# 코스 참조표 조회: 산 목록, 산별 코스 목록, 코스 폴리라인과 고도 프로파일 제공
# 원천: DTO-2 실데이터(산별 JSON) + 아이나비 100대 명산 코스 입구 목록을
#       1회 전처리한 경량 참조표(Dashboard/assets/courses, tools/build_course_ref.py)
# DB 무수정 원칙 유지. 서버에 코스 테이블이 적재되면 조회 대상만 DB로 교체 가능한 구조

from __future__ import annotations

from typing import Any

import numpy as np
import streamlit as st

from core.registry import REPO_ROOT

_COURSE_DIR = REPO_ROOT / "Dashboard" / "assets" / "courses"


@st.cache_resource(show_spinner=False)
def _load_courses() -> dict[str, Any] | None:
    """코스 지표표 적재 (앱 기동 시 1회)"""
    import json

    try:
        with open(_COURSE_DIR / "courses.json", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return None
    courses = data.get("courses") or []
    if not courses:
        return None
    # 코스 목록 순서를 그대로 폴리라인 오프셋 index로 사용
    for index, course in enumerate(courses):
        course["line_index"] = index
    by_mountain: dict[str, list[dict]] = {}
    for course in courses:
        by_mountain.setdefault(str(course["mountain_id"]), []).append(course)
    mountains = [
        {
            "mountain_id": mountain_id,
            "mountain_name": items[0]["mountain_name"],
            "course_count": len(items),
        }
        for mountain_id, items in by_mountain.items()
    ]
    mountains.sort(key=lambda m: m["mountain_name"])
    return {
        "meta": data.get("meta") or {},
        "courses": courses,
        "by_mountain": by_mountain,
        "mountains": mountains,
    }


@st.cache_resource(show_spinner=False)
def _load_lines() -> dict[str, Any] | None:
    """코스 폴리라인과 고도 프로파일 적재 (앱 기동 시 1회)"""
    try:
        data = np.load(_COURSE_DIR / "course_lines.npz")
    except Exception:
        return None
    return {
        "lat": data["lat"].astype(np.float64),
        "lon": data["lon"].astype(np.float64),
        "alt": data["alt"].astype(np.float64),
        "cum_m": data["cum_m"].astype(np.float64),
        "off": data["off"],
    }


def available() -> bool:
    """코스 참조표 연결 여부"""
    return _load_courses() is not None


def meta() -> dict[str, Any]:
    """참조표 생성 정보 (출처, 코스 수, 인기도 분위)"""
    data = _load_courses()
    return dict(data["meta"]) if data else {}


def popular_top_pct(value: float) -> float | None:
    """전국 코스 중 인기도 상위 몇 %인지 (자기보다 인기도가 높은 코스 비율, 0~100)

    원값(아이나비 links[].popular 거리 가중 평균)은 단위가 없는 내부 지표라
    화면에서 크고 작음을 판단할 수 없음. 같은 참조표 코스 전체와 견준 순위로 바꿔 표기
    """
    data = _load_courses()
    if not data:
        return None
    values = [float(c.get("popular_mean") or 0.0) for c in data["courses"]]
    if not values:
        return None
    higher = sum(1 for v in values if v > float(value))
    return 100.0 * (higher + 1) / len(values)


def course_count() -> int:
    """참조표 전체 코스 수"""
    data = _load_courses()
    return len(data["courses"]) if data else 0


def mountains() -> list[dict[str, Any]]:
    """코스가 확보된 산 목록 (이름 오름차순)"""
    data = _load_courses()
    return list(data["mountains"]) if data else []


def courses_of(mountain_id: str) -> list[dict[str, Any]]:
    """특정 산의 코스 목록 (course_id 오름차순)"""
    data = _load_courses()
    if not data:
        return []
    items = list(data["by_mountain"].get(str(mountain_id), []))
    items.sort(key=lambda c: str(c["course_id"]))
    return items


def find_mountain(mountain_name: str) -> dict[str, Any] | None:
    """산 이름으로 산 정보 조회"""
    for item in mountains():
        if item["mountain_name"] == mountain_name:
            return item
    return None


def course_path(course: dict[str, Any]) -> list[list[float]]:
    """코스 폴리라인 ([[lon, lat], ...]). 지도 PathLayer용"""
    lines = _load_lines()
    if lines is None:
        return []
    index = int(course.get("line_index", -1))
    off = lines["off"]
    if index < 0 or index + 1 >= len(off):
        return []
    start, end = int(off[index]), int(off[index + 1])
    return [
        [float(lon), float(lat)]
        for lat, lon in zip(lines["lat"][start:end], lines["lon"][start:end])
    ]


def course_profile(course: dict[str, Any]) -> tuple[list[float], list[float]]:
    """코스 고도 프로파일 (누적 거리 m 목록, 고도 m 목록)"""
    lines = _load_lines()
    if lines is None:
        return [], []
    index = int(course.get("line_index", -1))
    off = lines["off"]
    if index < 0 or index + 1 >= len(off):
        return [], []
    start, end = int(off[index]), int(off[index + 1])
    return (
        [float(v) for v in lines["cum_m"][start:end]],
        [float(v) for v in lines["alt"][start:end]],
    )


# ── 국립공원공단 등급제 대조 (외부 준거) ──────────────────


@st.cache_resource(show_spinner=False)
def _load_official() -> dict[str, Any] | None:
    """국립공원공단 등급제 대조표 적재 (tools/build_official_ref.py 산출물)

    파일이 없으면 None. 화면은 값이 있을 때만 대조 표기를 붙이므로
    국립공원공단 데이터 갱신 시 전처리 재실행만으로 표기가 따라감
    """
    import json

    try:
        with open(_COURSE_DIR / "official_knps.json", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def official_meta() -> dict[str, Any]:
    """국립공원공단 대조표 생성 정보 (출처, 매칭 건수, 상관)"""
    data = _load_official()
    return dict(data.get("meta") or {}) if data else {}


def official_of(course: dict[str, Any]) -> dict[str, Any] | None:
    """코스 1건의 국립공원공단 등급제 대조값. 매칭 성립 코스만 반환

    반환 필드: coverage, rated_frac, official_score, official_grade,
    official_label, knps_course_names, our_grade
    """
    data = _load_official()
    if not data:
        return None
    item = (data.get("courses") or {}).get(str(course.get("course_id")))
    if not item or not item.get("matched"):
        return None
    return dict(item)


# ── 공식 척도 코스 난이도 (국립공원공단 등급제 이식) ──────────────


@st.cache_resource(show_spinner=False)
def _load_scale() -> dict[str, Any] | None:
    """공식 척도 난이도표 적재 (tools/build_official_scale.py 산출물)"""
    import json

    try:
        with open(_COURSE_DIR / "official_scale.json", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def scale_meta() -> dict[str, Any]:
    """공식 척도 생성 정보 (교정 계수, 실측 대 추정 건수, 5분위 컷)"""
    data = _load_scale()
    return dict(data.get("meta") or {}) if data else {}


def scale_of(course: dict[str, Any]) -> dict[str, Any] | None:
    """코스 1건의 공식 척도 값

    반환 필드: scale_score (국립공원공단 척도 1~5 연속값),
    source ("official" 국립공원공단 실측 / "estimated" 경사 기준 교정 추정),
    knps_slope_score, stairs_per_km (있을 때)
    """
    data = _load_scale()
    if not data:
        return None
    item = (data.get("courses") or {}).get(str(course.get("course_id")))
    return dict(item) if item else None


def slope_score_top_pct(value: float) -> float | None:
    """경사 기준 원점수(knps_slope_score)가 전국 코스 중 험한 쪽 상위 몇 %인지 (0~100)

    최종 난이도는 이 원점수를 전국 코스 5분위로 나눈 값이므로, 화면에서
    "몇 번째로 험한지"를 보여 주어 등급이 나온 과정을 읽게 함 (11/30 피드백 8번)
    """
    data = _load_scale()
    if not data:
        return None
    values = [float(v.get("knps_slope_score") or 0.0)
              for v in (data.get("courses") or {}).values()
              if v.get("knps_slope_score") is not None]
    if not values:
        return None
    higher = sum(1 for v in values if v > float(value))
    return 100.0 * (higher + 1) / len(values)


def official_touch_of(course: dict[str, Any]) -> dict[str, Any] | None:
    """코스 1건의 국립공원공단 매칭 원자료 (매칭 미성립 포함)

    국립공원공단 탐방로와 일부라도 겹친 코스는 coverage와 matched 여부를 담아 반환.
    아예 겹치지 않은 코스는 None
    """
    data = _load_official()
    if not data:
        return None
    item = (data.get("courses") or {}).get(str(course.get("course_id")))
    return dict(item) if item else None
