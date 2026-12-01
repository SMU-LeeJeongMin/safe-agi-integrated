# 등산로 참조표 조회: 현재 위치의 최근접 등산로와 산 판정, 지도 표시용 폴리라인 제공
# 원천: DTO-2 실데이터(산별 JSON 120개, 노드 58,731 / 링크 62,848)를 1회 전처리한
#       경량 참조표(Dashboard/assets/trails). DB 무수정 원칙 유지, 서버 trail_nodes
#       적재 후에는 조회 대상만 DB로 교체 가능한 구조

from __future__ import annotations

import json
from typing import Any

import numpy as np
import streamlit as st

from core.registry import REPO_ROOT

_TRAIL_DIR = REPO_ROOT / "Dashboard" / "assets" / "trails"

# 등산 중 판정 반경: 등산로에서 이 거리 이내면 해당 산 산행으로 간주
# (산 중심점 기준 반경은 도심 오탐이 커서 등산로 최근접 거리 기준으로 전환)
ON_TRAIL_M = 500.0
# 산 이름 병기 반경: 등산로에서 이 거리 이내면 산 이름을 표기 (근처 판정)
NEAR_TRAIL_M = 2000.0

_R_EARTH_M = 6371008.8


@st.cache_resource(show_spinner=False)
def _load_index() -> dict[str, Any] | None:
    """최근접 판정용 지점 배열과 산 목록 적재 (앱 기동 시 1회)"""
    try:
        data = np.load(_TRAIL_DIR / "trail_index.npz")
        with open(_TRAIL_DIR / "mountains.json", encoding="utf-8") as fh:
            mountains = json.load(fh)
    except Exception:
        return None
    return {
        "lat": data["lat"].astype(np.float64),
        "lon": data["lon"].astype(np.float64),
        "mid": data["mid"],
        "mountains": mountains,
    }


@st.cache_resource(show_spinner=False)
def _load_lines() -> dict[str, Any] | None:
    """지도 표시용 링크 폴리라인 적재 (앱 기동 시 1회)"""
    try:
        data = np.load(_TRAIL_DIR / "trail_lines.npz")
    except Exception:
        return None
    return {
        "lat": data["lat"].astype(np.float64),
        "lon": data["lon"].astype(np.float64),
        "off": data["off"],
        "mid": data["mid"],
    }


