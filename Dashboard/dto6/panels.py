# DTO-6 화면 패널 6종
# 시나리오 페이지 패널 디자인을 그대로 따름 (신규 CSS 없음)
#   [1] = 시나리오 [1] dto1 입력 말풍선(dto1-grid) + 원본 상세 expander
#   [2] = 시나리오 [2] feat2-grid 카드 + story 기여도 막대 + 전체 표 expander
#   [3] = 시나리오 [3] 계산 단계 카드 + 코스별 적합도 비교 막대
#   [4] = 시나리오 [4] What-If 좌우 대비 (현재값 회색 트랙 / 시뮬레이션 슬라이더)
#   [5] = Course Map (공용 지도 + 시나리오 [1] 시계열 그래프와 동일한 축 글씨 규격)
#   [6] = 시나리오 [6] DTO-5 Output과 동일한 dto5-quad 말풍선 + JSON expander
#
# 소제목 아래 설명은 시나리오와 동일하게 panel-description(연한 회색)으로 표기

from __future__ import annotations

from html import escape
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from components.panel_kit import (
    render_detail_expander,
    render_input_bubbles,
    render_json_expander,
    render_location_map,
    render_panel_banner,
    render_soft_notice,
    render_subsection,
)
from dto6 import course_ref, profile, spec

# 추천 순위별 색 (시나리오 [2] 기여도 막대 STORY_BAR_COLORS와 동일 계열)
RANK_COLORS_HEX = ("#2e6b35", "#688e5d", "#a3b285", "#c3cfa8")
RANK_COLORS_RGB = ([46, 107, 53], [104, 142, 93], [163, 178, 133])
SUMMIT_COLOR_RGB = [200, 62, 62]

# 시나리오 [2] story 막대와 동일한 세그먼트 색
STORY_BAR_COLORS = ("#2e6b35", "#688e5d", "#a3b285", "#c3cfa8")

# 시나리오 [1] 시계열 그래프 축 글씨 규격 (panel_kit.style_feature_fig와 동일 값)
AXIS_FONT = dict(size=16)
AXIS_TICK_FONT = dict(size=14)
CHART_TITLE_FONT = dict(size=20)
CHART_LEGEND_FONT = dict(size=15)
CHART_MARGIN = dict(l=20, r=20, t=58, b=34)


def _rank_color_rgb(rank: int, alpha: int = 220) -> list[int]:
    base = RANK_COLORS_RGB[min(rank - 1, len(RANK_COLORS_RGB) - 1)]
    return [*base, alpha]


def _difficulty_text(course: dict[str, Any]) -> str:
    return spec.DIFFICULTY_LABELS.get(int(course.get("difficulty", 0)), "-")


def _subsection(title: str, description: str, first: bool = False) -> None:
    """소제목 + 연한 회색 설명 한 줄 (시나리오 패널과 동일 규격).

    설명을 i 툴팁에 숨기지 않고 소제목 아래 panel-description으로 표기
    """
    render_subsection(title, first=first)
    st.markdown(f'<div class="panel-description">{escape(description)}</div>', unsafe_allow_html=True)


# ── story 규격 기여도 막대 (시나리오 [2]와 동일) ───────────


def _score_shares(course: dict[str, Any]) -> list[tuple[str, float]]:
    """적합도 항목별 기여 비중 (이름, 0~1). 시나리오 story_shares와 동일 방식"""
    contributions = [
        (spec.SCORE_ITEM_LABELS[key], spec.SCORE_WEIGHTS[key] * max(course["items"][key], 0.0))
        for key in spec.SCORE_WEIGHTS
    ]
    total = sum(amount for _name, amount in contributions)
    if total <= 0:
        total = sum(spec.SCORE_WEIGHTS.values()) or 1.0
        return [(spec.SCORE_ITEM_LABELS[key], spec.SCORE_WEIGHTS[key] / total) for key in spec.SCORE_WEIGHTS]
    return [(name, amount / total) for name, amount in contributions]


def _share_segments_html(shares: list[tuple[str, float]]) -> str:
    """story-wbar 세그먼트 HTML (시나리오 [2] 규격)"""
    segments = "".join(
        (
            f'<span style="width:{share * 100:.1f}%; background:{STORY_BAR_COLORS[min(i, 3)]}; color:#ffffff;">'
            + (f'{share * 100:.0f}%' if share >= 0.07 else "")
            + '</span>'
        )
        for i, (_name, share) in enumerate(shares)
        if share >= 0.005
    )
    return f'<div class="story-wbar">{segments}</div>'


