# -*- coding: utf-8 -*-
"""
test_lightning_dual_input.py — 낙뢰 이중 입력 정규화 검증 (Phase 6-4)
=====================================================================
E2 낙뢰는 하드룰(무조건 하산 권고)이므로 무동작이 곧 false negative 다.
입력 경로가 WMO 정수와 boolean 둘로 갈리는데, boolean 을 정수 경로에 넣으면
`True in (95,96,99)` → False 가 되어 조용히 무시된다. 그 실패를 고정한다.
"""
from __future__ import annotations

import os
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

from env_logs_provider import (EnvironmentLogsProvider, lightning_flag,
                               normalize_weather)


# ── WMO 코드 경로 ─────────────────────────────────────────
@pytest.mark.parametrize("code", [95, 96, 99])
def test_wmo_thunder_codes_detected(code):
    assert lightning_flag(weather_code=code) == 1.0


@pytest.mark.parametrize("code", [0, 3, 61, 71, 80, 82, 94, 100])
def test_wmo_non_thunder_codes_clear(code):
    assert lightning_flag(weather_code=code) == 0.0


def test_wmo_code_as_string_still_works():
    """JSON·CSV 경유로 문자열이 되어도 판정된다."""
    assert lightning_flag(weather_code="95") == 1.0
    assert lightning_flag(weather_code="61") == 0.0


# ── boolean 경로 (environment_logs) ───────────────────────
@pytest.mark.parametrize("v", [True, 1, "true", "T", "1", "yes"])
def test_boolean_true_variants(v):
    assert lightning_flag(lightning_detected=v) == 1.0


@pytest.mark.parametrize("v", [False, 0, "false", "F", "0", "no"])
def test_boolean_false_variants(v):
    assert lightning_flag(lightning_detected=v) == 0.0


def test_boolean_true_not_swallowed_by_code_path():
    """핵심 회귀 — boolean True 가 정수 코드 경로로 새면 False 가 된다.

    종전 구조에서 environment_logs 의 boolean 을 weather_code 자리에 넣으면
    `True in (95,96,99)` 가 False 라서 낙뢰 하드룰이 무동작했다.
    """
    assert lightning_flag(weather_code=True) != 1.0, (
        "boolean 을 코드 경로로 넣으면 판정되지 않는 것이 정상 — "
        "호출부가 lightning_detected 인자를 써야 한다."
    )
    assert lightning_flag(lightning_detected=True) == 1.0


def test_observation_wins_over_inference():
    """관측 boolean 이 WMO 추론보다 우선한다."""
    # 코드는 맑음인데 관측은 낙뢰 → 관측 채택
    assert lightning_flag(weather_code=0, lightning_detected=True) == 1.0
    # 코드는 뇌우인데 관측은 없음 → 관측 채택
    assert lightning_flag(weather_code=95, lightning_detected=False) == 0.0


# ── 결측 ──────────────────────────────────────────────────
@pytest.mark.parametrize("kw", [
    {}, {"weather_code": None}, {"weather_code": "null"},
    {"weather_code": float("nan")}, {"weather_code": -9.0},
    {"lightning_detected": None}, {"lightning_detected": "null"},
    {"lightning_detected": -9.0},
])
def test_missing_returns_none_not_zero(kw):
    """결측은 None 이며 0.0 으로 대체하지 않는다.

    하드룰이 __max 를 보므로 결측을 0 으로 채우면 기상 미측정 구간이
    '낙뢰 없음'으로 읽혀 안전 구간이 된다.
    """
    assert lightning_flag(**kw) is None, f"입력 {kw} 가 0.0 으로 채워졌음"


# ── 풍속 부재 표기 ────────────────────────────────────────
def test_wind_absence_is_flagged_not_zeroed():
    """environment_logs 에 풍속 컬럼이 없다. 0 으로 채우면 '무풍'이 된다."""
    out = normalize_weather({
        "temperature": 18.0, "humidity": 80.0,
        "precipitation_mm": 4.5, "lightning_detected": True,
    })
    assert out["wind_speed"] is None
    assert out["wind_available"] is False
    assert out["lightning_flag"] == 1.0


def test_wind_present_is_flagged_available():
    out = normalize_weather({
        "temperature": 18.0, "humidity": 80.0, "wind_speed": 7.2,
        "precipitation_mm": 0.0, "weather_code": 3,
    })
    assert out["wind_available"] is True
    assert out["lightning_flag"] == 0.0


def test_temperature_negative_is_not_treated_as_missing():
    """영하 기온은 실제값이다. -9.0 센티널만 결측으로 본다."""
    out = normalize_weather({"temperature": -8.2, "humidity": 60.0})
    assert out["temperature"] == -8.2
    out2 = normalize_weather({"temperature": -9.0, "humidity": 60.0})
    assert out2["temperature"] is None


# ── environment_logs 공급자 ───────────────────────────────
def test_provider_reports_unavailable_when_empty():
    """적재 전에는 available()=False 이고 get_weather 가 None 이다."""
    p = EnvironmentLogsProvider([])
    assert p.available() is False
    assert p.get_weather(37.66, 126.98, None) is None


def test_provider_filters_by_session():
    rows = [
        {"session_id": "S1", "temperature": 20.0, "lightning_detected": False},
        {"session_id": "S2", "temperature": 15.0, "lightning_detected": True},
    ]
    p = EnvironmentLogsProvider(rows)
    assert p.available() is True
    got = p.get_weather(session_id="S2")
    assert got["temperature"] == 15.0 and got["lightning_flag"] == 1.0
    assert p.get_weather(session_id="S9") is None
