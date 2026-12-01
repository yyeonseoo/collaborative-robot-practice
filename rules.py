"""튜브 한 개의 검수 판정 규칙과 처리 순서(스케줄링)."""

from config import TUBE_NAME
from lis import required_tube

# Modbus에 기록할 반려 사유 코드
REASON_CODE = {
    None: 0, "라벨 누락/판독 불가": 1, "오더 없음": 2, "캡 없음/체결 불량": 3,
    "튜브 종류 판별 불가": 4, "튜브 오선택": 5, "채혈량 부족": 6,
}


def judge(obs, order, cfg):
    """obs: {"code", "cap_type", "cap_z", "fill_pct"} → (목적지, 사유, 상세)

    목적지는 "EDTA"/"SST"/"CIT" 또는 "REJECT".
    """
    if not obs.get("code"):
        return "REJECT", "라벨 누락/판독 불가", "라벨이 없거나 읽을 수 없습니다"
    if order is None:
        return "REJECT", "오더 없음", f"오더 {obs['code']}를 찾을 수 없습니다"

    ref = cfg.get("cap_ref_z")
    if cfg.get("cap_check") and ref is not None:
        z = obs.get("cap_z")
        if z is None or z < ref - cfg["cap_tol_mm"]:
            detail = "캡에 닿지 않음" if z is None else f"캡 높이 {z - ref:+.1f}mm"
            return "REJECT", "캡 없음/체결 불량", detail

    cap = obs.get("cap_type")
    if cap is None:
        return "REJECT", "튜브 종류 판별 불가", "캡 색을 인식하지 못했습니다"

    need = required_tube(order)
    if cap != need:
        return "REJECT", "튜브 오선택", f"{order['test']}는 {TUBE_NAME.get(need, need)} 필요 / 실제 {TUBE_NAME[cap]}"

    fill = obs.get("fill_pct")
    if cfg.get("fill_check") and cap == "CIT" and fill is not None and fill < cfg["fill_min_pct"]:
        return "REJECT", "채혈량 부족", f"채혈량 {fill:.0f}% (기준 {cfg['fill_min_pct']}% 이상)"

    return cap, None, "검수 통과"


def next_slot(slots):
    """처리할 접수대 칸 번호를 고릅니다. 응급(STAT) 먼저, 그다음 먼저 들어온 순서.

    slots: {칸번호: {"since": 들어온 시각, "stat": bool}} (튜브가 있는 칸만)
    """
    if not slots:
        return None
    return min(slots, key=lambda i: (not slots[i]["stat"], slots[i]["since"], i))
