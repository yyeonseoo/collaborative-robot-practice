"""튜브 라벨(QR 또는 세로 바코드) 인쇄용 A4 이미지 만들기.

인쇄할 때는 반드시 '실제 크기(100%)'로 인쇄하세요. 300dpi 기준입니다.
"""

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config import ROOT, TUBE_NAME
from lis import required_tube

DPI = 300
MM = DPI / 25.4
A4 = (round(210 * MM), round(297 * MM))
FONT_FILE = "C:/Windows/Fonts/malgun.ttf"

# ── EAN-13 (병원 튜브처럼 세로로 붙이는 1D 바코드) ──────────────
_L = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"]
_G = ["0100111", "0110011", "0011011", "0100001", "0011101", "0111001", "0000101", "0010001", "0001001", "0010111"]
_R = ["1110010", "1100110", "1101100", "1000010", "1011100", "1001110", "1010000", "1000100", "1001000", "1110100"]
_PARITY = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"]


def ean13(order_id):
    """오더 번호 → 13자리 EAN 문자열 (앞자리 2 = 매장 내부용 코드)."""
    body = "2" + str(order_id).zfill(11)
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(body))
    return body + str((10 - total % 10) % 10)


def order_from_code(text):
    """QR(오더 번호 그대로) 또는 EAN-13 바코드 문자열 → 오더 번호."""
    text = (text or "").strip()
    if len(text) == 13 and text.isdigit() and text[0] == "2":
        return str(int(text[1:12]))
    return text or None


def _ean_bits(code):
    first, left, right = int(code[0]), code[1:7], code[7:]
    bits = "101"
    for d, p in zip(left, _PARITY[first]):
        bits += (_L if p == "L" else _G)[int(d)]
    bits += "01010"
    for d in right:
        bits += _R[int(d)]
    return bits + "101"


def barcode_image(order_id, module_mm=0.4, bar_mm=10):
    # 0.4mm: 지름 14mm 튜브 곡면 시뮬레이션에서 가장 안정적 (15개 조건 중 14개 판독)
    """세로 방향 바코드(흰 바탕 검정 막대) PIL 이미지."""
    bits = "0" * 9 + _ean_bits(ean13(order_id)) + "0" * 9
    module = max(1, round(module_mm * MM))
    row = np.array([0 if b == "1" else 255 for b in bits], np.uint8).repeat(module)
    img = np.tile(row, (round(bar_mm * MM), 1))
    return Image.fromarray(img).rotate(90, expand=True)


def qr_image(text, size_mm):
    qr = cv2.QRCodeEncoder.create().encode(str(text))
    px = round(size_mm * MM)
    qr = cv2.resize(qr, (px, px), interpolation=cv2.INTER_NEAREST)
    return Image.fromarray(qr)


def _font(pt):
    return ImageFont.truetype(FONT_FILE, round(pt / 72 * DPI))


def make_label(order, style="qr", qr_mm=12):
    """튜브 한 개용 라벨 이미지. 액체가 보이도록 라벨 폭은 둘레의 절반 정도로 작게."""
    need = required_tube(order)
    lines = [
        (f"#{order['order_id']}" + ("  응급" if order.get("stat") == "1" else ""), 9),
        (order["patient"], 8),
        (order["test"], 6),
        (f"튜브: {TUBE_NAME.get(need, '?')}", 6),
    ]
    if style == "qr":
        w, h = round(26 * MM), round(qr_mm * MM + 22 * MM)
        label = Image.new("L", (w, h), 255)
        code = qr_image(order["order_id"], qr_mm)
        label.paste(code, ((w - code.width) // 2, round(1.5 * MM)))
        y = code.height + round(2.5 * MM)
        x = round(1.5 * MM)
    else:
        code = barcode_image(order["order_id"])
        w, h = round(28 * MM), code.height + round(3 * MM)
        label = Image.new("L", (w, h), 255)
        label.paste(code, (round(1 * MM), round(1.5 * MM)))
        y = round(3 * MM)
        x = code.width + round(2 * MM)
    draw = ImageDraw.Draw(label)
    for text, pt in lines:
        font = _font(pt)
        draw.text((x, y), text, font=font, fill=0)
        y += font.size + round(1 * MM)
    draw.rectangle([0, 0, w - 1, h - 1], outline=160)  # 자르는 선
    return label


def make_sheet(labels, path):
    """라벨 이미지들을 A4 한 장(넘치면 여러 장)에 배치해 PNG로 저장."""
    margin, gap = round(10 * MM), round(4 * MM)
    pages, page, x, y, row_h = [], Image.new("L", A4, 255), margin, margin, 0
    for label in labels:
        if x + label.width > A4[0] - margin:
            x, y, row_h = margin, y + row_h + gap, 0
        if y + label.height > A4[1] - margin:
            pages.append(page)
            page, x, y, row_h = Image.new("L", A4, 255), margin, margin, 0
        page.paste(label, (x, y))
        x += label.width + gap
        row_h = max(row_h, label.height)
    pages.append(page)
    saved = []
    for i, p in enumerate(pages, start=1):
        out = path if len(pages) == 1 else path.with_name(f"{path.stem}_{i}{path.suffix}")
        p.save(out, dpi=(DPI, DPI))
        saved.append(out)
    return saved


def make_test_sheet(path):
    """인식률 테스트용: QR 크기별 + 바코드 막대 굵기별 라벨."""
    sample = {"order_id": "1001", "patient": "테스트", "test": "CBC(혈액 수치)", "stat": "0"}
    labels = [make_label(sample, "qr", size) for size in (8, 10, 12, 15)]
    for module in (0.33, 0.4, 0.5):
        img = barcode_image("1001", module_mm=module)
        draw = ImageDraw.Draw(img)
        draw.text((2, 2), f"{module}mm", font=_font(5), fill=0)
        labels.append(img)
    return make_sheet(labels, path)


if __name__ == "__main__":
    from lis import load_orders
    out = make_sheet([make_label(o) for o in load_orders().values()], ROOT / "labels_qr.png")
    out += make_sheet([make_label(o, "barcode") for o in load_orders().values()], ROOT / "labels_barcode.png")
    out += make_test_sheet(ROOT / "labels_test.png")
    print("\n".join(str(p) for p in out))
