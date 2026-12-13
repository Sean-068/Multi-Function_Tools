"""
测试 / tests.

运行:  python -m unittest discover -s tests -v
不依赖 pytest, 只用标准库 unittest(本机装不了额外包也能跑)。

覆盖点(对应最容易回归的地方):
  1. 几何: 27 个预设全部能生成, 焊盘编号唯一, 庭院包住所有焊盘
  2. 导出: KiCad 括号配平 / STEP 引用完整 + 每条实体带分号 / DXF 段结构
  3. 脚本: Altium 脚本里焊盘数量与模型一致
  4. 视频: 分享文案提链接、抖音/小红书 HTML 抽取(用内置 fixture, 不联网)
  5. 总结: 无字幕/有简介时的降级行为
  6. API : 关键接口的冒烟测试
"""

from __future__ import annotations

import asyncio
import json
import re
import unittest

from app.services.footprint.exporters import allegro, altium, dxf, kicad_mod, step
from app.services.footprint.generator import SpecError, build
from app.services.footprint.spec import PRESETS, PackageSpec

# ---------------------------------------------------------------- 几何
class FootprintGeometryTests(unittest.TestCase):
    def test_all_presets_build(self):
        for p in PRESETS:
            with self.subTest(preset=p["name"]):
                fp = build(PackageSpec(**p))
                self.assertGreater(len(fp.pads), 0)
                nums = [p.number for p in fp.pads if p.number != "EP"]
                self.assertEqual(len(nums), len(set(nums)), "焊盘编号重复")
                self.assertEqual(len(nums), p["pin_count"], "焊盘数与 pin_count 不一致")

    def test_courtyard_contains_pads(self):
        for p in PRESETS:
            with self.subTest(preset=p["name"]):
                fp = build(PackageSpec(**p))
                cx1, cy1, cx2, cy2 = fp.courtyard
                for pad in fp.pads:
                    x1, y1, x2, y2 = pad.bounds()
                    self.assertGreaterEqual(x1, cx1 - 1e-6)
                    self.assertGreaterEqual(y1, cy1 - 1e-6)
                    self.assertLessEqual(x2, cx2 + 1e-6)
                    self.assertLessEqual(y2, cy2 + 1e-6)

    def test_pad_centers_on_grid(self):
        """SOIC-8 的焊盘中心应在 ±2.475, x = ±1.905/±0.635 (与 KiCad 官方库一致)。"""
        fp = build(PackageSpec(**PRESETS[7]))  # SOIC-8
        ys = {round(p.y, 3) for p in fp.pads}
        xs = sorted({round(p.x, 3) for p in fp.pads})
        self.assertEqual(ys, {2.475, -2.475})
        self.assertEqual(xs, [-1.905, -0.635, 0.635, 1.905])

    def test_pin1_position_dual(self):
        fp = build(PackageSpec(**PRESETS[7]))
        p1 = next(p for p in fp.pads if p.number == "1")
        self.assertLess(p1.x, 0)
        self.assertLess(p1.y, 0)  # 双列: 1 号脚左下(Altium/Allegro 惯例)

    def test_qfp_numbering_counterclockwise(self):
        fp = build(PackageSpec(family="QFP", pin_count=32, pitch=0.8, body_x=7, body_y=7,
                               lead_width=0.45, lead_length=0.6, span=9.0))
        p1 = next(p for p in fp.pads if p.number == "1")
        p8 = next(p for p in fp.pads if p.number == "8")
        p9 = next(p for p in fp.pads if p.number == "9")
        self.assertAlmostEqual(p1.x, p8.x, places=3)   # 1、8 同属左边
        self.assertGreater(p1.y, p8.y)                 # 1 在最上, 向下编号
        self.assertLess(p9.y, p8.y)                    # 9 转到下边
        self.assertLess(p1.x, 0)                       # 1 号脚在左上

    def test_bad_params(self):
        with self.assertRaises(SpecError):
            build(PackageSpec(family="SOIC", pin_count=7, pitch=1.27))
        with self.assertRaises(SpecError):
            build(PackageSpec(family="QFP", pin_count=30, pitch=0.5))
        with self.assertRaises(SpecError):
            build(PackageSpec(family="QFN", pin_count=32, pitch=0.5, lead_width=0.6, body_x=5, body_y=5))


