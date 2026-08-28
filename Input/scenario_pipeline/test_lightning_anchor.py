# -*- coding: utf-8 -*-
"""
test_lightning_anchor.py — 낙뢰 정박점이 **연보를 벗어나지 않는가**
==================================================================
종전 `E2_lightning` 은 "PLACEHOLDER (낙뢰 관측자료 대기)" 였고, 합성은
`weather_critical` 아키타입의 **50%** 에 낙뢰를 넣었다 — 근거 없는 값이다.
기상청 낙뢰연보 2023-2025 로 정박했다.

⚠️ 여기서 확인하는 것은 '값이 맞다' 가 아니라 **'우리가 내는 비율이 기저율과
   얼마나 벌어지는가를 알고 있다'** 이다. 모르는 것을 아는 척하지 않기 위해서다.
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import pytest

import anchor_map as AM
import e2_params as E2P


def test_radius_comes_from_the_safety_rule_not_a_guess():
    """위험 반경은 30-30 규칙에서 유도된다 — 임의로 고른 반경이 아니다."""
    assert E2P.LIGHTNING_RISK_RADIUS_M == pytest.approx(
        E2P.LIGHTNING_SAFE_RULE_SEC * E2P.SPEED_OF_SOUND_MPS)
    assert 9_000 < E2P.LIGHTNING_RISK_RADIUS_M < 12_000


def test_climatology_covers_the_target_area_and_three_years():
    """대상 산이 걸친 행정구역을, 한 해가 아니라 여러 해로 잡았는가.

    2024년 8월 은평구가 3.12회/㎢ 로 튄다 — 한 해만 쓰면 그 해에 정박된다."""
    years = set(E2P.LIGHTNING_PER_KM2_YEAR)
    assert years >= {"2023", "2024", "2025"}
    for y, d in E2P.LIGHTNING_PER_KM2_YEAR.items():
        assert {"종로구", "강북구", "도봉구", "은평구"} <= set(d), y
        for k, v in d.items():
            assert 0.0 <= v < 20.0, (y, k, v)


def test_base_rate_is_a_plausible_probability():
    r = E2P.lightning_session_base_rate(minutes=45.0)
    assert 0.0 < r < 0.5, f"45분 기저 확률 {r} — 확률이 아닙니다."
    # 창이 길어지면 기대값도 커져야 한다(선형)
    assert E2P.lightning_session_base_rate(90.0) == pytest.approx(2 * r)


def test_anchor_status_names_both_halves():
    """관측에서 온 부분과 우리가 가정한 부분을 **갈라서** 말하는가."""
    st = E2P.LIGHTNING_ANCHOR_STATUS
    assert "OFFICIAL_DERIVED" in st and "낙뢰연보" in st
    assert "PROJECT_DERIVED" in st, (
        "동반 모델(뇌우면 낙뢰)은 우리 가정이다 — 관측이라고 말하면 안 된다.")
    # 가장 약한 등급이 등급이다
    assert AM.grade_of(st) == "PROJECT_DERIVED"


def test_synth_lightning_rate_is_measured_against_the_base_rate(tmp_path):
    """**분포를 적지 말고 재라** — 합성이 내는 비율과 연보 기저율의 간극.

    지금 아키타입 구조(weather_critical 12/484)로는 기저율에 닿을 수 없다.
    그 사실을 테스트가 들고 있어야, 나중에 '낙뢰가 충분하다' 고 잘못 말하지 않는다."""
    import csv as _csv
    from scenario_synth import build_sessions
    data = os.path.join(_HERE, "data")
    if not os.path.exists(os.path.join(data, "hazard_poi.json")):
        pytest.skip("정박점 파일이 없는 환경입니다")
    out = str(tmp_path / "s.csv")
    build_sessions(200, 45, out, data, 20260804)
    rows = list(_csv.DictReader(open(out, encoding="utf-8")))
    per = {}
    for r in rows:
        per.setdefault(r["session_id"], 0.0)
        per[r["session_id"]] = max(per[r["session_id"]],
                                   float(r.get("lightning_flag") or 0.0))
    got = sum(1 for v in per.values() if v > 0) / max(len(per), 1)
    base = E2P.lightning_session_base_rate(45.0)
    assert got > 0.0, "낙뢰가 한 세션도 안 나왔습니다 — 하드룰을 검증할 표본이 없습니다."
    # 아직 기저율에 못 미치는 것이 **현재 상태**다. 넘어서면 그것도 알아야 한다.
    assert got <= base * 1.5, (
        f"합성 낙뢰 비율 {got:.3f} 이 연보 기저율 {base:.3f} 을 크게 넘습니다 — "
        "과대 표현입니다.")
