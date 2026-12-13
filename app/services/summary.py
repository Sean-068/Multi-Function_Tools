"""
内容总结 / summarization.

两种引擎, 自动选择, 前端会显示到底用了哪个(避免"假装 AI"):
  1) llm      : 环境变量配置了 OpenAI 兼容接口时使用, 质量最好。
  2) heuristic: 无 Key 时本地抽取式摘要(词频打分 + 位置加权), 纯离线、零成本。

【交接提示】要换成公司内部模型/其它厂商, 只改 _llm_chat() 里的请求体即可,
其余流程(map-reduce、JSON 解析、降级)都能复用。
"""

from __future__ import annotations

import json
import re
from collections import Counter

import httpx

from app import config
from app.services.video.base import VideoInfo

# ---------------------------------------------------------------- public
async def summarize(info: VideoInfo, style: str = "brief") -> dict:
    text = info.plain_text()
    chapters = info.chapters or []
    body = _transcript(info)

    if len(body.strip()) < 40 and len(info.description.strip()) < 20:
        return {
            "engine": "none",
            "tldr": info.title,
            "points": [],
            "outline": [{"title": c.get("name", ""), "desc": c.get("time", "")} for c in chapters],
            "tags": info.tags,
            "note": "该视频既没有字幕也没有有效简介, 无法自动总结。"
            " 后续可接入 ASR(whisper) 从音轨转写后再总结, 见 docs/roadmap.md。",
            "transcript_chars": len(body),
        }

    if config.LLM_BASE_URL and config.LLM_API_KEY:
        try:
            result = await _llm_summary(info, body or info.description, style)
            result["engine"] = "llm"
            result["engine_label"] = f"大模型 · {config.LLM_MODEL}"
            result["transcript_chars"] = len(body)
            if chapters and not result.get("outline"):
                result["outline"] = [{"title": c.get("name", ""), "desc": c.get("time", "")} for c in chapters]
            return result
        except Exception as exc:  # noqa: BLE001 - LLM 失败必须降级, 不能让接口 500
            fallback = _heuristic(info)
            fallback["note"] = f"大模型调用失败({type(exc).__name__}: {str(exc)[:120]}), 已降级为本地摘要。"
            fallback["transcript_chars"] = len(body)
            return fallback

    out = _heuristic(info)
    out["transcript_chars"] = len(body)
    if chapters:
        out["outline"] = [{"title": c.get("name", ""), "desc": c.get("time", "")} for c in chapters] + out["outline"]
    return out


# ---------------------------------------------------------------- llm
_SYSTEM = (
    "你是严谨的视频内容分析助手。只依据给定文本, 不要编造文本里没有的信息。"
    "输出必须是合法 JSON, 不要 markdown 代码块之外的任何文字。"
)

_USER_TMPL = """请分析以下视频信息并输出 JSON, 字段:
- tldr: 一句话总结(≤40字)
- points: 3-7 条要点, 每条≤60字, 具体、可验证
- outline: 2-6 段内容大纲, 每项 {{"title": "小节名", "desc": "该段讲了什么(≤30字)"}}
- tags: 3-6 个主题标签

视频信息:
{text}
"""

_CHUNK_TMPL = """以下是一段视频字幕的其中一部分。请只输出该部分的要点, 每行一条, 以 "- " 开头, 不要总结全文。
{text}
"""


