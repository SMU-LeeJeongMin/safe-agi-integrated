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
