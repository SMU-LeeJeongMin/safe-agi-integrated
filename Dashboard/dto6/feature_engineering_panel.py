# DTO-6 [2] Course Feature Engineering Panel
# DTO-2 등산로망 좌표를 개인 프로필과 비교 가능한 코스 단위 feature로 변환하는 과정 표기

from __future__ import annotations

from html import escape
import pandas as pd
import streamlit as st

from components.panel_kit import render_panel_banner
from dto6 import profile
from dto6.panel_common import _subsection

# ── [2] Course Feature Panel ──────────────────────────────


def _feat2_card(feature: str, title: str, value: str, tooltip: str,
                formula: str, calc: str, formula_source: str = "",
                used_in: str = "") -> str:
    """시나리오 [2] feature 카드와 동일 구조의 feat2 카드 HTML

    formula_source가 있으면 공식 라벨 옆 i 툴팁으로 공식의 출처를 표기.
    used_in은 이 feature가 판정 어디에 들어가는지를 카드 맨 아래에 적음 —
    화면에 값만 늘어놓고 쓰임을 밝히지 않으면 "이 카드 왜 있지"가 됨
    """
    tooltip_html = (
        '<span class="dto1-tooltip" aria-label="설명 보기">i'
        f'<span class="dto1-tooltip-text">{escape(tooltip)}</span>'
        '</span>'
        if tooltip
        else ""
    )
    source_html = (
        ' <span class="dto1-tooltip" aria-label="공식 출처 보기">i'
        f'<span class="dto1-tooltip-text">{escape(formula_source)}</span>'
        '</span>'
        if formula_source
        else ""
    )
    return (
        '<div class="feat2-col">'
        f'<div class="feat2-head">{escape(feature)}</div>'
        '<div class="feat2-body">'
        f'<div class="feat2-sub">{escape(title)}{tooltip_html}</div>'
        f'<div class="feat2-text">{escape(value)}</div>'
        f'<div class="feat2-sub">공식{source_html}</div>'
        f'<div class="feat2-text">{escape(formula)}</div>'
        '<div class="feat2-sub">이 코스 계산</div>'
        f'<div class="feat2-text">{escape(calc)} = {escape(value)}</div>'
        + ('<div class="feat2-sub">쓰이는 곳</div>'
           f'<div class="feat2-text">{escape(used_in)}</div>' if used_in else "")
        + '</div>'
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
            "평지 환산 거리 (km)": course["load_km"],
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
        "popular를 거리 가중으로 집계한 값입니다. "
        "카드 4장은 모두 판정에 실제로 쓰이는 값이며 어디에 쓰이는지를 맨 아래에 적었습니다. "
        f"아래 값은 1위 {best['name']} 기준입니다.",
        first=True,
    )
    popular_low = float(meta.get("popular_p05", 14.6))
    popular_high = float(meta.get("popular_p95", 1192.3))
    popularity_norm = best["items"]["popularity"]
    cards = [
        _feat2_card(
            "distance_m",
            "코스 거리",
            f"{int(best['distance_m']):,} m",
            "경로에 속한 DTO-2 링크 length_m 합",
            "Σ link.length_m",
            f"링크 {best['link_count']}개 합산",
            "아이나비 DTO-2 실데이터(links[].length_m)의 단순 합산. 별도 가공 없음",
            "평지 환산 거리의 재료. DTO-6 응답 distance_m 필드로도 그대로 반환",
        ),
        _feat2_card(
            "ascent_m",
            "누적 상승 고도",
            f"{int(best['ascent_m']):,} m",
            "경로 좌표열의 altitude_m 증가분만 합산. 1m 미만 변화는 측정 잡음으로 제외",
            "Σ max(0, 고도 증가분)",
            f"입구 {best['entrance_alt_m']:,}m → 정상 {best['summit_alt_m']:,}m",
            "아이나비 DTO-2 링크 좌표의 고도(altitude_m)에서 산출. "
            "오르막 증가분만 합산하는 것은 등산 누적 상승(cumulative elevation gain)의 표준 정의",
            "평지 환산 거리의 재료. 같은 고도 데이터가 Official Difficulty Check Panel의 난이도 등급 산출에도 쓰임",
        ),
        _feat2_card(
            "load_km",
            "평지 환산 거리",
            f"{best['load_km']:.1f} km",
            "거리와 누적 상승을 하나의 거리 값으로 환산. 개인이 감당해 온 거리와 직접 비교하기 위한 feature",
            "거리 km + 누적 상승 m / 100",
            f"감당 가능 {user.load_capacity_km:.1f}km의 {best['load_km'] / max(1.0, user.load_capacity_km):.0%}",
            "상승 100m를 평지 1km로 보는 등산 거리 환산 관례(Naismith 규칙 계열). "
            "이 환산으로 만든 예상 소요 시간이 safe_db 등산 세션 실측 중앙값과 0.1% 차이로 "
            "일치함을 검증했음 (4번 탭)",
            "Model Explanation Panel의 체력 허용 범위 판정. 예상 소요 시간도 이 값에서 나오므로 "
            "시간 허용 범위와 하산 시각, 시간 적합까지 이어짐",
        ),
        _feat2_card(
            "popular_mean",
            "코스 인기도",
            f"{best['popular_mean']:,.1f}",
            "경로에 속한 DTO-2 링크 popular의 거리 가중 평균. 사람이 많이 다니는 길일수록 큼",
            "Σ(popular × length) / Σ length",
            f"링크 {best['link_count']}개 거리 가중",
            "아이나비 DTO-2 실데이터(links[].popular). 값의 정의는 아이나비 산출이며 "
            "우리는 코스 단위로 집계만 함",
            f"Model Explanation Panel 종합 점수의 인기도 항목 (가중 0.70). 전국 코스 {popular_low:,.1f} ~ "
            f"{popular_high:,.1f} 범위로 0~1에 맞춰 {popularity_norm:.2f}",
        ),
    ]
    st.markdown(f'<div class="feat2-grid">{"".join(cards)}</div>', unsafe_allow_html=True)

    # 종전에 있던 "각 Feature의 적합도 기여도" 막대와 "코스 값과 판단 기준" 설명은 삭제함
    #   (2026-08-25). 기여도는 [4] 점수 표가, 판단 사유는 [4] 순위 사유 열이 같은 내용을
    #   더 정확하게 적고 있어 두 곳에 두면 한쪽만 낡음
    st.markdown('<div class="feature-table-gap"></div>', unsafe_allow_html=True)
    with st.expander("코스 비교표 상세 보기"):
        st.dataframe(_course_table(scored), use_container_width=True, hide_index=True)

