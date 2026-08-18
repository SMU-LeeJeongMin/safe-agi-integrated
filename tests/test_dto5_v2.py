# -*- coding: utf-8 -*-
"""Model/dto5.py v2 (DTO v1.5 정합) 테스트.

- 9종 시나리오 대표 케이스 build → 필수 필드 존재·타입 검증
- F1 회귀: f1_model 실제 import 경로로 risk/fatigue 값 동일성 확인
- 문구 동치: ALERT_TEXT == Dashboard/core/dto5_spec.py ALERT_PHRASES 원문
  (DTO_v1.5_20260728.docx 5.7 — 정본 갱신 시 자동으로 드리프트 경보)
- level 경계값(0.50/0.65/0.85) + E1 stage 전이·stage 4 cap
- A1 낙석=lv2 / 낭떠러지=lv3 상이 검증
"""
import os
import sys
import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Model.dto5 import (  # noqa: E402
    ALERT_TEXT, F1_ALERTS, build_dto5, f1_alert, make_alert, make_shelter,
    risk_level, ecall_stage, make_escalation, build_processing, build_error,
)

TS = datetime.datetime(2026, 8, 18, 10, 0)
LOC = {"lat": 37.6612, "lon": 126.9882}
A_LOC = {"lat": 37.6620, "lon": 126.9890, "poi_id": 20001, "hazard_type": "rockfall"}

TOP_KEYS = ["uuid", "userId", "ts", "user_location", "risk",
            "fatigue", "descent_warning", "course_recommendation", "alerts"]

DETAIL = {"scenario_id": "A1-001", "grade": 2, "decision_ts": TS.isoformat(),
          "evaluated": True, "confidence": 0.91, "params_version": "v1.5",
          "status": "active", "dedup_key": "A1|20001|rockfall"}


def _assert_top(d):
    for k in TOP_KEYS:
        assert k in d, f"최상위 필드 누락: {k}"
    r = d["risk"]
    for k in ("e1_biometric", "e2_combined", "representative"):
        assert isinstance(r[k], float), f"risk.{k} 타입"
    assert r["representative"] == round(max(r["e1_biometric"], r["e2_combined"]), 4)
    assert isinstance(d["alerts"], list)


# ── 9종 대표 케이스 ──────────────────────────────────────────

def test_f1_fatigue():
    d = build_dto5(uuid="s_f1", ts=TS, e1_biometric=0.80, e2_combined=0.72,
                   fatigue_state="휴식 권고", fatigue_confidence=0.76,
                   nearest_shelter=make_shelter(10001, "깔딱고개쉼터", 37.66, 126.98, 197, 3),
                   alerts=[f1_alert(1)],
                   userId="u1", user_location=LOC, scenario_type="F1")
    _assert_top(d)
    assert d["fatigue"]["state"] == "휴식 권고"
    assert d["fatigue"]["nearest_shelter"]["est_min"] == 3
    assert d["alerts"][0]["situation"] == "fatigue_rest"
    assert d["alerts"][0]["title"] == "잠시 쉬어가세요"
    assert d["descent_warning"] is None and d["course_recommendation"] is None


def test_f2_overload():
    d = build_dto5(uuid="s_f2", ts=TS, e1_biometric=0.55, e2_combined=0.78,
                   fatigue_state="정상", fatigue_confidence=0.7,
                   nearest_shelter=make_shelter(10002, "약수터쉼터", 37.65, 126.97, 320, 7),
                   alerts=[make_alert("F2", 1, "overload_pace")],
                   userId="u1", user_location=LOC, scenario_type="F2")
    _assert_top(d)
    assert d["risk"]["representative"] == 0.78  # e2 중심
    assert d["fatigue"]["nearest_shelter"]["poi_id"] == 10002
    assert d["alerts"][0]["title"] == "속도를 조절하세요"  # v1.5 원문 (F2,1)


def test_f3_sunset():
    d = build_dto5(uuid="s_f3", ts=TS, e1_biometric=0.3, e2_combined=0.4,
                   fatigue_state=None, fatigue_confidence=0.0,
                   descent_required=True, descent_reason="일몰임박",
                   remaining_daylight_min=42,
                   alerts=[make_alert("F3", 2, "sunset_prepare")],
                   userId="u1", user_location=LOC, scenario_type="F3")
    _assert_top(d)
    dw = d["descent_warning"]
    assert dw["required"] is True and dw["reason"] == "일몰임박"
    assert isinstance(dw["remaining_daylight_min"], int)
    assert d["fatigue"] is None  # 미사용 블록 null


