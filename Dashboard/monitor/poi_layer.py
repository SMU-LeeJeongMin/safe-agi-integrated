# 실시간 모니터링 지도 POI 층 구성
# 원칙: 실데이터는 core.poi_ref 자산(pois.csv.gz)에서 읽고, 자산이 없을 때만
#       DB(pois 테이블)를 읽기 전용으로 조회함. 실지점이 없는 항목만 예시로 보완
#
# 2026-08-19 변경
#   카테고리 코드표를 core.poi_ref.CATEGORIES(사양서 32종)로 통합함
#   기존에는 5종만 등록하고 위험을 700900 하나로 묶고 있었는데,
#   실적재는 700900이 0건이고 700910~701000 세분류만 존재해
#   위험 지점이 한 건도 조회되지 않는 상태였음

from __future__ import annotations

import hashlib
import math
from typing import Any

import streamlit as st

from core import poi_ref

# DTO-3 카테고리 코드 → 표시 정보
# 아이나비 POI 사양서 v1.2 전량 32종을 core.poi_ref에서 공용으로 관리함
_CATE_INFO = {
    code: {"name": info["name"], "group": info["group"]}
    for code, info in poi_ref.CATEGORIES.items()
}

# 마커 색: 위험 = 빨강, 쉼터 = 진초록, 정상 = 앰버, 입구 = 연초록, 시설 = 회색
_GROUP_COLOR = {
    group: [*rgb, 235 if group in ("hazard", "shelter", "summit") else 220]
    for group, rgb in poi_ref.GROUP_COLOR_RGB.items()
}
_GROUP_HEX = dict(poi_ref.GROUP_HEX)

# 시연용 예시 지점 구성 (scenario_pipeline 기준값 사용)
# 실좌표(DTO-3 POI, accident_history)가 전부 미수신 상태라 표시 구조 확인용으로
# 위험 지점 1개, 쉼터 1개만 표시. 실데이터 수신 시 DB 지점이 함께 표시됨
# 반경 감각: a1_params R_OUTER=300m(접근 경보 반경)을 배치 기준으로 사용

# 위험 지점 후보: 세션마다 이 중 하나를 선택해 표시
# (A1 hazard_type은 a1_session_synth의 cliff, rockfall 구분을 따름)
_HAZARD_KINDS = [
    {"name": "낭떠러지 (예시)", "bearing": 35.0, "dist_m": 420.0,
     "desc": "A1 cliff, 경보 반경 300m"},
    {"name": "낙석 구간 (예시)", "bearing": 150.0, "dist_m": 650.0,
     "desc": "A1 rockfall, 경보 반경 300m"},
    {"name": "야생동물 출몰 (예시)", "bearing": 250.0, "dist_m": 540.0,
     "desc": "A2 출몰 이력 구역"},
    {"name": "과거 사고 지역 (예시)", "bearing": 320.0, "dist_m": 830.0,
     "desc": "A5 사고 다발 구간"},
]

_SHELTER_SPEC = {"name": "쉼터 (예시)", "group": "shelter", "bearing": 95.0, "dist_m": 380.0,
                 "desc": "DTO-3 300200"}


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    # scenario_pipeline geo_engine.haversine_m와 동일 공식 (스칼라 전용 경량판)
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def _offset_latlon(lat: float, lon: float, bearing_deg: float, dist_m: float) -> tuple[float, float]:
    # 국소 등장방형 근사: 수 km 이내 배치용 (geo_engine 국소 투영과 동일 가정)
    b = math.radians(bearing_deg)
    dlat = (dist_m * math.cos(b)) / 111320.0
    dlon = (dist_m * math.sin(b)) / (111320.0 * max(0.2, math.cos(math.radians(lat))))
    return lat + dlat, lon + dlon


# 실시간 모니터링 지도에 표시할 그룹
#   분기점 4,116건과 조망점 3,509건까지 얹으면 반경 1km에 80개가 넘어 판독이 안 되므로
#   산행 중 안전 판단에 쓰이는 위험 계열과 쉼터 계열만 표시함
_SHOWN_GROUPS = ("hazard", "shelter")


@st.cache_data(show_spinner=False)
def _asset_pois() -> list[dict[str, Any]]:
    """POI 자산(pois.csv.gz)에서 안전 관련 지점만 평탄화."""
    if not poi_ref.available():
        return []
    items: list[dict[str, Any]] = []
    for mountain_id in poi_ref.mountain_ids():
        for poi in poi_ref.pois_of(mountain_id, groups=_SHOWN_GROUPS):
            items.append({
                "name": poi["name"],
                "group": poi["group"],
                "lat": poi["lat"], "lon": poi["lon"],
                "category": poi["category"],
                "desc": poi["desc"] or poi["category"],
                "source": "DTO-3 (POI 자산)",
            })
    return items


