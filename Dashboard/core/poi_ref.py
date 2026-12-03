# DTO-3 POI 참조 (아이나비 pois 테이블)
#
# 읽는 순서 (2026-12-02 DB 전환)
#   1) safe_db pois 를 읽기 전용으로 조회 (core.db_source._engine 재사용, SELECT 전용)
#      결과는 1시간 캐시. POI는 거의 바뀌지 않음
#   2) DB 조회가 실패하거나 결과가 비면 전처리 자산을 읽음 (배포판, DB 미연결 환경)
#      자산: Dashboard/assets/poi/pois.csv.gz (15,998행, 산 119개, 2026-08-19 내보내기)
#   DB가 안 될 때 매 호출마다 접속을 재시도하지 않도록 실패 후 60초간은 자산을 바로 씀
#
# 자산을 대체 경로로 남기는 이유
#   폐쇄망 밖과 DB 미연결 환경에서도 지도 표시가 동작함
#
# 두 경로가 같은 모양을 내도록 맞춘 필터 (원본 15,999행 → 15,998행과 같은 기준)
#   mountain_id ~ '^[0-9]+$' 만 사용. 아래 행이 걸러짐
#     mountain_id = 'string', 좌표 (0, 0), poi_id = 0 인 API 테스트 흔적 1행
#     mountain_id = 'MNTN_001' 시드 1행 (poi_id 10001, 매봉 쉼터)
#   좌표 (0, 0) 행도 추가로 제외
#   11/17 PoC 테스트 POI 5건(poi_id 990001~990005, 산 1961)은 숫자 산 코드라 DB 경로에서
#   표시됨 (2026-12-02 결정: 표시). 자산에는 없음
#
# 카테고리 코드는 아이나비 POI 사양서 v1.2 (2026-04-27) 전량 32종
#   기존 코드는 5종만 등록하고 위험을 700900 하나로 묶고 있었으나
#   실적재는 700900이 0건이고 700910~701000 세분류만 존재하므로
#   세분류를 등록하지 않으면 위험 지점이 한 건도 조회되지 않음

from __future__ import annotations

import csv
import gzip
import math
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

import streamlit as st

_POI_PATH = Path(__file__).resolve().parents[1] / "assets" / "poi" / "pois.csv.gz"

# DB 조회 결과 캐시 시간 (POI는 거의 바뀌지 않음)
_POI_TTL_SEC = 3600
# DB 조회 실패 후 이 시간 동안은 재시도하지 않고 자산을 씀 (접속 대기 반복 방지)
_DB_RETRY_SEC = 60.0
# SELECT 전용. pois 에는 env 컬럼이 없음 (참조 테이블)
#   산 코드가 숫자인 행만 쓰고 (시드, 테스트 흔적 제외), 좌표 0 더미 행은 뺌
_DB_QUERY = """
    SELECT poi_id, mountain_id, poi_name, cate_cd, lat, lon, altitude_m, description
    FROM pois
    WHERE mountain_id::text ~ '^[0-9]+$'
      AND lat IS NOT NULL AND lon IS NOT NULL AND lat <> 0 AND lon <> 0
"""
_db_failed_at: float | None = None
_last_source = "file"   # 가장 최근 _load() 가 쓴 경로 ("db" 또는 "file")

R_EARTH_M = 6371008.8

