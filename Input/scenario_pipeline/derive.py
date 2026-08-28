# -*- coding: utf-8 -*-
"""
derive.py — 파생 신호 계산층 (합성·DB 공용)
============================================
좌표·시각·정박점에서 **규칙이 읽는 신호**를 만드는 순수 함수들.

## 왜 분리하는가

이 계산들은 `scenario_synth.build_sessions()` 안에 인라인으로 묻혀 있었다.
합성 생성기가 유일한 세션 생산자인 동안에는 문제가 없었지만, 실측 DB 세션이
같은 57컬럼을 내려면 **같은 계산을 다시 써야 한다.** 두 벌이 되는 순간
한쪽만 고치는 사고가 시작된다 — 10차에 A5 실좌표 정박이 F3 잔여거리를
상수로 붕괴시킨 사고(`descent_distance` 의 지정로 참조 누락)가 정확히
그 유형이었다.

그래서 계산을 여기로 올리고 **합성 경로가 먼저 이 함수를 쓰게** 한다.
검증 스위트 104항이 합성 세션을 검사하는 동안 이 층이 함께 검사되고,
DB 소스가 붙을 때는 이미 검증된 층을 재사용하게 된다.

## 무엇이 여기 오고 무엇이 안 오는가

- **온다**: 좌표·시각·정박점 → 신호. 결정론적이고 rng 를 받지 않는다.
- **안 온다**: 아키타입 서사 주입, 목표 등급 역산, 난수 기반 개인차.
  이건 합성 고유이며 DB 경로에는 대응물이 없다.

`rng` 인자를 받는 함수가 이 파일에 생기면 경계가 무너진 것이다.

## 좌표 프레임 규약

A5 세션은 프레임 전체(궤적·지정로·POI·사고점)를 실측 클러스터로 강체
평행이동한다. 따라서 이 파일의 함수는 **항상 같은 프레임의 좌표들**을 받아야
한다. 궤적만 이동하고 지정로는 원본을 넘기면 거리가 수십 km 로 튄다.
호출부가 `f_tr_*` 처럼 이동된 배열을 넘기는 이유다.
"""
from __future__ import annotations

import numpy as np

from geo_engine import (haversine_m, nearest_hazard, point_to_polyline_dist_m,
                        slope_deg_from_track, approaching_flag_from_dist,
                        accident_density, age_risk_weight)


# ══════════════════════════════════════════════════════════════
#  이동·속도
# ══════════════════════════════════════════════════════════════
def minute_speed_m(lat, lon):
    """분당 이동거리(m). 첫 원소는 차분 구조상 0 — '관측 없음'이지 정지가 아니다.

    이 0 을 그대로 하산 속도 추정에 넣으면 세션 시작 시점이 항상 '정지'로
    읽힌다. `observed_descent_speed()` 가 그 인공물을 제거한다.
    """
    return np.concatenate([[0.0], haversine_m(lat[:-1], lon[:-1],
                                              lat[1:], lon[1:])])


def track_progress(lat, lon, total_dist_m):
    """(진행거리 누적, 잔여거리). 잔여는 음수로 내려가지 않는다."""
    prog = np.concatenate([[0.0], np.cumsum(
        haversine_m(lat[:-1], lon[:-1], lat[1:], lon[1:]))])
    return prog, np.clip(total_dist_m - prog, 0, None)


def rolling_mean(a, w):
    """관측 하산 속도 평활. 앞쪽은 첫 값으로 패딩(창 길이 유지)."""
    if w <= 1:
        return np.asarray(a, float).copy()
    a = np.asarray(a, float)
    pad = np.concatenate([np.full(w - 1, a[0]), a])
    return np.convolve(pad, np.ones(w) / w, mode="valid")


def causal_speed_estimate(sp, min_samples, no_obs_fallback_mpm):
    """시점 t 까지의 관측만으로 개인 이동속도를 추정(확장 중위). 길이 n 배열 반환.

    비인과 추정(세션 전체 중위)을 쓰면 학습셋에 미래 정보가 새고 실서비스에서
    재현되지 않는다. 표본이 min_samples 미만인 초반은 관측 평균으로 대체한다.

    ⚠️ no_obs_fallback_mpm 은 **호출부가 넘긴다.** 이동 관측이 아직 0건인
    구간의 대체값인데, 0 으로 두면 expected_descent 가 0 나눗셈으로 발산한다.
    합성 경로는 GIS FLINK 실측 보행속도를 넘긴다(매직넘버 금지). 이 층이
    시나리오 파라미터를 직접 import 하면 DB 경로가 F3 상수에 묶인다.
    """
    sp = np.asarray(sp, float)
    out = np.empty(len(sp))
    for t in range(len(sp)):
        seen = sp[:t + 1]
        pos = seen[seen > 0]
        if pos.size >= min_samples:
            out[t] = float(np.median(pos))
        elif pos.size:
            out[t] = float(pos.mean())
        else:
            out[t] = no_obs_fallback_mpm
    return out


