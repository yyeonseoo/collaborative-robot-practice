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
        w, h = code.width + round(26 * MM), code.height + round(3 * MM)   # 튜브 둘레(약 53mm) 안에 들어가는 폭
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


# 시연 시나리오: (오더 번호 또는 None, 붙일 튜브의 캡 스티커 색, 장면 설명)
DEMO = [
    ("1001", "초록", "정상 → 초록 줄로 분류"),
    ("1005", "파랑", "응급 → 나중에 올려도 먼저 처리, 응급 전달 칸"),
    ("1002", "초록", "스티커 불일치 (응고검사인데 초록) → 사람 확인"),
    ("1004", "노랑", "캡을 빼고 올림 → 캡 없음 → 사람 확인"),
    ("1006", "노랑", "정상 → 노랑 줄로 분류"),
    ("1003", "파랑", "정상 → 파랑 줄로 분류 (예비)"),
    (None, "노랑", "라벨을 붙이지 않음 → 라벨 누락 → 사람 확인"),
]


def make_demo_sheet(path, copies=2):
    """내일 바로 인쇄할 시연용 한 장: 시나리오 표 + 라벨(예비 포함) + 인쇄 크기 확인 눈금"""
    from lis import load_orders
    orders = load_orders()
    page = Image.new("L", A4, 255)
    draw = ImageDraw.Draw(page)
    m = round(12 * MM)
    y = m
    draw.text((m, y), "PreLab QC 시연용 바코드 라벨", font=_font(16), fill=0)
    y += round(9 * MM)
    draw.text((m, y), "반드시 '실제 크기(100%)'로 인쇄  ·  아래 막대가 정확히 50mm인지 자로 확인", font=_font(9), fill=0)
    y += round(6 * MM)
    draw.rectangle([m, y, m + round(50 * MM), y + round(2 * MM)], fill=0)
    draw.text((m + round(52 * MM), y - round(1 * MM)), "← 50mm", font=_font(8), fill=0)
    y += round(7 * MM)

    # 시나리오 표
    draw.text((m, y), "붙이는 법: 라벨을 튜브 길이 방향(세로)으로, 캡 바로 아래부터 붙입니다. 캡 윗면에는 색 스티커.", font=_font(8), fill=0)
    y += round(7 * MM)
    for i, (oid, color, scene) in enumerate(DEMO, start=1):
        who = f"#{oid} {orders[oid]['patient']}" if oid in orders else "라벨 없음"
        draw.text((m, y), f"{i}.  {who:<12}   →  {color} 스티커 튜브   :  {scene}", font=_font(9), fill=0)
        y += round(6 * MM)
    y += round(5 * MM)
    draw.line([m, y, A4[0] - m, y], fill=160, width=3)
    y += round(6 * MM)

    # 라벨 (번호를 위에 적어 어느 시나리오용인지 표시)
    x, row_h, gap = m, 0, round(5 * MM)
    for i, (oid, color, _) in enumerate(DEMO, start=1):
        if oid not in orders:
            continue
        for _ in range(copies):
            label = make_label(orders[oid], "barcode")
            if x + label.width > A4[0] - m:
                x, y, row_h = m, y + row_h + gap, 0
            draw.text((x, y), f"{i}번 · {color}", font=_font(8), fill=0)
            page.paste(label, (x, y + round(5 * MM)))
            x += label.width + gap
            row_h = max(row_h, label.height + round(5 * MM))
    page.save(path, dpi=(DPI, DPI))
    pdf = path.with_suffix(".pdf")
    page.convert("RGB").save(pdf, resolution=DPI)  # PDF는 실제 크기 정보가 들어가 인쇄가 정확함
    return path, pdf


if __name__ == "__main__":
    from lis import load_orders
    out = make_sheet([make_label(o) for o in load_orders().values()], ROOT / "labels_qr.png")
    out += make_sheet([make_label(o, "barcode") for o in load_orders().values()], ROOT / "labels_barcode.png")
    out += make_test_sheet(ROOT / "labels_test.png")
    print("\n".join(str(p) for p in out))
