# -*- coding: utf-8 -*-
"""
test_a1_hardrule_flag.py — A1 하드룰의 '지정로 이탈' 조건을 못질한다
====================================================================
2026-08-24 단독 확정으로 **켜졌다**. 대상 산이 북한산으로 확정되어 이 조건
없이는 A1 라벨의 단조감소가 깨진다(위험 10,982 > 경고 2,034).

이 파일은 두 가지를 못질한다.
  ① 하드룰 이탈 조건의 **값을 고정**한다 — 조용히 되돌아가면 잡는다.
     (테스트를 지우지 않고 값을 바꿔 못질한다. 8/24 F2 등급 사고의 교훈.)
  ② 켰을 때의 효과가 한 방향(위험 등급이 줄어들기만 함)임을 확인한다.
  ③ 함께 켠 A1_OFFTRAIL_PRIMARY 가 **실측 지정로에서 이탈을 만들되**,
     종전에 정상 동작했던 경우(위험점이 목표보다 멀다)는 건드리지 않는다.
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


def test_flag_default_is_pinned_on():
    """소스에서 직접 읽는다 — 다른 테스트가 런타임에 끄고 원복을 잊어도 잡히게.

    ⚠️ 값을 되돌리려면 이 테스트를 지우지 말고 **함께 바꾸십시오.** 그러면
       diff 에 근거 없는 되돌림이 드러난다."""
    src = open(os.path.join(_HERE, "a1_params.py"), encoding="utf-8").read()
    assert "HARD_RULE_INNER_REQUIRES_OFFTRAIL = True" in src, (
        "하드룰 이탈 조건이 꺼졌습니다 — 북한산 세트에서 A1 위험 > 경고 가 됩니다.")
    assert "A1_OFFTRAIL_PRIMARY = True" in src, (
        "이탈량 1차 목표가 꺼졌습니다 — 이탈 조건만 켜면 A1 위험 표본이 30건이 "
        "됩니다. 두 플래그는 함께 켜야 합니다.")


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


# ══════════════════════════════════════════════════════════
#  ③ A1_OFFTRAIL_PRIMARY — 실측 지정로에서 이탈을 만드는가
# ══════════════════════════════════════════════════════════
def _straight_trail(lat0=37.65, lon0=127.00, n=4000, step_m=10.0):
    """남북으로 뻗은 직선 지정로. 격자 간격을 실측 파이프라인과 같게 둔다."""
    dlat = step_m / 111_320.0
    lat = lat0 + np.arange(n) * dlat
    lon = np.full(n, lon0, float)
    return lat, lon


def _track(offset_m, flag, seed=7, n_min=45):
    """지정로에서 offset_m 옆에 위험 POI 를 하나 두고 궤적을 만든다.

    offset_m 이 목표거리(14~28m)보다 크면 종전 역산 경로,
    작으면 g_peak==0 이 되어 새 경로로 갈라진다."""
    import a1_session_synth as A1S
    from geo_engine import haversine_m, point_to_polyline_dist_m
    tl, tn = _straight_trail()
    # 노선 중간 지점의 동쪽으로 offset_m — 경도 성분은 cos(lat) 보정
    j = len(tl) // 2
    _jc = float(np.cos(np.radians(float(tl[j]))))
    hz_lat = np.array([tl[j]])
    hz_lon = np.array([tn[j] + offset_m / (111_320.0 * _jc)])
    ctx = {"trail_lat": tl, "trail_lon": tn, "hz_lat": hz_lat, "hz_lon": hz_lon,
           "trail_step_m": 10.0, "hz_trail_idx": [j]}
    old = A1S.AP.A1_OFFTRAIL_PRIMARY
    A1S.AP.A1_OFFTRAIL_PRIMARY = flag
    try:
        rng = np.random.default_rng(seed)
        lat, lon = A1S.build_track(rng, ctx, ("off_trail_approach", "A1",
                                              (14.0, 28.0)), n_min)
    finally:
        A1S.AP.A1_OFFTRAIL_PRIMARY = old
    off = np.array([float(np.asarray(point_to_polyline_dist_m(a, b, tl, tn)).ravel()[0])
                    for a, b in zip(lat, lon)], float)
    dh = haversine_m(lat, lon, hz_lat[0], hz_lon[0])
    return off, np.asarray(dh, float)


def test_far_poi_path_is_untouched_by_the_new_flag():
    """위험점이 목표보다 멀면(청계산 실측 66m) 종전 궤적과 **바이트로 같아야** 한다.

    이 등식이 깨지면 검증된 청계산 분포가 조용히 움직인다."""
    off_a, dh_a = _track(66.0, False)
    off_b, dh_b = _track(66.0, True)
    assert np.array_equal(off_a, off_b), "먼 POI 인데 이탈 궤적이 달라졌습니다."
    assert np.array_equal(dh_a, dh_b), "먼 POI 인데 접근 거리가 달라졌습니다."
    assert off_b.max() > AP.OFFTRAIL_MIN_M, (
        f"먼 POI 에서도 이탈이 {off_b.max():.1f}m 뿐입니다 — 픽스처가 종전 "
        "정상 경로를 담고 있지 않습니다.")


def test_close_poi_produced_no_offtrail_before_the_fix():
    """결함의 재현: 위험 표지가 길 옆(북한산 실측 중위 1.2m)이면
    종전 코드는 **이탈을 아예 만들지 못했다.**"""
    off, dh = _track(1.2, False)
    assert off.max() <= AP.OFFTRAIL_MIN_M, (
        f"이탈 {off.max():.1f}m — 결함이 재현되지 않았습니다. 픽스처를 "
        "확인하십시오(위험점이 목표거리 14~28m 보다 가까워야 합니다).")


def test_close_poi_now_makes_a_real_deviation():
    """켜면 이탈이 격자 셀(10m)을 넘어야 한다 — 그래야 하드룰이 의미를 갖는다."""
    off, dh = _track(1.2, True)
    assert off.max() > AP.OFFTRAIL_MIN_M, (
        f"이탈 {off.max():.1f}m — 켰는데도 격자 셀 {AP.OFFTRAIL_MIN_M}m 를 "
        "넘지 못했습니다.")
    # off_trail_approach 의 목표대역 14~28m 안에서 정점을 찍어야 한다
    assert 12.0 <= off.max() <= 32.0, (
        f"이탈 정점 {off.max():.1f}m 가 목표대역(14~28m)에서 벗어났습니다.")
    # 그리고 실제로 위험점 반경 안에 들어가야 한다 — '이탈 후 접근'
    assert dh.min() <= AP.R_INNER, (
        f"이탈은 했으나 위험점 최근접이 {dh.min():.1f}m 로 R_INNER"
        f"({AP.R_INNER}m) 밖입니다 — 접근이 성립하지 않습니다.")


def test_deviation_returns_to_the_trail():
    """이탈은 일시적이어야 한다 — 세션 끝까지 길 밖에 있으면 궤적이 아니다."""
    off, _ = _track(1.2, True)
    assert off[0] <= AP.OFFTRAIL_MIN_M and off[-1] <= AP.OFFTRAIL_MIN_M, (
        f"시작 {off[0]:.1f}m · 끝 {off[-1]:.1f}m — 복귀하지 않았습니다.")
    assert (off > AP.OFFTRAIL_MIN_M).sum() < len(off) // 2, (
        "세션의 절반 이상이 이탈 상태입니다 — 체류 구간이 과도합니다.")
