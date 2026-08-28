# DTO-6 [7] Output Panel
# AI 서버가 앱으로 돌려주는 응답 구조를 규격 필드 그대로 표기
# 반환 건수는 spec.RETURN_TOP_N (아이나비 확인 회신 2026-08-19 기준 Top-2)

from __future__ import annotations

from html import escape
import streamlit as st

from components.panel_kit import (
    render_json_expander,
    render_panel_banner,
    render_subsection,
)
from dto6 import course_ref, profile, spec
from dto6.panel_common import _difficulty_text


def _difficulty_tooltip(course: dict) -> str:
    """difficulty 필드 설명. 국립공원공단 등급제 매칭 코스에는 대조값을 덧붙임"""
    base = "국립공원공단 등급구분표의 경사도 기준(8, 12, 25, 32%)을 코스 고도 데이터에 적용한 점수를 전체 코스 5분위로 나눈 값"
    official = course_ref.official_of(course)
    if official:
        base += (
            f". 국립공원공단 등급제 대조: 공식 점수 {official['official_score']:.2f}"
            f" ({official['official_label']}), 국립공원공단 탐방로와 일치도 {official['coverage']:.0%}"
        )
    return base

# ── [7] DTO-6 Output Panel ────────────────────────────────

BUBBLE_COLOR = "#a3b285"


def _bubble_block(label: str, value: object, tooltip: str | None = None, wide: bool = False) -> str:
    """시나리오 [6] dto5 말풍선 내부 블록과 동일 구조"""
    if tooltip:
        wide_class = " dto1-tooltip-wide" if wide else ""
        label_html = (
            '<div class="dto1-label-row">'
            f'<div class="dto1-label">{escape(label)}</div>'
            f'<span class="dto1-tooltip{wide_class}" aria-label="설명 보기">i'
            f'<span class="dto1-tooltip-text">{escape(tooltip)}</span>'
            '</span>'
            '</div>'
        )
    else:
        label_html = f'<div class="dto1-label">{escape(label)}</div>'
    return f'<div class="dto1-block">{label_html}<div class="dto1-value">{escape(str(value))}</div></div>'


# 열을 균등 분할해도 줄바꿈이 없는 값 길이 상한 (scenario_kit과 같은 기준)
_FILL_MAX_CHARS = {2: 12, 3: 7}


def _quad_bubble(title: str, blocks_html: str, columns: int = 0,
                 longest_value: int = 0) -> str:
    """시나리오 [6] dto5-quad 말풍선과 동일 구조

    columns가 0보다 크면 그 열 수의 격자로 배치해 위아래 줄의 필드명이
    같은 x 위치에 오게 한다. flex 배치는 값 길이에 따라 다음 줄 시작점이
    밀려 code와 type, msg와 timestamp가 어긋나 보이는 문제가 있었음
    """
    if columns > 0:
        fill = longest_value <= _FILL_MAX_CHARS.get(int(columns), 0)
        classes = f'dto5-quad-grid{" fill" if fill else ""} cols-{int(columns)}'
        blocks_html = f'<div class="{classes}">{blocks_html}</div>'
    return (
        f'<div class="dto1-bubble dto5-quad-bubble" style="--bubble:{BUBBLE_COLOR};">'
        f'<div class="dto1-bubble-title">{escape(title)}</div>'
        f'{blocks_html}'
        '</div>'
    )


def render_output_panel(scored: list[dict], response: dict, user: profile.UserProfile) -> None:
    render_panel_banner(
        6,
        "DTO-6 Output Panel",
        "모델 판단 결과가 아이나비 서버로 전달될 DTO-6 핵심 필드로 정리되는 과정을 보여주는 panel",
    )

    del user  # 표기 문구 삭제로 더 이상 사용하지 않음 (호출부 시그니처는 유지)
    render_subsection("DTO-6 핵심 필드", first=True)

    # (제목, 블록 목록, 격자 열 수). 열 수는 카드 안 필드 수를 2줄로 나눈 값
    quads: list[tuple[str, list[tuple], int]] = [
        (
            "Response",
            [
                ("code", response["code"], "정상 처리 코드. 오류 코드 체계는 확정 대기"),
                ("msg", response["msg"]),
                ("type", response["type"], "코스 추천 응답 식별 값"),
                ("timestamp", response["timestamp"], "AI 처리 완료 시각 (ISO 8601 UTC)"),
            ],
            2,
        ),
    ]
    for rank, course in enumerate(spec.top_courses(scored), start=1):
        quads.append((
            f"{spec.RESPONSE_COURSES_KEY}[{rank - 1}] {rank}위",
            [
                ("course_id", course["course_id"], "DTO-2, DTO-4의 course_id와 동일 값"),
                ("name", course["name"], "코스 명칭 미제공 항목이라 산 이름과 코스 번호로 생성한 값"),
                ("score", f"{course['score']:.2f}", "적합도 0~1. 높을수록 추천. 추천 순위와 크기 순서가 일치하도록 보정된 값이라 배열 순서로 쓰든 score로 재정렬하든 같은 순위"),
                ("distance_m", f"{int(course['distance_m']):,}"),
                ("est_min", int(course["est_min"])),
                # wide(nowrap) 금지: 설명이 길어 한 줄로 펴면 말풍선 밖으로 잘림.
                #   기본 폭(230~280px)에서 여러 줄로 접히게 두는 것이 score 툴팁과 같은 규격
                ("difficulty", f"{int(course['difficulty'])} ({_difficulty_text(course)})",
                 _difficulty_tooltip(course)),
            ],
            3,
        ))

    quads_html = "".join(
        _quad_bubble(
            title,
            "".join(
                _bubble_block(
                    block[0],
                    block[1],
                    block[2] if len(block) > 2 else None,
                    block[3] if len(block) > 3 else False,
                )
                for block in blocks
            ),
            columns,
            max((len(str(block[1])) for block in blocks), default=0),
        )
        for title, blocks, columns in quads
    )
    st.markdown('<div class="dto5-quad">' + quads_html + '</div>', unsafe_allow_html=True)

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    render_json_expander(
        response,
        title="DTO-6 응답 JSON 상세 보기",
        empty_text="safe-api가 연결되면 서버 응답 JSON을 그대로 표시합니다.",
    )
