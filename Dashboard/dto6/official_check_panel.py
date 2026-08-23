# DTO-6 [3] Official Difficulty Check Panel
# 코스 난이도를 국립공원공단 탐방로 등급제와 대조해 검증하고,
# 그 결과가 추천 계산 어디에 들어가는지 흐름으로 보여주는 panel
# 자산 원천: tools/build_official_ref.py(선형 매칭), tools/build_official_scale.py(척도)

from __future__ import annotations

from html import escape

import streamlit as st

from components.panel_kit import render_panel_banner, render_soft_notice
from dto6 import course_ref, spec
from dto6.panel_common import _subsection

# ── 공단 등급제 점수의 5등급 라벨 (등급제 정보 문서 2018-10-01의 점수 경계) ──

_OFFICIAL_CUTS = (1.10, 1.60, 2.60, 3.10)
_OFFICIAL_LABELS = {1: "매우쉬움", 2: "쉬움", 3: "보통", 4: "어려움", 5: "매우어려움"}

_COVERAGE_TOOLTIP = (
    "코스 경로를 25m마다 점으로 나눴을 때 50m 안에서 공단 탐방로를 찾은 점의 비율. "
    "100%면 코스 전체가 공단 탐방로와 같은 길이라는 뜻"
)

_LEGACY_TOOLTIP = (
    "교체 전 기준(경사 20도 이상 구간의 길이 비중을 전체 코스 5분위로 배정)으로 "
    "산출한 등급. 정의의 출처가 자체 판단이라 공단 기준으로 교체함"
)

_FINAL_TOOLTIP = (
    "현행 산출 기준. 공단 등급구분표의 경사도 컷(8, 12, 25, 32%)을 코스 고도 "
    "데이터에 적용해 구간 점수를 매기고, 그 길이 가중 평균을 전체 399코스 "
    "5분위로 배정한 등급. 화면 표기와 선호 난이도 대조 모두 이 값을 사용함"
)

_USAGE_TOOLTIP = (
    "등급 산출 기준으로 공단 등급구분표의 경사도 컷(8, 12, 25, 32%)을 코스 고도 "
    "데이터에 적용하고, 매칭된 코스는 공단 실측 점수로 계산 일치 여부를 확인함. "
    "여기서 나온 난이도 등급이 설문의 선호 난이도와 대조되어 지형 적합 점수로 반영됨"
)


def _legacy_grade(course: dict) -> int:
    """교체 전 기준(험한 구간 비중 5분위)의 등급. 전후 비교 표기용"""
    try:
        frac = float(course.get("hard4_frac"))
    except (TypeError, ValueError):
        return 0
    return sum(frac > cut for cut in spec.difficulty_cuts()) + 1


def _official_label(score_value: float) -> str:
    grade = 1 + sum(score_value >= cut for cut in _OFFICIAL_CUTS)
    return _OFFICIAL_LABELS[grade]


def _official_card(title: str, rows: list[tuple[str, str, str | None]]) -> str:
    """대조 카드. (라벨, 값, 툴팁) 목록이며 툴팁이 있으면 라벨 옆에 i 표시"""
    body = ""
    for label, value, tooltip in rows:
        tip = ""
        if tooltip:
            tip = (
                ' <span class="dto1-tooltip" aria-label="설명 보기">i'
                f'<span class="dto1-tooltip-text">{escape(tooltip)}</span></span>'
            )
        body += (
            f'<div class="feat2-sub">{escape(label)}{tip}</div>'
            f'<div class="feat2-text">{escape(value)}</div>'
        )
    return (
        '<div class="feat2-col model-step-card">'
        f'<div class="feat2-head">{escape(title)}</div>'
        f'<div class="feat2-body">{body}</div>'
        '</div>'
    )


def render_official_panel(scored: list[dict]) -> None:
    """[3] 패널 진입점. 대조 카드와 활용 흐름을 표기"""
    render_panel_banner(
        3,
        "Official Difficulty Check Panel",
        "코스 난이도를 국립공원공단 탐방로 등급제와 대조해 검증하고 그 결과가 추천 계산에 어떻게 들어가는지 보여주는 panel",
    )
    if not _render_official_check(scored):
        render_soft_notice(
            "공단 등급제 대조 자산이 연결되지 않았습니다. "
            "python Dashboard/tools/build_official_ref.py <공단_공간데이터.csv> 와 "
            "python Dashboard/tools/build_official_scale.py 를 1회 실행하면 표시됩니다."
        )


