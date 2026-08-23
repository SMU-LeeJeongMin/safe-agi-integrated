# -*- coding: utf-8 -*-
"""
conftest.py — scenario_pipeline 테스트 픽스처

test_scenario_specs.py 가 session_csv / baseline_csv 픽스처를 참조하는데
정의가 어디에도 없어 4개 테스트(test_f1_equivalence, test_slope_axis,
test_joint_distributions, test_f2_reachability)가 항상 ERROR 로 떨어지고
있었음. 테스트 자체는 내부에 os.path.exists 가드를 갖고 있어 경로가 없으면
skip 하도록 설계돼 있으므로, 픽스처만 공급하면 정상 동작한다.

경로 지정 방법 (우선순위 순):
  1) pytest --session-csv=out/a1_sessions.csv --baseline-csv=out/baseline.csv
  2) 환경변수 SAFE_SESSION_CSV / SAFE_BASELINE_CSV
  3) 기본 탐색 경로(아래 _DEFAULT_*) 중 존재하는 첫 번째
  4) 못 찾으면 None → 각 테스트가 자체 가드로 skip

CI 에서 세션 CSV 없이 돌려도 ERROR 가 아니라 skip 이 되도록 하는 것이 목적임.
"""
from __future__ import annotations

import os

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))

_DEFAULT_SESSION = [
    # 10차: scenario_synth 의 산출물명이 통합 세션 CSV(all_sessions.csv)로 바뀌었다.
    # 이 목록의 첫 항목이 현재 생성기 기본 출력이다.
    os.path.join(_HERE, "out", "all_sessions.csv"),
    os.path.join(_HERE, "out", "a1_sessions.csv"),
    os.path.join(_HERE, "out", "sessions.csv"),
    os.path.join(_HERE, "..", "F1", "out", "sessions.csv"),
]
_DEFAULT_BASELINE = [
    os.path.join(_HERE, "out", "baseline.csv"),
    os.path.join(_HERE, "..", "F1", "out", "baseline.csv"),
]


def pytest_addoption(parser):
    parser.addoption(
        "--session-csv", action="store", default=None,
        help="시나리오 세션 CSV 경로. 미지정 시 환경변수·기본경로 탐색.",
    )
    parser.addoption(
        "--baseline-csv", action="store", default=None,
        help="개인 baseline CSV 경로. 미지정 시 환경변수·기본경로 탐색.",
    )


def _resolve(cli_value, env_key, candidates):
    if cli_value:
        return os.path.abspath(cli_value)
    env_value = os.environ.get(env_key)
    if env_value:
        return os.path.abspath(env_value)
    for c in candidates:
        if os.path.exists(c):
            return os.path.abspath(c)
    return None


@pytest.fixture(scope="session")
def session_csv(request):
    """세션 단위 원본 CSV 경로. 없으면 None (테스트가 자체 skip)."""
    return _resolve(
        request.config.getoption("--session-csv"),
        "SAFE_SESSION_CSV",
        _DEFAULT_SESSION,
    )


@pytest.fixture(scope="session")
def baseline_csv(request):
    """개인 baseline CSV 경로. 없으면 None (테스트가 자체 skip)."""
    return _resolve(
        request.config.getoption("--baseline-csv"),
        "SAFE_BASELINE_CSV",
        _DEFAULT_BASELINE,
    )
