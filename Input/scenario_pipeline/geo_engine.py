# -*- coding: utf-8 -*-
"""
geo_engine.py — A1 공간 신호 유도 (공식 tier)
==============================================
회의록 7/10 "② 공식 유도" 항목을 그대로 구현한다.
  · Haversine 거리
  · 진행 방위(bearing)
  · 경사도(고도차 / 수평거리)
  · 등산로 폴리라인 수직거리(off-trail)
  · 반경 내 사고 수 정규화(accident_density)

전부 순수 공식 — 실측 데이터(POI 좌표·사고 좌표·DEM 고도)를 입력으로 받는다.
좌표계: 단일 산 범위(수 km)를 가정한 국소 등장방형 투영으로 m 변환.
"""
from __future__ import annotations
import numpy as np

R_EARTH_M = 6371008.8

# ── WGS84 타원체 ────────────────────────────────────────────
# 기존 코드가 위도·경도 양쪽 모두에 111_320.0 을 상수로 썼는데, 이 값은
# '적도에서의 경도 1도'(111.32km)임. 위도 1도는 적도에서 110.57km,
# 위도 37.4°에서 110.99km 로 값이 다르며 축(axis)도 다르다. 위도 오프셋
# 계산에 경도 상수를 쓰면 약 0.30% 계통 편차가 생긴다. R_INNER=25m /
# R_OUTER=300m 임계와 직접 비교되는 양이라 정확한 값으로 대체한다.
_WGS84_A = 6378137.0
_WGS84_F = 1.0 / 298.257223563
_WGS84_E2 = _WGS84_F * (2.0 - _WGS84_F)

M_PER_DEG_LON_EQUATOR = 111_320.0   # 구버전 호환용 참조값(신규 코드에서 쓰지 말 것)


def m_per_deg_lat(lat_deg):
    """해당 위도에서 위도 1도의 실거리(m). 자오선 곡률 반경 기반."""
    phi = np.radians(np.asarray(lat_deg, float))
    s2 = np.sin(phi) ** 2
    m_rad = _WGS84_A * (1.0 - _WGS84_E2) / (1.0 - _WGS84_E2 * s2) ** 1.5
    return np.radians(1.0) * m_rad


def m_per_deg_lon(lat_deg):
    """해당 위도에서 경도 1도의 실거리(m). 묘유선 곡률 반경 × cos(위도).

    호출 지점의 실제 위도를 받는다 — 전역 기준 위도 상수를 쓰면 남부 산에서
    거리가 과소 계산되어 off-trail 감지가 지연된다(false negative 방향).
    """
    phi = np.radians(np.asarray(lat_deg, float))
    s2 = np.sin(phi) ** 2
    n_rad = _WGS84_A / np.sqrt(1.0 - _WGS84_E2 * s2)
    return np.radians(1.0) * n_rad * np.cos(phi)


# ══════════════════════════════════════════════════════════
#  거리 · 방위
# ══════════════════════════════════════════════════════════
def haversine_m(lat1, lon1, lat2, lon2):
    """Haversine 대권거리(m). 스칼라·배열 모두 허용(브로드캐스팅)."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp = p2 - p1
    dl = np.radians(np.asarray(lon2) - np.asarray(lon1))
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * R_EARTH_M * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def bearing_deg(lat1, lon1, lat2, lon2):
    """점1 → 점2 진행 방위(0~360°, 북=0, 시계방향)."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dl = np.radians(np.asarray(lon2) - np.asarray(lon1))
    y = np.sin(dl) * np.cos(p2)
    x = np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dl)
    return (np.degrees(np.arctan2(y, x)) + 360.0) % 360.0


def angle_diff_deg(a, b):
    """두 방위의 최소 각차(0~180°)."""
    d = np.abs((np.asarray(a) - np.asarray(b) + 180.0) % 360.0 - 180.0)
    return d


