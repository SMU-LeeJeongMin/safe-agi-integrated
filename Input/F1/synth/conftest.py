# -*- coding: utf-8 -*-
"""
conftest.py — F1 synth 테스트 픽스처

test_rule_ref_equivalence.py 는 CLI 하네스(main())로 설계돼 있어 pytest 로
수집하면 rr / fm / fm_path 픽스처가 없어 5개 테스트 전부 ERROR 였다.
"F1 md5 동치 상시 테스트 유지"가 원칙 항목인데 실제로는 pytest 경로에서
한 번도 실행되지 않고 있었음 — main() 을 직접 호출해야만 돌았다.

main() 이 쓰는 로드 로직(_load / _find_f1_model / _load_f1_model)을 그대로
재사용해 픽스처로 노출한다. 판정 기준도 main() 과 동일하게 맞춘다.

  · rule_ref.py 부재      → 수집 자체가 불가 → 명시적 실패
  · Model/f1_model.py 부재 → skip (input 브랜치 단독 환경. main() 과 동일 취급)

Model/f1_model.py 경로는 --f1-model 또는 SAFE_F1_MODEL 로 지정 가능.
"""
from __future__ import annotations

import os
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import test_rule_ref_equivalence as T  # noqa: E402


def pytest_addoption(parser):
    parser.addoption(
        "--f1-model", action="store", default=None,
        help="Model/f1_model.py 경로. 미지정 시 환경변수·자동탐색.",
    )


@pytest.fixture(scope="session")
def rr():
    """검산 사본 rule_ref 모듈."""
    p = os.path.join(_HERE, "rule_ref.py")
    if not os.path.exists(p):
        pytest.fail(f"rule_ref.py 없음: {p}")
    return T._load(p, "_rule_ref_under_test")


@pytest.fixture(scope="session")
def fm_path(request):
    """단일 출처 Model/f1_model.py 경로. 없으면 skip."""
    explicit = (request.config.getoption("--f1-model")
                or os.environ.get("SAFE_F1_MODEL"))
    p = T._find_f1_model(explicit)
    if not p:
        pytest.skip(
            "Model/f1_model.py 미발견 → skip. input 브랜치 단독 환경으로 "
            "판단함(main() 과 동일 취급). 통합 환경에서 재실행하거나 "
            "--f1-model 로 경로를 지정할 것."
        )
    return p


@pytest.fixture(scope="session")
def fm(fm_path):
    """단일 출처 f1_model 모듈."""
    try:
        return T._load_f1_model(fm_path)
    except Exception as e:                      # noqa: BLE001
        pytest.fail(f"f1_model 로드 실패: {type(e).__name__}: {e}")