# ---------------------------------------------------------------- 导出
class ExporterTests(unittest.TestCase):
    def setUp(self):
        self.fp = build(PackageSpec(**PRESETS[7]))  # SOIC-8

    def test_kicad_mod(self):
        text = kicad_mod.export(self.fp)
        self.assertEqual(kicad_mod.validate(text), [])
        self.assertEqual(text.count("(pad "), len(self.fp.pads))
        self.assertIn('(layer "F.Cu")', text)

    def test_step(self):
        text = step.export(self.fp)
        self.assertEqual(step.selfcheck(text), [])
        for line in text.splitlines():
            if line.startswith("#"):
                self.assertTrue(line.endswith(";"), "STEP 实体缺少分号: " + line[:40])
        self.assertIn("AUTOMOTIVE_DESIGN", text)

    def test_step_entities_balanced(self):
        text = step.export(self.fp)
        data = text.split("DATA;")[1].split("ENDSEC;")[0]
        depth = 0
        for ch in data:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                self.assertGreaterEqual(depth, 0)
        self.assertEqual(depth, 0)

    def test_dxf(self):
        text = dxf.export(self.fp)
        self.assertEqual(dxf.selfcheck(text), [])
        # 焊盘矩形 4 条边 + 丝印/装配/庭院矩形同样是 LINE
        self.assertGreaterEqual(text.count("\nLINE\n"), len(self.fp.pads) * 4)
    def test_altium_script(self):
        text = altium.export(self.fp)
        self.assertEqual(text.count("Footprint.AddPCBObject(Pad);"), len(self.fp.pads))
        self.assertIn("Function MM(V : Real) : TCoord;", text)
        self.assertIn("Procedure BuildFootprint;", text)

    def test_allegro_export(self):
        files = allegro.export(self.fp)
        pads = [k for k in files if k.endswith(".pad")]
        self.assertTrue(pads)
        for k in pads:
            body = files[k]
            self.assertIn("PAD_STACK_NAME", body)
            self.assertIn("UNITS  MM", body)
        place = next(v for k, v in files.items() if k.endswith("_place.csv"))
        self.assertEqual(len(place.strip().splitlines()), len(self.fp.pads) + 1)  # 含表头


# ---------------------------------------------------------------- 视频工具
class VideoUtilTests(unittest.TestCase):
    def test_extract_url_from_share_text(self):
        from app.services.video.registry import extract_url

        txt = "7.99 复制打开抖音，看看【某某】的作品 https://v.douyin.com/abcDEFg/ 复制此链接"
        self.assertEqual(extract_url(txt), "https://v.douyin.com/abcDEFg/")

    def test_extract_url_none(self):
        from app.services.video.registry import extract_url

        self.assertEqual(extract_url("没有链接"), "")

    def test_parser_pick(self):
        from app.services.video.registry import pick_parser

        self.assertEqual(pick_parser("https://www.bilibili.com/video/BV1xx411c7mD").name, "bilibili")
        self.assertEqual(pick_parser("https://v.douyin.com/xx/").name, "douyin")
        self.assertEqual(pick_parser("https://www.xiaohongshu.com/explore/abcdef").name, "xiaohongshu")
        self.assertEqual(pick_parser("https://example.com/a.mp4").name, "generic")

    def test_safe_filename(self):
        from app.services.video.store import safe_filename

        self.assertNotIn("/", safe_filename("a/b:c*d?.mp4"))
        self.assertTrue(safe_filename("   "))

    def test_json_after_marker_with_undefined(self):
        from app.services.video.http import extract_json_after

        html = '<script>window.__INITIAL_STATE__={"a":undefined,"b":{"c":1},}</script>'
        data = extract_json_after(html, "__INITIAL_STATE__")
        self.assertEqual(data["a"], None)
        self.assertEqual(data["b"]["c"], 1)


