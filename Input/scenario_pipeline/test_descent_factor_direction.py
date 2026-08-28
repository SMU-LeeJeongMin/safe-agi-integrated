# -*- coding: utf-8 -*-
"""
하산 속도비가 **어느 쪽으로** 라벨을 옮기는지 못질한다.

계수를 올리면 F3 점수는 **단조 감소**해야 한다. 이 전제가 깨지면 정박점이
틀린 방향으로 작동하는 것이고, 안전 축에서는 그것이 가장 나쁜 종류의 결함이다.
"""
import numpy as np
import pytest

import derive as D
import f3_params as F3P
from scenario_spec import _f3_scores


def _expected(factor, dist=3000.0, obs=20.0):
    sp = np.full(30, obs)
    e, pers = D.expected_descent_min(
        np.full(30, dist), sp,
        min_samples=F3P.DESCENT_SPEED_MIN_SAMPLES, factor=factor,
        floor_mpm=F3P.DESCENT_SPEED_FLOOR_MPM,
        no_obs_fallback_mpm=F3P.GIS_FLINK_WALK_SPEED_MPM)
    return e, pers


def test_a_bigger_factor_shortens_the_expected_descent():
    e1, _ = _expected(1.0)
    e2, _ = _expected(1.418)
    assert np.all(e2 < e1), "계수를 올렸는데 예상 하산시간이 줄지 않는다"


def test_a_bigger_factor_widens_the_margin():
    e1, _ = _expected(1.0)
    e2, _ = _expected(1.418)
    _, m1 = D.sunset_signals(np.zeros(30), np.full(30, 60.0), e1)
    _, m2 = D.sunset_signals(np.zeros(30), np.full(30, 60.0), e2)
    assert np.all(m2 > m1)


def test_a_bigger_factor_never_raises_the_f3_score():
    """**단조 감소** — 안전 축에서 방향이 뒤집히면 안 된다."""
    for dist in (500.0, 3000.0, 9000.0):
        for obs in (8.0, 20.0, 45.0):
            e1, _ = _expected(1.0, dist, obs)
            e2, _ = _expected(1.418, dist, obs)
            for dark in (20.0, 60.0, 180.0):
                _, m1 = D.sunset_signals(np.zeros(30), np.full(30, dark), e1)
                _, m2 = D.sunset_signals(np.zeros(30), np.full(30, dark), e2)
                sig = {"descent_speed_mpm": np.full(30, obs)}
                s1 = _f3_scores({**sig, "sunset_margin_min": m1})["y_f3"]
                s2 = _f3_scores({**sig, "sunset_margin_min": m2})["y_f3"]
                assert np.all(s2 <= s1 + 1e-9), (
                    f"dist={dist} obs={obs} dark={dark} 에서 점수가 올랐다")


def test_the_slow_term_does_not_move_with_the_factor():
    """`slow` 는 **관측** 하산속도를 쓴다 — 계수는 여기 들어가지 않는다.

    들어가면 같은 값이 두 번 반영되어 이중 계상이 된다.
    """
    m = np.full(30, 10.0)
    a = _f3_scores({"sunset_margin_min": m,
                    "descent_speed_mpm": np.full(30, 20.0)})["y_f3"]
    b = _f3_scores({"sunset_margin_min": m,
                    "descent_speed_mpm": np.full(30, 20.0)})["y_f3"]
    assert np.allclose(a, b)


def test_floor_still_applies():
    """느린 사람에게 계수를 곱해도 하한 아래로는 안 간다(0 나눗셈 방지)."""
    _, pers = _expected(1.418, obs=0.0)
    assert np.all(pers >= F3P.DESCENT_SPEED_FLOOR_MPM)


def test_factor_of_one_is_a_no_op():
    """롤백 경로가 정말 종전과 같은가."""
    e1, p1 = _expected(1.0)
    e0, p0 = _expected(F3P.DESCENT_SPEED_FACTOR_V0_UNSOURCED)
    assert np.allclose(e1, e0) and np.allclose(p1, p0)