# 표시 그룹
#   hazard   위험 계열. 빨간 표기
#   shelter  쉼터와 음수대. 진초록 표기
#   summit   정상과 조망 지점. 코스 목적지 후보
#   gate     입구와 분기점. 진입과 갈림 지점
#   facility 편의와 안전 시설물. 회색 표기
CATEGORIES: dict[str, dict[str, str]] = {
    "100000": {"name": "입구", "group": "gate"},
    "100100": {"name": "분기점", "group": "gate"},
    "100200": {"name": "계단", "group": "facility"},
    "100300": {"name": "숲길", "group": "facility"},
    "100400": {"name": "도로", "group": "facility"},
    "200000": {"name": "정상", "group": "summit"},
    "200200": {"name": "자연", "group": "facility"},
    "300000": {"name": "안내시설물", "group": "facility"},
    "300100": {"name": "화장실", "group": "facility"},
    "300200": {"name": "쉼터", "group": "shelter"},
    "300300": {"name": "음수대", "group": "shelter"},
    "300700": {"name": "식당, 매점", "group": "facility"},
    "300800": {"name": "주차장", "group": "facility"},
    "300900": {"name": "기타편의시설", "group": "facility"},
    "400000": {"name": "표석", "group": "facility"},
    "400800": {"name": "정류장", "group": "facility"},
    "400900": {"name": "기타시설물", "group": "facility"},
    "600000": {"name": "조망점", "group": "summit"},
    "600100": {"name": "전망대", "group": "summit"},
    "700000": {"name": "안전시설물", "group": "facility"},
    "700900": {"name": "위험구간", "group": "hazard"},
    "700910": {"name": "낭떠러지, 추락, 암릉", "group": "hazard"},
    "700920": {"name": "낙석, 산사태, 붕괴", "group": "hazard"},
    "700930": {"name": "야생동물", "group": "hazard"},
    "700940": {"name": "일반위험, 사고다발", "group": "hazard"},
    "700950": {"name": "결빙, 미끄럼", "group": "hazard"},
    "700960": {"name": "수계, 물길위험", "group": "hazard"},
    "700970": {"name": "통제, 출입금지, 폐쇄", "group": "hazard"},
    "700980": {"name": "시설, 전기, 군사위험", "group": "hazard"},
    "700990": {"name": "등로훼손, 장애물", "group": "hazard"},
    "701000": {"name": "기상, 재해", "group": "hazard"},
    "900000": {"name": "기타", "group": "facility"},
}

# 시나리오별 대응 카테고리 (Step7 반경 원을 실지점으로 교체할 때 사용)
SCENARIO_CATEGORIES: dict[str, tuple[str, ...]] = {
    "a1": ("700910", "700920"),   # 낭떠러지와 낙석
    "a2": ("700930",),            # 야생동물
    "a5": ("700940",),            # 사고다발
    "e1": ("300200", "300300"),   # 쉼터와 음수대
}

GROUP_COLOR_RGB: dict[str, list[int]] = {
    "hazard": [200, 62, 62],
    "shelter": [46, 107, 53],
    "summit": [138, 89, 0],
    "gate": [104, 142, 93],
    "facility": [102, 112, 133],
}
GROUP_HEX: dict[str, str] = {
    "hazard": "c83e3e",
    "shelter": "2e6b35",
    "summit": "8a5900",
    "gate": "688e5d",
    "facility": "667085",
}

HAZARD_CODES: tuple[str, ...] = tuple(
    code for code, info in CATEGORIES.items() if info["group"] == "hazard"
)


def category_name(code: str) -> str:
    """카테고리 코드 표시명 (사양서 미등재 코드는 코드 자체를 표기)"""
    info = CATEGORIES.get(str(code))
    return info["name"] if info else f"미등재 {code}"


def category_group(code: str) -> str:
    info = CATEGORIES.get(str(code))
    return info["group"] if info else "facility"


def available() -> bool:
    """POI 보유 여부 (DB 또는 자산 중 하나라도 읽히면 True)"""
    return bool(_load())


