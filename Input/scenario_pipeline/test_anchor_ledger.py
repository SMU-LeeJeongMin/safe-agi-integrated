# -*- coding: utf-8 -*-
"""
test_anchor_ledger.py — 근거 장부가 **한 벌**이고, 과장하지 않는가
================================================================
"모든 시나리오 학습 가능"이 무엇을 뜻하느냐는 질문에서 나온 테스트다.
확인해 보니 장부가 두 벌이었다 —

  · `scenario_synth.ANCHORS` 표     : A2·E1 을 아직 PENDING 이라고 적고 있었다
  · 각 params 의 `*_ANCHOR_STATUS`  : 이미 승급된 등급을 적고 있었다

표를 보고 답한 사람은 이미 승급된 정박점을 미정이라고 말하게 되고,
반대로 params 만 본 사람은 표에만 있는 PLACEHOLDER 를 못 본다.
그리고 앵커 게이트는 20개 중 3개만 덮고 있었다.
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import pytest

import anchor_map as AM
import scenario_spec as SS
import scenario_synth as SYN


def test_gated_map_matches_legacy_literal():
    """유도한 _GATED 가 종전 리터럴과 **정확히** 같은가.

    같지 않으면 DB 경로의 컬럼 게이팅 동작이 조용히 바뀐 것이다."""
    legacy = {
        "hazard_poi": ["dist_to_hazard_m", "approaching_flag"],
        "accident_cluster": ["dist_to_accident_cluster_m",
                             "accident_cluster_density", "accident_severity"],
        "trail": ["off_trail_dist_m"],
        "elevation": ["slope_deg", "altitude_m"],
        "user_fitness": ["fitness_level", "past_load"],
        "trail_route": ["remaining_dist_m", "trail_difficulty",
                        "expected_descent_min", "min_to_sunset",
                        "sunset_margin_min"],
        "accident": ["accident_density"],
        "age_risk": ["age_risk_weight"],
    }
    assert AM.GATED_BY_ANCHOR == legacy


def test_session_source_uses_the_single_map():
    """사본을 만들지 않았는가 — 리터럴이 되살아나면 다시 두 벌이 된다."""
    import session_source as SRC
    assert SRC.DbSessionSource._GATED is AM.GATED_BY_ANCHOR


def test_grade_takes_the_weakest_not_the_first():
    """⚠️ 맨 앞 토큰만 읽으면 강한 것으로 약한 것을 가리게 된다."""
    mixed = "MEASURED:pois.cate_cd=700930 60점 + MODELED:sighting_recency_h = 상시"
    assert AM.grade_of(mixed) == "MODELED", "앞의 MEASURED 로 뒤의 MODELED 를 덮었습니다."
    assert AM.grade_of("OFFICIAL_DERIVED:… + PLACEHOLDER:…") == "PLACEHOLDER"
    assert AM.grade_of("아무 등급도 없는 문장") == "STRUCTURAL"


def test_no_scenario_is_missing_from_the_ledger():
    """장부에 빠진 시나리오가 없는가.

    11차에 F1 은 ANCHORS 표에 항목 자체가 없었다 — 없는 것은 조용히 통과한다."""
    ev = SYN.label_evidence()
    assert set(ev) == set(SS.REGISTRY), (
        f"장부에 없는 시나리오: {sorted(set(SS.REGISTRY) - set(ev))}")
    empty = [sid for sid, e in ev.items() if not e["static"] and not e["runtime"]]
    assert not empty, (
        f"정박점이 하나도 적히지 않은 시나리오: {empty}\n"
        "  → ANCHORS 표에 항목이 없으면 '근거 없음'이 아니라 '조용히 통과'가 됩니다.")


def test_gate_is_derived_not_hand_written():
    """게이트가 신호에서 유도되는가 — 손으로 적은 목록은 늘 뒤처진다.

    A1 은 hazard_poi 뿐 아니라 accident·age_risk·trail 에도 기댄다.
    종전 손목록은 hazard_poi 하나만 적고 있었다."""
    gate = SYN.anchor_gate()
    assert {"hazard_poi", "accident", "age_risk", "trail"} <= set(gate["A1"]), (
        f"A1 게이트가 {gate.get('A1')} 뿐입니다 — 손으로 적힌 목록으로 되돌아갔습니다.")
    assert "sunset" in gate["F3"]
    assert "accident_cluster" in gate["A5"]


def test_ledger_does_not_call_ungrounded_scenarios_grounded():
    """근거 없는 정박점을 가진 시나리오가 evidence_grounded 에 있으면 안 된다."""
    st = SYN._scenario_status(
        set().union(*[set(s.signals()[0]) | set(s.signals()[1])
                      for s in SS.REGISTRY.values()]),
        {"anchor_origin": {"hazard_poi": "MEASURED:x", "accident": "MEASURED:x",
                           "age_risk": "MEASURED:x", "trail": "MEASURED:x",
                           "accident_cluster": "MEASURED:x",
                           "sunset": "OFFICIAL_DERIVED:x"}})
    for sid in st["evidence_grounded"]:
        assert not st["label_evidence"][sid]["ungrounded"], sid
    for sid in st["evidence_caveated"]:
        assert st["label_evidence"][sid]["ungrounded"], sid
    # 🔴 [12차 결정] F2 는 caveated 에서 나왔다. **대신 등급을 못 박는다.**
    #
    #    종전 이 자리는 "F2 는 반드시 caveated" 였다. stress_index 원본이
    #    safe_db 24테이블 조사에서 없다고 확인됐기 때문이다. 그 사실은 그대로다.
    #    바뀐 것은 **부르는 이름**이다 — `PLACEHOLDER`(아직 아무 근거 없음)가
    #    아니라 `MODELED`(우리가 세운 모델로 채운 값)가 정확하다.
    #    밴드 경계는 삼성헬스 UI 규격 승계이고, 값은 2성분 모델이다.
    #
    #    ⚠️ 이 테스트를 지우지 않는 이유: 재분류가 **승급으로 번지는 것**을 막는다.
    #       누가 F2 를 실측·외부정박·공식유도로 올리면 여기서 실패한다.
    import f2_params as _F2P
    _g = AM.grade_of(_F2P.F2_ANCHOR_STATUS)
    assert _g == "MODELED", (
        f"F2 등급이 {_g} 입니다. stress_index 는 값 분포에 외부 정박점이 없고 "
        "계수를 우리가 정했으므로 MODELED 가 정확합니다. "
        "실측·외부정박·공식유도로 올리는 것은 과대주장입니다.")
    assert _g not in ("MEASURED", "OFFICIAL_DERIVED", "EXTERNAL_ANCHORED")
    assert "미측정" in _F2P.STRESS_UNMEASURED, (
        "재분류의 대가는 미측정 경로다 — 없으면 실데이터에 조용히 0 이 들어간다.")


def test_roadmap_words_do_not_pose_as_grades():
    """앞으로 할 일이 등급 어휘를 쓰면 현재 근거가 미정으로 잘못 읽힌다."""
    import e2_params as E2P
    assert "PENDING" not in E2P.E2_ANCHOR_STATUS, (
        "E2_ANCHOR_STATUS 에 로드맵용 PENDING 이 섞였습니다 — "
        "현재 근거 등급이 PENDING 으로 보고됩니다. E2_ROADMAP 에 적으십시오.")
    assert E2P.E2_ROADMAP
