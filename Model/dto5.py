"""
DTO-5 스키마 v2 (전송 스키마 정본 DTO v1.5 아이나비 합의본 정합)
================================================================
최상위: uuid / userId / ts / user_location{lat,lon} /
        risk{e1_biometric,e2_combined,representative} / fatigue /
        descent_warning / course_recommendation / alerts[]

v1.5 확정값:
- risk 블록은 e1_biometric / e2_combined / representative 3개로 한정
  (level/label은 규격 외 — 대시보드 하위호환용으로만 존치, [EXT] 표기)
- representative = max(e1_biometric, e2_combined)
- 전 알림 문구는 v1.5 확정 원문 → ALERT_TEXT 참조
  (원문: Dashboard/core/dto5_spec.py ALERT_PHRASES = DTO_v1.5_20260728.docx 5.7)
- 미사용 블록은 null
- level 기준: 정상<0.5 / 주의0.50~0.64 / 경고0.65~0.84 / 위험0.85~1.0

지원 시나리오 9종: F1 F2 F3 F4 / A1 A2 A5 / E1 E2
"""
from dataclasses import dataclass, field
from typing import Optional
import datetime


# [EXT] v1.5 규격 외 — 대시보드 하위호환 (Dashboard/utils/explanation.py가 import)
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
# v1.5 확정 알림 문구 — 원문 그대로 (창작 금지)
# 원문: Dashboard/core/dto5_spec.py ALERT_PHRASES = DTO_v1.5_20260728.docx 5.7
# (Model→Dashboard import 금지 규칙에 따라 문자열 복사로 동치 유지,
#  동치는 tests/test_dto5_v2.py의 문구 동치 테스트가 강제)
# situation 키 기준. E계열은 stage(int)별 하위 딕셔너리.
# ─────────────────────────────────────────────────────────────
ALERT_TEXT = {
    # F1 피로 — 원문 (F1,1)/(F1,2)
    "fatigue_rest": {  # lv1
        "title": "잠시 쉬어가세요",
        "message": "심박과 피로 신호가 평소보다 높아요. 가까운 쉼터에서 5분 정도 쉬어가세요.",
    },
    "fatigue_stop": {  # lv2
        "title": "즉시 휴식이 필요해요",
        "message": "피로가 많이 쌓였어요. 가까운 쉼터에서 충분히 휴식을 취한 후 산행을 이어가세요.",
    },
    # F2 운동 과부하 — 원문 (F2,1)/(F2,2)
    "overload_pace": {  # lv1
        "title": "속도를 조절하세요",
        "message": "평소보다 몸에 무리가 가고 있어요. 속도를 늦추고 호흡을 정리하세요.",
    },
    "overload_recovery": {  # lv2
        "title": "회복이 필요해요",
        "message": "평소보다 몸에 무리가 많이 갔어요. 가까운 쉼터에서 충분히 휴식을 취한 후 컨디션에 맞춰 산행을 이어가세요.",
    },
    # F3 일몰 하산 — 원문 (F3,2)/(F3,3)
    "sunset_prepare": {  # lv2
        "title": "하산 준비를 해주세요",
        "message": "산행 중 일몰 가능성이 높아요. 안내된 최단 하산 경로를 따라 하산을 시작해 주세요.",
    },
    "sunset_now": {  # lv3
        "title": "즉시 하산하세요",
        "message": "일몰이 임박했어요. 야간 산행은 위험하니 안전에 유의하여 최단 하산 경로로 즉시 하산해 주세요.",
    },
    # TODO(협의): (F3,4)는 v1.5 표에 미정의 → lv3 문구로 폴백
    #   (dto5_spec.alert_phrase의 하위 레벨 폴백 규칙과 동일 동작)
    "sunset_urgent": {  # lv4
        "title": "즉시 하산하세요",
        "message": "일몰이 임박했어요. 야간 산행은 위험하니 안전에 유의하여 최단 하산 경로로 즉시 하산해 주세요.",
    },
    # F4 코스 추천 — 원문 (F4,1)
    "course_rebalance": {
        "title": "더 적합한 코스가 있어요",
        "message": "지금 체력과 컨디션에 맞는 코스를 새로 찾았어요. 추천 목록을 확인해 보세요.",
    },
    # A1 지형 위험 — 원문 (A1_낙석,2)/(A1_낭떠러지,3), v1.5 명시: 낙석=lv2, 낭떠러지=lv3
    "rockfall_approach": {  # lv2
        "title": "낙석 위험 구간이에요",
        "message": "위험 구간을 피해 안전한 경로로 이동해 주세요.",
    },
    "cliff_approach": {  # lv3
        "title": "낭떠러지 주의 구간이에요",
        "message": "위험 구간을 피해 안전한 경로로 이동해 주세요.",
    },
    # A2 야생동물 — 원문 (A2,2)/(A2,3)
    "wildlife_zone": {  # lv2
        "title": "야생동물 출몰 구간이에요",
        "message": "이 구간은 야생동물이 자주 나타나는 구간이에요. 주변을 살피며 안전하게 이동해 주세요.",
    },
    "wildlife_anomaly": {  # lv3
        "title": "야생동물 출몰 가능성이 있어요",
        # TODO(협의): animal_species별 분기 문구 — 국립공원공단 기준 확정 대기
        #   곰(뒷걸음 후퇴)/멧돼지(정지·시선회피)/뱀(경로이탈 금지) 대응이 상반되어
        #   종별 message는 의도적 보류. 확정 전까지 v1.5 원문(범용) 사용.
        "message": "현재 구간에서 평소와 다른 움직임이 감지되었어요. 주변을 살피며 안전하게 이동해 주세요.",
    },
    # A5 사고 다발 — 원문 (A5,1)
    "accident_hotspot": {  # lv1
        "title": "사고가 잦은 구간이에요",
        "message": "산악 사고가 자주 발생하는 구간이에요. 주변을 살피며 안전하게 이동해 주세요.",
    },
    # E1 무응답 e-call — stage별 문구, 원문 (E1,2)/(E1,3)/(E1,4)
    "ecall_detect": {
        # [EXT] v1.5 미정의(사전 감지 단계) — TODO(협의)
        1: {"title": "괜찮으신가요?",
            "message": "이상 신호가 감지됐어요. 응답이 없으면 보호자에게 알림이 전송돼요."},
    },
    "ecall_escalate": {
        2: {"title": "이상 신호가 감지되었어요",
            "message": "위급한 상황이신가요? 도움이 필요하면 등록된 긴급 연락처로 도움을 요청해 주세요."},
        3: {"title": "긴급 연락처로 도움을 요청할까요?",
            "message": "응답이 없어 안전을 확인하기 어려워요. 등록된 긴급 연락처로 현재 위치를 전송하여 도움을 요청해 보세요."},
        4: {"title": "119 신고가 진행됩니다",
            "message": "위급 상황으로 판단되어 119에 위치 정보와 함께 자동 신고됩니다."},
    },
    # E2 기상 급변 복합 — 원문 (E2,2)/(E2,3)/(E2,4)
    "weather_compound": {
        2: {"title": "안전한 장소에서 대기해 주세요",
            "message": "몸에 무리가 가면서 날씨도 갑자기 나빠지고 있어요. 안전한 장소에서 잠시 대기하거나 하산을 준비해 주세요."},
        3: {"title": "즉시 하산하세요",
            "message": "날씨와 몸 상태가 더 안 좋아졌어요. 최단 하산 경로로 즉시 하산해 주세요."},
        4: {"title": "119 신고가 진행됩니다",
            "message": "기상 급변 상황에서 응답이 확인되지 않아 119에 자동 신고됩니다."},
    },
}