class DouyinParseTests(unittest.TestCase):
    """用内置 HTML 样张验证抽取逻辑(不联网)。"""

    HTML = (
        "<html><script>window._ROUTER_DATA = "
        + json.dumps(
            {
                "loaderData": {
                    "video_(id)/page": {
                        "videoInfoRes": {
                            "item_list": [
                                {
                                    "aweme_id": "7300000000000000000",
                                    "desc": "测试作品 #测试",
                                    "create_time": 1700000000,
                                    "author": {"nickname": "作者A", "unique_id": "uid1",
                                               "avatar_thumb": {"url_list": ["https://x/a.jpg"]}},
                                    "video": {
                                        "duration": 15000,
                                        "height": 1080,
                                        "play_addr": {"url_list": [
                                            "https://aweme.snssdk.com/aweme/v1/playwm/?video_id=v0&ratio=720p"
                                        ]},
                                        "cover": {"url_list": ["https://x/c.jpg"]},
                                        "bit_rate": [
                                            {"gear_name": "高清 1080P", "bit_rate": 2000000, "width": 1920,
                                             "height": 1080, "format": "mp4",
                                             "play_addr": {"url_list": [
                                                 "https://aweme.snssdk.com/aweme/v1/playwm/?video_id=v1"
                                             ]}}
                                        ],
                                    },
                                    "music": {"title": "原声", "play_url": {"url_list": ["https://x/m.mp3"]}},
                                    "statistics": {"digg_count": 10, "comment_count": 2},
                                    "text_extra": [{"hashtag_name": "测试"}],
                                }
                            ]
                        }
                    }
                }
            },
            ensure_ascii=False,
        )
        + ";</script></html>"
    )

    def test_parse(self):
        from app.services.video import http as H
        from app.services.video.douyin import DouyinParser

        async def fake_get_text(url, **kw):
            return url, self.HTML

        original = H.get_text
        H.get_text = fake_get_text
        try:
            info = asyncio.run(DouyinParser().parse("https://www.douyin.com/video/7300000000000000000"))
        finally:
            H.get_text = original

        self.assertEqual(info.title, "测试作品 #测试")
        self.assertEqual(info.author, "作者A")
        self.assertAlmostEqual(info.duration, 15.0)
        videos = [v for v in info.variants if v.kind == "video"]
        self.assertTrue(videos)
        for v in videos:
            self.assertNotIn("playwm", v.url, "无水印处理失效")
        self.assertIn("测试", info.tags)


class DouyinDomTests(unittest.TestCase):
    """抖音改为"本机浏览器渲染"后的 DOM 抽取逻辑(纯函数, 不联网/不起浏览器)。"""

    DOM = (
        "<html><head><title>测试标题 - 抖音</title>"
        '<meta name="description" content="这是简介内容 - 某某作者于20251206发布在抖音，已经收获了1.2万个喜欢">'
        "</head><body>"
        '<script>var a="https://v11-weba.douyinvod.com/aaa/bbb/video/tos/cn/tos-cn-ve-15/xyz/?a=6383&amp;mime_type=video_mp4&amp;__vid=7580741775929724196";</script>'
        '<script>var b="https://v26-web.douyinvod.com/ccc/ddd/video/tos/cn/tos-cn-ve-15/xyz/?a=6383&amp;mime_type=video_mp4&amp;__vid=7580741775929724196";</script>'
        '<script>var c="https://v11-weba.douyinvod.com/eee/fff/video/tos/cn/tos-cn-ve-15/other/?a=6383&amp;mime_type=video_mp4&amp;__vid=999999";</script>'
        '<script>var d="https://v11-weba.douyinvod.com/ggg/hhh/video/tos/cn/tos-cn-ve-15/cover/?a=6383&amp;mime_type=image_jpeg&amp;__vid=7580741775929724196";</script>'
        "</body></html>"
    )

    def test_from_dom(self):
        from app.services.video.douyin import DouyinParser

        info, diag = DouyinParser()._from_dom(self.DOM, "7580741775929724196", "https://www.douyin.com/video/x")
        self.assertEqual(diag["urls"], 4)
        self.assertEqual(diag["rejected_vid"], 1)
        self.assertEqual(diag["rejected_mime"], 1)
        self.assertEqual(info.title, "测试标题")
        self.assertEqual(info.author, "某某作者")
        self.assertEqual(len(info.variants), 1, "同一路流的多 CDN 副本应去重")
        url = info.variants[0].url
        self.assertIn("mime_type=video_mp4", url)
        self.assertNotIn("&amp;", url, "HTML 转义必须还原")
        self.assertIn("__vid=7580741775929724196", url)

    def test_filters_other_video_and_non_mp4(self):
        from app.services.video.douyin import DouyinParser

        info, _diag = DouyinParser()._from_dom(self.DOM, "7580741775929724196", "https://x")
        joined = " ".join(v.url for v in info.variants)
        self.assertNotIn("__vid=999999", joined, "不能抓到推荐位/合集的相邻视频")
        self.assertNotIn("mime_type=image_jpeg", joined)

    def test_iso_duration(self):
        from app.services.video.douyin import _iso_duration

        self.assertEqual(_iso_duration("PT0H0M16S"), 16.0)
        self.assertEqual(_iso_duration("PT1M5S"), 65.0)
        self.assertEqual(_iso_duration("PT1H"), 3600.0)
        self.assertEqual(_iso_duration(""), 0.0)


