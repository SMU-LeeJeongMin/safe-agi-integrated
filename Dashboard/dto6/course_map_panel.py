# DTO-6 [6] Course Map Panel
# 추천 코스의 실제 경로와 고도 프로파일을 DTO-2 등산로망 좌표로 표기
#
# 지도 표기 규약
#   정상   DTO-3 POI(cate_cd 200000) 실좌표. 앰버 원
#   도착점 등산로망 최고 고도 노드. 회색 원. 정상과 벌어질 때만 별도 표시
#   위험   코스 선형 근접 POI 위험 계열. 빨간 세모 (입구 세모와 동일 크기)
#   시설   국립공원공단 탐방로 시설(계단, 교량). 노란 세모. tools/build_facilities.py 산출 asset
#
# POI 커버리지 (아이나비 회신 2026-08-19)
#   119개 산 적재분이 최종이며 추가 수신 예정 없음
#   정상 보유 96산 / 입구 보유 87산이므로 나머지는 영구히 대체 방안이 필요함
#   "원칙적으로 모든 산에서 추천 결과가 나와야 한다"는 회신에 따라
#   미보유 산도 미지원 처리하지 않고 근사값으로 표기하며 유지함

from __future__ import annotations

import math

from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from components.panel_kit import render_location_map, render_panel_banner
from core import poi_ref
from dto6 import course_ref, spec
from dto6.panel_common import (
    AXIS_FONT,
    AXIS_TICK_FONT,
    CHART_LEGEND_FONT,
    CHART_MARGIN,
    CHART_TITLE_FONT,
    ENDPOINT_COLOR_RGB,
    HAZARD_COLOR_RGB,
    POI_ON_COURSE_M,
    RANK_COLORS_HEX,
    SUMMIT_COLOR_RGB,
    _rank_color_rgb,
    _subsection,
)

# ── [6] Course Map Panel ──────────────────────────────────

# 국립공원공단 탐방로 시설(계단, 교량) 마커 색 (노란 세모)
FACILITY_COLOR_RGB = [234, 179, 8]
FACILITY_COLOR_HEX = "#eab308"


@st.cache_resource(show_spinner=False)
def _load_facilities() -> list[dict[str, Any]]:
    """국립공원공단 시설 asset 적재 (없으면 빈 목록 — 표기가 조용히 생략됨)"""
    from core.registry import REPO_ROOT

    path = REPO_ROOT / "Dashboard" / "assets" / "poi" / "facilities.csv.gz"
    try:
        frame = pd.read_csv(path)
    except Exception:
        return []
    return frame.to_dict("records")


# 지도 자동 줌
#   고정 zoom 12.0은 코스 범위와 무관해 화면이 넓게 잡히고 여백이 많았음
#   코스 선형과 마커를 모두 담는 최소 줌을 계산해 쓴다
#   웹 메르카토르에서 1픽셀 거리 = 156543.034 × cos(위도) ÷ 2^zoom (미터)
MAP_WIDTH_PX = 900.0      # 패널 폭 보수적 추정값
MAP_HEIGHT_PX = 420.0     # 지도 높이(460)에서 여백 제외
MAP_PADDING = 1.35        # 경계에 붙지 않게 두는 여유 배율
MAP_ZOOM_RANGE = (9.5, 15.5)


def _fit_zoom(lats: list[float], lons: list[float]) -> float:
    """좌표 묶음을 화면에 담는 줌 값 (가로와 세로 중 더 조이는 쪽 기준)"""
    if len(lats) < 2:
        return 13.0
    center_lat = sum(lats) / len(lats)
    lat_span_m = (max(lats) - min(lats)) * 111_320.0
    lon_span_m = (max(lons) - min(lons)) * 111_320.0 * max(0.2, math.cos(math.radians(center_lat)))
    scale = 156_543.034 * math.cos(math.radians(center_lat))
    candidates: list[float] = []
    for span_m, pixels in ((lat_span_m, MAP_HEIGHT_PX), (lon_span_m, MAP_WIDTH_PX)):
        span_m = max(span_m * MAP_PADDING, 120.0)
        candidates.append(math.log2(scale * pixels / span_m))
    zoom = min(candidates)
    return round(max(MAP_ZOOM_RANGE[0], min(MAP_ZOOM_RANGE[1], zoom)), 1)