# 기존 import 호환용 얇은 래퍼 — 문구 원본은 ALERT_TEXT가 정본
F1_ALERTS = {
    1: ALERT_TEXT["fatigue_rest"],
    2: ALERT_TEXT["fatigue_stop"],
}

# F1 level → situation 매핑 (f1_alert 호환용)
_F1_SITUATION = {1: "fatigue_rest", 2: "fatigue_stop"}


# ─────────────────────────────────────────────────────────────
# E계열 무응답 단계 전이 (stage 1~4, stage 4 cap)
# TODO(협의): 전이 임계(초)는 임시값 — 서버팀 정렬 필요
# ─────────────────────────────────────────────────────────────
ECALL_STAGE_THRESHOLDS_SEC = {2: 30, 3: 60, 4: 120}

# TODO(협의): DTO-1 §1.4 escalation.action 참조 — 서버팀 정렬 필요
#   (v1.5 본문 내 action 정의 모순 있음 → escalation은 optional, 기본 미포함)
ECALL_ACTIONS = {
    1: "notify_user",
    2: "recheck_user",
    3: "notify_guardian",
    4: "call_119",
}


def ecall_stage(non_response_sec):
    """무응답 경과 시간(초) → e-call stage(1~4, 4에서 cap)."""
    if non_response_sec >= ECALL_STAGE_THRESHOLDS_SEC[4]:
        return 4
    if non_response_sec >= ECALL_STAGE_THRESHOLDS_SEC[3]:
        return 3
    if non_response_sec >= ECALL_STAGE_THRESHOLDS_SEC[2]:
        return 2
    return 1


def make_escalation(non_response_sec):
    """escalation{action, stage} 블록 (optional — 기본 미포함).

    TODO(협의): DTO-1 §1.4 escalation.action 참조 — 서버팀 정렬 필요
    """
    stage = ecall_stage(non_response_sec)
    return {"action": ECALL_ACTIONS[stage], "stage": stage}


_A_LOCATION_KEYS = ("lat", "lon", "poi_id", "hazard_type")