class DouyinStreamSelectTests(unittest.TestCase):
    """从浏览器请求记录里挑流: 既要拿全(含不带 __vid 的高码率流), 又不能下错相邻作品。"""

    @staticmethod
    def _u(vid="", br="1000", ft="SESS1", path="a1", host="v11-weba.douyinvod.com"):
        q = [f"mime_type=video_mp4", f"br={br}", f"ft={ft}"]
        if vid:
            q.append(f"__vid={vid}")
        # path 放在 /video/tos/ 之后: 那里才是流的身份(去重键取的就是这段)
        return f"https://{host}/sig123/video/tos/cn/tos-cn-ve-15/{path}/?{'&'.join(q)}"

    def test_keeps_higher_bitrate_without_vid_same_session(self):
        from app.services.video.douyin import _select_streams

        target = "7581086331011353856"
        urls = [
            self._u(vid=target, br="1000", ft="SESS1", path="low"),
            self._u(vid="", br="1611", ft="SESS1", path="high"),  # 不带 __vid 但同一次播放会话
        ]
        picked, diag = _select_streams(urls, target)
        self.assertEqual(len(picked), 2)
        self.assertEqual(picked[0][1], 1611, "码率高的应排在最前, 作为原画")
        self.assertEqual(diag["rejected_vid"], 0)

    def test_rejects_other_video_and_other_session(self):
        from app.services.video.douyin import _select_streams

        target = "7581086331011353856"
        urls = [
            self._u(vid=target, br="1000", ft="SESS1", path="mine"),
            self._u(vid="999999", br="2000", ft="SESS2", path="other"),   # 别的作品
            self._u(vid="", br="1500", ft="SESS9", path="stranger"),      # 别的会话
        ]
        picked, _diag = _select_streams(urls, target)
        joined = " ".join(u for u, _ in picked)
        self.assertIn("/mine/", joined)
        self.assertNotIn("/other/", joined)
        self.assertNotIn("/stranger/", joined)

    def test_dedupes_cdn_copies_and_bitrates(self):
        from app.services.video.douyin import _select_streams

        target = "7581086331011353856"
        urls = [
            self._u(vid=target, br="1000", path="same", host="v11-weba.douyinvod.com"),
            self._u(vid=target, br="1000", path="same", host="v26-web.douyinvod.com"),  # 同流不同 CDN
            self._u(vid=target, br="1611", path="other"),
            self._u(vid=target, br="1611", path="other2"),  # 同码率另一份, 只留一条
        ]
        picked, _diag = _select_streams(urls, target)
        self.assertEqual([br for _u, br in picked], [1611, 1000])

    def test_ignores_non_video(self):
        from app.services.video.douyin import _select_streams

        target = "7581086331011353856"
        urls = [
            self._u(vid=target, br="1000", path="v"),
            "https://v11-weba.douyinvod.com/x/video/tos/cn/x/?mime_type=image_jpeg&br=1&__vid=" + target,
            "https://v11-weba.douyinvod.com/x/video/tos/cn/x/?mime_type=audio_mp4&br=1&__vid=" + target,
        ]
        picked, diag = _select_streams(urls, target)
        self.assertEqual(len(picked), 1)
        self.assertEqual(diag["rejected_mime"], 2)

    def test_unescapes_html_entities(self):
        from app.services.video.douyin import _select_streams

        target = "7581086331011353856"
        u = self._u(vid=target).replace("&", "&amp;")
        picked, _diag = _select_streams([u], target)
        self.assertEqual(len(picked), 1)
        self.assertNotIn("&amp;", picked[0][0])


class Mp4HeadTests(unittest.TestCase):
    """时长校验用: 从文件头读 mvhd, 判断"是不是同一支片子"。"""

    @staticmethod
    def _mvhd(version: int, timescale: int, duration: int) -> bytes:
        import struct

        head = b"mvhd" + bytes([version, 0, 0, 0])
        if version == 0:
            body = struct.pack(">II", 0, 0) + struct.pack(">II", timescale, duration)
        else:
            body = b"\x00" * 16 + struct.pack(">I", timescale) + struct.pack(">Q", duration)
        return head + body + b"\x00" * 32

    def test_version0(self):
        from app.services.video.douyin import _mp4_duration

        self.assertAlmostEqual(_mp4_duration(self._mvhd(0, 1000, 16213)), 16.21, places=2)

    def test_version1(self):
        from app.services.video.douyin import _mp4_duration

        self.assertAlmostEqual(_mp4_duration(self._mvhd(1, 90000, 90000 * 16)), 16.0, places=2)

    def test_missing_moov(self):
        from app.services.video.douyin import _mp4_duration

        self.assertEqual(_mp4_duration(b"\x00\x00\x00 ftypisom" + b"\x00" * 100), 0.0)


class BrowserBridgeTests(unittest.TestCase):
    def test_find_chrome_does_not_raise(self):
        from app.services.video import browser

        # 找不到也应返回 None 而不是抛异常
        path = browser.find_chrome()
        self.assertTrue(path is None or isinstance(path, str))