def render_map_panel(scored: list[dict]) -> None:
    render_panel_banner(
        5,
        "Course Map Panel",
        f"추천 코스 {spec.RETURN_TOP_N}건의 실제 경로와 고도 프로파일을 "
        "DTO-2 등산로망 좌표로 그려 확인하는 panel",
    )

    top = spec.top_courses(scored)
    paths: list[dict[str, Any]] = []
    points: list[dict[str, Any]] = []
    for rank, course in enumerate(top, start=1):
        path = course_ref.course_path(course)
        if path:
            paths.append({
                "path": path,
                "color": _rank_color_rgb(rank),
                "width": 6 if rank == 1 else 4,
                "tooltip": f"{rank}위 {course['name']}",
            })
        points.append({
            "lat": course["entrance_lat"],
            "lon": course["entrance_lon"],
            "label": "",
            "kind": "entrance",
            "marker": "▲",
            "color": _rank_color_rgb(rank, 235),
            "tooltip": f"{rank}위 입구, {course['name']} ({course['entrance_address']})",
        })
    # 정상과 도착점 표기
    #   정상은 DTO-3 POI(cate_cd 200000) 실좌표, 도착점은 등산로망 최고 고도 노드
    #   목적지가 정상이 아닐 수도 있다는 규격 확인(2026-08-19)에 따라 둘을 분리해 표시
    summit = top[0]
    has_poi = summit.get("summit_source") == "poi"
    passthrough = has_poi and float(summit.get("poi_summit_frac", 1.0)) < 0.95

    if has_poi:
        points.append({
            "lat": summit["poi_summit_lat"],
            "lon": summit["poi_summit_lon"],
            "label": "",
            "kind": "summit",
            "color": [*SUMMIT_COLOR_RGB, 235],
            "size": 90,
            "tooltip": (f"정상 {summit['poi_summit_name']} "
                        f"(고도 {summit['poi_summit_alt_m']:,} m, DTO-3 POI 실좌표)"),
        })
    # 도착점은 정상 POI가 없을 때, 또는 정상을 지나 더 올라가는 경우에만 별도 표시
    if not has_poi or passthrough:
        points.append({
            "lat": summit["summit_lat"],
            "lon": summit["summit_lon"],
            "label": "",
            "kind": "summit",
            "color": [*ENDPOINT_COLOR_RGB, 235],
            "size": 80,
            "tooltip": f"코스 도착점 (고도 {summit['summit_alt_m']:,} m, 등산로망 최고 고도 노드)",
        })

    # 코스 위 위험 지점 (DTO-3 POI 위험 계열 11종)
    #   700900(위험구간 일반)은 실적재가 0건이고 700910~701000 세분류만 존재함
    mountain_id = str(summit["mountain_id"])
    course_line: list[Any] = []
    for course in top:
        course_line.extend(course_ref.course_path(course) or [])
    hazards = poi_ref.near_path(
        poi_ref.hazards_of(mountain_id), course_line, POI_ON_COURSE_M)
    for item in hazards:
        points.append({
            "lat": item["lat"],
            "lon": item["lon"],
            "label": "",
            "kind": "hazard",
            # 세모 마커는 IconLayer에서 22픽셀 고정이라 입구 세모와 크기가 같음
            "marker": "▲",
            "color": [*HAZARD_COLOR_RGB, 235],
            "tooltip": (f"{item['name']} ({item['category']}), "
                        f"코스에서 {item['dist_m']:,} m"),
        })

    # 코스 위 국립공원공단 시설 (계단, 교량) — 국립공원 권역만 좌표가 존재
    facilities = poi_ref.near_path(_load_facilities(), course_line, POI_ON_COURSE_M)
    for item in facilities:
        length = float(item.get("length_m") or 0)
        length_text = f", 길이 {length:.0f} m" if length else ""
        points.append({
            "lat": item["lat"],
            "lon": item["lon"],
            "label": "",
            "kind": "facility",
            "marker": "▲",
            "color": [*FACILITY_COLOR_RGB, 235],
            "tooltip": (f"{item['kind']} {item['name']}{length_text}, "
                        f"코스에서 {item['dist_m']:,} m (국립공원공단 시설)"),
        })

    if has_poi and not passthrough:
        summit_note = (
            f"정상은 DTO-3 POI 실좌표입니다 ({summit['poi_summit_name']}, "
            f"고도 {summit['poi_summit_alt_m']:,} m). 코스 도착점과 "
            f"{summit['poi_summit_snap_m']:,} m 이내로 붙어 한 지점으로 표시합니다."
        )
    elif has_poi:
        summit_note = (
            f"정상은 DTO-3 POI 실좌표입니다 ({summit['poi_summit_name']}, "
            f"고도 {summit['poi_summit_alt_m']:,} m). 이 산은 코스가 정상을 지나 "
            f"더 높은 지점까지 이어져 도착점을 따로 표시합니다 "
            f"(도착점 고도 {summit['summit_alt_m']:,} m)."
        )
    else:
        summit_note = (
            "이 산은 DTO-3 POI에 코스 위 정상 지점이 없어, 등산로망에서 고도가 가장 높은 "
            f"노드를 도착점으로 근사한 값입니다 (고도 {summit['summit_alt_m']:,} m). "
            "POI는 119개 산 적재분이 최종이며 추가 수신 예정이 없어, "
            "미보유 산의 대체 방안(고도값 대체 등)은 8/26 논의 항목입니다."
        )

    _subsection(
        "추천 코스 경로",
        "선은 DTO-2 링크 geometry를 이어붙인 실제 등산로 좌표입니다. "
        "순위가 높은 코스를 진하게 그립니다. " + summit_note,
        first=True,
    )
    legend = [
        (f"icon:{RANK_COLORS_HEX[min(rank - 1, 2)]}:▲", f"{rank}위 {course['name']}")
        for rank, course in enumerate(top, start=1)
    ] + [("br", "")]
    if has_poi:
        legend.append(("dot-amber", f"정상 {summit['poi_summit_name']} (POI 실좌표)"))
    if not has_poi or passthrough:
        legend.append(("dot-gray", "코스 도착점 (등산로망 최고 고도 노드)"))
    if hazards:
        legend.append(("icon:#c83e3e:▲", f"코스 위 위험 지점 {len(hazards)}곳 (DTO-3 POI)"))
    if facilities:
        stairs_count = sum(1 for item in facilities if item["kind"] == "계단")
        bridge_count = len(facilities) - stairs_count
        parts = []
        if stairs_count:
            parts.append(f"계단 {stairs_count}개소")
        if bridge_count:
            parts.append(f"교량 {bridge_count}개소")
        legend.append((f"icon:{FACILITY_COLOR_HEX}:▲",
                       f"코스 위 시설 {', '.join(parts)} (국립공원공단)"))
    # 코스 선형과 마커를 모두 담는 줌 (고정값 대신 범위에서 유도)
    fit_lats = [point["lat"] for point in points]
    fit_lons = [point["lon"] for point in points]
    for entry in paths:
        for vertex in entry.get("path") or []:
            fit_lons.append(float(vertex[0]))
            fit_lats.append(float(vertex[1]))
    render_location_map(points, zoom=_fit_zoom(fit_lats, fit_lons),
                        legend=legend, paths=paths, height=460)

    st.markdown('<div class="dto5-section-gap"></div>', unsafe_allow_html=True)
    _subsection(
        "고도 프로파일",
        "가로축은 입구부터의 누적 거리, 세로축은 고도입니다. 같은 정상까지 가는 코스라도 "
        "어느 입구에서 출발하는지에 따라 거리와 경사 배분이 달라집니다.",
    )
    frames: list[pd.DataFrame] = []
    color_map: dict[str, str] = {}
    for rank, course in enumerate(top, start=1):
        distances, altitudes = course_ref.course_profile(course)
        if not distances:
            continue
        name = f"{rank}위 {course['name']}"
        color_map[name] = RANK_COLORS_HEX[min(rank - 1, 2)]
        frames.append(pd.DataFrame({
            "누적 거리(km)": [value / 1000.0 for value in distances],
            "고도(m)": altitudes,
            "코스": name,
        }))
    if not frames:
        st.caption("코스 폴리라인이 참조표에 없습니다.")
        return
    graph_df = pd.concat(frames, ignore_index=True)
    figure = px.line(
        graph_df,
        x="누적 거리(km)",
        y="고도(m)",
        color="코스",
        title="누적 거리별 고도 변화",
        color_discrete_map=color_map,
    )
    # 시나리오 [1] 시계열 그래프와 동일한 글씨 규격 (선 색은 순위별 구분 유지)
    figure.update_traces(line=dict(width=3))
    figure.update_layout(
        font=AXIS_FONT,
        title_font=CHART_TITLE_FONT,
        legend_font=CHART_LEGEND_FONT,
        legend_title_text="",
        margin=CHART_MARGIN,
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
    )
    figure.update_xaxes(title_font=AXIS_FONT, tickfont=AXIS_TICK_FONT)
    figure.update_yaxes(title_font=AXIS_FONT, tickfont=AXIS_TICK_FONT)
    st.plotly_chart(figure, use_container_width=True)
