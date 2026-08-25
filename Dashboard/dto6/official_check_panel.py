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


def render_official_panel(scored: list[dict]) -> None:
    """[3] 패널 진입점. 대조 카드와 활용 흐름을 표기"""
    render_panel_banner(
        3,
        "Official Difficulty Check Panel",
        "코스 난이도를 국립공원공단 탐방로 등급제와 대조해 검증하고 그 결과가 추천 계산에 어떻게 들어가는지 보여주는 panel",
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
        "국립공원공단이 탐방로 등급제(경사도 0.286, 거리 0.196, 암릉 0.193, 노면 0.169, "
        "소요시간 0.154 가중 합산)로 매긴 공식 난이도 점수와 이 산의 코스를 매칭한 "
        "것입니다. 두 난이도는 매기는 방식이 달라 숫자가 다르게 보이는 것이 정상이며, "
        "확인할 것은 국립공원공단이 험하다고 매긴 코스를 우리도 험하다고 매기는지입니다. "
        "같은 길로 확인된 전국 53개 코스를 두 개씩 짝지어 어느 쪽이 더 험한지 견주면 "
        "우리 판단과 국립공원공단 판단이 74% 일치합니다(1,378쌍 중 1,008쌍).",
    )
    cards = []
    for course, scale, touch in rows:
        grade = int(course.get("difficulty") or 0)
        matched = bool(touch and touch.get("matched"))
        if matched:
            score_value = float(touch["official_score"])
            label = touch.get("official_label") or _official_label(score_value)
            score_text = f"{score_value:.2f} ({label})"
            match_text = f"{float(touch['coverage']):.0%} (같은 길)"
        else:
            score_value = float(scale["scale_score"])
            score_text = f"{score_value:.2f} ({_official_label(score_value)})"
            if touch is None:
                match_text = "0% (겹치는 국립공원공단 탐방로 없음)"
            elif float(touch["coverage"]) < 0.70:
                # 길 자체가 충분히 겹치지 않는 경우. 판정 기준은 i에 있으므로 값만 적음
                match_text = f"{float(touch['coverage']):.0%}"
            else:
                # 길은 같으나 국립공원공단이 점수를 매긴 구간이 코스의 절반이 안 되어
                #   실측 점수를 못 쓰는 경우. 일치도만 보면 높아서 미달 표기가
                #   모순으로 읽혔던 자리이므로 사유를 그대로 적음
                rated = float(touch.get("rated_frac") or 0.0)
                match_text = (f"{float(touch['coverage']):.0%} (길은 같으나 점수가 "
                              f"매겨진 구간이 {rated:.0%}뿐이라 추정 사용)")
        legacy = _legacy_grade(course)
        card_rows: list[tuple[str, str, str | None]] = [
            ("국립공원공단 난이도 점수", score_text, _OFFICIAL_SCORE_TOOLTIP),
            ("DTO-6 표기 난이도 (기존)",
             f"{legacy} ({spec.DIFFICULTY_LABELS.get(legacy, '-')})", _LEGACY_TOOLTIP),
            ("국립공원공단 탐방로와 일치도", match_text, _MATCH_TOOLTIP),
            ("최종 산출 난이도",
             f"{grade} ({spec.DIFFICULTY_LABELS.get(grade, '-')})",
             _FINAL_TOOLTIP),
        ]
        cards.append(_official_card(str(course.get("name", course["course_id"])), card_rows))
    st.markdown(f'<div class="feat2-grid">{"".join(cards)}</div>', unsafe_allow_html=True)
    return True


def _render_official_usage_flow() -> None:
    """국립공원공단 난이도 활용 흐름 — 개인화 전후 흐름과 동일 규격의 두 카드 + 화살표"""
    _subsection(
        "국립공원공단 난이도 활용 흐름",
        "국립공원공단 데이터가 코스 추천 계산에 어떻게 들어가는지의 요약입니다. "
        "아래 대조 카드가 그 검증 결과입니다.",
        first=True,
    )
    st.markdown(
        (
            '<div class="maml-flow">'
            '<div class="model3-card">'
            '<div class="model3-name">자체 정의 (기존)</div>'
            '<div class="model3-value text">험한 구간 비중의 5분위 등급</div>'
            '<div class="model3-desc">DTO-2 링크 난이도가 4 이상인 구간이 코스 길이에서 '
            '차지하는 비중으로 배정. 어디부터 험한 구간으로 볼지를 우리가 정한 것이라 '
            '정의의 출처가 자체 판단이라는 한계가 있어 교체 필요</div>'
            '</div>'
            '<div class="maml-flow-arrow">→</div>'
            '<div class="model3-card highlight">'
            '<div class="model3-name">국립공원공단 등급제 반영 (현행 적용)</div>'
            '<div class="model3-value text">국립공원공단 기준으로 산출하고 실측으로 검증</div>'
            '<div class="model3-desc">국립공원공단 등급구분표의 경사도 기준을 코스 고도 '
            '데이터에 적용해 전국 399개 코스 전량의 난이도를 다시 계산. 국립공원공단이 '
            '매겨 둔 난이도 점수는 이 재계산이 맞는지 대조하는 데만 씀. '
            '최종 산출 난이도는 모든 코스에 같은 경사도 기준을 적용하기 위해 '
            '일치도와 무관하게 어느 코스든 재계산한 값 사용</div>'
            '</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )
