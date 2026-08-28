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
    ("[5] Course Map Panel", "dto6-map-panel"),
    ("[6] DTO-6 Output Panel", "dto6-output-panel"),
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


def _render_profile_picker() -> profile.UserProfile:
    """설문 3문항을 문항별 드롭다운으로 직접 선택 (산 선택과 동일한 드롭다운 규격)

    보기 구성은 아이나비 실문항 확정 전 임시이며, 확정 시 profile의
    EXPERIENCE_OPTIONS, FITNESS_OPTIONS, PREF_OPTIONS 표만 교체하면 됨
    """
    with st.sidebar.container(key="sb_dto6_profile"):
        st.markdown(
            """
            <div class="sidebar-section-heading">설문 3문항</div>
            <div class="sidebar-section-caption">요청에 함께 오는 응답을 문항별로 선택</div>
            """,
            unsafe_allow_html=True,
        )
        exp_key = "dto6_survey_experience"
        fit_key = "dto6_survey_fitness"
        pref_key = "dto6_survey_pref"
        if exp_key not in st.session_state:
            st.session_state[exp_key] = profile.DEFAULT_EXPERIENCE
        if fit_key not in st.session_state:
            st.session_state[fit_key] = profile.DEFAULT_FITNESS
        if pref_key not in st.session_state:
            st.session_state[pref_key] = 3.0

        st.selectbox(
            "등산을 얼마나 하셨나요? (경력)",
            list(profile.EXPERIENCE_OPTIONS),
            key=exp_key,
        )
        st.selectbox(
            "평소 체력이 어느 정도인가요? (체력)",
            list(profile.FITNESS_OPTIONS.keys()),
            key=fit_key,
        )
        st.selectbox(
            "어떤 코스를 즐겨 가시나요? (선호 난이도)",
            list(profile.PREF_OPTIONS),
            format_func=lambda value: profile.PREF_LABELS.get(value, str(value)),
            key=pref_key,
        )
        # 요청 시각 (시연용) — 실제 운영에서는 요청 수신 시각.
        #   일몰 연동(늦은 요청 → 시간 상한) 시연을 위해 조절 가능하게 둠
        from datetime import datetime, timedelta, timezone

        kst_now = datetime.now(timezone(timedelta(hours=9)))
        time_key = "dto6_request_time"
        # 기본값은 최초 1회만 심음 — value 인자를 매 실행 넘기면 분이 넘어갈 때마다
        #   기본값이 달라져 streamlit이 위젯 상태를 초기화하고, 사용자가 고른
        #   시각이 되돌아가는 문제가 생김 (고른 값이 한 번에 안 먹히는 증상)
        if time_key not in st.session_state:
            st.session_state[time_key] = kst_now.time().replace(second=0, microsecond=0)
        st.time_input(
            "요청 시각 (KST, 시연용)",
            key=time_key,
            step=900,
        )
        # 고른 시각을 날짜와 요일까지 붙여 한 줄로 표기
        #   (2026-08-24 (월) 17:14 KST). 별도 요약 상자를 두지 않고 이 자리에 둠
        picked = st.session_state.get(time_key)
        stamp = kst_now
        if picked is not None:
            stamp = kst_now.replace(hour=picked.hour, minute=picked.minute,
                                    second=0, microsecond=0)
        weekday = "월화수목금토일"[stamp.weekday()]
        st.markdown(
            '<div class="sidebar-time-box">'
            '<div class="sidebar-time-value">'
            f'{stamp:%Y-%m-%d} ({weekday}) {stamp:%H:%M} KST'
            '</div></div>',
            unsafe_allow_html=True,
        )

    return profile.from_survey(
        st.session_state[exp_key],
        st.session_state[fit_key],
        float(st.session_state[pref_key]),
    )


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


def render_dto6_sidebar() -> tuple[dict | None, "profile.UserProfile"]:
    """DTO-6 사이드바 렌더링.

    반환: (선택된 산 정보 dict 또는 None, 설문 응답으로 만든 사용자 프로필)
    """
    selected = _render_mountain_picker()
    st.sidebar.divider()
    user = _render_profile_picker()
    _render_panel_navigation()
    render_sidebar_links()
    return selected, user


def picked_request_time():
    """사이드바에서 고른 요청 시각을 오늘 날짜의 KST datetime으로 반환"""
    from datetime import datetime, timedelta, timezone, time as dtime

    kst = timezone(timedelta(hours=9))
    now = datetime.now(kst)
    picked = st.session_state.get("dto6_request_time")
    if isinstance(picked, dtime):
        return now.replace(hour=picked.hour, minute=picked.minute, second=0, microsecond=0)
    return now
