"""
DTO-5 스키마 v3 (규격서 DTO_v1.2 정합)
=======================================
5블록 통합 JSON: course_recommendation / risk / fatigue / descent_warning / alerts[]
F1 시나리오는 fatigue + alerts[] 사용.

규격 확정값 (docs/spec_reconciliation_v3.md):
- risk.representative = max(e1_biometric, e2_combined)
- fatigue.state ∈ {정상, 휴식 권고, 즉시 중단}
- nearest_shelter: poi_id/name/lat/lon/distance_m/est_min (cate_cd 없음)
- level 기준: 정상<0.5 / 주의0.50~0.64 / 경고0.65~0.84 / 위험0.85~1.0
"""
from dataclasses import dataclass, field
from typing import Optional
import datetime


# 규격 주3: risk.level 색상 기준
def risk_level(representative):
    """대표 위험도 → (level_int, label)."""
    if representative >= 0.85:
        return 3, "위험"
    if representative >= 0.65:
        return 2, "경고"
    if representative >= 0.50:
        return 1, "주의"
    return 0, "정상"


# ─────────────────────────────────────────────────────────────
# v1.5 확정 알림 문구 (전량 구어체 "~해요" / "~주세요")
# situation 키 기준. E계열은 stage(int)별 하위 딕셔너리.
# ─────────────────────────────────────────────────────────────
ALERT_TEXT = {
    # F1 피로
    "fatigue_rest": {  # lv1
        "title": "잠시 쉬어가세요",
        "message": "심박과 피로 신호가 평소보다 높아요. 가까운 쉼터에서 5분 이상 쉬어 주세요.",
    },
    "fatigue_stop": {  # lv2
        "title": "즉시 휴식이 필요해요",
        "message": "피로가 한계치에 가까워요. 가장 가까운 쉼터로 이동해 충분히 회복한 뒤 이동해 주세요.",
    },
    # F2 운동 과부하
    "overload_pace": {  # lv1
        "title": "속도를 조절해 주세요",
        "message": "현재 페이스가 체력에 비해 빨라요. 속도를 낮춰 천천히 이동해 주세요.",
    },
    "overload_recovery": {  # lv2
        "title": "회복이 필요해요",
        "message": "운동 부하가 누적됐어요. 잠시 멈추고 호흡을 고르며 회복해 주세요.",
    },
    # F3 일몰 하산
    "sunset_prepare": {  # lv2
        "title": "하산 준비를 해주세요",
        "message": "일몰이 가까워지고 있어요. 남은 일조 시간 안에 하산 준비를 해주세요.",
    },
    "sunset_now": {  # lv3
        "title": "즉시 하산해 주세요",
        "message": "일몰까지 시간이 얼마 남지 않았어요. 지금 바로 하산을 시작해 주세요.",
    },
    "sunset_urgent": {  # lv4
        "title": "하산이 시급해요",
        "message": "일몰이 임박했어요. 가장 가까운 탈출로로 즉시 이동해 주세요.",
    },
    # F4 코스 추천 (정보성 lv0)
    "course_rebalance": {  # lv0
        "title": "더 적합한 코스가 있어요",
        "message": "현재 컨디션에 맞는 코스를 찾았어요. 추천 코스를 확인해 보세요.",
    },
    # A1 지형 위험 — v1.5 명시: 낙석=lv2, 낭떠러지=lv3
    "rockfall_approach": {  # lv2
        "title": "낙석 위험 구간이에요",
        "message": "전방에 낙석 위험 구간이 있어요. 우회 경로를 확인하고 주의해서 이동해 주세요.",
    },
    "cliff_approach": {  # lv3
        "title": "낭떠러지 주의 구간이에요",
        "message": "낭떠러지 인접 구간에 접근하고 있어요. 등산로 안쪽으로 이동해 주세요.",
    },
    # A2 야생동물
    "wildlife_zone": {  # lv2
        "title": "야생동물 출몰 구간이에요",
        "message": "야생동물이 자주 나타나는 구간이에요. 소리를 내며 천천히 이동해 주세요.",
    },
    "wildlife_anomaly": {  # lv3
        "title": "야생동물 출몰 가능성이 있어요",
        # TODO(협의): animal_species별 분기 문구 — 국립공원공단 기준 확정 대기
        #   곰(뒷걸음 후퇴)/멧돼지(정지·시선회피)/뱀(경로이탈 금지) 대응이 상반되어
        #   종별 message는 의도적 보류. 확정 전까지 범용 안전 문구 사용.
        "message": "주변을 살피며 안전하게 이동해 주세요.",
    },
    # A5 사고 다발
    "accident_hotspot": {  # lv1
        "title": "사고가 잦은 구간이에요",
        "message": "과거 사고가 잦았던 구간이에요. 발밑을 확인하며 천천히 이동해 주세요.",
    },
    # E1 무응답 e-call — stage별 문구
    "ecall_detect": {
        1: {"title": "괜찮으신가요?",
            "message": "이상 신호가 감지됐어요. 응답이 없으면 보호자에게 알림이 전송돼요."},
    },
    "ecall_escalate": {
        2: {"title": "응답을 기다리고 있어요",
            "message": "응답이 확인되지 않아 재확인 알림을 보냈어요."},
        3: {"title": "보호자에게 알렸어요",
            "message": "응답이 없어 등록된 보호자에게 상황을 알렸어요."},
        4: {"title": "119 신고가 진행돼요",
            "message": "계속 응답이 없어 119 신고 절차가 진행되고 있어요."},
    },
    # E2 기상 급변 복합
    "weather_compound": {
        2: {"title": "기상 상황이 나빠지고 있어요",
            "message": "기상 급변 가능성이 있어요. 하산을 준비해 주세요."},
        3: {"title": "기상 급변이 감지됐어요",
            "message": "안전한 경로로 하산을 시작해 주세요."},
        4: {"title": "긴급 기상 위험이에요",
            "message": "즉시 가까운 대피소로 이동해 주세요. 응답이 없으면 보호자에게 알림이 전송돼요."},
    },
}

