# DTO-6 화면 전용 사이드바
# 시나리오 사이드바와 동일한 규격을 따름
#   - 섹션 머리글(sidebar-section-heading) + 캡션(sidebar-section-caption)
#   - 산 선택과 사용자 프로필은 같은 드롭다운 규격으로 통일
#   - Panel Navigation은 시나리오와 같은 expander 목록이되 DTO-6 panel만 표시
#     (산행 중 시나리오와 실시간 모니터링은 각 화면 사이드바에서만 다룸)

from __future__ import annotations

from html import escape

import streamlit as st

from components.sidebar import render_panel_links, render_sidebar_links
from dto6 import course_ref, profile

PANEL_NAV_LINKS = [
    ("화면 요약", "dto6-top"),
    ("[1] DTO-6 Request Panel", "dto6-request-panel"),
    ("[2] Course Feature Panel", "dto6-feature-panel"),
    ("[3] Official Difficulty Panel", "dto6-official-panel"),
    ("[4] Model Explanation Panel", "dto6-model-panel"),
    ("[5] What-If Simulating Panel", "dto6-whatif-panel"),
    ("[6] Course Map Panel", "dto6-map-panel"),
    ("[7] DTO-6 Output Panel", "dto6-output-panel"),
]

DEFAULT_MOUNTAIN_NAME = "북한산"


def _render_mountain_picker() -> dict | None:
    """산 선택. 대상이 119개라 라디오 목록 대신 드롭다운으로 표시"""
    mountain_list = course_ref.mountains()
    with st.sidebar.container(key="sb_dto6_mountain"):
        st.markdown(
            """
            <div class="sidebar-section-heading">산 선택</div>
            <div class="sidebar-section-caption">코스 확보된 100대 명산</div>
            """,
            unsafe_allow_html=True,
        )
        if not mountain_list:
            st.caption("코스 참조표 연결 대기")
            return None

        names = [item["mountain_name"] for item in mountain_list]
        state_key = "dto6_mountain_name"
        if state_key not in st.session_state:
            st.session_state[state_key] = (
                DEFAULT_MOUNTAIN_NAME if DEFAULT_MOUNTAIN_NAME in names else names[0]
            )
        picked = st.selectbox(
            "산 선택",
            names,
            label_visibility="collapsed",
            key=state_key,
        )
        selected = next(
            (item for item in mountain_list if item["mountain_name"] == picked),
            mountain_list[0],
        )

    with st.sidebar.container(key="sb_dto6_mountain_value"):
        st.markdown(
            f"""
            <div class="sidebar-time-box">
                <div class="sidebar-time-label">mountain_id</div>
                <div class="sidebar-time-value">{escape(str(selected['mountain_id']))}
                &nbsp;(코스 {selected['course_count']}건)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    return selected


def _render_profile_picker() -> str:
    """사용자 프로필 선택. 산 선택과 동일한 드롭다운 규격"""
    keys = list(profile.PRESETS.keys())
    state_key = "dto6_profile_key"
    if state_key not in st.session_state:
        st.session_state[state_key] = profile.DEFAULT_PRESET

    with st.sidebar.container(key="sb_dto6_profile"):
        st.markdown(
            """
            <div class="sidebar-section-heading">설문 3문항</div>
            <div class="sidebar-section-caption">요청에 함께 오는 등산 경력, 체력, 선호 난이도</div>
            """,
            unsafe_allow_html=True,
        )
        st.selectbox(
            "사용자 프로필",
            keys,
            format_func=lambda key: profile.PRESETS[key].label,
            label_visibility="collapsed",
            key=state_key,
        )
    return st.session_state[state_key]


def _render_panel_navigation() -> None:
    """Panel Navigation. 시나리오 사이드바와 동일한 expander 디자인, DTO-6 panel만 표시"""
    st.sidebar.divider()
    with st.sidebar.container(key="sb_dto6_panel_nav"):
        st.markdown(
            """
            <div class="sidebar-section-heading">Panel Navigation</div>
            <div class="sidebar-section-caption">DTO-6 Panel 바로가기</div>
            """,
            unsafe_allow_html=True,
        )
        # expander 라벨은 마크다운으로 렌더링되어 "1. "이 순서 리스트로 파싱되며
        # 번호가 사라짐. "1\."로 점을 이스케이프해 일반 텍스트로 표시한다
        with st.expander("1\\. [DTO-6] 산행 시작 시 코스 추천", expanded=True):
            st.markdown(
                render_panel_links([(label, f"#{anchor}") for label, anchor in PANEL_NAV_LINKS]),
                unsafe_allow_html=True,
            )


def render_dto6_sidebar() -> tuple[dict | None, str]:
    """DTO-6 사이드바 렌더링.

    반환: (선택된 산 정보 dict 또는 None, 프로필 프리셋 key)
    """
    selected = _render_mountain_picker()
    st.sidebar.divider()
    profile_key = _render_profile_picker()
    _render_panel_navigation()
    render_sidebar_links()
    return selected, profile_key