# ══════════════════════════════════════════════════════════
#  국소 투영 (m 좌표)
# ══════════════════════════════════════════════════════════
def to_local_xy(lat, lon, lat0, lon0):
    """등장방형 투영 → (x_east_m, y_north_m). 수 km 범위에서 오차 무시 가능."""
    lat = np.asarray(lat, dtype=float)
    lon = np.asarray(lon, dtype=float)
    x = np.radians(lon - lon0) * R_EARTH_M * np.cos(np.radians(lat0))
    y = np.radians(lat - lat0) * R_EARTH_M
    return x, y


# ══════════════════════════════════════════════════════════
#  경사도
# ══════════════════════════════════════════════════════════
def slope_deg_from_track(lat, lon, alt_m, min_horiz_m=3.0):
    """
    연속 GPS·고도로부터 분단위 경사도(°).
    수평이동이 min_horiz_m 미만이면(정지) 직전 경사 유지 — 0으로 나눔 방지.
    반환 길이 = 입력 길이 (첫 점은 두 번째 값으로 채움).
    """
    lat = np.asarray(lat, float); lon = np.asarray(lon, float)
    alt = np.asarray(alt_m, float)
    n = len(lat)
    if n < 2:
        return np.zeros(n)
    horiz = haversine_m(lat[:-1], lon[:-1], lat[1:], lon[1:])
    dz = np.abs(np.diff(alt))
    with np.errstate(divide="ignore", invalid="ignore"):
        slope = np.degrees(np.arctan2(dz, np.maximum(horiz, 1e-9)))
    slope[horiz < min_horiz_m] = np.nan
    slope = np.concatenate([slope[:1], slope])
    # 정지 구간은 직전 유효값으로 전진 채움, 남은 앞부분은 0
    idx = np.where(~np.isnan(slope), np.arange(n), 0)
    idx = np.maximum.accumulate(idx)
    slope = np.nan_to_num(slope[idx], nan=0.0)
    return slope


# ══════════════════════════════════════════════════════════
#  off-trail 수직거리
# ══════════════════════════════════════════════════════════
def point_to_polyline_dist_m(lat, lon, trail_lat, trail_lon, lat0=None, lon0=None):
    """
    각 점에서 등산로 폴리라인까지의 최단(수직) 거리(m).
    세그먼트별 사영 → 클램프 → 최소값. 노드 사이 구간도 정확히 처리.
    """
    lat = np.atleast_1d(np.asarray(lat, float))
    lon = np.atleast_1d(np.asarray(lon, float))
    tlat = np.asarray(trail_lat, float); tlon = np.asarray(trail_lon, float)
    if lat0 is None:
        lat0 = float(tlat.mean()); lon0 = float(tlon.mean())

    px, py = to_local_xy(lat, lon, lat0, lon0)          # (n,)
    tx, ty = to_local_xy(tlat, tlon, lat0, lon0)        # (m,)
    ax, ay = tx[:-1], ty[:-1]                            # 세그먼트 시작 (m-1,)
    bx, by = tx[1:], ty[1:]
    sx, sy = bx - ax, by - ay
    seg_len2 = sx ** 2 + sy ** 2
    seg_len2 = np.where(seg_len2 < 1e-12, 1e-12, seg_len2)

    # (n, m-1) 브로드캐스팅
    wx = px[:, None] - ax[None, :]
    wy = py[:, None] - ay[None, :]
    t = np.clip((wx * sx[None, :] + wy * sy[None, :]) / seg_len2[None, :], 0.0, 1.0)
    cx = ax[None, :] + t * sx[None, :]
    cy = ay[None, :] + t * sy[None, :]
    d = np.sqrt((px[:, None] - cx) ** 2 + (py[:, None] - cy) ** 2)
    return d.min(axis=1)


# ══════════════════════════════════════════════════════════
#  최근접 위험 POI
# ══════════════════════════════════════════════════════════
def nearest_hazard(lat, lon, hazard_lat, hazard_lon, hazard_type=None):
    """
    각 점의 최근접 위험 POI 거리(m)·인덱스·유형을 반환.
    hazard_* 가 비면 (inf 배열, -1, None) — POI 미확보 상황을 명시적으로 표현.
    """
    lat = np.atleast_1d(np.asarray(lat, float))
    lon = np.atleast_1d(np.asarray(lon, float))
    hlat = np.atleast_1d(np.asarray(hazard_lat, float))
    hlon = np.atleast_1d(np.asarray(hazard_lon, float))
    if hlat.size == 0:
        n = len(lat)
        return np.full(n, np.inf), np.full(n, -1, int), None
    d = haversine_m(lat[:, None], lon[:, None], hlat[None, :], hlon[None, :])
    j = d.argmin(axis=1)
    dmin = d[np.arange(len(lat)), j]
    types = None if hazard_type is None else np.asarray(hazard_type, object)[j]
    return dmin, j, types


