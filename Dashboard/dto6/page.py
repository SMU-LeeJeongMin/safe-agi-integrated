# DTO-6 응답 뷰어 (골격 화면)
# 산행 시작 시 코스 추천의 요청, 응답 구조를 미리 보여주는 화면
# - DTO-5의 course_recommendation(산행 중 재추천)과 별개의 시작 시 추천 규격
# - 서버 연동 전이므로 예시 데이터로 구조만 표시. 8/26 시연 시 safe-api 응답을
#   같은 자리에 연결하는 것으로 소스만 교체 예정

from __future__ import annotations

from html import escape

import streamlit as st

from components.panel_kit import render_json_expander, render_subsection
from dto6 import spec

GREY_TEXT = "#667085"
GREEN_DARK = "#2e6b35"


def _field_bubble(label: str, value: object, note: str = "") -> str:
    note_html = (
        f'<div style="font-size:0.78rem;color:{GREY_TEXT};margin-top:2px;">{escape(note)}</div>'
        if note
        else ""
    )
    return (
        '<div style="background:#fff;border:1px solid #dde4d8;border-radius:12px;'
        'padding:12px 16px;flex:1;min-width:0;">'
        f'<div style="font-size:0.82rem;color:{GREY_TEXT};">{escape(label)}</div>'
        f'<div style="font-size:1.05rem;font-weight:700;color:#1f2937;margin-top:2px;">{escape(str(value))}</div>'
        f'{note_html}'
        '</div>'
    )


def _course_card(rank: int, course: dict) -> str:
    difficulty = spec.DIFFICULTY_LABELS.get(int(course.get("difficulty", 0)), "-")
    highlight = rank == 1
    border = GREEN_DARK if highlight else "#dde4d8"
    badge_bg = GREEN_DARK if highlight else "#eef3ea"
    badge_color = "#fff" if highlight else GREEN_DARK
    rows = (
        ("course_id", str(course.get("course_id", "-"))),
        ("score", f"{course.get('score', 0):.2f}"),
        ("distance_m", f"{course.get('distance_m', 0):,} m"),
        ("est_min", f"약 {course.get('est_min', 0)}분"),
        ("difficulty", difficulty),
    )
    rows_html = "".join(
        (
            '<div style="display:flex;justify-content:space-between;font-size:0.86rem;margin-top:4px;">'
            f'<span style="color:{GREY_TEXT};">{escape(k)}</span>'
            f'<span style="color:#1f2937;font-weight:600;">{escape(v)}</span>'
            '</div>'
        )
        for k, v in rows
    )
    return (
        f'<div style="background:#fff;border:1.5px solid {border};border-radius:14px;'
        'padding:16px 18px;flex:1;min-width:0;">'
        f'<span style="display:inline-block;background:{badge_bg};color:{badge_color};'
        f'border-radius:999px;padding:2px 10px;font-size:0.75rem;font-weight:700;">{rank}위 추천</span>'
        f'<div style="font-size:1.02rem;font-weight:700;color:{GREEN_DARK};margin-top:8px;">'
        f'{escape(str(course.get("name", "-")))}</div>'
        f'{rows_html}'
        '</div>'
    )


def render_dto6_page() -> None:
    """DTO-6 응답 뷰어 골격 페이지 렌더링"""
    st.markdown(
        (
            '<div class="scenario-hero">'
            '<div class="scenario-hero-eyebrow">DTO-6 VIEWER</div>'
            '<h1 class="scenario-hero-title">산행 시작 시 코스 추천 (DTO-6)</h1>'
            '<div class="scenario-hero-sub">'
            '산 선택 시 요청과 응답(top3_courses) 구조를 보여주는 골격 화면'
            '<br />서버 연동 전 예시 데이터 표시, 8/26 시연 시 safe-api 응답 연결 자리'
            '</div>'
            '</div>'
            '<div style="height:24px;"></div>'
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        '<a href="?page=scenario" target="_self" style="color:#2e6b35;font-weight:600;">← 시나리오 선택으로</a>',
        unsafe_allow_html=True,
    )

    render_subsection("요청 (앱 → 서버)", first=True)
    st.markdown(
        (
            '<div class="panel-description">사용자가 산을 선택하면 앱이 서버에 보내는 요청 필드입니다. '
            'DTO-5의 course_recommendation(산행 중 재추천)과 별개인 산행 시작 시 추천 규격입니다.</div>'
        ),
        unsafe_allow_html=True,
    )
    req = spec.SAMPLE_REQUEST
    st.markdown(
        '<div style="display:flex;gap:12px;">'
        + _field_bubble("mountain_id", req["mountain_id"], "산 식별자")
        + _field_bubble("mountain_name", req["mountain_name"], "산 이름")
        + '</div>',
        unsafe_allow_html=True,
    )

    render_subsection("응답 (서버 → 앱)")
    st.markdown(
        (
            '<div class="panel-description">모델이 개인 프로필과 산 정보를 바탕으로 추천 코스 3건을 반환합니다. '
            '아래 값은 코스 DB 연계 전 구조 표시용 예시입니다.</div>'
        ),
        unsafe_allow_html=True,
    )
    res = spec.SAMPLE_RESPONSE
    st.markdown(
        '<div style="display:flex;gap:12px;margin-bottom:14px;">'
        + _field_bubble("code", res["code"], "응답 상태")
        + _field_bubble("msg", res["msg"])
        + _field_bubble("type", res["type"], "코스 추천 응답 식별 값")
        + '</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div style="display:flex;gap:12px;">'
        + "".join(
            _course_card(rank, course)
            for rank, course in enumerate(res["top3_courses"], start=1)
        )
        + '</div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    render_json_expander(res, title="DTO-6 응답 JSON 상세 보기")