# ══════════════════════════════════════════════════════════════
#  A1 · 공간 신호
# ══════════════════════════════════════════════════════════════
def a1_spatial(lat, lon, alt, *, hz_lat, hz_lon, hz_type,
               trail_lat, trail_lon, acc_lat, acc_lon,
               age, age_risk_table, acc_radius_m, acc_density_cap):
    """궤적 + 정박점 → A1 공간 6신호.

    반환 dict: dist_to_hazard_m · hazard_type · off_trail_dist_m · slope_deg
               · approaching_flag · accident_density · age_risk_weight

    ⚠️ hz_*/trail_*/acc_* 는 **궤적과 같은 프레임**이어야 한다(파일 상단 규약).
    """
    dist, _, hztype = nearest_hazard(lat, lon, hz_lat, hz_lon, hz_type)
    off = point_to_polyline_dist_m(lat, lon, trail_lat, trail_lon)
    slope = slope_deg_from_track(lat, lon, alt)
    appr = approaching_flag_from_dist(dist)
    dens = accident_density(lat, lon, acc_lat, acc_lon,
                            radius_m=acc_radius_m, cap=acc_density_cap)
    agew = float(age_risk_weight(age, age_risk_table)[0])
    return {"dist_to_hazard_m": dist, "hazard_type": hztype,
            "off_trail_dist_m": off, "slope_deg": slope,
            "approaching_flag": appr, "accident_density": dens,
            "age_risk_weight": agew}


def nearest_cell_dist_m(lat, lon, cell_lat, cell_lon, *, chunk=4096):
    """궤적 각 점 → 가장 가까운 **등산로 격자 칸**까지의 거리(m).

    `point_to_polyline_dist_m` 과 무엇이 다른가:

        폴리라인   연속한 두 점을 **선분**으로 보고 선분까지의 거리를 잰다.
                   점 순서가 경로 순서여야 한다.
        격자       순서 없는 **점 집합**까지의 최근접 거리를 잰다.

    실측 GPS 궤적에서 유도한 등산로는 순서가 없다 — 수백 세션이 겹쳐 만든
    '지나간 자리' 의 집합이다. 임의 순서를 붙여 선분으로 이으면 산을
    가로지르는 가짜 선분이 생긴다. 그래서 점 집합으로 다룬다.

    격자 간격(기본 10m)이 거리 해상도의 하한이다. 칸 중심까지의 거리이므로
    실제보다 최대 격자/2 만큼 크게 나올 수 있고, 반대로 GPS 오차가 격자를
    번지게 해 전체적으로는 **안전측(작게)** 으로 치우친다.

    메모리: 격자가 1~2만 칸이고 궤적이 수백 분이면 곱이 커진다. chunk 로
    나눠 계산해 (N x M) 배열을 한 번에 만들지 않는다.
    """
    lat = np.asarray(lat, dtype=float)
    lon = np.asarray(lon, dtype=float)
    cl = np.asarray(cell_lat, dtype=float)
    co = np.asarray(cell_lon, dtype=float)
    if cl.size == 0:
        return np.full(lat.shape, np.nan)
    out = np.empty(lat.shape, dtype=float)
    for i in range(0, len(lat), chunk):
        sl = slice(i, i + chunk)
        d = haversine_m(lat[sl][:, None], lon[sl][:, None],
                        cl[None, :], co[None, :])
        out[sl] = d.min(axis=1)
    return out


# ══════════════════════════════════════════════════════════════
#  A5 · 사고 클러스터 신호
# ══════════════════════════════════════════════════════════════
def a5_cluster(lat, lon, cluster_lat, cluster_lon,
               density_attr, severity_attr, *, r_outer):
    """궤적 + 클러스터 → A5 3신호. **반경 밖에서는 속성을 0 으로 게이팅한다.**

    density·severity 를 무조건 방출하면 A5 가 '근접' 없이 발동한다.
    검산: prox=0 이어도 0.25·1.000 + 0.10·0.893 = 0.339 > 주의컷 0.25.
    두 신호는 '근접한 클러스터의 속성' 이므로 반경 밖에서는 정의되지 않는다
    → 스펙 수식은 건드리지 않고 신호 쪽에서 게이팅한다.
    """
    cl_dist, _, _ = nearest_hazard(lat, lon,
                                   np.array([cluster_lat]),
                                   np.array([cluster_lon]))
    in_range = cl_dist <= r_outer
    return {"dist_to_accident_cluster_m": cl_dist,
            "accident_cluster_density": np.where(in_range, density_attr, 0.0),
            "accident_severity": np.where(in_range, severity_attr, 0.0)}