def _group(rows: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """행(CSV 문자열 또는 DB 값)을 산코드별 POI 목록으로 변환. 두 경로가 같은 모양을 냄"""
    by_mountain: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        code = str(row["cate_cd"])
        altitude = row.get("altitude_m")
        has_altitude = altitude is not None and str(altitude).strip() != ""
        by_mountain[str(row["mountain_id"])].append({
            "poi_id": str(row["poi_id"]),
            "name": row["poi_name"] or category_name(code),
            "raw_name": row["poi_name"] or "",   # 빈 이름을 채우기 전 값 (core.anchor_ref)
            "cate_cd": code,
            "category": category_name(code),
            "group": category_group(code),
            "lat": float(row["lat"]),
            "lon": float(row["lon"]),
            "alt_m": int(float(altitude)) if has_altitude else None,
            "desc": row.get("description") or "",
        })
    return dict(by_mountain)


def _poi_id_key(value: Any) -> tuple[int, int, str]:
    text = str(value)
    return (0, int(text), "") if text.isdigit() else (1, 0, text)


@st.cache_data(show_spinner=False)
def _load_file() -> dict[str, list[dict[str, Any]]]:
    """산코드별 POI 목록 적재 (자산 1회 읽기 후 캐시). 대체 경로"""
    if not _POI_PATH.exists():
        return {}
    with gzip.open(_POI_PATH, "rt", encoding="utf-8") as handle:
        return _group(csv.DictReader(handle))


@st.cache_data(ttl=_POI_TTL_SEC, show_spinner=False)
def _load_db() -> dict[str, list[dict[str, Any]]]:
    """safe_db pois 조회 (SELECT 전용). 실패하거나 비면 예외 (예외는 캐시되지 않음)"""
    from sqlalchemy import text

    from core.db_source import _engine

    with _engine().connect() as conn:
        rows = [dict(row) for row in conn.execute(text(_DB_QUERY)).mappings().all()]
    if not rows:
        raise RuntimeError("pois 조회 결과가 비어 있음")
    # 자산과 같은 순서 (산 코드 숫자순, 카테고리 코드, poi_id)
    rows.sort(key=lambda r: (int(r["mountain_id"]), str(r["cate_cd"]), _poi_id_key(r["poi_id"])))
    return _group(rows)


def _load() -> dict[str, list[dict[str, Any]]]:
    """산코드별 POI 목록. DB 우선, 실패하면 자산 (실패 후 60초간은 DB 재시도 안 함)"""
    global _db_failed_at, _last_source
    if _db_failed_at is None or time.monotonic() - _db_failed_at >= _DB_RETRY_SEC:
        try:
            data = _load_db()
            _db_failed_at = None
            _last_source = "db"
            return data
        except Exception:
            _db_failed_at = time.monotonic()
    _last_source = "file"
    return _load_file()


def mountain_ids() -> list[str]:
    """POI를 보유한 산코드 목록"""
    return sorted(_load().keys(), key=lambda value: int(value))


def pois_of(mountain_id: str, codes: tuple[str, ...] | None = None,
            groups: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
    """산 1개의 POI 목록 (카테고리 코드 또는 그룹으로 필터)"""
    items = _load().get(str(mountain_id), [])
    if codes:
        allowed = set(codes)
        items = [item for item in items if item["cate_cd"] in allowed]
    if groups:
        wanted = set(groups)
        items = [item for item in items if item["group"] in wanted]
    return items


def hazards_of(mountain_id: str) -> list[dict[str, Any]]:
    """산 1개의 위험 계열 POI 전량"""
    return pois_of(mountain_id, codes=HAZARD_CODES)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """두 지점 거리 (scenario_pipeline geo_engine과 동일 공식)"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    term = (math.sin((p2 - p1) / 2) ** 2
            + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * R_EARTH_M * math.asin(math.sqrt(min(1.0, max(0.0, term))))


def near_path(items: list[dict[str, Any]], deck_path: list[Any],
              radius_m: float) -> list[dict[str, Any]]:
    """deck.gl PathLayer 좌표열(경도, 위도 순)로 near_line 호출

    course_ref.course_path()는 deck.gl 규약대로 [경도, 위도] 순서를 반환하므로
    위도, 경도 순으로 뒤집어 넘겨야 함. 순서를 틀리면 조회 결과가 전부 0건이 됨
    """
    line = [(float(point[1]), float(point[0])) for point in (deck_path or [])]
    return near_line(items, line, radius_m)


def near_line(items: list[dict[str, Any]], line: list[tuple[float, float]],
              radius_m: float) -> list[dict[str, Any]]:
    """폴리라인에서 radius_m 이내인 POI만 남기고 최단 거리를 dist_m으로 기록

    line은 (위도, 경도) 순서임. deck.gl 경로를 넘길 때는 near_path를 쓸 것
    정점 기준 근사이며 폴리라인 정점 간격이 25m라 오차는 그 절반 수준
    """
    if not line:
        return []
    result: list[dict[str, Any]] = []
    for item in items:
        best = min(haversine_m(item["lat"], item["lon"], lat, lon) for lat, lon in line)
        if best <= radius_m:
            picked = dict(item)
            picked["dist_m"] = int(round(best))
            result.append(picked)
    result.sort(key=lambda entry: entry["dist_m"])
    return result


def stats() -> dict[str, Any]:
    """자산 요약 (화면 안내 문구용)"""
    data = _load()
    total = sum(len(items) for items in data.values())
    hazard = sum(1 for items in data.values() for item in items if item["group"] == "hazard")
    return {
        "poi_count": total,
        "mountain_count": len(data),
        "hazard_count": hazard,
        "source": ("safe_db pois (실시간 조회)" if _last_source == "db"
                   else "safe_db pois 스냅샷 (2026-08-19)"),
    }