def approaching_flag_from_dist(dist_m, tol_m=1.0):
    """
    접근 게이트. '직전 분 대비 최근접 위험까지 거리가 줄었는가'로 판정.
    회의록의 'heading이 POI 향함'과 동치이며, bearing 노이즈에 더 강건하다.
    tol_m: GPS 지터 흡수 여유. 첫 분은 후속 값으로 채움.
    """
    d = np.asarray(dist_m, float)
    n = len(d)
    if n < 2:
        return np.zeros(n)
    dec = (d[:-1] - d[1:]) > tol_m
    flag = np.concatenate([dec[:1], dec]).astype(float)
    flag[~np.isfinite(d)] = 0.0
    return flag


def approaching_flag_from_bearing(lat, lon, hz_lat, hz_lon, tol_deg=60.0):
    """대안 정의: 진행 방위가 위험 POI 방위와 tol_deg 내로 일치하면 접근."""
    lat = np.asarray(lat, float); lon = np.asarray(lon, float)
    n = len(lat)
    if n < 2:
        return np.zeros(n)
    head = bearing_deg(lat[:-1], lon[:-1], lat[1:], lon[1:])
    head = np.concatenate([head[:1], head])
    to_hz = bearing_deg(lat, lon, hz_lat, hz_lon)
    return (angle_diff_deg(head, to_hz) <= tol_deg).astype(float)


# ══════════════════════════════════════════════════════════
#  사고 밀도
# ══════════════════════════════════════════════════════════
def accident_density(lat, lon, acc_lat, acc_lon, radius_m=200.0, cap=None):
    """
    반경 내 사고 건수를 0~1로 정규화. cap=None 이면 관측 최대값으로 정규화하되,
    세션 간 스케일이 흔들리지 않도록 cap 을 명시적으로 넘기는 것을 권장.
    """
    lat = np.atleast_1d(np.asarray(lat, float))
    lon = np.atleast_1d(np.asarray(lon, float))
    alat = np.atleast_1d(np.asarray(acc_lat, float))
    alon = np.atleast_1d(np.asarray(acc_lon, float))
    if alat.size == 0:
        return np.zeros(len(lat))
    cnt = np.zeros(len(lat))
    # 점 수가 많을 수 있어 청크 처리
    step = max(1, int(2e6 // max(alat.size, 1)))
    for i in range(0, len(lat), step):
        d = haversine_m(lat[i:i + step, None], lon[i:i + step, None],
                        alat[None, :], alon[None, :])
        cnt[i:i + step] = (d <= radius_m).sum(axis=1)
    denom = float(cap) if cap else max(cnt.max(), 1.0)
    return np.clip(cnt / denom, 0.0, 1.0)


# ══════════════════════════════════════════════════════════
#  연령 가중 (실측 유도 tier)
# ══════════════════════════════════════════════════════════
def age_risk_weight(age, age_risk_table):
    """
    연령대별 실족·추락 사고 비율을 0~1 가중으로 변환.
    age_risk_table: {"40-49": 0.21, ...} 형태. 최대 비율로 정규화.
    표에 없는 연령대는 전체 평균으로 대체(결측 안전).
    """
    if not age_risk_table:
        return np.ones(np.size(age))
    mx = max(age_risk_table.values()) or 1.0
    mean = sum(age_risk_table.values()) / len(age_risk_table)
    ages = np.atleast_1d(np.asarray(age, float))
    out = np.empty(len(ages))
    for i, a in enumerate(ages):
        band = f"{int(a // 10) * 10}-{int(a // 10) * 10 + 9}"
        out[i] = age_risk_table.get(band, mean) / mx
    return np.clip(out, 0.0, 1.0)
