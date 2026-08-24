# 좌표가 없는 세션의 시연용 이동 경로
#
# 왜 필요한가
#   실시간 모니터링의 리플레이는 분 단위 신호를 되감아 보여 주는데, 지도는
#   user_lat, user_lon 이 있을 때만 그림. 통합 파이프라인 세션은 좌표를 방출하지만
#   F1 전용 학습셋(Input/F1/synth)에는 좌표 컬럼이 없어 지도가 비어 있음.
#   시연에서 "움직이는 것"을 보여 주려면 경로가 필요함
#
# 무엇을 하는가
#   세션이 가진 분당 이동 속도(speed_mean_mpm)를 누적해 이동 거리를 만들고,
#   그 거리를 실제 코스 폴리라인(DTO-2 등산로망 파생 참조표) 위에 투영함.
#   즉 좌표를 발명하는 것이 아니라 실측 등산로 위의 위치로 환산함
#
# 지켜야 하는 것
#   이 값은 실측 GPS 가 아님. user_lat, user_lon 컬럼에 채워 넣지 않고 별도
#   경로로만 넘겨 화면이 시연 경로임을 밝히게 함. 좌표가 있는 세션에서는
#   호출되지 않으며, 실측 좌표를 덮지 않음

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import streamlit as st

# 시연 대상 산 — 파이프라인 이설 대상과 같은 산으로 둠
DEMO_MOUNTAIN = "북한산"
# 속도 컬럼이 없을 때 쓰는 대체 속도 (m/분).
#   safe_db 실측 산행 세션의 이동 속도 중앙값 대역이며, 없으면 균등 간격이 됨
FALLBACK_SPEED_MPM = 25.0


def _course_candidates() -> list[dict[str, Any]]:
    """시연 대상 산의 코스 목록 (거리 오름차순). 참조표가 없으면 빈 목록"""
    try:
        from dto6 import course_ref
    except Exception:
        return []
    if not course_ref.available():
        return []
    mountain = course_ref.find_mountain(DEMO_MOUNTAIN)
    if not mountain:
        return []
    courses = course_ref.courses_of(str(mountain.get("mountain_id")))
    return sorted(courses, key=lambda c: float(c.get("distance_m") or 0.0))


def _cumulative_distance_m(features: pd.DataFrame) -> np.ndarray:
    """분 단위 누적 이동 거리 (m)

    speed_mean_mpm 이 그 분의 평균 이동 속도(m/분)이므로 분마다 그 값을 더함.
    결측은 대체 속도로 채움 — 0으로 두면 그 분에 멈춘 것으로 그려짐
    """
    n = len(features)
    if n == 0:
        return np.zeros(0)
    if "speed_mean_mpm" in features.columns:
        speed = pd.to_numeric(features["speed_mean_mpm"], errors="coerce")
        speed = speed.fillna(FALLBACK_SPEED_MPM).clip(lower=0.0).to_numpy(dtype=float)
    else:
        speed = np.full(n, FALLBACK_SPEED_MPM, dtype=float)
    # 첫 분은 출발점(이동 0)으로 두어 들머리에서 시작하게 함
    return np.concatenate([[0.0], np.cumsum(speed[:-1])])


def _path_arc_length(path: list[list[float]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """폴리라인 [[lon, lat], ...] → (누적 호장 m, lat 배열, lon 배열)"""
    lons = np.array([p[0] for p in path], dtype=float)
    lats = np.array([p[1] for p in path], dtype=float)
    if len(lats) < 2:
        return np.zeros(len(lats)), lats, lons
    lat_mid = np.radians((lats[:-1] + lats[1:]) / 2.0)
    dy = np.diff(lats) * 110_540.0
    dx = np.diff(lons) * 111_320.0 * np.cos(lat_mid)
    seg = np.hypot(dx, dy)
    return np.concatenate([[0.0], np.cumsum(seg)]), lats, lons


def _pick_course(total_m: float) -> dict[str, Any] | None:
    """이동 거리를 담을 수 있는 가장 짧은 코스

    세션 이동 거리보다 짧은 코스를 고르면 도중에 정상에 닿아 멈춰 버리므로
    담을 수 있는 것 중 가장 짧은 것을 씀. 전부 짧으면 가장 긴 코스를 씀
    """
    courses = _course_candidates()
    if not courses:
        return None
    for course in courses:
        if float(course.get("distance_m") or 0.0) >= total_m:
            return course
    return courses[-1]


@st.cache_data(show_spinner=False)
def _track_for(distances: tuple[float, ...]) -> dict[str, Any] | None:
    """누적 거리 목록을 코스 위 좌표로 환산 (같은 세션은 캐시 재사용)"""
    if not distances:
        return None
    course = _pick_course(max(distances))
    if course is None:
        return None
    from dto6 import course_ref

    path = course_ref.course_path(course)
    if len(path) < 2:
        return None
    arc, lats, lons = _path_arc_length(path)
    if arc[-1] <= 0:
        return None
    # 코스 끝을 넘는 거리는 정상에서 멈춘 것으로 둠 (없는 길을 이어 그리지 않음)
    clipped = np.clip(np.asarray(distances, dtype=float), 0.0, arc[-1])
    return {
        "lat": np.interp(clipped, arc, lats).tolist(),
        "lon": np.interp(clipped, arc, lons).tolist(),
        "course_name": str(course.get("name") or course.get("course_id")),
        "course_distance_m": float(course.get("distance_m") or 0.0),
        "walked_m": float(clipped[-1]),
        "reached_end": bool(clipped[-1] >= arc[-1] - 1.0),
    }


def demo_track(features: pd.DataFrame) -> dict[str, Any] | None:
    """좌표 없는 세션의 시연 경로. 산출 불가 시 None

    반환: lat, lon (분 단위 목록), course_name, walked_m, reached_end
    """
    if features is None or features.empty:
        return None
    if "user_lat" in features.columns and "user_lon" in features.columns:
        # 실측 좌표가 있는 세션은 대상이 아님 (덮지 않는다)
        values = pd.to_numeric(features["user_lat"], errors="coerce").fillna(0.0)
        if float(values.abs().max()) > 0:
            return None
    distances = _cumulative_distance_m(features)
    if len(distances) == 0:
        return None
    return _track_for(tuple(round(float(v), 1) for v in distances))


def notice(track: dict[str, Any]) -> str:
    """화면에 붙일 안내 문구. 실측이 아님을 먼저 밝힘"""
    walked = track.get("walked_m") or 0.0
    name = track.get("course_name") or "코스"
    text = (f"이 세션에는 위치 좌표가 없어 지도에 실제 이동이 표시되지 않습니다. "
            f"대신 세션의 분당 이동 속도를 누적해 {name}(참조표 실측 등산로) 위에 "
            f"투영한 시연 경로를 표시합니다. 누적 이동 {walked / 1000:.2f} km")
    if track.get("reached_end"):
        text += " (코스 끝에 도달해 이후 구간은 제자리)"
    return text + "."
