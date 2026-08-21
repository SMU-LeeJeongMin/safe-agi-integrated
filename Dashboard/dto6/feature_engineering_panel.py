# DTO-6 [2] Course Feature Engineering Panel
# DTO-2 등산로망 좌표를 개인 프로필과 비교 가능한 코스 단위 feature로 변환하는 과정 표기

from __future__ import annotations

from html import escape
import pandas as pd
import streamlit as st

from components.panel_kit import render_panel_banner, render_soft_notice
from dto6 import profile, spec
from dto6.panel_common import (
    _difficulty_text,
    _share_bar_html,
    _score_shares,
    _subsection,
)

# ── [2] Course Feature Panel ──────────────────────────────


def _feat2_card(feature: str, title: str, value: str, tooltip: str,
                formula: str, calc: str) -> str:
    """시나리오 [2] feature 카드와 동일 구조의 feat2 카드 HTML"""
    tooltip_html = (
        '<span class="dto1-tooltip" aria-label="설명 보기">i'
        f'<span class="dto1-tooltip-text">{escape(tooltip)}</span>'
        '</span>'
        if tooltip
        else ""
    )
    return (
        '<div class="feat2-col">'
        f'<div class="feat2-head">{escape(feature)}</div>'
        '<div class="feat2-body">'
        f'<div class="feat2-sub">{escape(title)}{tooltip_html}</div>'
        f'<div class="feat2-text">{escape(value)}</div>'
        '<div class="feat2-sub">공식</div>'
        f'<div class="feat2-text">{escape(formula)}</div>'
        '<div class="feat2-sub">이 코스 계산</div>'
        f'<div class="feat2-text">{escape(calc)} = {escape(value)}</div>'
        '</div>'
        '</div>'
    )