def test_f4_course():
    top3 = [{"course_id": f"C{i}", "name": f"코스{i}", "score": 0.9 - i * 0.1,
             "distance_m": 3200 + i * 500, "est_min": 90 + i * 20,
             "difficulty": "중"} for i in range(3)]
    d = build_dto5(uuid="s_f4", ts=TS, e1_biometric=0.2, e2_combined=0.3,
                   fatigue_state=None, fatigue_confidence=0.0,
                   course_recommendation={"top3_courses": top3},
                   alerts=[make_alert("F4", 0, "course_rebalance")],
                   userId="u1", user_location=LOC, scenario_type="F4")
    _assert_top(d)
    cs = d["course_recommendation"]["top3_courses"]
    assert len(cs) == 3
    for c in cs:
        for k in ("course_id", "name", "score", "distance_m", "est_min", "difficulty"):
            assert k in c
    assert d["alerts"][0]["level"] == 0  # 정보성


def test_a1_terrain():
    a = make_alert("A1", 2, "rockfall_approach",
                   location=A_LOC, detour_available=True, detail=DETAIL)
    d = build_dto5(uuid="s_a1", ts=TS, e1_biometric=0.6, e2_combined=0.6,
                   fatigue_state=None, fatigue_confidence=0.0,
                   alerts=[a], userId="u1", user_location=LOC, scenario_type="A1")
    _assert_top(d)
    al = d["alerts"][0]
    assert al["location"] == A_LOC and al["detour_available"] is True
    assert al["detail"] == DETAIL  # 공통 봉투 그대로 수용
    assert d["fatigue"] is None and d["descent_warning"] is None


def test_a2_wildlife():
    loc = dict(A_LOC, hazard_type="wildlife")
    a = make_alert("A2", 3, "wildlife_anomaly", location=loc, detour_available=False)
    d = build_dto5(uuid="s_a2", ts=TS, e1_biometric=0.5, e2_combined=0.5,
                   fatigue_state=None, fatigue_confidence=0.0,
                   alerts=[a], userId="u1", user_location=LOC, scenario_type="A2")
    _assert_top(d)
    assert d["alerts"][0]["message"] == (  # v1.5 원문 (A2,3)
        "현재 구간에서 평소와 다른 움직임이 감지되었어요. 주변을 살피며 안전하게 이동해 주세요.")


def test_a5_hotspot():
    loc = dict(A_LOC, hazard_type="accident_hotspot")
    a = make_alert("A5", 1, "accident_hotspot", location=loc, detour_available=False)
    d = build_dto5(uuid="s_a5", ts=TS, e1_biometric=0.5, e2_combined=0.5,
                   fatigue_state=None, fatigue_confidence=0.0,
                   alerts=[a], userId="u1", user_location=LOC, scenario_type="A5")
    _assert_top(d)
    assert d["alerts"][0]["level"] == 1


def test_e1_ecall():
    d = build_dto5(uuid="s_e1", ts=TS, e1_biometric=0.9, e2_combined=0.7,
                   fatigue_state="즉시 중단", fatigue_confidence=0.8,
                   alerts=[make_alert("E1", 3, "ecall_escalate")],
                   userId="u1", user_location=LOC,
                   non_response_sec=70, scenario_type="E1")
    _assert_top(d)
    assert d["risk"]["representative"] == 0.9  # e1 중심
    esc = d["alerts"][0]["escalation"]
    assert esc["stage"] == 3 and esc["action"] == "notify_guardian"
    assert d["alerts"][0]["title"] == "긴급 연락처로 도움을 요청할까요?"  # v1.5 원문 (E1,3)


def test_e2_weather():
    d = build_dto5(uuid="s_e2", ts=TS, e1_biometric=0.6, e2_combined=0.88,
                   fatigue_state=None, fatigue_confidence=0.0,
                   descent_required=True, descent_reason="기상급변",
                   alerts=[make_alert("E2", 4, "weather_compound")],
                   userId="u1", user_location=LOC,
                   non_response_sec=500, scenario_type="E2")
    _assert_top(d)
    assert d["risk"]["representative"] == 0.88  # e2 중심
    assert d["descent_warning"]["reason"] == "기상급변"
    assert d["alerts"][0]["escalation"]["stage"] == 4  # cap


# ── F1 회귀: f1_model 실제 import 경로 ───────────────────────

def test_f1_model_regression():
    from Model.f1_model import compute_e1_e2, infer_f1
    f = {"uuid": "s_reg", "ts": TS,
         "hr_ratio_maxhr": 0.75, "spo2_min_pct": 93, "hr_z_personal": 4.0,
         "steps_1min": 60, "speed_mean_mpm": 40, "cumulative_min": 95,
         "heat_index": 31, "accident_prior": 0.2,
         "hr_overload_5min": True, "spo2_grade": "경고", "rest_due_90min": True,
         "user_lat": 37.66, "user_lon": 126.98}
    e1, e2 = compute_e1_e2(f)
    d = infer_f1(f, shelters=None)  # 기존 호출부(신규 인자 미사용)가 그대로 동작
    assert d["risk"]["e1_biometric"] == e1
    assert d["risk"]["e2_combined"] == e2
    assert d["risk"]["representative"] == round(max(e1, e2), 4)
    assert d["fatigue"]["state"] == "즉시 중단"  # 과부하 지속 + SpO2 경고
    assert d["alerts"][0]["situation"] == "fatigue_stop"
    # v2 신규 최상위 필드가 기본값으로 존재
    assert d["userId"] is None and d["user_location"] is None


