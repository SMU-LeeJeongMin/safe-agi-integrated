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

# ── 국립공원공단 등급제 점수의 5등급 라벨 (등급제 정보 문서 2018-10-01의 점수 경계) ──

_OFFICIAL_CUTS = (1.10, 1.60, 2.60, 3.10)
_OFFICIAL_LABELS = {1: "매우쉬움", 2: "쉬움", 3: "보통", 4: "어려움", 5: "매우어려움"}

# i 툴팁 문구 규약
#   [3] 패널 전체에서 같은 내용을 두 번 적지 않음. 소제목 설명, 흐름 카드 설명,
#   툴팁 중 가장 가까운 한 곳에만 두고 명사형 어미로 맺음

_OFFICIAL_SCORE_TOOLTIP = (
    "코스 자체에 매긴 점수. 구간마다 매긴 점수를 코스 전체에 평균한 값이며, "
    "1.10 / 1.60 / 2.60 / 3.10을 경계로 매우쉬움부터 매우어려움까지 구분"
)

_MATCH_TOOLTIP = (
    "코스를 25m마다 점으로 나눠, 각 점의 50m 안에 국립공원공단 탐방로가 있는 "
    "점의 비율. 70% 이상이고 점수가 매겨진 구간이 코스의 절반 이상이면 같은 길로 "
    "보아 위 점수 칸에 국립공원공단 실측값을 표기하고, 그렇지 않으면 추정값을 표기"
)

_LEGACY_TOOLTIP = "자체 정의(기존)로 산출한 등급"

