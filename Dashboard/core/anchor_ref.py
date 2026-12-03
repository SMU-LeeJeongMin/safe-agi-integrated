# 북한산 쉼터 정박점을 safe_db pois 에서 만듦 (2026-12-03 DB 전환)
#
# 반환 형식은 Input/scenario_pipeline/build_shelter_poi.py 가 쓰는 shelter_poi.json 과
# 같음 (키, 값, 좌표 7자리, 정렬 순서). 읽는 쪽(core.trainset)은 DB를 먼저 보고
# 실패하거나 0건이면 shelter_poi.json 을 읽음. pois.csv.gz 로는 넘어가지 않음
#
# 전환 대상은 쉼터뿐임. 위험 지점과 들머리는 합성 학습셋이 그 좌표를 기준으로
# 생성되었으므로 JSON 을 유지함 (scenarios.scenario_kit._geo_anchors)

from __future__ import annotations

import logging
import sys
import time
from typing import Any

import streamlit as st

from core import poi_ref
from core.registry import REPO_ROOT

MOUNTAIN_ID = "1787"      # mountains 에서 "북한산" 인 산 코드 (2026-12-03 DB 확인, 1개)
MOUNTAIN_NAME = "북한산"

# 앱 기본 설정은 INFO 를 출력하지 않으므로 이 모듈 로그만 콘솔에 남김
_LOG = logging.getLogger(__name__)
if not _LOG.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [anchor] %(message)s"))
    _LOG.addHandler(_handler)
    _LOG.setLevel(logging.INFO)
    _LOG.propagate = False

_db_failed_at: float | None = None
_last_source: str | None = None


def _priority_table() -> dict[str, tuple[int, str]]:
    """쉼터 코드, 우선순위, 유형명의 정본 (Input/F1). poi_ref 의 분류명과 다름"""
    f1_dir = str(REPO_ROOT / "Input" / "F1")
    if f1_dir not in sys.path:
        sys.path.insert(0, f1_dir)
    from data_adapters.location import REST_POI_PRIORITY

    return REST_POI_PRIORITY


def build_shelter_payload(items: list[dict[str, Any]]) -> dict[str, Any] | None:
    """poi_ref 의 산 1개 POI 목록을 shelter_poi.json 형식으로 변환. 쉼터가 0건이면 None

    build_shelter_poi.to_points, build_payload 와 같은 규칙. 키 순서는 JSON 이
    sort_keys 로 저장된 것에 맞춰 사전순
    """
    table = _priority_table()
    points: list[dict[str, Any]] = []
    for item in items:
        code = item["cate_cd"]
        if code not in table:
            continue
        priority, label = table[code]
        name = str(item.get("raw_name") or "").strip()
        altitude = item.get("alt_m")
        points.append({
            "altitude_m": None if altitude is None else float(altitude),
            "cate_cd": code,
            "lat": round(float(item["lat"]), 7),
            "lon": round(float(item["lon"]), 7),
            "mountain": MOUNTAIN_NAME,
            "name": name,
            # 이름이 유형명과 같으면 안내 문구로 쓸 수 없음 (200200 계곡)
            "name_usable": bool(name) and name != label and name not in label,
            "poi_type": label,
            "priority": int(priority),
        })
    if not points:
        return None
    points.sort(key=lambda p: (p["lat"], p["lon"], p["cate_cd"], p["name"]))

    counts: dict[str, int] = {}
    for point in points:
        counts[point["poi_type"]] = counts.get(point["poi_type"], 0) + 1
    unusable = sum(1 for p in points if not p["name_usable"])
    origin = (f"MEASURED:safe_db pois.cate_cd {len(table)}종 → {len(points)}점"
              f" ({MOUNTAIN_NAME})"
              ". ⚠️ 개방 여부·운영 시간은 pois 에 없다 — '거기 있다' 는 실측이고 "
              "'지금 쓸 수 있다' 는 아니다"
              + (f". 🔴 이름을 안내에 쓸 수 없는 점 {unusable}건" if unusable else ""))
    return {
        "anchor_origin": origin,
        "codes": list(table),
        "counts": dict(sorted(counts.items())),
        "grade": "MEASURED",
        "mountain": MOUNTAIN_NAME,
        "name_unusable": unusable,
        "points": points,
    }


@st.cache_data(ttl=poi_ref._POI_TTL_SEC, show_spinner=False)
def _query_shelter() -> dict[str, Any]:
    """DB 조회 후 변환. 실패하거나 0건이면 예외 (예외는 캐시되지 않음)"""
    # poi_ref._load_db 의 조회를 재사용하되 그쪽 캐시는 건너뜀
    #   (1시간 캐시를 두 겹으로 두면 갱신 반영이 최대 2시간까지 늦어짐)
    items = poi_ref._load_db.__wrapped__().get(MOUNTAIN_ID, [])
    payload = build_shelter_payload(items)
    if payload is None:
        raise RuntimeError("쉼터 조회 결과 0건")
    return payload


def shelter_from_db() -> dict[str, Any] | None:
    """DB 쉼터 정박점. 실패하면 None (실패 후 재시도 간격은 poi_ref 와 같음)"""
    global _db_failed_at
    if _db_failed_at is not None and time.monotonic() - _db_failed_at < poi_ref._DB_RETRY_SEC:
        return None
    try:
        payload = _query_shelter()
    except Exception as exc:
        _db_failed_at = time.monotonic()
        # 접속 정보가 섞이지 않도록 예외 종류만 남김
        _LOG.warning("쉼터 DB 조회 실패 (%s), %.0f초 동안 JSON 사용",
                     type(exc).__name__, poi_ref._DB_RETRY_SEC)
        return None
    _db_failed_at = None
    return payload


def note_shelter_source(source: str, count: int) -> None:
    """어느 경로로 읽었는지 로그에 남김 (경로가 바뀔 때만)"""
    global _last_source
    if source != _last_source:
        _last_source = source
        _LOG.info("쉼터 정박점 경로=%s, %d점", source, count)