def _course_table(scored: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([
        {
            "순위": rank,
            "course_id": course["course_id"],
            "코스": course["name"],
            "거리 (m)": int(course["distance_m"]),
            "누적 상승 (m)": int(course["ascent_m"]),
            "평균 경사 (도)": course["slope_deg_mean"],
            "난이도": int(course["difficulty"]),
            "인기도": course["popular_mean"],
            "환산 부하 (km)": course["load_km"],
            "예상 소요 (분)": int(course["est_min"]),
            "적합도": course["score"],
            "입구 주소": course["entrance_address"],
            "입구 고도 (m)": course["entrance_alt_m"],
            "정상 고도 (m)": course["summit_alt_m"],
            "링크 수": course["link_count"],
        }
        for rank, course in enumerate(scored, start=1)
    ])


def render_feature_panel(scored: list[dict], user: profile.UserProfile, meta: dict) -> None:
    render_panel_banner(
        2,
        "Course Feature Engineering Panel",
        "DTO-2 등산로망 좌표를 개인 프로필과 비교할 수 있는 코스 단위 feature로 변환하는 과정을 보여주는 panel",
    )

    best = scored[0]
    _subsection(
        "DTO-6 코스 추천에 사용되는 대표 Feature",
        "입구 노드에서 정상 노드까지 최단 경로를 잡고, 경로에 속한 DTO-2 링크의 length_m, altitude_m, "
        "slope_deg, difficulty, popular를 거리 가중으로 집계한 값입니다. "
        f"아래 값은 1위 {best['name']} 기준입니다.",
        first=True,
    )
    cards = [
        _feat2_card(
            "distance_m",
            "코스 거리",
            f"{int(best['distance_m']):,} m",
            "경로에 속한 DTO-2 링크 length_m 합",
            "Σ link.length_m",
            f"링크 {best['link_count']}개 합산",
        ),
        _feat2_card(
            "ascent_m",
            "누적 상승 고도",
            f"{int(best['ascent_m']):,} m",
            "경로 좌표열의 altitude_m 증가분만 합산. 1m 미만 변화는 측정 잡음으로 제외",
            "Σ max(0, 고도 증가분)",
            f"입구 {best['entrance_alt_m']:,}m → 정상 {best['summit_alt_m']:,}m",
        ),
        _feat2_card(
            "slope_deg_mean",
            "평균 경사",
            f"{best['slope_deg_mean']:.1f} 도",
            "링크 slope_deg 절대값의 거리 가중 평균. DTO-2 부호는 링크 진행 방향 기준이라 절대값 사용",
            "Σ(|slope| × length) / Σ length",
            f"허용 {user.slope_tolerance:.0f}도 대비",
        ),
        _feat2_card(
            "load_km",
            "환산 부하",
            f"{best['load_km']:.1f} km",
            "거리와 누적 상승을 하나의 부하 값으로 환산. 개인 소화 가능 부하와 직접 비교하기 위한 feature",
            "거리 km + 누적 상승 m / 100",
            f"소화 가능 {user.load_capacity_km:.1f}km의 {best['load_km'] / max(1.0, user.load_capacity_km):.0%}",
        ),
    ]
    st.markdown(f'<div class="feat2-grid">{"".join(cards)}</div>', unsafe_allow_html=True)

    # 설명 블록 — 시나리오 [2] story 카드와 동일 규격 (기여도 막대 + 코스 값과 판단 기준)
    shares = _score_shares(best)
    load_ratio = best["load_km"] / max(1.0, user.load_capacity_km)
    slope_slack = user.slope_tolerance - best["slope_deg_mean"]
    time_slack = user.available_min - int(best["est_min"])
    # 시나리오 [2] story 카드와 같은 어투: headline은 핵심 값 강조, items는 값 중심 한 줄,
    # 마지막 항목은 why(판정에서의 역할)로 구분
    headline = (
        f'적합도 <span class="story-hl">{best["score"]:.2f}</span>, '
        f'코스 {len(scored)}건 중 1위'
    )
    reasons = [
        (
            f'환산 부하 <b>{best["load_km"]:.1f}km</b>, 소화 가능 부하 '
            f'{user.load_capacity_km:.1f}km의 <b>{load_ratio:.0%}</b>로 '
            f'가장 잘 맞는 지점({spec.LOAD_TARGET_RATIO:.0%}) 근처',
            False,
        ),
        (
            f'난이도 <b>{int(best["difficulty"])}({_difficulty_text(best)})</b>'
            + (f' (험한 구간 {float(best["hard4_frac"]):.0%})'
               if best.get("hard4_frac") is not None else '')
            + f', 선호 '
            f'{user.pref_difficulty:.1f}과의 차이 {abs(int(best["difficulty"]) - user.pref_difficulty):.1f}, '
            f'평균 경사 <b>{best["slope_deg_mean"]:.1f}도</b>로 허용 경사보다 '
            + (f'{slope_slack:.0f}도 완만' if slope_slack >= 0 else f'{-slope_slack:.0f}도 급함'),
            False,
        ),
        (
            f'예상 소요 <b>{int(best["est_min"])}분</b>, 확보 시간 {user.available_min}분보다 '
            + (f'{time_slack}분 여유' if time_slack >= 0 else f'{-time_slack}분 초과'),
            False,
        ),
        (
            '같은 산이라도 <b>어느 입구에서 오르는지</b>에 따라 거리와 누적 상승이 갈리므로 '
            '개인 부하 대비 <b>환산 부하</b>가 순위를 가르는 핵심 축',
            True,
        ),
    ]
    item_lines = "".join(
        f'<div class="story-item{" why" if is_why else ""}"><span>{text}</span></div>'
        for text, is_why in reasons
    )
    # 기여도 막대를 닫는 결론 한 줄 (시나리오 [2]의 conclusion과 같은 자리, 같은 어투)
    top_name, top_share = max(shares, key=lambda item: item[1])
    conclusion_html = (
        f'<div class="story-conclusion">가장 큰 몫은 {escape(top_name)}'
        f'({top_share * 100:.0f}%) → 적합도 <b>{best["score"]:.2f}</b></div>'
    )
    st.markdown(
        (
            '<div class="panel-subsection story-subsection">'
            '<span>각 Feature의 적합도 기여도</span>'
            f'<span class="story-badge">규칙 기준, {escape(best["name"])}</span>'
            '</div>'
            '<div class="panel-description">현재 dto6/spec.py에 확정된 적합도 공식을 분해해 '
            '각 feature가 적합도 점수에 얼마나 기여했는지 비율을 보여줍니다.</div>'
            + _share_bar_html(shares)
            + conclusion_html
            + '<div class="panel-subsection story-subsection"><span>코스 값과 판단 기준</span></div>'
            '<div class="panel-description">선택한 코스의 지형 값이 무엇이고, 개인 프로필의 어느 '
            '기준에 견줘 순위가 갈리는지 설명합니다.</div>'
            f'<div class="story-head">{headline}</div>'
            f'{item_lines}'
        ),
        unsafe_allow_html=True,
    )

    st.markdown('<div class="feature-table-gap"></div>', unsafe_allow_html=True)
    with st.expander("코스 비교표 상세 보기"):
        st.dataframe(_course_table(scored), use_container_width=True, hide_index=True)

    render_soft_notice(
        "코스 명칭은 아이나비 미제공 항목이라 산 이름과 코스 번호로 생성한 값입니다. "
        "실제 명칭 확보 시 참조표의 name 필드만 교체하면 화면 전체에 반영됩니다. "
        "정상 노드는 등산로망 최고 고도 노드로 근사했습니다."
    )
