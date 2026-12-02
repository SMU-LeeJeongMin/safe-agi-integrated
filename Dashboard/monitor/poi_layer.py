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

# 시연용 예시 지점은 제거함 (2026-08-20)
#   DTO-3 POI 실적재 15,998건(pois.csv.gz)이 들어오면서 "실좌표 미수신 상태의
#   표시 구조 확인용"이라는 존재 이유가 사라졌음. 실지점과 예시가 같은 세모로
#   섞여 보이면 어느 것이 실데이터인지 화면에서 구분되지 않아 더 위험함


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    # scenario_pipeline geo_engine.haversine_m와 동일 공식 (스칼라 전용 경량판)
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, max(0.0, a))))


# 실시간 모니터링 지도에 표시할 그룹
#   분기점 4,116건과 조망점 3,509건까지 얹으면 반경 1km에 80개가 넘어 판독이 안 되므로
#   산행 중 안전 판단에 쓰이는 위험 계열과 쉼터 계열만 표시함
_SHOWN_GROUPS = ("hazard", "shelter")


@st.cache_data(ttl=3600, show_spinner=False)
def _asset_pois() -> list[dict[str, Any]]:
    """core.poi_ref 의 POI(DB 우선, 실패 시 pois.csv.gz)에서 안전 관련 지점만 평탄화.

    DB에서 읽은 값이 갱신되도록 TTL을 둠 (poi_ref 쪽 캐시와 같은 1시간).
    """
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


# 그룹별 표시 상한 (가까운 순)
#   쉼터는 한 산에 수십 곳이 있어 반경 1.5km에 50개 넘게 찍히면 판독이 안 됨.
#   위험 계열은 안전 판단에 직접 쓰이므로 상한을 넉넉히 둠
_GROUP_LIMIT = {"hazard": 12, "shelter": 3}


def poi_map_points(
    user_lat: float,
    user_lon: float,
    session_key: str,
    radius_m: float = 1500.0,
) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """지도에 얹을 POI 마커 점 목록과 범례 항목 반환.

    현재 위치 반경 radius_m 이내 지점만, 그룹별로 가까운 순 상한까지 표시.
    실데이터는 POI 자산 우선, 자산이 없으면 DB 조회로 대체함
    시연용 예시 지점은 표시하지 않음 (실적재 수신으로 폐지)
    반환: (points, legend)
    """
    del session_key  # 예시 지점 선택에만 쓰던 값 (호출부 시그니처는 유지)
    if not user_lat or not user_lon:
        return [], []
    real = _asset_pois() or _db_pois()

    # 반경 안 지점을 그룹별로 모아 거리순 정렬 후 상한만 남김
    by_group: dict[str, list[tuple[float, dict[str, Any]]]] = {}
    for poi in real:
        dist = _haversine_m(user_lat, user_lon, poi["lat"], poi["lon"])
        if dist > radius_m:
            continue
        by_group.setdefault(poi["group"], []).append((dist, poi))
    selected: list[tuple[float, dict[str, Any]]] = []
    for group, items in by_group.items():
        items.sort(key=lambda pair: pair[0])
        selected.extend(items[: _GROUP_LIMIT.get(group, 6)])

    points: list[dict[str, Any]] = []
    groups_shown: set[str] = set()
    hazard_kinds: set[str] = set()
    for dist, poi in selected:
        group = poi["group"]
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
        legend.append((f"icon:#{_GROUP_HEX['shelter']}:▲",
                       f"가까운 쉼터, 음수대 {_GROUP_LIMIT['shelter']}곳"))
    if "facility" in groups_shown:
        legend.append((f"icon:#{_GROUP_HEX['facility']}:▲", "편의시설"))
    return points, legend