# 기존 import 호환용 얇은 래퍼 — 문구 원본은 ALERT_TEXT가 정본
F1_ALERTS = {
    1: ALERT_TEXT["fatigue_rest"],
    2: ALERT_TEXT["fatigue_stop"],
}


def build_dto5(*, uuid, ts, e1_biometric, e2_combined,
               fatigue_state, fatigue_confidence, nearest_shelter=None,
               descent_required=False, descent_reason=None,
               remaining_daylight_min=None, course_recommendation=None,
               alerts=None):
    """
    규격 정합 DTO-5 JSON 생성.
    F1에서 채우는 값 위주, 나머지 블록은 규격 기본값.
    """
    representative = round(max(e1_biometric, e2_combined), 4)
    lvl, label = risk_level(representative)
    return {
        "uuid": uuid,
        "ts": ts.isoformat() if hasattr(ts, "isoformat") else ts,
        "course_recommendation": course_recommendation,   # F-4용, F1은 null
        "risk": {
            "e1_biometric": round(e1_biometric, 4),
            "e2_combined": round(e2_combined, 4),
            "representative": representative,
            "level": lvl,
            "label": label,
        },
        "fatigue": {
            "state": fatigue_state,                # 정상|휴식 권고|즉시 중단
            "confidence": round(fatigue_confidence, 4),
            "nearest_shelter": nearest_shelter,    # 정상이면 null
        },
        "descent_warning": {
            "required": descent_required,
            "reason": descent_reason,              # null|일몰임박|기상급변
            "remaining_daylight_min": remaining_daylight_min,
        },
        "alerts": alerts or [],
    }


def f1_alert(level):
    """F1 alert 객체 생성 (규격 표55 문구)."""
    a = F1_ALERTS.get(level)
    if not a:
        return None
    return {"type": "F1", "level": level,
            "title": a["title"], "message": a["message"]}


def make_shelter(poi_id, name, lat, lon, distance_m, est_min):
    """nearest_shelter 블록 (규격 정합: est_min 포함, cate_cd 없음)."""
    return {"poi_id": poi_id, "name": name, "lat": lat, "lon": lon,
            "distance_m": int(distance_m), "est_min": int(est_min)}


if __name__ == "__main__":
    d = build_dto5(
        uuid="sess_demo_f1", ts=datetime.datetime(2025, 8, 21, 6, 27),
        e1_biometric=0.80, e2_combined=0.72,
        fatigue_state="휴식 권고", fatigue_confidence=0.76,
        nearest_shelter=make_shelter(10001, "깔딱고개쉼터", 37.6617, 126.9879, 197, 3),
        alerts=[f1_alert(1)],
    )
    import json
    print(json.dumps(d, ensure_ascii=False, indent=2))