def _haversine_vec(lat: float, lon: float, lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    """한 점과 좌표 배열 사이 거리(m) 벡터 계산"""
    p1 = np.radians(lat)
    p2 = np.radians(lats)
    dp = p2 - p1
    dl = np.radians(lons - lon)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * _R_EARTH_M * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def nearest_trail(lat: float, lon: float) -> dict[str, Any] | None:
    """현재 위치의 최근접 등산로 정보.

    반환: {"name", "mountain_id", "dist_m", "on_trail"} 또는 None
      on_trail: 등산로 ON_TRAIL_M 이내 여부 (등산 중 판정)
    NEAR_TRAIL_M 밖이면 None (산과 무관한 위치)
    """
    index = _load_index()
    if index is None or not lat or not lon:
        return None
    lats, lons = index["lat"], index["lon"]
    # 1차 사각 필터(약 ±25km)로 후보를 좁힌 뒤 정밀 거리 계산
    box = 0.23
    mask = (np.abs(lats - lat) < box) & (np.abs(lons - lon) < box)
    if not mask.any():
        return None
    idx = np.flatnonzero(mask)
    dist = _haversine_vec(lat, lon, lats[idx], lons[idx])
    j = int(np.argmin(dist))
    dmin = float(dist[j])
    if dmin > NEAR_TRAIL_M:
        return None
    meta = index["mountains"][int(index["mid"][idx[j]])]
    return {
        "name": meta.get("name"),
        "mountain_id": meta.get("mountain_id"),
        "dist_m": dmin,
        "on_trail": dmin <= ON_TRAIL_M,
    }


def location_label(lat: float, lon: float) -> str:
    """위치 좌표 옆에 붙일 산과 등산로 거리 표기.

    예: " (관악산, 등산로 320m)" / 등산로 위면 " (관악산 등산로)" / 미판정 시 ""
    """
    info = nearest_trail(lat, lon)
    if info is None or not info.get("name"):
        return ""
    dist = info["dist_m"]
    if dist <= 40:
        return f" ({info['name']} 등산로)"
    return f" ({info['name']}, 등산로 {dist:,.0f}m)"


def trail_paths_near(lat: float, lon: float, radius_m: float = 2500.0) -> list[dict[str, Any]]:
    """현재 위치 주변 등산로 폴리라인 목록 (지도 PathLayer용).

    반환 항목: {"path": [[lon, lat], ...], "tooltip": "등산로"}
    반경 밖 링크는 제외하며, 표시량 상한을 둬 지도 렌더 비용을 제한한다.
    """
    lines = _load_lines()
    if lines is None or not lat or not lon:
        return []
    lats, lons, off = lines["lat"], lines["lon"], lines["off"]
    # 링크 시작점 기준 사각 필터로 후보 링크를 먼저 좁힘
    deg = radius_m / 111320.0 * 1.6
    starts = off[:-1]
    cand = np.flatnonzero(
        (np.abs(lats[starts] - lat) < deg) & (np.abs(lons[starts] - lon) < deg)
    )
    paths: list[dict[str, Any]] = []
    for k in cand[:1500]:  # 표시 상한 (반경 내 링크 과다 시 렌더 비용 방지)
        s, e = int(off[k]), int(off[k + 1])
        seg_lat, seg_lon = lats[s:e], lons[s:e]
        if _haversine_vec(lat, lon, seg_lat, seg_lon).min() > radius_m:
            continue
        paths.append({
            "path": [[float(x), float(y)] for x, y in zip(seg_lon, seg_lat)],
            "tooltip": "등산로",
        })
    return paths


def trail_route(lat1: float, lon1: float, lat2: float, lon2: float,
                max_snap_m: float = 300.0) -> dict[str, Any] | None:
    """두 지점 사이를 등산로를 따라 잇는 경로 (지도 표시 전용, 판정에는 쓰지 않음)

    두 지점을 둘러싼 범위의 등산로 링크만 잘라 그래프를 만들고(꼭짓점 좌표를
    1e-5도 단위로 반올림해 링크 끝점끼리 연결), 각 지점에서 가장 가까운 꼭짓점
    사이 최단 경로를 다익스트라로 구함.

    반환: {"path": [[lon, lat], ...] 등산로 위 경로,
           "start_gap": [[lon, lat], [lon, lat]] 출발점에서 등산로까지,
           "end_gap": [[lon, lat], [lon, lat]] 등산로에서 도착점까지,
           "trail_m": 등산로 구간 길이, "total_m": 출발점부터 도착점까지 전체 길이}
    등산로 자료가 없거나, 지점이 등산로에서 max_snap_m 넘게 떨어져 있거나,
    두 지점이 이어진 길 위에 없으면 None (화면은 직선 표시로 대체)
    """
    import heapq

    lines = _load_lines()
    if lines is None or not lat1 or not lon1 or not lat2 or not lon2:
        return None
    lats, lons, off = lines["lat"], lines["lon"], lines["off"]

    # 두 지점을 감싸는 상자에 여유(약 600m)를 더해 후보 링크를 좁힘
    pad = 0.0055
    lat_lo, lat_hi = min(lat1, lat2) - pad, max(lat1, lat2) + pad
    lon_lo, lon_hi = min(lon1, lon2) - pad, max(lon1, lon2) + pad
    starts = off[:-1]
    cand = np.flatnonzero(
        (lats[starts] > lat_lo) & (lats[starts] < lat_hi)
        & (lons[starts] > lon_lo) & (lons[starts] < lon_hi)
    )
    if len(cand) == 0:
        return None

    # 꼭짓점 번호 부여와 인접 목록 구성
    key_to_id: dict[tuple[int, int], int] = {}
    coords: list[tuple[float, float]] = []
    adj: list[list[tuple[int, float]]] = []

    def _vid(la: float, lo: float) -> int:
        key = (int(round(la * 1e5)), int(round(lo * 1e5)))
        vid = key_to_id.get(key)
        if vid is None:
            vid = len(coords)
            key_to_id[key] = vid
            coords.append((la, lo))
            adj.append([])
        return vid

    for k in cand[:4000]:  # 후보 상한 (계산 시간 제한)
        s, e = int(off[k]), int(off[k + 1])
        seg_lat, seg_lon = lats[s:e], lons[s:e]
        if len(seg_lat) < 2:
            continue
        steps = _haversine_vec(float(seg_lat[0]), float(seg_lon[0]), seg_lat, seg_lon)
        prev = _vid(float(seg_lat[0]), float(seg_lon[0]))
        for i in range(1, len(seg_lat)):
            cur = _vid(float(seg_lat[i]), float(seg_lon[i]))
            w = float(_haversine_vec(float(seg_lat[i - 1]), float(seg_lon[i - 1]),
                                     seg_lat[i:i + 1], seg_lon[i:i + 1])[0])
            if cur != prev:
                adj[prev].append((cur, w))
                adj[cur].append((prev, w))
            prev = cur
        del steps

    if not coords:
        return None
    arr_lat = np.array([c[0] for c in coords])
    arr_lon = np.array([c[1] for c in coords])
    d1 = _haversine_vec(lat1, lon1, arr_lat, arr_lon)
    d2 = _haversine_vec(lat2, lon2, arr_lat, arr_lon)
    src, dst = int(np.argmin(d1)), int(np.argmin(d2))
    snap1, snap2 = float(d1[src]), float(d2[dst])
    if snap1 > max_snap_m or snap2 > max_snap_m:
        return None

    # 다익스트라 최단 경로
    dist = {src: 0.0}
    prev_of: dict[int, int] = {}
    heap = [(0.0, src)]
    while heap:
        d, u = heapq.heappop(heap)
        if u == dst:
            break
        if d > dist.get(u, float("inf")):
            continue
        for v, w in adj[u]:
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                prev_of[v] = u
                heapq.heappush(heap, (nd, v))
    if dst not in dist:
        return None
    order = [dst]
    while order[-1] != src:
        order.append(prev_of[order[-1]])
    order.reverse()
    path = [[float(coords[i][1]), float(coords[i][0])] for i in order]
    trail_m = float(dist[dst])
    return {
        "path": path,
        "start_gap": [[float(lon1), float(lat1)], path[0]],
        "end_gap": [path[-1], [float(lon2), float(lat2)]],
        "trail_m": trail_m,
        "total_m": trail_m + snap1 + snap2,
        "start_gap_m": snap1,
        "end_gap_m": snap2,
    }
