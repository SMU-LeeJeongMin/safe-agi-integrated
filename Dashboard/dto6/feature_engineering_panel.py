# DTO-6 [2] Course Feature Engineering Panel
# DTO-2 등산로망 좌표를 개인 프로필과 비교 가능한 코스 단위 feature로 변환하는 과정 표기

from __future__ import annotations

from html import escape
import pandas as pd
import streamlit as st

from components.panel_kit import render_panel_banner
from dto6 import course_ref, profile
from dto6.panel_common import _subsection

# ── [2] Course Feature Panel ──────────────────────────────


def _feat2_card(feature: str, title: str, value: str, tooltip: str,
                formula: str, calc: str, formula_source: str = "",
                used_in: str = "", value_note: str = "") -> str:
    """시나리오 [2] feature 카드와 동일 구조의 feat2 카드 HTML

    머리글은 한글 이름(title)을 크게, 응답 필드명(feature)은 아래 작은 글씨로 둠.
    DTO-6 응답 JSON과 대조할 때 찾는 이름이라 지우지 않음 (1027 보고서 피드백 1번).
    본문은 값과 뜻, 쓰이는 곳만 보이고 공식과 계산 과정은 "계산 방법 보기"를 눌러야 보임.
    처음 보는 사람이 값의 의미부터 읽게 하기 위함 (11/30 피드백)
    value_note가 있으면 큰 값 아래 작은 글씨로 덧붙임 (예: 인기도 원값)
    """
    source_html = (
        ' <span class="dto1-tooltip" aria-label="공식 출처 보기">i'
        f'<span class="dto1-tooltip-text">{escape(formula_source)}</span>'
        '</span>'
        if formula_source
        else ""
    )
    note_html = (f'<div class="feat2-value-note">{escape(value_note)}</div>'
                 if value_note else "")
    return (
        '<div class="feat2-col">'
        '<div class="feat2-head">'
        f'{escape(title)}'
        f'<div class="feat2-head-field">{escape(feature)}</div>'
        '</div>'
        '<div class="feat2-body">'
        '<div class="feat2-sub">값</div>'
        f'<div class="feat2-value-big">{escape(value)}</div>'
        f'{note_html}'
        '<div class="feat2-sub">뜻</div>'
        f'<div class="feat2-text">{escape(tooltip)}</div>'
        + ('<div class="feat2-sub">쓰이는 곳</div>'
           f'<div class="feat2-text">{escape(used_in)}</div>' if used_in else "")
        + '<details class="feat2-calc">'
        '<summary>계산 방법 보기</summary>'
        f'<div class="feat2-sub">공식{source_html}</div>'
        f'<div class="feat2-text">{escape(formula)}</div>'
        '<div class="feat2-sub">이 코스 계산</div>'
        f'<div class="feat2-text">{escape(calc)}</div>'
        '</details>'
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
            "평지 환산 거리 (km)": course["load_km"],
            "예상 소요 (분)": int(course["est_min"]),
            "맞춤 점수": course["score"],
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
        "코스 길이, 오르막, 체력 부담, 인기를 코스마다 계산",
    )

    best = scored[0]
    _subsection(
        "DTO-6 코스 추천에 사용되는 대표 Feature",
        "코스마다 길이, 오르막, 체력 부담, 인기를 재서 사람에게 맞는 코스를 고르는 재료로 씁니다. "
        "아이나비 등산로 자료(DTO-2)에서 입구부터 정상까지 길을 따라 계산합니다. "
        f"아래 값은 1위 {best['name']} 기준입니다.",
        first=True,
    )
    popular_low = float(meta.get("popular_p05", 14.6))
    popular_high = float(meta.get("popular_p95", 1192.3))
    popularity_norm = best["items"]["popularity"]
    # 인기도 원값은 단위 없는 내부 지표라 전국 코스 순위로 바꿔 크게 표기 (11/30 피드백)
    top_pct = course_ref.popular_top_pct(best["popular_mean"])
    total = course_ref.course_count()
    # 상위 1% 미만은 "상위 0%"로 읽히지 않게 등수로 표기
    if top_pct is not None and total:
        rank_no = max(1, int(round(top_pct * total / 100.0)))
        popular_value = (f"전국 {total:,}개 코스 중 {rank_no}위" if top_pct < 1.0
                         else f"전국 {total:,}개 코스 중 상위 {top_pct:.0f}%")
    else:
        popular_value = f"{best['popular_mean']:,.1f}"
    load_ratio = best["load_km"] / max(1.0, user.load_capacity_km)
    cards = [
        _feat2_card(
            "distance_m",
            "코스 거리",
            f"{int(best['distance_m']):,} m",
            "입구에서 정상까지 걷는 길의 길이",
            "구간 길이를 모두 더함 (Σ link.length_m)",
            f"구간 {best['link_count']}개 길이 합 = {int(best['distance_m']):,} m",
            "아이나비 DTO-2 실데이터(links[].length_m)의 단순 합산. 별도 가공 없음",
            "체력 부담 거리 계산에 들어감. 앱으로 보내는 결과(distance_m)에도 그대로 들어감",
        ),
        _feat2_card(
            "ascent_m",
            "누적 상승 고도",
            f"{int(best['ascent_m']):,} m",
            "오르막만 모두 더한 높이. 중간에 내려갔다가 다시 오르는 높이도 포함",
            "고도가 올라간 만큼만 더함 (Σ max(0, 고도 증가분)). 1 m 미만 변화는 측정 오차로 제외",
            f"입구 {best['entrance_alt_m']:,} m에서 정상 {best['summit_alt_m']:,} m까지 "
            f"오르막 합 = {int(best['ascent_m']):,} m",
            "아이나비 DTO-2 링크 좌표의 고도(altitude_m)에서 계산. "
            "오르막 증가분만 합산하는 것은 등산 누적 상승(cumulative elevation gain)의 표준 정의",
            "체력 부담 거리 계산에 들어감. 같은 고도 자료가 난이도 등급 계산(3번 패널)에도 쓰임",
        ),
        _feat2_card(
            "load_km",
            "평지 환산 거리",
            f"{best['load_km']:.1f} km",
            "오르막을 평지 거리로 바꿔 더한 체력 부담 거리. 오르막 100 m를 평지 1 km로 침",
            "거리 km + 오르막 m / 100",
            f"{best['distance_m'] / 1000:.1f} km + {int(best['ascent_m']):,} m / 100 = {best['load_km']:.1f} km",
            "상승 100m를 평지 1km로 보는 등산 거리 환산 관례(Naismith 규칙 계열). "
            "이 환산으로 만든 예상 소요 시간이 safe_db 등산 세션 실측 중앙값과 0.1% 차이로 "
            "일치함을 검증했음 (4번 탭)",
            "체력에 무리인지 확인하고, 예상 소요 시간과 하산 시각을 계산하는 데 쓰임",
            value_note=f"이 사람이 평소 감당하는 거리 {user.load_capacity_km:.1f} km의 {load_ratio:.0%}",
        ),
        _feat2_card(
            "popular_mean",
            "코스 인기도",
            popular_value,
            "사람들이 많이 다니는 길일수록 높음. 아이나비가 매긴 인기도 숫자는 크기만 봐서는 "
            "많은지 적은지 알 수 없어 전국 코스 순위로 표시",
            "구간별 인기도를 길이만큼 반영한 평균 (Σ(popular × length) / Σ length)",
            f"구간 {best['link_count']}개의 인기도를 길이만큼 반영해 평균 = {best['popular_mean']:,.1f}. "
            f"전국 코스 {popular_low:,.1f} ~ {popular_high:,.1f} 범위로 100점 만점 환산 "
            f"{popularity_norm * 100:.0f}점",
            "아이나비 DTO-2 실데이터(links[].popular). 값의 정의는 아이나비 산출이며 "
            "우리는 코스 단위로 집계만 함",
            f"맞춤 점수의 인기도 항목 (100점 만점 {popularity_norm * 100:.0f}점, 비중 0.70)",
            value_note=f"아이나비 인기도 원값 {best['popular_mean']:,.1f} (단위 없는 지표)",
        ),
    ]
    st.markdown(f'<div class="feat2-grid">{"".join(cards)}</div>', unsafe_allow_html=True)

    # 종전에 있던 "각 Feature의 적합도 기여도" 막대와 "코스 값과 판단 기준" 설명은 삭제함
    #   (2026-08-25). 기여도는 [4] 점수 표가, 판단 사유는 [4] 순위 사유 열이 같은 내용을
    #   더 정확하게 적고 있어 두 곳에 두면 한쪽만 낡음
    st.markdown('<div class="feature-table-gap"></div>', unsafe_allow_html=True)
    with st.expander("코스 비교표 상세 보기"):
        st.dataframe(_course_table(scored), use_container_width=True, hide_index=True)