def nearest_cluster(lat, lon, cl_geo, cl_joint, *, r_outer):
    """실좌표 궤적 → **최근접** 사고 클러스터의 속성. (실데이터 전용)

    합성 경로는 클러스터를 *추첨*해 그 좌표로 프레임을 옮긴다(A5 아키타입).
    실데이터는 궤적이 이미 실좌표에 있으므로 옮길 것이 없다 — 대신 **가장 가까운
    클러스터를 찾는다.** 같은 신호를 만드는 두 방식이고, 이쪽이 실측 의미다.

    cl_geo 와 cl_joint 는 **같은 인덱스**로 정렬돼 있어야 한다(속성-위치 결합 보존).
    합성 쪽 sample_cluster_full 이 같은 불변식을 쓴다.

    반환: (dist_m, density, severity) — 반경 밖이면 속성은 0 으로 게이팅한다
          (a5_cluster 와 동일한 규약: 속성은 '근접한 클러스터의 것'이다).
    """
    if not cl_geo or not cl_joint:
        return None
    clat = np.array([g[0] for g in cl_geo], float)
    clon = np.array([g[1] for g in cl_geo], float)
    ok = ~(np.isnan(clat) | np.isnan(clon))
    if not ok.any():
        return None
    idx = np.where(ok)[0]
    lat = np.asarray(lat, float); lon = np.asarray(lon, float)
    # 분(minute)마다 최근접 클러스터를 따로 찾는다 — 긴 궤적은 이동 중 바뀔 수 있다.
    d_all = np.stack([haversine_m(lat, lon,
                                  np.full(len(lat), clat[i]),
                                  np.full(len(lon), clon[i])) for i in idx], axis=0)
    j = np.argmin(d_all, axis=0)
    dist = d_all[j, np.arange(len(lat))]
    dens = np.array([cl_joint[idx[k]][0] for k in j], float)
    sev = np.array([cl_joint[idx[k]][1] for k in j], float)
    in_range = dist <= r_outer
    return dist, np.where(in_range, dens, 0.0), np.where(in_range, sev, 0.0)


# ══════════════════════════════════════════════════════════════
#  E1 · 충격 래치
# ══════════════════════════════════════════════════════════════
def impact_latch(impact, *, threshold_g, latch_min):
    """순간 충격 g 를 유효창 동안 유지 → (impact_peak, impact_recency).

    지속성을 규칙이 아니라 **신호**로 표현한다(E1 원칙). 규칙에 상태를 두면
    분단위 무상태 판정이 불가능해진다.
    recency 미발생 구간은 999.0 — 0 으로 두면 '방금 충격'으로 읽힌다.
    """
    n = len(impact)
    peak = np.zeros(n)
    recency = np.full(n, 999.0)
    for h in np.where(np.asarray(impact) >= threshold_g)[0]:
        span = slice(h, min(n, h + int(latch_min) + 1))
        peak[span] = np.maximum(peak[span], impact[h])
        recency[span] = np.minimum(recency[span],
                                   np.arange(span.stop - h, dtype=float))
    return peak, recency


# ══════════════════════════════════════════════════════════════
#  F3 · 하산·일몰 신호
# ══════════════════════════════════════════════════════════════
def descent_distance(lat, lon, trail_lat, trail_lon, trail_arc, off_trail_dist):
    """들머리까지 잔여거리 = 최근접 지정로 노드의 호장 + 복귀(이탈) 거리.

    🔴 **반드시 궤적과 같은 프레임의 지정로**를 넘겨야 한다. 10차에 A5 세션을
    실좌표로 평행이동하면서 궤적만 옮기고 지정로는 원본을 참조해 F3 잔여거리가
    전 세션 상수로 붕괴했다(세션내 폭 2,057m → 4.3m · expected_descent 42.6 →
    81.5분). F3 는 READY 라 오염된 피처가 학습에 그대로 들어갔다.
    trail_arc 는 호장이라 평행이동에 불변 — 인덱스만 맞으면 된다.
    """
    _, j, _ = nearest_hazard(lat, lon, trail_lat, trail_lon)
    return trail_arc[np.asarray(j, int)] + off_trail_dist


def observed_descent_speed(speed, *, window_min):
    """관측 하산 속도(최근 N분 평활). 급감속 조기 포착용 보조 신호.

    speed[0] 의 구조적 0(관측 없음)은 speed[1] 로 대체한다. no_motion 으로 인한
    **진짜** 0 은 그대로 남긴다 — 둘을 같이 지우면 낙상 정지가 사라진다.
    반환: (평활 속도, 인공물 제거된 원본 sp_obs)
    """
    sp_obs = np.asarray(speed, float).copy()
    if len(sp_obs) > 1:
        sp_obs[0] = sp_obs[1]
    return rolling_mean(sp_obs, window_min), sp_obs


def expected_descent_min(descent_dist, sp_obs, *,
                         min_samples, factor, floor_mpm, no_obs_fallback_mpm):
    """도달 예상시간(분) = 잔여거리 / 개인 하산속도 추정(인과적).

    반환: (expected_descent, pers_speed)
    """
    pers = causal_speed_estimate(sp_obs, min_samples, no_obs_fallback_mpm)
    pers = np.maximum(pers * factor, floor_mpm)
    return descent_dist / pers, pers


def sunset_signals(clock, dark_eff_clock, expected_descent):
    """(min_to_sunset, sunset_margin).

    margin 은 하드룰·오라클이 함께 쓰는 **정본**이다. 상류에서 1회만 정의하고
    하류가 재계산하지 않는다 — 재계산이 생기면 두 정의가 갈라진다.
    """
    min_to_sunset = dark_eff_clock - clock
    return min_to_sunset, min_to_sunset - expected_descent
