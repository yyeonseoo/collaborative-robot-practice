"""가상 병원 전산(LIS): 검사 오더 CSV + 검사별 필요 튜브.

orders.csv 한 줄 = 튜브 한 개에 대한 오더.
라벨의 QR/바코드에는 오더 번호(order_id)가 들어갑니다.
"""

import csv
from datetime import datetime
from pathlib import Path

ORDERS_FILE = Path(__file__).resolve().with_name("orders.csv")
FIELDS = ["order_id", "patient", "ward", "test", "stat", "ordered_at", "status"]

# 검사 → 필요한 튜브 종류
TESTS = {
    "CBC(혈액 수치)": "EDTA",
    "HbA1c(당화혈색소)": "EDTA",
    "생화학(간·신장 기능)": "SST",
    "지질(콜레스테롤)": "SST",
    "PT/aPTT(혈액응고)": "CIT",
    "D-dimer(혈전)": "CIT",
}

SAMPLE_ORDERS = [
    ("1001", "김민준", "내과 병동", "CBC(혈액 수치)", "0"),
    ("1002", "이서연", "외래", "PT/aPTT(혈액응고)", "0"),
    ("1003", "박지호", "외래", "PT/aPTT(혈액응고)", "0"),
    ("1004", "최유나", "내과 병동", "생화학(간·신장 기능)", "0"),
    ("1005", "정도윤", "응급실", "D-dimer(혈전)", "1"),
    ("1006", "한지우", "외래", "지질(콜레스테롤)", "0"),
]


def load_orders():
    if not ORDERS_FILE.exists():
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_orders([
            dict(zip(FIELDS, (*row, now, "대기"))) for row in SAMPLE_ORDERS
        ])
    with ORDERS_FILE.open(encoding="utf-8-sig", newline="") as f:
        return {row["order_id"]: row for row in csv.DictReader(f)}


def save_orders(orders):
    rows = orders.values() if isinstance(orders, dict) else orders
    with ORDERS_FILE.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def add_order(patient, ward, test, stat):
    orders = load_orders()
    next_id = str(max((int(k) for k in orders if k.isdigit()), default=1000) + 1)
    orders[next_id] = {
        "order_id": next_id, "patient": patient, "ward": ward, "test": test,
        "stat": "1" if stat else "0",
        "ordered_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "status": "대기",
    }
    save_orders(orders)
    return orders[next_id]


def set_status(order_id, status):
    orders = load_orders()
    if order_id in orders:
        orders[order_id]["status"] = status
        save_orders(orders)


def required_tube(order):
    return TESTS.get(order["test"])