_FINAL_TOOLTIP = (
    "국립공원공단 경사도 기준(계곡 및 사면부 8, 12, 25, 32%)을 코스 고도 "
    "데이터에 적용해 구간마다 점수를 매기고, 그 평균이 전국 399개 코스 중 "
    "몇 번째로 험한지에 따라 5등급으로 나눈 값"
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


def _difficulty_dots(grade: int) -> str:
    """5단계 난이도 도트 (1027 보고서 피드백 8번). 숫자와 문구를 옆에 그대로 둠"""
    dots = "".join(
        f'<span class="diff-dot{" on" if i <= grade else ""}"></span>' for i in range(1, 6)
    )
    return (f'<span class="diff-dots" aria-label="난이도 {grade}단계">{dots}</span>'
            f'<span class="diff-dot-label">{grade} ({escape(spec.DIFFICULTY_LABELS.get(grade, "-"))})</span>')


def _flow_card(title: str, grade: int, values: list[tuple[str, str]],
               check_value: str, check_note: str, legacy_text: str) -> str:
    """코스 1개의 최종 난이도 카드 (11/30 피드백 8번, 12/1 보정)

    계산 순서(고도 자료 → 공단 경사 기준 채점 → 전국 순위 → 5단계)는 코스마다 같으므로
    위 "국립공원공단 난이도 활용 흐름"에 한 번만 두고, 카드에는 코스마다 달라지는 값
    (구간 점수 평균, 전국 순위)과 최종 난이도만 둠. 단계 번호를 붙여 흐름과 이어 읽게 함.
    공단 점수는 계산에 쓰지 않는 확인용 칸으로 분리함
    """
    value_html = "".join(
        f'<div class="feat2-sub">{escape(label)}</div>'
        f'<div class="feat2-text">{escape(value)}</div>'
        for label, value in values
    )
    return (
        '<div class="feat2-col model-step-card">'
        f'<div class="feat2-head">{escape(title)}</div>'
        '<div class="feat2-body">'
        f'{value_html}'
        '<div class="diff-final">'
        '<div class="diff-final-name">③ 최종 난이도'
        ' <span class="dto1-tooltip" aria-label="설명 보기">i'
        f'<span class="dto1-tooltip-text">{escape(_FINAL_TOOLTIP)}</span></span></div>'
        f'<div class="diff-final-value">{_difficulty_dots(grade)}</div>'
        '</div>'
        '<div class="diff-check">'
        '<div class="diff-check-name">확인용 (최종 계산에는 쓰지 않음)'
        ' <span class="dto1-tooltip" aria-label="설명 보기">i'
        f'<span class="dto1-tooltip-text">{escape(_MATCH_TOOLTIP)}</span></span></div>'
        f'<div class="diff-check-value">{escape(check_value)}</div>'
        f'<div class="diff-check-note">{escape(check_note)}</div>'
        '</div>'
        f'<div class="diff-legacy">{escape(legacy_text)}</div>'
        '</div>'
        '</div>'
    )


def render_official_panel(scored: list[dict]) -> None:
    """[3] 패널 진입점. 대조 카드와 활용 흐름을 표기"""
    render_panel_banner(
        3,
        "Official Difficulty Check Panel",
        "코스마다 최종 난이도가 어떻게 나오는지, 그리고 그 난이도가 국립공원공단 판단과 비슷한지 확인하는 과정",
    )
    if not _render_official_check(scored):
        render_soft_notice(
            "국립공원공단 등급제 대조 자산이 연결되지 않았습니다. "
            "python Dashboard/tools/build_official_ref.py <국립공원공단_공간데이터.csv> 와 "
            "python Dashboard/tools/build_official_scale.py 를 1회 실행하면 표시됩니다."
        )


def _render_official_check(scored: list[dict]) -> bool:
    """코스 난이도 외부 대조. 표기 여부를 반환

    국립공원공단 탐방로와 일치도가 높은 코스는 국립공원공단 실측 점수,
    그렇지 않은 코스는 국립공원공단 경사도 기준을 코스 고도 데이터에 적용한 추정 점수를 보여줌.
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
        "위 계산 순서에 따라 코스마다 나온 값과 최종 난이도입니다. 최종 난이도는 "
        "국립공원공단의 경사 기준을 우리 코스 고도 자료에 적용해 계산하고, 국립공원공단이 "
        "직접 매긴 점수는 우리 계산이 맞는지 확인하는 데만 씁니다. 두 점수는 매기는 방식이 "
        "달라 숫자가 다른 것이 정상이며, 같은 길로 확인된 전국 53개 코스를 두 개씩 짝지어 "
        "어느 쪽이 더 험한지 견주면 "
        "우리 판단과 국립공원공단 판단이 74% 일치합니다(1,378쌍 중 1,008쌍).",
    )
    total = len((course_ref._load_scale() or {}).get("courses") or {}) or 399
    cards = []
    for course, scale, touch in rows:
        grade = int(course.get("difficulty") or 0)
        matched = bool(touch and touch.get("matched"))
        # 확인용 칸: 국립공원공단이 직접 매긴 점수(같은 길일 때) 또는 공단 기준 환산 추정
        #   최종 난이도 계산에는 쓰지 않으므로 흐름 아래에 따로 둠 (11/30 피드백 8번)
        if matched:
            score_value = float(touch["official_score"])
            label = touch.get("official_label") or _official_label(score_value)
            check_value = f"공단 점수 {score_value:.2f} ({label})"
            check_note = f"공단 탐방로와 {float(touch['coverage']):.0%} 겹치는 같은 길"
        else:
            score_value = float(scale["scale_score"])
            check_value = f"공단 기준 추정 {score_value:.2f} ({_official_label(score_value)})"
            if touch is None:
                check_note = "겹치는 공단 탐방로가 없어 공단 점수 대신 추정값"
            elif float(touch["coverage"]) < 0.70:
                check_note = (f"공단 탐방로와 {float(touch['coverage']):.0%}만 겹쳐 "
                              "공단 점수 대신 추정값")
            else:
                rated = float(touch.get("rated_frac") or 0.0)
                check_note = (f"길은 같으나 공단이 점수를 매긴 구간이 {rated:.0%}뿐이라 "
                              "추정값")
        slope_score = scale.get("knps_slope_score")
        top_pct = (course_ref.slope_score_top_pct(float(slope_score))
                   if slope_score is not None else None)
        if top_pct is None:
            step3 = "-"
        elif top_pct < 1.0:
            # 상위 1% 미만은 "상위 0%"로 읽히지 않게 등수로 표기
            step3 = f"{max(1, int(round(top_pct * total / 100.0)))}번째로 험함"
        else:
            step3 = f"험한 쪽 상위 {top_pct:.0f}%"
        legacy = _legacy_grade(course)
        cards.append(_flow_card(
            str(course.get("name", course["course_id"])),
            grade,
            [
                ("① 구간 점수 코스 평균",
                 f"{float(slope_score):.2f}점" if slope_score is not None else "-"),
                (f"② 전국 {total:,}개 코스 중 순위", step3),
            ],
            check_value, check_note,
            f"예전 방식 등급 {legacy} ({spec.DIFFICULTY_LABELS.get(legacy, '-')})",
        ))
    st.markdown(f'<div class="feat2-grid">{"".join(cards)}</div>', unsafe_allow_html=True)
    return True


def _render_official_usage_flow() -> None:
    """국립공원공단 난이도 활용 흐름 — 최종 난이도 계산 순서를 카드 4장 + 화살표로 표기

    종전에는 자체 정의(기존)와 공단 등급제 반영(현행) 두 카드를 두고, 계산 순서는
    코스 카드마다 반복해 적었음. 활용 흐름이 곧 계산 순서이므로 이 자리를 계산 순서로
    바꾸고, 기존 방식은 설명 문장과 코스 카드의 "예전 방식 등급"으로만 남김 (12/1 피드백)
    """
    _subsection(
        "국립공원공단 난이도 활용 흐름",
        "국립공원공단 경사 기준으로 모든 코스의 난이도를 아래 순서로 다시 계산합니다. "
        "예전에는 험한 구간이 코스에서 차지하는 비중으로 우리가 정한 기준을 썼는데, "
        "기준의 출처가 자체 판단이라 공단 기준으로 바꿨습니다.",
        first=True,
    )

    # 현행 계산 순서: 코스 카드마다 반복되던 단계를 여기 한 번만 둠 (12/1 피드백)
    cuts_pct = course_ref.scale_meta().get("slope_cuts_pct") or [8.0, 12.0, 25.0, 32.0]
    cuts_txt = ", ".join(f"{float(v):g}" for v in cuts_pct)
    total = len((course_ref._load_scale() or {}).get("courses") or {}) or 399
    steps = [
        ("코스 고도 자료", "아이나비 등산로 자료의 오르내림",
         "코스를 따라 고도가 어떻게 오르내리는지 읽음", False),
        ("① 구간마다 점수", "공단 경사 기준 1~5점",
         f"경사 {cuts_txt}%를 경계로 구간마다 점수를 매기고 코스 전체 평균을 냄", False),
        ("② 전국 순위 비교", f"전국 {total:,}개 코스 중 몇 번째로 험한지",
         "같은 방식으로 계산한 전국 코스의 평균 점수와 견줌", False),
        ("③ 최종 난이도", "순위를 5단계로 나눔",
         "전국 코스를 험한 순서로 20%씩 묶어 1 ~ 5단계. 공단이 직접 매긴 점수는 이 계산에 "
         "쓰지 않고 아래 카드의 확인용 칸에만 씀", True),
    ]
    parts = []
    for index, (name, value, desc, highlight) in enumerate(steps):
        if index:
            parts.append('<div class="maml-flow-arrow">→</div>')
        parts.append(
            f'<div class="model3-card{" highlight" if highlight else ""}">'
            f'<div class="model3-name">{escape(name)}</div>'
            f'<div class="model3-value text">{escape(value)}</div>'
            f'<div class="model3-desc">{escape(desc)}</div>'
            '</div>'
        )
    st.markdown(
        f'<div class="maml-flow diff-order-flow">{"".join(parts)}</div>',
        unsafe_allow_html=True,
    )