@st.cache_data(ttl=60, show_spinner=False)
def _db_pois() -> list[dict[str, Any]]:
    """pois 테이블 읽기 전용 조회. 자산이 없을 때의 대체 경로."""
    try:
        from sqlalchemy import text
        from core.db_source import _engine
        with _engine().connect() as conn:
            rows = conn.execute(text(
                "SELECT poi_id, poi_name, cate_cd, lat, lon, description FROM pois"
            )).mappings().all()
    except Exception:
        return []
    pois: list[dict[str, Any]] = []
    for row in rows:
        try:
            lat, lon = float(row["lat"]), float(row["lon"])
        except (TypeError, ValueError):
            continue
        if not lat or not lon:
            continue  # 타입 확인용 더미 행(0, 0) 제외
        info = _CATE_INFO.get(str(row.get("cate_cd") or ""))
        if info is None:
            continue
        pois.append({
            "name": str(row.get("poi_name") or info["name"]),
            "group": info["group"],
            "lat": lat, "lon": lon,
            "desc": str(row.get("description") or ""),
            "source": "DTO-3 (pois)",
        })
    return pois


def _demo_pois(user_lat: float, user_lon: float, session_key: str) -> list[dict[str, Any]]:
    """현재 위치 기준 시연용 예시 지점 (위험 1개, 쉼터 1개).

    위험 지점 종류는 낭떠러지, 낙석, 야생동물, 과거 사고 중 하나를 세션별로 선택.
    선택과 방위 회전량 모두 세션 키 해시로 고정해 갱신마다 흔들리지 않게 한다.
    """
    digest = int(hashlib.md5(session_key.encode("utf-8")).hexdigest(), 16)
    spin = digest % 360
    hazard = _HAZARD_KINDS[(digest // 360) % len(_HAZARD_KINDS)]
    specs = [{**hazard, "group": "hazard"}, _SHELTER_SPEC]
    pois = []
    for spec in specs:
        lat, lon = _offset_latlon(
            user_lat, user_lon, (spec["bearing"] + spin) % 360.0, spec["dist_m"]
        )
        pois.append({
            "name": spec["name"], "group": spec["group"],
            "lat": lat, "lon": lon, "desc": spec["desc"],
            "source": "시연용 예시 (scenario_pipeline 기준)",
        })
    return pois


def poi_map_points(
    user_lat: float,
    user_lon: float,
    session_key: str,
    radius_m: float = 1500.0,
) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """지도에 얹을 POI 마커 점 목록과 범례 항목 반환.

    현재 위치 반경 radius_m 이내 지점만 표시.
    실데이터는 POI 자산 우선, 자산이 없으면 DB 조회로 대체함
    실지점이 반경 안에 없을 때만 시연용 예시 지점이 함께 표시됨
    반환: (points, legend)
    """
    if not user_lat or not user_lon:
        return [], []
    real = _asset_pois() or _db_pois()
    merged = real + _demo_pois(user_lat, user_lon, session_key)
    points: list[dict[str, Any]] = []
    groups_shown: set[str] = set()
    hazard_kinds: set[str] = set()
    for poi in merged:
        if _haversine_m(user_lat, user_lon, poi["lat"], poi["lon"]) > radius_m:
            continue
        group = poi["group"]
        dist = _haversine_m(user_lat, user_lon, poi["lat"], poi["lon"])
        tooltip = f"{poi['name']}\n현재 위치에서 {dist:.0f}m"
        if poi.get("desc"):
            tooltip += f"\n{poi['desc']}"
        points.append({
            "lat": poi["lat"], "lon": poi["lon"],
            "label": "",
            "kind": "poi",
            "marker": "▲",
            "color": _GROUP_COLOR.get(group, _GROUP_COLOR["facility"]),
            "grade_hex": _GROUP_HEX.get(group, _GROUP_HEX["facility"]),
            "tooltip": tooltip,
        })
        groups_shown.add(group)
        if group == "hazard" and poi.get("category"):
            hazard_kinds.add(str(poi["category"]))
    legend: list[tuple[str, str]] = []
    if "hazard" in groups_shown:
        # 카테고리 이름 자체에 쉼표가 들어 있어 구분자는 슬래시를 사용함
        kinds = " / ".join(sorted(hazard_kinds)[:2])
        more = len(hazard_kinds) - 2
        if more > 0:
            kinds += f" 외 {more}종"
        legend.append((f"icon:#{_GROUP_HEX['hazard']}:▲",
                       f"위험 지점 ({kinds})" if kinds else "위험 지점"))
    if "shelter" in groups_shown:
        legend.append((f"icon:#{_GROUP_HEX['shelter']}:▲", "쉼터, 음수대"))
    if "facility" in groups_shown:
        legend.append((f"icon:#{_GROUP_HEX['facility']}:▲", "편의시설"))
    return points, legend