# ── 문구 동치: v1.5 원문(dto5_spec)과 완전 일치 ─────────────
# 원문 정본: Dashboard/core/dto5_spec.py ALERT_PHRASES (DTO_v1.5 5.7).
# Model 코드는 Dashboard를 import하지 않으므로(의존 방향), 동치는 여기서 강제.

# situation(+stage) → dto5_spec ALERT_PHRASES 키
SPEC_KEY = {
    ("fatigue_rest", None): ("F1", 1),
    ("fatigue_stop", None): ("F1", 2),
    ("overload_pace", None): ("F2", 1),
    ("overload_recovery", None): ("F2", 2),
    ("sunset_prepare", None): ("F3", 2),
    ("sunset_now", None): ("F3", 3),
    # (F3,4)는 v1.5 미정의 → lv3 문구 폴백 (dto5_spec.alert_phrase 폴백과 동일)
    ("sunset_urgent", None): ("F3", 3),
    ("course_rebalance", None): ("F4", 1),
    ("rockfall_approach", None): ("A1_낙석", 2),
    ("cliff_approach", None): ("A1_낭떠러지", 3),
    ("wildlife_zone", None): ("A2", 2),
    ("wildlife_anomaly", None): ("A2", 3),
    ("accident_hotspot", None): ("A5", 1),
    ("ecall_escalate", 2): ("E1", 2),
    ("ecall_escalate", 3): ("E1", 3),
    ("ecall_escalate", 4): ("E1", 4),
    ("weather_compound", 2): ("E2", 2),
    ("weather_compound", 3): ("E2", 3),
    ("weather_compound", 4): ("E2", 4),
}


def test_alert_text_matches_v15_spec():
    from Dashboard.core.dto5_spec import ALERT_PHRASES
    for (situation, stage), spec_key in SPEC_KEY.items():
        entry = ALERT_TEXT[situation] if stage is None else ALERT_TEXT[situation][stage]
        title, message = ALERT_PHRASES[spec_key]
        where = situation if stage is None else f"{situation}[{stage}]"
        assert entry["title"] == title, f"{where}.title ≠ v1.5 원문 {spec_key}"
        assert entry["message"] == message, f"{where}.message ≠ v1.5 원문 {spec_key}"
    # v1.5 미정의 [EXT] 항목: ecall_detect stage1만 허용 (그 외 창작 금지)
    mapped = {s for (s, _), _ in SPEC_KEY.items()}
    assert set(ALERT_TEXT) - mapped == {"ecall_detect"}
    # F1_ALERTS 래퍼도 ALERT_TEXT 정본을 참조
    assert F1_ALERTS[1] is ALERT_TEXT["fatigue_rest"]
    assert F1_ALERTS[2] is ALERT_TEXT["fatigue_stop"]


# ── 경계값 ───────────────────────────────────────────────────

def test_risk_level_boundaries():
    assert risk_level(0.49) == (0, "정상")
    assert risk_level(0.50) == (1, "주의")
    assert risk_level(0.64) == (1, "주의")
    assert risk_level(0.65) == (2, "경고")
    assert risk_level(0.84) == (2, "경고")
    assert risk_level(0.85) == (3, "위험")
    assert risk_level(1.00) == (3, "위험")


def test_ecall_stage_transitions():
    assert ecall_stage(0) == 1
    assert ecall_stage(29) == 1
    assert ecall_stage(30) == 2
    assert ecall_stage(59) == 2
    assert ecall_stage(60) == 3
    assert ecall_stage(119) == 3
    assert ecall_stage(120) == 4
    assert ecall_stage(99999) == 4  # stage 4 cap
    assert make_escalation(120) == {"action": "call_119", "stage": 4}


# ── A1 낙석=2 / 낭떠러지=3 상이 (v1.5 명시) ─────────────────

def test_a1_level_split():
    rock = make_alert("A1", 2, "rockfall_approach",
                      location=A_LOC, detour_available=True)
    cliff = make_alert("A1", 3, "cliff_approach",
                       location=dict(A_LOC, hazard_type="cliff"), detour_available=False)
    assert rock["level"] == 2 and cliff["level"] == 3
    assert rock["level"] != cliff["level"]
    assert rock["title"] == "낙석 위험 구간이에요"
    assert cliff["title"] == "낭떠러지 주의 구간이에요"


def test_a_series_requires_location():
    try:
        make_alert("A1", 2, "rockfall_approach")
    except ValueError:
        pass
    else:
        raise AssertionError("A계열 location 누락인데 통과")
    try:
        make_alert("A1", 2, "rockfall_approach", location=A_LOC)
    except ValueError:
        pass
    else:
        raise AssertionError("A계열 detour_available 누락인데 통과")


def test_status_envelopes():
    assert build_processing() == {"status": "processing"}
    assert build_error("boom") == {"status": "error", "message": "boom"}


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items())
           if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"\n{len(fns)}개 테스트 전부 통과")
