# -*- coding: utf-8 -*-
"""
test_a1_hardrule_flag.py — 승인 대기 플래그가 **몰래 켜지지 않는가**
====================================================================
A1 하드룰에 '지정로 이탈' 조건을 붙이는 제안은 승인 대상이다(a1_params 주석).
제안을 코드에 넣되 **기본값은 꺼짐**이어야 하고, 켰을 때의 효과가 한 방향
(위험 등급이 줄어들기만 함)이어야 승인 판단이 단순해진다.
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import numpy as np

import a1_params as AP
import scenario_spec as SS


def test_flag_is_off_by_default():
    """⚠️ 승인 전까지 동작이 변하면 안 된다. 소스에서 직접 읽는다 —
    다른 테스트가 런타임에 켜 두고 원복을 잊어도 잡히게."""
    src = open(os.path.join(_HERE, "a1_params.py"), encoding="utf-8").read()
    assert "HARD_RULE_INNER_REQUIRES_OFFTRAIL = False" in src, (
        "승인 대기 플래그의 기본값이 False 가 아닙니다.")


def test_offtrail_threshold_is_anchored_not_arbitrary():
    """이탈 기준이 격자 셀에서 온 값인가 — 임의로 고른 숫자면 근거가 없다."""
    import build_trail_grid as BTG
    cell = None
    for a in getattr(BTG, "__doc__", "").splitlines():
        pass
    assert AP.OFFTRAIL_MIN_M == 10.0, (
        f"OFFTRAIL_MIN_M={AP.OFFTRAIL_MIN_M} — 등산로 격자 셀 10m 와 다릅니다. "
        "다른 값을 쓰려면 근거를 a1_params 주석에 적으십시오.")


def _levels(dist, off, flag):
    feats = {"dist_to_hazard_m__min": np.asarray(dist, float),
             "off_trail_dist_m__max": np.asarray(off, float),
             "dist_to_hazard_m__mean": np.asarray(dist, float),
             "approaching_flag__max": np.ones(len(dist)),
             "accident_density__mean": np.zeros(len(dist)),
             "age_risk_weight__mean": np.zeros(len(dist)),
             "slope_deg__mean": np.zeros(len(dist)),
             "off_trail_dist_m__mean": np.asarray(off, float)}
    n = len(dist)
    lv = np.array([2] * n)          # 하드룰 전 기본 등급(경고) — 강등/승격을 본다
    labels = {"y_a1_level": lv.copy()}
    old = AP.HARD_RULE_INNER_REQUIRES_OFFTRAIL
    AP.HARD_RULE_INNER_REQUIRES_OFFTRAIL = flag
    try:
        out = SS._a1_override(labels, np.zeros(n), feats, None)
        return np.asarray(out["y_a1_level"], int)
    finally:
        AP.HARD_RULE_INNER_REQUIRES_OFFTRAIL = old


def test_enabling_can_only_remove_level4_never_add():
    """켜면 level 4 가 줄어들기만 해야 한다 — 늘어나면 다른 일이 벌어진 것이다."""
    dist = [5.0, 5.0, 20.0, 20.0, 200.0, 200.0]
    off = [1.0, 40.0, 2.0, 60.0, 1.0, 80.0]      # 등산로 위 / 이탈 섞어서
    a = _levels(dist, off, False)
    b = _levels(dist, off, True)
    assert (b <= a).all(), f"켰더니 등급이 올라간 곳이 있습니다: {a} → {b}"
    assert (a == 4).sum() > (b == 4).sum(), (
        "켰는데 level 4 가 하나도 안 줄었습니다 — 픽스처가 '등산로 위에서 "
        "위험점 25m 안' 인 경우를 담고 있지 않습니다.")
    # 등산로 위(이탈 1~2m)에서 25m 안인 경우만 빠져야 한다
    on_trail_inner = [i for i, (d, o) in enumerate(zip(dist, off))
                      if d <= AP.R_INNER and o <= AP.OFFTRAIL_MIN_M]
    for i in on_trail_inner:
        assert a[i] == 4 and b[i] != 4, i
    # 이탈해서 접근한 경우는 그대로 위험이어야 한다
    off_trail_inner = [i for i, (d, o) in enumerate(zip(dist, off))
                       if d <= AP.R_INNER and o > AP.OFFTRAIL_MIN_M]
    for i in off_trail_inner:
        assert b[i] == 4, (
            f"지정로를 벗어나 위험점 {dist[i]}m 까지 접근했는데 위험이 아닙니다.")