def make_alert(type, level, situation, **kw):
    """v1.5 alert 객체 생성 — title/message는 ALERT_TEXT에서 situation 기준 자동 조회.

    - E계열(단계형 situation)은 level을 stage로 해석해 하위 문구 조회.
    - A계열(type이 'A'로 시작)은 location{lat,lon,poi_id,hazard_type}과
      detour_available 인자를 요구.
    - detail(optional dict)은 alerts[].detail에 그대로 수용.
      공통 봉투 키: scenario_id, grade, decision_ts, evaluated, confidence,
                    params_version, status, dedup_key
    - escalation(optional dict {action, stage})은 기본 미포함.
      # TODO(협의): DTO-1 §1.4 escalation.action 참조 — 서버팀 정렬 필요
    """
    text = ALERT_TEXT.get(situation)
    if text is None:
        raise KeyError(f"ALERT_TEXT에 없는 situation: {situation}")
    if isinstance(next(iter(text)), int):  # 단계형(E계열): stage별 하위 조회
        text = text.get(level)
        if text is None:
            raise KeyError(f"situation '{situation}'에 stage {level} 문구 없음")

    alert = {
        "type": type,
        "level": level,
        "situation": situation,
        "title": text["title"],
        "message": text["message"],
    }

    if str(type).upper().startswith("A"):
        location = kw.get("location")
        if not isinstance(location, dict) or not all(k in location for k in _A_LOCATION_KEYS):
            raise ValueError(
                f"A계열 alert는 location{{{','.join(_A_LOCATION_KEYS)}}} 인자가 필요해요: {situation}")
        if "detour_available" not in kw:
            raise ValueError(f"A계열 alert는 detour_available 인자가 필요해요: {situation}")
        alert["location"] = {k: location[k] for k in _A_LOCATION_KEYS}
        alert["detour_available"] = bool(kw["detour_available"])

    detail = kw.get("detail")
    if detail is not None:
        alert["detail"] = detail

    escalation = kw.get("escalation")
    if escalation is not None:
        alert["escalation"] = escalation

    return alert


def build_dto5(*, uuid, ts, e1_biometric, e2_combined,
               fatigue_state, fatigue_confidence, nearest_shelter=None,
               descent_required=False, descent_reason=None,
               remaining_daylight_min=None, course_recommendation=None,
               alerts=None,
               userId=None, user_location=None, non_response_sec=0,
               scenario_alerts=None, scenario_type="F1"):
    """
    DTO v1.5 정합 JSON 생성 (9종 시나리오 공용).
    기존(F1) 호출부는 신규 인자 없이 그대로 동작 — 신규 인자는 전부 키워드 기본값.

    - user_location: {lat, lon} 또는 None
    - scenario_alerts: 시나리오 빌더가 만든 alerts 추가분 (alerts와 병합)
    - non_response_sec: E계열에서 escalation stage 산출에 사용 (E1/E2 한정)
    - 미사용 블록은 null (v1.5 기본값):
      fatigue_state가 None이면 fatigue=null,
      descent 관련 인자가 모두 비어 있으면 descent_warning=null
    """
    representative = round(max(e1_biometric, e2_combined), 4)
    lvl, label = risk_level(representative)

    merged_alerts = list(alerts or []) + list(scenario_alerts or [])

    # E계열: escalation 미지정 alert에 non_response_sec 기반 stage 부여
    if scenario_type in ("E1", "E2") and non_response_sec > 0:
        esc = make_escalation(non_response_sec)
        for a in merged_alerts:
            if a and str(a.get("type", "")).upper().startswith("E") and "escalation" not in a:
                a["escalation"] = esc

    fatigue = None
    if fatigue_state is not None:
        fatigue = {
            "state": fatigue_state,                # 정상|휴식 권고|즉시 중단
            "confidence": round(fatigue_confidence, 4),
            "nearest_shelter": nearest_shelter,    # 정상이면 null
        }

    descent_warning = None
    if descent_required or descent_reason is not None or remaining_daylight_min is not None:
        descent_warning = {
            "required": descent_required,
            "reason": descent_reason,              # null|일몰임박|기상급변
            "remaining_daylight_min": remaining_daylight_min,
        }

    return {
        "uuid": uuid,
        "userId": userId,
        "ts": ts.isoformat() if hasattr(ts, "isoformat") else ts,
        "user_location": user_location,            # {lat, lon} | null
        "risk": {
            "e1_biometric": round(e1_biometric, 4),
            "e2_combined": round(e2_combined, 4),
            "representative": representative,
            "level": lvl,      # [EXT] v1.5 규격 외 — 대시보드 하위호환
            "label": label,    # [EXT] v1.5 규격 외 — 대시보드 하위호환
        },
        "fatigue": fatigue,
        "descent_warning": descent_warning,
        "course_recommendation": course_recommendation,  # F4 외 null
        "alerts": merged_alerts,
    }


def build_processing():
    """서버 처리중 상태 응답 (v1.5 상태 봉투)."""
    return {"status": "processing"}


def build_error(msg):
    """서버 에러 상태 응답 (v1.5 상태 봉투)."""
    return {"status": "error", "message": msg}


def f1_alert(level):
    """F1 alert 객체 생성 (ALERT_TEXT 참조 — v1.5 구어체 문구)."""
    situation = _F1_SITUATION.get(level)
    if not situation:
        return None
    return make_alert("F1", level, situation)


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
        userId="user_demo", user_location={"lat": 37.6612, "lon": 126.9882},
    )
    import json
    print(json.dumps(d, ensure_ascii=False, indent=2))