class XhsParseTests(unittest.TestCase):
    HTML = (
        "<script>window.__INITIAL_STATE__="
        + json.dumps(
            {
                "note": {
                    "noteDetailMap": {
                        "abcdef0123456789abcdef01": {
                            "note": {
                                "noteId": "abcdef0123456789abcdef01",
                                "title": "笔记标题",
                                "desc": "笔记正文 内容",
                                "type": "video",
                                "user": {"nickname": "小红薯"},
                                "video": {
                                    "media": {
                                        "stream": {"h264": [{"masterUrl": "https://sns-video/x.mp4",
                                                             "width": 1080, "height": 1920, "size": 1234}]},
                                        "video": {"duration": 30000, "consumer": {"originVideoKey": "k/abc"}},
                                    }
                                },
                                "imageList": [{"urlDefault": "https://x/i.jpg"}],
                                "tagList": [{"name": "旅行"}],
                                "interactInfo": {"likedCount": "100"},
                            }
                        }
                    }
                }
            },
            ensure_ascii=False,
        )
        + "</script>"
    )

    def test_parse(self):
        from app.services.video import http as H
        from app.services.video.xiaohongshu import XiaohongshuParser

        async def fake_get_text(url, **kw):
            return url, self.HTML

        original = H.get_text
        H.get_text = fake_get_text
        try:
            info = asyncio.run(XiaohongshuParser().parse("https://www.xiaohongshu.com/explore/abcdef0123456789abcdef01"))
        finally:
            H.get_text = original

        self.assertEqual(info.title, "笔记标题")
        self.assertEqual(info.author, "小红薯")
        self.assertTrue(any("sns-video" in v.url for v in info.variants))
        self.assertTrue(any("xhscdn" in v.url for v in info.variants), "originVideoKey 兜底失效")
        self.assertEqual(info.images, ["https://x/i.jpg"])


# ---------------------------------------------------------------- 总结
class SummaryTests(unittest.TestCase):
    def test_heuristic_from_description(self):
        from app.services.summary import summarize
        from app.services.video.base import VideoInfo

        info = VideoInfo(
            platform="bilibili",
            video_id="BV1",
            title="测试视频",
            source_url="https://x",
            description="这是一段用于测试的简介内容。它包含多个句子，用来验证抽取式摘要是否工作。"
            "摘要应当挑选出有信息量的句子，而不是随机拼接。最后一句用于补充长度。",
        )
        out = asyncio.run(summarize(info))
        self.assertEqual(out["engine"], "heuristic")
        self.assertTrue(out["points"])
        self.assertTrue(out["tldr"])

    def test_empty(self):
        from app.services.summary import summarize
        from app.services.video.base import VideoInfo

        info = VideoInfo(platform="douyin", video_id="1", title="只有标题", source_url="https://x")
        out = asyncio.run(summarize(info))
        self.assertEqual(out["engine"], "none")
        self.assertTrue(out["note"])


# ---------------------------------------------------------------- API 冒烟
class ApiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from fastapi.testclient import TestClient

            from app.main import app
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"TestClient 不可用: {exc}")
        cls.client = TestClient(app)

    def test_health(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

    def test_index(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("多功能工具箱", r.text)

    def test_families(self):
        d = self.client.get("/api/footprint/families").json()
        self.assertTrue(d["ok"])
        self.assertGreaterEqual(len(d["data"]["families"]), 6)

    def test_generate(self):
        r = self.client.post("/api/footprint/generate", json={"preset": "QFN-32_5x5mm_P0.5mm"})
        self.assertEqual(r.status_code, 200)
        d = r.json()["data"]
        self.assertEqual(d["name"], "QFN-32_5x5mm_P0.5mm")
        self.assertTrue(any(c["format"] == "KiCad" and c["ok"] for c in d["checks"]))
        self.assertTrue(d["zip_url"])

    def test_generate_bad_spec(self):
        r = self.client.post("/api/footprint/generate", json={"spec": {"family": "SOIC", "pin_count": 7, "pitch": 1.27}})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["ok"])

    def test_preview(self):
        r = self.client.post("/api/footprint/preview", json={"spec": {"family": "DIP", "pin_count": 8, "pitch": 2.54,
                                                                    "row_spacing": 7.62, "body_x": 9.4, "body_y": 6.4}})
        self.assertEqual(r.status_code, 200)
        self.assertIn("<svg", r.json()["data"]["svg"])

    def test_video_bad_url(self):
        r = self.client.post("/api/video/parse", json={"url": "不是链接"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "no_url")


if __name__ == "__main__":
    unittest.main(verbosity=2)
