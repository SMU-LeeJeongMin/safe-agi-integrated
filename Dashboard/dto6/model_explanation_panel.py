# DTO-6 [4] Model Explanation Panel
# 상단 추천 결과 카드, 적합도 산출 단계, 코스별 적합도 비교를 표기
# 가중치는 DTO-4 등반 이력 학습 전 규칙 기반 초기값이며 학습 대기 상태로 명시
# 공단 등급제 대조는 [3] official_check_panel로 분리함

from __future__ import annotations

from html import escape
import plotly.graph_objects as go
import streamlit as st

from components.panel_kit import render_panel_banner
from dto6 import course_ref, profile, spec
from components.panel_kit import render_subsection
from dto6.panel_common import RANK_COLORS_HEX, _subsection

# ── [4] Model Explanation Panel ───────────────────────────


def _render_top_pick_cards(scored: list[dict]) -> None:
    """추천 결과 요약 카드. 1순위는 진초록 강조, 2순위는 연초록

    실시간 모니터링 위험 점수 카드(model3-card)와 동일 규격
    """
    picks = spec.top_courses(scored)
    if not picks:
        return
    cards = []
    for rank, course in enumerate(picks, start=1):
        highlight = " highlight" if rank == 1 else ""
        desc = (
            f"적합도 {course['score']:.2f}, 거리 {int(course['distance_m']):,} m, "
            f"예상 소요 {int(course['est_min'])}분, 난이도 {int(course['difficulty'])} "
            f"({spec.DIFFICULTY_LABELS.get(int(course['difficulty']), '-')})"
        )
        cards.append(
            f'<div class="model3-card{highlight}">'
            f'<div class="model3-name">{rank}순위 추천</div>'
            f'<div class="model3-value text">{escape(str(course["name"]))}</div>'
            f'<div class="model3-desc">{escape(desc)}</div>'
            '</div>'
        )
    _subsection(
        "추천 결과",
        f"이 산의 코스 {len(scored)}건 중 적합도 상위 {len(picks)}건입니다. "
        "아래 단계가 이 순위를 만든 과정입니다.",
        first=True,
    )
    st.markdown(
        f'<div class="model3-grid" style="grid-template-columns: repeat({len(cards)}, minmax(0, 1fr));">'
        + "".join(cards) + '</div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)


# 열 머리글 i에 표기하는 계산식
_ITEM_FORMULAS = {
    "fit_load": (
        f"exp(-(부하비율 - {spec.LOAD_TARGET_RATIO:.2f})² / (2 × {spec.LOAD_SIGMA:.2f}²)). "
        "부하비율 = 코스 환산 부하 ÷ 소화 가능 부하"
    ),
    "fit_terrain": (
        "0.5 × (1 - |코스 난이도 - 선호 난이도| / 4) + 0.5 × 경사 여유. "
        "경사 여유 = 평균 경사가 허용 경사 이내면 1, 초과하면 초과분만큼 감점"
    ),
    "fit_time": (
        "예상 소요가 확보 시간 이내면 0.55 + 0.45 × (예상 소요 ÷ 확보 시간), "
        "초과하면 1 - 2 × 초과율"
    ),
    "popularity": "(코스 인기도 - 전체 p5) ÷ (전체 p95 - 전체 p5). 0~1로 절단",
}

_SCORE_FORMULA = " + ".join(
    f"{spec.SCORE_WEIGHTS[key]:.2f} × {spec.SCORE_ITEM_LABELS[key]}"
    for key in spec.SCORE_WEIGHTS
) + (
    ". 응답 score는 추천 순위와 크기 순서가 항상 일치하도록 상한 보정을 적용한 값 "
    "(앱이 score로 재정렬해도 순위가 유지되게 하는 처리)"
)


def _rank_reason(course: dict, user: profile.UserProfile,
                 group_position: int, group_size: int) -> str:
    """순위 사유 문장. 정렬 축(안전 여유, 선호 차, 그룹 내 종합 점수)의 판정값에서 생성"""
    load_ratio = course["load_km"] / max(1.0, user.load_capacity_km)
    time_ratio = course["est_min"] / max(1.0, user.available_min)
    over = int(course["difficulty"]) - float(user.pref_difficulty)
    gap = abs(over)
    # 경력별 안전 여유 폭 (spec.safety_bounds와 동일 판정)
    load_lim, time_lim, gap_allow = spec.safety_bounds(user)

    causes = []
    if load_ratio > load_lim:
        causes.append(f"코스 부하가 이 사용자가 감당해 온 수준의 {load_ratio:.1f}배"
                      f"(경력 기준 허용 {load_lim:.2f}배)")
    if time_ratio > time_lim:
        causes.append(f"예상 소요가 확보한 시간의 {time_ratio:.1f}배"
                      f"(경력 기준 허용 {time_lim:.1f}배)")
    if over > gap_allow:
        causes.append(f"난이도가 선호보다 {int(over)}등급 높은 급경사")
    sunset_remain = getattr(user, "sunset_remain_min", None)
    if sunset_remain is not None and course["est_min"] > sunset_remain:
        causes.append(
            f"예상 소요 {course['est_min']:.0f}분이 일몰까지 남은 {max(sunset_remain, 0):.0f}분을 넘어 야간 하산 위험"
        )

    if causes:
        head = f"{'이고 '.join(causes)}라서, 안전을 위해 추천 순위를 뒤로 내린 코스"
    elif gap <= spec.DIFF_GAP_BAND and gap >= 0.5:
        direction = "어려운" if over > 0 else "쉬운"
        head = (f"선호보다 {gap:.0f}등급 {direction} 코스이나 동급 밴드"
                f"(등급 차 {spec.DIFF_GAP_BAND} 이하) 안이라 종합 점수로 경쟁")
    elif gap < 0.5:
        head = "선호한 난이도와 꼭 맞는 코스"
    else:
        direction = "어려운" if over > 0 else "쉬운"
        head = f"선호보다 {gap:.0f}등급 {direction} 코스"

    parts = [head]
    if group_size > 1:
        parts.append(f"같은 조건의 후보 {group_size}개 중 종합 점수 {group_position + 1}위")
    density = spec.stairs_per_km(course)
    if getattr(user, "stairs_sensitive", False) and density > 0:
        parts.append(f"계단 밀도 km당 {density:.1f}개소 감점 반영")
    return ". ".join(parts)


def _render_score_matrix(scored: list[dict], user: profile.UserProfile) -> None:
    """코스 × 항목 점수 매트릭스와 순위 사유

    Streamlit 기본 표 스타일(회색 테두리)을 피하려고 table 태그 대신
    div 그리드로 그림. 머리글은 [3] 카드와 같은 연초록 알약, 몸통은
    선 없는 카드 하나. 항목별 최고값 칸만 진초록으로 강조
    """
    def group_key(c: dict):
        load_ratio = c["load_km"] / max(1.0, user.load_capacity_km)
        time_ratio = c["est_min"] / max(1.0, user.available_min)
        over = int(c["difficulty"]) - float(user.pref_difficulty)
        load_lim, time_lim, gap_allow = spec.safety_bounds(user)
        sunset_remain = getattr(user, "sunset_remain_min", None)
        unsafe = (load_ratio > load_lim
                  or time_ratio > time_lim
                  or over > gap_allow
                  or (sunset_remain is not None and c["est_min"] > sunset_remain))
        # 정렬과 동일하게 동급 밴드 적용 (spec.rank_courses의 gap 계산과 일치)
        return (unsafe, max(0.0, abs(over) - spec.DIFF_GAP_BAND))

    positions: dict[str, tuple[int, int]] = {}
    seen: dict[tuple, int] = {}
    for c in scored:
        key = group_key(c)
        seen[key] = seen.get(key, 0) + 1
        positions[str(c["course_id"])] = (seen[key] - 1, 0)
    totals = dict(seen)
    for c in scored:
        pos, _ = positions[str(c["course_id"])]
        positions[str(c["course_id"])] = (pos, totals[group_key(c)])

    item_keys = list(spec.SCORE_WEIGHTS)
    best_values = {key: max(round(c["items"][key], 2) for c in scored) for key in item_keys}

    columns = "52px 1.35fr 64px 1fr 1fr 1fr 1fr 78px 2.7fr"

    def tip_html(tooltip: str | None) -> str:
        if not tooltip:
            return ""
        return (
            ' <span class="dto1-tooltip" aria-label="설명 보기">i'
            f'<span class="dto1-tooltip-text">{escape(tooltip)}</span></span>'
        )

    def head(label: str, tooltip: str | None = None, align: str = "center") -> str:
        return (
            f'<div style="color:#2e6b35;'
            f'font-weight:800;padding:12px 10px;text-align:{align};'
            f'display:flex;align-items:center;justify-content:'
            f'{"flex-start" if align == "left" else "center"};gap:2px">'
            f'{escape(label)}{tip_html(tooltip)}</div>'
        )

    header_cells = (
        head("순위")
        + head("코스", align="left")
        + head("난이도")
        + "".join(head(spec.SCORE_ITEM_LABELS[key], _ITEM_FORMULAS.get(key))
                  for key in item_keys)
        + head("score", _SCORE_FORMULA)
        + head("순위 사유", "정렬 축(안전 여유, 선호 난이도 근접, 나머지 가중합)의 "
                          "판정값에서 자동 생성되는 문장", align="left")
    )

    cell_base = "padding:14px 10px;display:flex;align-items:center;justify-content:center"
    body_cells = ""
    for rank, c in enumerate(scored, start=1):
        pos, size = positions[str(c["course_id"])]
        item_html = ""
        for key in item_keys:
            value = round(c["items"][key], 2)
            if value >= best_values[key]:
                inner = (f'<span style="display:inline-block;min-width:56px;padding:6px 0;'
                         f'border-radius:9px;font-weight:800;text-align:center;'
                         f'background:#2e6b35;color:#ffffff">{value:.2f}</span>')
            else:
                inner = f'<span style="font-weight:600">{value:.2f}</span>'
            item_html += f'<div style="{cell_base}">{inner}</div>'
        body_cells += (
            f'<div style="{cell_base};font-weight:900;color:#2e6b35">{rank}</div>'
            f'<div style="{cell_base};justify-content:flex-start;font-weight:700;'
            f'white-space:nowrap">{escape(str(c["name"]))}</div>'
            f'<div style="{cell_base}">{int(c["difficulty"])}</div>'
            + item_html +
            f'<div style="{cell_base};font-weight:900;color:#2e6b35">{c["score"]:.2f}</div>'
            f'<div style="{cell_base};justify-content:flex-start;color:#1f2937;'
            f'font-size:1rem;font-weight:700;line-height:1.5;text-align:left">'
            f'{escape(_rank_reason(c, user, pos, size))}</div>'
        )

    st.markdown(
        (
            '<div style="background:#e9ecdf;border-radius:12px">'
            f'<div style="display:grid;grid-template-columns:{columns};'
            'column-gap:8px;align-items:stretch">'
            f'{header_cells}</div></div>'
            '<div style="background:#ffffff;border-radius:14px;margin-top:10px;'
            'padding:6px 0">'
            f'<div style="display:grid;grid-template-columns:{columns};'
            f'column-gap:8px;align-items:stretch">{body_cells}</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


def render_model_panel(scored: list[dict], user: profile.UserProfile) -> None:
    render_panel_banner(
        4,
        "Model Explanation Panel",
        "코스 feature와 개인 프로필을 항목 점수로 바꾼 뒤 가중합으로 적합도와 순위가 어떻게 계산되는지 보여주는 panel",
    )
    _render_top_pick_cards(scored)

    render_subsection("적합도 계산 단계")
    _render_score_matrix(scored, user)

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    _subsection(
        "코스별 적합도 비교",
        f"같은 산의 전체 코스를 추천 순위 순으로 늘어놓아 상위 {spec.RETURN_TOP_N}건이 "
        "어느 정도 차이로 선정되었는지 확인합니다.",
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