def _render_official_check(scored: list[dict]) -> bool:
    """코스 난이도 외부 대조. 표기 여부를 반환

    공단 탐방로와 선형이 겹치는 코스는 공단 실측 점수, 겹치지 않는 코스는
    공단 경사도 기준을 코스 고도 데이터에 적용한 추정 점수를 보여줌.
    자산이 없으면 아무것도 그리지 않음 (값 도착 시 코드 수정 없이 표기)
    """
    rows = []
    for course in sorted(scored, key=lambda c: str(c["course_id"])):
        scale = course_ref.scale_of(course)
        if scale is None:
            continue
        rows.append((course, scale, course_ref.official_touch_of(course)))
    if not rows:
        return False

    _render_official_usage_flow()
    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    _subsection(
        "코스 난이도 외부 대조 및 DTO-6 표기 난이도 변경",
        "국립공원공단이 탐방로 등급제(경사도 0.286, 거리 0.196, 암릉 0.193, 노면 0.169, "
        "소요시간 0.154 가중 합산)로 매긴 공식 난이도 점수와 이 산의 코스를 매칭한 "
        "것입니다. 공단 탐방로와 충분히 겹치지 않는 코스는 공단의 경사도 기준을 "
        "코스 고도 데이터에 적용해 추정한 점수로 표기합니다.",
    )
    cards = []
    for course, scale, touch in rows:
        grade = int(course.get("difficulty") or 0)
        matched = bool(touch and touch.get("matched"))
        if matched:
            score_value = float(touch["official_score"])
            label = touch.get("official_label") or _official_label(score_value)
            score_text = f"{score_value:.2f} ({label})"
            source_text = "공단 실측 (탐방로 매칭)"
            coverage_text = f"{float(touch['coverage']):.0%}"
        else:
            score_value = float(scale["scale_score"])
            score_text = f"{score_value:.2f} ({_official_label(score_value)})"
            source_text = "공단 경사도 기준 추정"
            if touch:
                coverage_text = f"{float(touch['coverage']):.0%}"
            else:
                coverage_text = "겹치는 공단 탐방로 없음"
        legacy = _legacy_grade(course)
        card_rows: list[tuple[str, str, str | None]] = [
            ("공단 난이도 점수", score_text, None),
            ("점수 출처", source_text, None),
            ("DTO-6 표기 난이도 (기존)",
             f"{legacy} ({spec.DIFFICULTY_LABELS.get(legacy, '-')})", _LEGACY_TOOLTIP),
            ("선형 커버리지", coverage_text, _COVERAGE_TOOLTIP),
            ("최종 산출 난이도",
             f"{grade} ({spec.DIFFICULTY_LABELS.get(grade, '-')})",
             _FINAL_TOOLTIP),
        ]
        cards.append(_official_card(str(course.get("name", course["course_id"])), card_rows))
    st.markdown(f'<div class="feat2-grid">{"".join(cards)}</div>', unsafe_allow_html=True)
    return True


def _render_official_usage_flow() -> None:
    """공단 난이도 활용 흐름 — 개인화 전후 흐름과 동일 규격의 두 카드 + 화살표"""
    _subsection(
        "공단 난이도 활용 흐름",
        "공단 데이터가 코스 추천 계산에 어떻게 들어가는지의 요약입니다. "
        "아래 대조 카드가 그 검증 결과입니다.",
        first=True,
    )
    tooltip = (
        ' <span class="dto1-tooltip" aria-label="설명 보기">i'
        f'<span class="dto1-tooltip-text">{escape(_USAGE_TOOLTIP)}</span></span>'
    )
    st.markdown(
        (
            '<div class="maml-flow">'
            '<div class="model3-card">'
            '<div class="model3-name">자체 정의 (기존)</div>'
            '<div class="model3-value text">험한 구간 비중의 5분위 등급</div>'
            '<div class="model3-desc">경사 20도 이상 구간이 코스 길이에서 차지하는 '
            '비중으로 배정. 정의의 출처가 자체 판단이라는 한계가 있어 교체함</div>'
            '</div>'
            '<div class="maml-flow-arrow">→</div>'
            '<div class="model3-card highlight">'
            '<div class="model3-name">공단 등급제 반영 (현행 적용)</div>'
            f'<div class="model3-value text">공단 기준으로 산출하고 실측으로 검증{tooltip}</div>'
            '<div class="model3-desc">등급 산출 기준을 공단 경사도 컷으로 교체 적용, '
            '매칭 코스는 공단 실측 점수로 대조. 이 등급이 선호 난이도와 대조되어 '
            '지형 적합에 반영</div>'
            '</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )
