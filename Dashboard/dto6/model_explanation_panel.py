# DTO-6 [3] Model Explanation Panel
# 적합도 산출 단계와 코스별 적합도 비교를 표기
# 가중치는 DTO-4 등반 이력 학습 전 규칙 기반 초기값이며 학습 대기 상태로 명시

from __future__ import annotations

from html import escape
import plotly.graph_objects as go
import streamlit as st

from components.panel_kit import render_panel_banner
from dto6 import course_ref, profile, spec
from dto6.panel_common import RANK_COLORS_HEX, _subsection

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
        _step_feat2_card(f"Step 4. 상위 {spec.RETURN_TOP_N}건 선정", [
            (f"{rank}위", f"{course['name']} ({course['score']:.2f})")
            for rank, course in enumerate(spec.top_courses(scored), start=1)
        ] + [("반환 건수", f"{len(spec.top_courses(scored))} / {len(scored)}건")]),
    ]
    st.markdown(f'<div class="feat2-grid">{"".join(steps)}</div>', unsafe_allow_html=True)

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    _subsection(
        "코스별 적합도 비교",
        f"같은 산의 전체 코스를 적합도 순으로 늘어놓아 상위 {spec.RETURN_TOP_N}건이 "
        "어느 정도 차이로 선정되었는지 확인합니다.",
    )
    _render_score_compare_bar(scored)
    _render_official_check(scored)


def _render_official_check(scored: list[dict]) -> None:
    """코스 난이도의 외부 준거 대조 (국립공원공단 등급제)

    tools/build_official_ref.py가 만든 대조표가 있고 이 산의 코스가 공단
    탐방로와 선형 매칭된 경우에만 표기. 공원 권역 밖 산에서는 아무것도
    그리지 않음 (값이 도착하면 코드 수정 없이 표기가 붙는 구조)
    """
    rows = []
    for course in scored:
        official = course_ref.official_of(course)
        if official:
            rows.append((course, official))
    if not rows:
        return
    meta = course_ref.official_meta()
    corr = meta.get("spearman_score_vs_hard4")
    matched_count = meta.get("matched_count")
    note = (
        "국립공원공단 탐방로 등급제(경사도 0.286, 거리 0.196, 암릉 0.193, 노면 0.169, "
        "소요시간 0.154 가중 합산) 공식 점수와 코스 선형을 25m 표본점으로 대조한 결과입니다. "
        "코스명 없이 선형만으로 매칭하므로 아이나비 코스명 부재와 무관합니다."
    )
    if corr is not None and matched_count:
        note += (
            f" 매칭 전체 {matched_count}건 기준 공식 점수와 험한 구간 비중의 "
            f"스피어만 상관 +{corr:.2f}."
        )
    _subsection("코스 난이도 외부 대조 (국립공원공단 등급제)", note)
    cards = []
    for course, official in rows:
        our_grade = int(course.get("difficulty") or official.get("our_grade") or 0)
        cards.append(_step_feat2_card(str(course.get("name", course["course_id"])), [
            ("공단 공식 점수", f"{official['official_score']:.2f} ({official['official_label']})"),
            ("우리 표기 난이도", f"{our_grade} ({spec.DIFFICULTY_LABELS.get(our_grade, '-')})"),
            ("선형 커버리지", f"{official['coverage']:.0%}"),
            ("공단 탐방로", ", ".join(official.get("knps_course_names") or []) or "-"),
        ]))
    st.markdown(f'<div class="feat2-grid">{"".join(cards)}</div>', unsafe_allow_html=True)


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