async def _llm_chat(messages: list[dict], temperature: float = 0.2) -> str:
    payload = {
        "model": config.LLM_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": 1200,
    }
    headers = {"Authorization": f"Bearer {config.LLM_API_KEY}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=120, trust_env=True) as c:
        r = await c.post(f"{config.LLM_BASE_URL}/chat/completions", json=payload, headers=headers)
        r.raise_for_status()
        data = r.json()
    return data["choices"][0]["message"]["content"]


async def _llm_summary(info: VideoInfo, body: str, style: str) -> dict:
    text = body[:12000]
    # 长文本先 map 分段提要点, 再 reduce, 控制单次上下文
    if len(text) > 4000:
        chunks = _chunk(text, 3500)
        partials: list[str] = []
        for ch in chunks[:6]:
            partials.append(await _llm_chat([{"role": "user", "content": _CHUNK_TMPL.format(text=ch)}]))
        condensed = "\n".join(f"【第{i+1}段】\n{p}" for i, p in enumerate(partials))
        prompt_text = (
            f"标题: {info.title}\n作者: {info.author}\n简介: {info.description[:600]}\n"
            f"分段要点:\n{condensed[:8000]}"
        )
    else:
        prompt_text = f"标题: {info.title}\n作者: {info.author}\n简介: {info.description[:600]}\n字幕:\n{text}"

    if style == "detailed":
        prompt_text += "\n\n(请给出更详细的分析, points 可 6-8 条)"
    raw = await _llm_chat(
        [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": _USER_TMPL.format(text=prompt_text)}]
    )
    return _parse_json_block(raw, fallback_title=info.title)


def _parse_json_block(raw: str, fallback_title: str) -> dict:
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return {"tldr": fallback_title, "points": [raw.strip()[:200]], "outline": [], "tags": []}
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {"tldr": fallback_title, "points": [raw.strip()[:200]], "outline": [], "tags": []}
    return {
        "tldr": str(data.get("tldr", "")).strip() or fallback_title,
        "points": [str(p).strip() for p in (data.get("points") or []) if str(p).strip()][:10],
        "outline": [
            {"title": str(o.get("title", "")).strip(), "desc": str(o.get("desc", "")).strip()}
            for o in (data.get("outline") or [])
            if isinstance(o, dict)
        ][:8],
        "tags": [str(t).strip() for t in (data.get("tags") or []) if str(t).strip()][:8],
    }


# ---------------------------------------------------------------- heuristic
_STOP = set(
    "的了呢吧啊就把被让给对和与及或是在有没这那什么怎么为什么可以我们你们他们自己一个这个那个"
    "因为所以但是然后如果还是已经非常真的很多一些这样那样时候现在大家觉得知道可能应该"
    "视频内容什么话说的看吧嗯哦哈哈哈"
)
_SPLIT = re.compile(r"(?<=[。！？!?；;\n])")


def _transcript(info: VideoInfo) -> str:
    if not info.subtitles:
        return ""
    texts = [c.text.strip() for c in info.subtitles if c.text.strip()]
    # 字幕有大量重复片段(B 站滚动字幕), 去重相邻重复
    out, prev = [], ""
    for t in texts:
        if t != prev:
            out.append(t)
        prev = t
    return "".join(out)


def _chunk(text: str, size: int) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]


def _tokens(s: str) -> list[str]:
    s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", " ", s)
    out = []
    for w in re.findall(r"[A-Za-z0-9]{2,}", s):
        out.append(w.lower())
    han = re.findall(r"[\u4e00-\u9fff]", s)
    out.extend("".join(han[i : i + 2]) for i in range(len(han) - 1))
    return [t for t in out if t not in _STOP]


def _heuristic(info: VideoInfo) -> dict:
    body = _transcript(info)
    source = body or info.description
    sents = [s.strip() for s in _SPLIT.split(source) if len(s.strip()) >= 8]
    if len(sents) < 3 and info.description:
        sents = [s.strip() for s in _SPLIT.split(info.description) if len(s.strip()) >= 6]
    # 过滤无实义的碎片(纯参数/符号行, 如 "id=12205"), 否则摘要质量会被拖低
    sents = [s for s in sents if _meaningful(s)]

    freq = Counter()
    for s in sents:
        freq.update(set(_tokens(s)))

    scored = []
    for i, s in enumerate(sents):
        toks = _tokens(s)
        if not toks:
            continue
        score = sum(freq[t] for t in toks) / (len(toks) ** 0.5 + 1)
        score *= 1.25 if i < 3 else 1.0  # 开头几句通常是主旨
        scored.append((score, i, s))

    top = sorted(scored, reverse=True)[:7]
    top.sort(key=lambda x: x[1])  # 还原时间顺序

    points = []
    for _, _, s in top:
        s = s.strip(" ，,、")
        if len(s) > 90:
            s = s[:88] + "…"
        if s and all(_sim(s, p) < 0.7 for p in points):
            points.append(s)

    tldr = points[0] if points else (info.description[:50] or info.title)
    if len(tldr) > 50:
        tldr = tldr[:48] + "…"

    return {
        "engine": "heuristic",
        "engine_label": "本地抽取式摘要(未配置大模型)",
        "tldr": tldr,
        "points": points[:7],
        "outline": [],
        "tags": info.tags[:6] or [t for t, _ in freq.most_common(5)],
        "note": "" if body else "未取到字幕, 摘要素材仅来自视频简介, 可能偏薄。",
    }


def _meaningful(s: str) -> bool:
    """一句话至少要有 4 个汉字(或 20 个字母), 且不是纯键值/参数行。"""
    cjk = len(re.findall(r"[\u4e00-\u9fff]", s))
    latin = len(re.findall(r"[A-Za-z]", s))
    if re.match(r"^[\w\-\.=:/]{0,24}=?\s*[\d\.]+$", s):
        return False
    return cjk >= 4 or latin >= 20


def _sim(a: str, b: str) -> float:
    sa, sb = set(_tokens(a)), set(_tokens(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)
