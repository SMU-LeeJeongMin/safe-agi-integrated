# DTO-6 (산행 시작 시 코스 추천) 화면
# 시나리오 페이지와 같은 흐름: 사이드바 상단 바 → hero 배너 → [1]부터 [7] panel
# 데이터 원천은 DTO-2 실데이터 기반 코스 참조표(Dashboard/assets/courses)이며,
# 8/26 시연 시 safe-api 응답을 [6] 패널 자리에 연결하는 것으로 소스만 교체 예정
#
# 패널 구현은 scenarios/f1과 같은 방식으로 파일을 나눠 두었고
# 이 파일이 패널 진입점 역할을 함 (panels 통합 모듈은 두지 않음)

from __future__ import annotations

from datetime import datetime, timezone

import streamlit as st

from components.panel_kit import render_scenario_header, render_soft_notice
from components.sidebar import render_sidebar_topbar
from scenarios.common import render_anchor
from dto6 import course_ref, profile, spec
from utils.time_utils import format_kst

# 패널 6종 (파일 1개 = 패널 1개)
from dto6.request_panel import render_request_panel
from dto6.feature_engineering_panel import render_feature_panel
from dto6.official_check_panel import render_official_panel
from dto6.model_explanation_panel import render_model_panel
from dto6.course_map_panel import render_map_panel
from dto6.output_panel import render_output_panel

PANEL_GAP_HTML = '<div style="height:96px;"></div>'


def _utc_timestamp() -> str:
    """규격 timestamp (AI 처리 완료 시각, ISO 8601 UTC)"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _request_time_text() -> str:
    """[1] 패널 요청 시점 카드 표기 (KST) — 사이드바에서 고른 요청 시각을 따름"""
    from dto6.sidebar import picked_request_time

    picked = picked_request_time()
    return picked.strftime("%Y-%m-%d %H:%M")


def _render_hero(mountain: dict | None, user: profile.UserProfile | None) -> None:
    if mountain and user:
        summary = (
            f'{mountain["mountain_name"]} 코스 {mountain["course_count"]}건을 '
            f'{user.label} 프로필로 평가해 상위 {spec.RETURN_TOP_N}건을 반환'
            '<br />DTO-5(산행 중 재추천)와 별개인 산행 시작 시 추천 규격'
        )
    else:
        summary = (
            f'산 선택 시 요청(mountain_id)과 응답({spec.RESPONSE_COURSES_KEY}) 구조를 보여주는 화면'
            '<br />코스 참조표 연결 대기'
        )
    render_scenario_header(
        eyebrow="DTO-6 COURSE RECOMMENDATION",
        title="산행 시작 시 코스 추천 (DTO-6)",
        summary_html=summary,
    )


def _render_waiting() -> None:
    """코스 참조표 미연결 시 안내"""
    render_soft_notice(
        "코스 참조표가 연결되지 않았습니다. "
        "python Dashboard/tools/build_course_ref.py <DTO-2 JSON 폴더> <오르다AI_100대명산.xlsx> 를 "
        "1회 실행하면 Dashboard/assets/courses 에 참조표가 생성됩니다."
    )


def render_dto6_page() -> None:
    """DTO-6 화면 렌더링 (main.py의 ?page=dto6 진입점)"""
    from dto6.sidebar import render_dto6_sidebar

    render_sidebar_topbar("?page=dto6")

    if not course_ref.available():
        render_dto6_sidebar()
        render_anchor("dto6-top")
        _render_hero(None, None)
        _render_waiting()
        return

    mountain, user = render_dto6_sidebar()

    render_anchor("dto6-top")
    _render_hero(mountain, user)

    if not mountain:
        _render_waiting()
        return

    meta = course_ref.meta()
    popular_low = float(meta.get("popular_p05", 0.0))
    popular_high = float(meta.get("popular_p95", 1.0))
    courses = course_ref.courses_of(mountain["mountain_id"])
    if not courses:
        render_soft_notice(
            f"{mountain['mountain_name']}의 코스 경로가 참조표에 없습니다. 다른 산을 선택해 주세요."
        )
        return

    # 일몰 연동: 요청 시각과 산 좌표(첫 코스 입구)로 일몰까지 남은 시간을 산출해
    #   안전 여유 판정의 시간 하드 컷으로 주입 (일몰 전 하산 완료 — 국립공원공단
    #   입산시간지정제 취지. 일몰 시각은 천문 근사식, 임의 여유 상수 없음)
    from dataclasses import replace as _replace

    from dto6.sidebar import picked_request_time

    request_kst = picked_request_time()
    entry = course_ref.course_path(courses[0])
    if entry:
        remain = spec.sunset_remain_min(entry[0][1], entry[0][0], request_kst)
        if remain is not None:
            user = _replace(user, sunset_remain_min=round(remain, 1))

    scored = spec.rank_courses(courses, user, popular_low, popular_high)
    request = spec.build_request(mountain["mountain_id"], mountain["mountain_name"], user)
    timestamp = _utc_timestamp()
    response = spec.build_response(scored, timestamp)

    st.markdown('<div style="height:44px;"></div>', unsafe_allow_html=True)

    render_anchor("dto6-request-panel")
    render_request_panel(mountain, user, request, _request_time_text())

    render_anchor("dto6-feature-panel")
    st.markdown(PANEL_GAP_HTML, unsafe_allow_html=True)
    render_feature_panel(scored, user, meta)

    render_anchor("dto6-official-panel")
    st.markdown(PANEL_GAP_HTML, unsafe_allow_html=True)
    render_official_panel(scored)

    render_anchor("dto6-model-panel")
    st.markdown(PANEL_GAP_HTML, unsafe_allow_html=True)
    render_model_panel(scored, user)

    render_anchor("dto6-map-panel")
    st.markdown(PANEL_GAP_HTML, unsafe_allow_html=True)
    render_map_panel(scored)

    render_anchor("dto6-output-panel")
    st.markdown(PANEL_GAP_HTML, unsafe_allow_html=True)
    render_output_panel(scored, response, user)
