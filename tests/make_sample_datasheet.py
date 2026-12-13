"""
生成一份"仿真规格书"测试样张 / synthetic datasheet fixture.

用途: 让接手者不用到处找真实 datasheet 就能验证 PDF 解析链路。
运行: python tests/make_sample_datasheet.py

生成 tests/fixtures/sample_qfn32.pdf, 内含常见的封装尺寸表文字
(pitch / body / terminal / 焊盘 等关键字), 用来验证 datasheet.py 的抽取。
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parent / "fixtures" / "sample_qfn32.pdf"

TEXT = """ACME Semiconductor  ACM-32A  Ultra Low Noise LDO

1. General Description
The ACM-32A is a low dropout regulator delivered in a 32-lead QFN package.

2. Package Information
Package: QFN-32   Body 5.0 x 5.0 mm   Pitch 0.5 mm
Terminal length L = 0.40 mm, Terminal width b = 0.25 mm
Exposed pad 3.10 x 3.10 mm
Overall height A = 0.90 mm

3. Mechanical Dimensions (mm)
Symbol   Min     Nom     Max
A        0.80    0.85    0.90
A1       0.00    0.02    0.05
D        4.90    5.00    5.10
E        4.90    5.00    5.10
e        -       0.50    -
b        0.20    0.25    0.30
L        0.35    0.40    0.45

4. Recommended Land Pattern
Pad width 0.28 mm, pad length 0.55 mm, pitch 0.5 mm
Thermal pad 3.10 x 3.10 mm with 4 paste windows

5. Pin Configuration
Pin 1  VIN     Pin 9   GND
"""


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4
    page.insert_textbox(
        pymupdf.Rect(56, 56, 539, 786),
        TEXT,
        fontsize=11,
        fontname="helv",
        lineheight=1.55,
    )
    doc.save(str(OUT))
    doc.close()
    print("written:", OUT)


if __name__ == "__main__":
    main()