def _share_legend_html(shares: list[tuple[str, float]]) -> str:
    """story-legend HTML (항목 이름만 표기, 비중은 세그먼트 안에 표시)"""
    legend = "".join(
        (
            f'<span><i style="background:{STORY_BAR_COLORS[min(i, 3)]};"></i>{escape(name)}</span>'
            if share >= 0.005
            else f'<span style="opacity:0.55;"><i style="background:#d5dbc9;"></i>{escape(name)}</span>'
        )
        for i, (name, share) in enumerate(shares)
    )
    return f'<div class="story-legend">{legend}</div>'


def _share_bar_html(shares: list[tuple[str, float]]) -> str:
    """세그먼트 + 범례를 함께 표기 (막대 1개만 그릴 때)"""
    return _share_segments_html(shares) + _share_legend_html(shares)


# ── [1] DTO-6 Request Panel ───────────────────────────────


def render_request_panel(mountain: dict, user: profile.UserProfile, request: dict,
                         request_time_text: str) -> None:
    render_panel_banner(
        1,
        "DTO-6 Request Panel",
        "앱에서 산을 선택했을 때 AI 서버로 들어온 요청 값이 어떤 형태인지 확인하는 panel",
    )

    groups: list[tuple[str, list[tuple]]] = [
        (
            "요청 Header",
            [
                ("env", "dev", "개발 및 상용 서버 구분. real 전환 시 상용 응답"),
                ("userId", "user_001", "아이나비 앱 사용자 ID. 개인 프로필 조회 키"),
            ],
        ),
        (
            "요청 Parameter",
            [
                ("mountain_id", str(request["mountain_id"]), "아이나비 100대 명산 ID. DTO-2 mountain_id와 동일 값"),
                ("mountain_name", request["mountain_name"], "산 이름. 사람이 읽기 위한 참고용"),
                ("코스 후보", f"{mountain['course_count']}건", "DTO-2 등산로망으로 경로가 확보된 코스 수"),
            ],
        ),
        (
            f"개인 프로필 ({user.label})",
            [
                ("소화 가능 부하", f"환산 {user.load_capacity_km:.1f} km", "거리 km와 누적 상승 m / 100을 합한 환산 부하 기준"),
                ("선호 난이도", f"{user.pref_difficulty:.1f} / 5", "규격 difficulty 척도의 선호 지점"),
                ("허용 평균 경사", f"{user.slope_tolerance:.0f} 도", "이 값을 넘으면 지형 적합 점수가 감점됨"),
            ],
        ),
        (
            "시간과 속도",
            [
                ("확보 산행 시간", f"{user.available_min}분", "예상 소요 시간이 이 값을 넘으면 시간 적합 점수가 급감"),
                ("환산 1km당 소요", f"{user.minutes_per_load_km:.1f} 분",
                 "safe_db 등산 세션 실측 계수. est_min = 환산 부하 × 이 값"),
            ],
        ),
    ]
    # 요청 시점 카드와 아이콘은 시나리오 [1]과 완전히 동일 (워치 아이콘 그대로 사용)
    render_input_bubbles(groups, time_text=request_time_text, clock_title="요청 시점")

    detail_rows: list[dict[str, Any]] = []
    for group_title, items in groups:
        for item in items:
            detail_rows.append({"구분": group_title, "항목": str(item[0]), "값": str(item[1])})
    render_detail_expander(detail_rows, title="원본 요청 상세 보기")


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

    # 설명 블록 — 시나리오 [2] story 카드와 동일 규격 (기여도 막대 + 중요한 이유)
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
            f'난이도 <b>{int(best["difficulty"])}({_difficulty_text(best)})</b>, 선호 '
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
    st.markdown(
        (
            '<div class="panel-subsection story-subsection">'
            '<span>각 Feature의 적합도 기여도</span>'
            f'<span class="story-badge">규칙 기준, {escape(best["name"])}</span>'
            '</div>'
            '<div class="panel-description">현재 dto6/spec.py에 확정된 적합도 공식을 분해해 '
            '각 feature가 적합도 점수에 얼마나 기여했는지 비율을 보여줍니다.</div>'
            + _share_bar_html(shares)
            + '<div class="panel-subsection story-subsection"><span>이 Feature들이 중요한 이유</span></div>'
            '<div class="panel-description">선택한 코스의 지형 값이 추천 판정에서 어떤 의미를 갖는지 '
            '개인 프로필과 비교해 설명합니다.</div>'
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


# ── [3] Model Explanation Panel ───────────────────────────


def _step_feat2_card(title: str, rows: list[tuple[str, str]]) -> str:
    """계산 단계 카드. feat2-grid 안에서 세로 길이가 서로 맞도록 feat2-col 사용"""
    body = "".join(
        f'<div class="feat2-sub">{escape(label)}</div><div class="feat2-text">{escape(value)}</div>'
        for label, value in rows
    )
    return (
        '<div class="feat2-col model-step-card">'
        f'<div class="feat2-head">{escape(title)}</div>'
        f'<div class="feat2-body">{body}</div>'
        '</div>'
    )


def render_model_panel(scored: list[dict], user: profile.UserProfile) -> None:
    render_panel_banner(
        3,
        "Model Explanation Panel",
        "코스 feature와 개인 프로필을 항목 점수로 바꾼 뒤 가중합으로 적합도와 순위가 어떻게 계산되는지 보여주는 panel",
    )
    best = scored[0]
    ratio = best["load_km"] / max(1.0, user.load_capacity_km)

    _subsection(
        "적합도 계산 단계",
        "각 항목 점수는 0~1로 정규화되고, 가중치를 곱해 더한 값이 규격 score가 됩니다. "
        "가중치 합은 1.00이며 DTO-4 이력 학습 전 규칙 기반 초기값입니다.",
        first=True,
    )
    steps = [
        _step_feat2_card("Step 1. 부하 환산", [
            ("환산 부하 / 소화 가능 부하", f"{best['load_km']:.1f} / {user.load_capacity_km:.1f} km"),
            ("부하 비율", f"{ratio:.2f}"),
            ("목표 비율", f"{spec.LOAD_TARGET_RATIO:.2f}"),
            ("곡선 폭", f"σ {spec.LOAD_SIGMA:.2f}"),
        ]),
        _step_feat2_card("Step 2. 항목 점수", [
            (spec.SCORE_ITEM_LABELS[key], f"{best['items'][key]:.3f}")
            for key in spec.SCORE_WEIGHTS
        ]),
        _step_feat2_card("Step 3. 가중합", [
            (f"{spec.SCORE_ITEM_LABELS[key]} 가중치", f"{weight:.2f} × {best['items'][key]:.3f}")
            for key, weight in spec.SCORE_WEIGHTS.items()
        ] + [("score", f"{best['score']:.2f}")]),
        _step_feat2_card("Step 4. 상위 3건 선정", [
            (f"{rank}위", f"{course['name']} ({course['score']:.2f})")
            for rank, course in enumerate(scored[:3], start=1)
        ] + [("반환 건수", f"{min(3, len(scored))} / {len(scored)}건")]),
    ]
    st.markdown(f'<div class="feat2-grid">{"".join(steps)}</div>', unsafe_allow_html=True)

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    _subsection(
        "코스별 적합도 비교",
        "같은 산의 전체 코스를 적합도 순으로 늘어놓아 상위 3건이 어느 정도 차이로 선정되었는지 확인합니다.",
    )
    _render_score_compare_bar(scored)


def _render_score_compare_bar(scored: list[dict]) -> None:
    """코스별 적합도 가로 막대.

    실시간 모니터링 [1] 알림 로그의 "발송 전 10분 평균 비교" 막대와 동일 규격
    (cornerradius 14, 막대 안 오른쪽 끝 흰 글씨, 회색 축 글씨, 세로 격자만)
    """
    rows = list(reversed(scored))  # 가로 막대는 아래에서 위로 그려지므로 1위가 맨 위
    cats = [course["name"] for course in rows]
    vals = [course["score"] for course in rows]
    colors = [
        RANK_COLORS_HEX[min(len(scored) - 1 - index, 3)]
        if len(scored) - 1 - index < 3
        else "#c3cfa8"
        for index in range(len(rows))
    ]
    texts = [f"{course['score']:.2f}    " for course in rows]
    figure = go.Figure(go.Bar(
        x=vals, y=cats, orientation="h",
        marker={"color": colors, "cornerradius": 14},
        text=texts,
        textposition="inside",
        insidetextanchor="end",
        insidetextfont={"size": 15, "color": "#ffffff"},
        constraintext="none",
        hovertemplate="%{y} 적합도 %{x:.2f}<extra></extra>",
    ))
    # 제목은 소제목(코스별 적합도 비교)과 중복되므로 그래프 안에는 넣지 않음
    figure.update_layout(
        height=max(240, 56 * len(rows) + 40),
        margin={"l": 8, "r": 8, "t": 16, "b": 8},
        plot_bgcolor="#ffffff", showlegend=False, font={"size": 16},
    )
    figure.update_yaxes(tickfont={"size": 15})
    figure.update_xaxes(
        range=[0.0, 1.08],
        gridcolor="#eef1ee", zeroline=False,
        tickfont={"size": 14, "color": "#8a8f8a"}, nticks=5,
        title_text="적합도(score)", title_font={"size": 14, "color": "#8a8f8a"},
    )
    st.plotly_chart(figure, use_container_width=True, config={"displayModeBar": False})


# ── [4] What-If Simulating Panel ──────────────────────────

# (라벨, 단위, (하한, 상한), step, 프로필 필드, 표기 형식)
# 라벨은 시나리오 [4]처럼 한 줄에 들어가는 길이로 유지
WHATIF_METRICS = [
    ("소화 부하", "km", (5.0, 35.0), 0.5, "load_capacity_km", "{:.1f}"),
    ("선호 난이도", "", (1.0, 5.0), 0.5, "pref_difficulty", "{:.1f}"),
    ("허용 경사", "도", (8.0, 40.0), 1.0, "slope_tolerance", "{:.0f}"),
    ("산행 시간", "분", (90.0, 480.0), 10.0, "available_min", "{:.0f}"),
    ("1km당 소요", "분", (7.0, 22.0), 0.5, "minutes_per_load_km", "{:.1f}"),
]

# 좌우 대비 열 비율. 시나리오 [4]와 같은 구도이며 라벨이 한글 두 단어라 라벨 열만 넓힘
WHATIF_HEAD_COLS = [0.42, 1.33, 0.12, 0.42, 1.33]
WHATIF_ROW_COLS = [0.42, 0.99, 0.34, 0.12, 0.42, 0.99, 0.34]


def _pct(value: float, low: float, high: float) -> float:
    if high <= low:
        return 0.0
    return max(0.0, min(1.0, (value - low) / (high - low))) * 100


def _course_status_line(label_prefix: str, course: dict) -> str:
    """시나리오 [4] 상태 줄과 동일 규격 (chip 표기)"""
    return (
        '<div class="whatif-side-status">'
        f'{escape(label_prefix)} <span class="whatif-chip">{course["score"]:.2f}</span>'
        f'&nbsp;1위 코스 <span class="whatif-chip" style="color:#16734f; background:#ddeee6;">'
        f'{escape(course["name"])}</span>'
        '</div>'
    )


def render_whatif_panel(courses: list[dict], base_user: profile.UserProfile,
                        popular_low: float, popular_high: float) -> None:
    render_panel_banner(
        4,
        "What-If Simulating Panel",
        "개인 프로필 값을 바꿨을 때 추천 순위와 적합도가 어떻게 달라지는지 확인하는 panel",
    )

    prefix = f"whatif_DTO6_{base_user.key}"
    for _label, _unit, bounds, _step, field, _fmt in WHATIF_METRICS:
        current = float(getattr(base_user, field))
        st.session_state.setdefault(f"{prefix}::{field}", min(max(current, bounds[0]), bounds[1]))
    changed = {field: float(st.session_state[f"{prefix}::{field}"])
               for _l, _u, _b, _s, field, _f in WHATIF_METRICS}

    adjusted_user = profile.adjusted(
        base_user,
        load_capacity_km=changed["load_capacity_km"],
        pref_difficulty=changed["pref_difficulty"],
        slope_tolerance=changed["slope_tolerance"],
        available_min=int(changed["available_min"]),
        minutes_per_load_km=changed["minutes_per_load_km"],
    )
    base_scored = spec.rank_courses(courses, base_user, popular_low, popular_high)
    adjusted_scored = spec.rank_courses(courses, adjusted_user, popular_low, popular_high)

    _hlab_l, head_l, _hgap, _hlab_r, head_r = st.columns(
        WHATIF_HEAD_COLS, vertical_alignment="top"
    )
    with head_l:
        st.markdown('<div class="whatif-side-title">현재 프로필</div>', unsafe_allow_html=True)
        st.markdown(_course_status_line("최고 적합도", base_scored[0]), unsafe_allow_html=True)
    with head_r:
        st.markdown('<div class="whatif-side-title">시뮬레이션 프로필</div>', unsafe_allow_html=True)
        st.markdown(_course_status_line("최고 적합도", adjusted_scored[0]), unsafe_allow_html=True)

    # 오른쪽 슬라이더 게이지 시각 주입 (시나리오 [4]와 동일한 채움 방식)
    gauge_styles = []
    for _label, _unit, bounds, _step, field, _fmt in WHATIF_METRICS:
        pct = _pct(changed[field], bounds[0], bounds[1])
        gauge_styles.append(
            f'.st-key-wfbar_DTO6_{field} div[data-baseweb="slider"] > div:first-child::before {{'
            'content:""; position:absolute; left:2px; right:2px; top:calc(50% + 10px);'
            'transform:translateY(-50%); height:26px; border-radius:999px; z-index:0;'
            f'background: linear-gradient(to right, #c9d4bb 0 {pct:.1f}%, #ecefe2 {pct:.1f}% 100%);'
            '}'
        )
    st.markdown("<style>" + "".join(gauge_styles) + "</style>", unsafe_allow_html=True)

    for label, unit, bounds, step, field, fmt in WHATIF_METRICS:
        current = min(max(float(getattr(base_user, field)), bounds[0]), bounds[1])
        new_value = changed[field]
        current_pct = _pct(current, bounds[0], bounds[1])
        unit_suffix = f" {unit}" if unit else ""

        lab_l, bar_l, v_l, _gap, lab_r, bar_r, v_r = st.columns(
            WHATIF_ROW_COLS, vertical_alignment="center"
        )
        with lab_l:
            st.markdown(f'<div class="whatif-metric-label gray">{escape(label)}</div>', unsafe_allow_html=True)
        with bar_l:
            st.markdown(
                (
                    '<div class="whatif-track gray">'
                    f'<div class="whatif-fill gray" style="width:{current_pct:.1f}%;"></div>'
                    '</div>'
                ),
                unsafe_allow_html=True,
            )
        with v_l:
            st.markdown(
                f'<div class="whatif-bar-value">{fmt.format(current)}{unit_suffix}</div>',
                unsafe_allow_html=True,
            )
        with lab_r:
            st.markdown(f'<div class="whatif-metric-label">{escape(label)}</div>', unsafe_allow_html=True)
        with bar_r:
            with st.container(key=f"wfbar_DTO6_{field}"):
                st.slider(
                    label,
                    min_value=bounds[0],
                    max_value=bounds[1],
                    step=step,
                    key=f"{prefix}::{field}",
                    label_visibility="collapsed",
                )
        with v_r:
            st.markdown(
                f'<div class="whatif-bar-value">{fmt.format(new_value)}{unit_suffix}</div>',
                unsafe_allow_html=True,
            )


# ── [5] Course Map Panel ──────────────────────────────────


def render_map_panel(scored: list[dict]) -> None:
    render_panel_banner(
        5,
        "Course Map Panel",
        "추천 코스 3건의 실제 경로와 고도 프로파일을 DTO-2 등산로망 좌표로 그려 확인하는 panel",
    )

    top3 = scored[:3]
    paths: list[dict[str, Any]] = []
    points: list[dict[str, Any]] = []
    for rank, course in enumerate(top3, start=1):
        path = course_ref.course_path(course)
        if path:
            paths.append({
                "path": path,
                "color": _rank_color_rgb(rank),
                "width": 6 if rank == 1 else 4,
                "tooltip": f"{rank}위 {course['name']}",
            })
        points.append({
            "lat": course["entrance_lat"],
            "lon": course["entrance_lon"],
            "label": "",
            "kind": "entrance",
            "marker": "▲",
            "color": _rank_color_rgb(rank, 235),
            "tooltip": f"{rank}위 입구, {course['name']} ({course['entrance_address']})",
        })
    summit = top3[0]
    points.append({
        "lat": summit["summit_lat"],
        "lon": summit["summit_lon"],
        "label": "",
        "kind": "summit",
        "color": [*SUMMIT_COLOR_RGB, 235],
        "size": 90,
        "tooltip": f"정상 (고도 {summit['summit_alt_m']:,} m)",
    })

    _subsection(
        "추천 코스 경로",
        "선은 DTO-2 링크 geometry를 이어붙인 실제 등산로 좌표입니다. "
        "순위가 높은 코스를 진하게 그립니다. "
        "정상 노드는 이 산 등산로망에서 고도가 가장 높은 노드를 임의로 잡은 지점이며, "
        f"모든 코스가 이 지점을 공통 도착점으로 삼습니다 (고도 {summit['summit_alt_m']:,} m).",
        first=True,
    )
    legend = [
        (f"icon:{RANK_COLORS_HEX[min(rank - 1, 2)]}:▲", f"{rank}위 {course['name']}")
        for rank, course in enumerate(top3, start=1)
    ] + [("br", ""), ("dot-red", "정상 노드")]
    render_location_map(points, zoom=12.0, legend=legend, paths=paths, height=460)

    st.markdown('<div class="dto5-section-gap"></div>', unsafe_allow_html=True)
    _subsection(
        "고도 프로파일",
        "가로축은 입구부터의 누적 거리, 세로축은 고도입니다. 같은 정상까지 가는 코스라도 "
        "어느 입구에서 출발하는지에 따라 거리와 경사 배분이 달라집니다.",
    )
    frames: list[pd.DataFrame] = []
    color_map: dict[str, str] = {}
    for rank, course in enumerate(top3, start=1):
        distances, altitudes = course_ref.course_profile(course)
        if not distances:
            continue
        name = f"{rank}위 {course['name']}"
        color_map[name] = RANK_COLORS_HEX[min(rank - 1, 2)]
        frames.append(pd.DataFrame({
            "누적 거리(km)": [value / 1000.0 for value in distances],
            "고도(m)": altitudes,
            "코스": name,
        }))
    if not frames:
        st.caption("코스 폴리라인이 참조표에 없습니다.")
        return
    graph_df = pd.concat(frames, ignore_index=True)
    figure = px.line(
        graph_df,
        x="누적 거리(km)",
        y="고도(m)",
        color="코스",
        title="누적 거리별 고도 변화",
        color_discrete_map=color_map,
    )
    # 시나리오 [1] 시계열 그래프와 동일한 글씨 규격 (선 색은 순위별 구분 유지)
    figure.update_traces(line=dict(width=3))
    figure.update_layout(
        font=AXIS_FONT,
        title_font=CHART_TITLE_FONT,
        legend_font=CHART_LEGEND_FONT,
        legend_title_text="",
        margin=CHART_MARGIN,
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
    )
    figure.update_xaxes(title_font=AXIS_FONT, tickfont=AXIS_TICK_FONT)
    figure.update_yaxes(title_font=AXIS_FONT, tickfont=AXIS_TICK_FONT)
    st.plotly_chart(figure, use_container_width=True)


# ── [6] DTO-6 Output Panel ────────────────────────────────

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


def _quad_bubble(title: str, blocks_html: str, horizontal: bool = True) -> str:
    """시나리오 [6] dto5-quad 말풍선과 동일 구조"""
    if horizontal:
        blocks_html = f'<div class="dto5-quad-row">{blocks_html}</div>'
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

    quads: list[tuple[str, list[tuple], bool]] = [
        (
            "Response",
            [
                ("code", response["code"], "정상 처리 코드. 오류 코드 체계는 확정 대기"),
                ("msg", response["msg"]),
                ("type", response["type"], "코스 추천 응답 식별 값"),
                ("timestamp", response["timestamp"], "AI 처리 완료 시각 (ISO 8601 UTC)"),
            ],
            True,
        ),
    ]
    for rank, course in enumerate(scored[:3], start=1):
        quads.append((
            f"top3_courses[{rank - 1}] {rank}위",
            [
                ("course_id", course["course_id"], "DTO-2, DTO-4의 course_id와 동일 값"),
                ("name", course["name"], "코스 명칭 미제공 항목이라 산 이름과 코스 번호로 생성한 값"),
                ("score", f"{course['score']:.2f}", "적합도 0~1. 높을수록 추천"),
                ("distance_m", f"{int(course['distance_m']):,}"),
                ("est_min", int(course["est_min"])),
                ("difficulty", f"{int(course['difficulty'])} ({_difficulty_text(course)})"),
            ],
            True,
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
            horizontal,
        )
        for title, blocks, horizontal in quads
    )
    st.markdown('<div class="dto5-quad">' + quads_html + '</div>', unsafe_allow_html=True)

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    render_json_expander(
        response,
        title="DTO-6 응답 JSON 상세 보기",
        empty_text="safe-api가 연결되면 서버 응답 JSON을 그대로 표시합니다.",
    )
