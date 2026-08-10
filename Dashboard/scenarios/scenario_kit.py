# 시나리오 공용 패널 키트 — F1 패널 디자인을 그대로 따르는 범용 렌더러
# 각 시나리오 폴더의 panel 파일은 F1과 동일한 파일명, 동일한 시그니처를 유지하고
# 실제 렌더링은 이 키트에 ScenarioView 설정을 넘겨 수행 (디자인 단일화 목적)

from __future__ import annotations

import json
import uuid as uuid_module
from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from typing import Any, Callable

import pandas as pd
import plotly.express as px
import streamlit as st

from components.layout import render_risk_gauge
from components.panel_kit import (
    INFERENCE_SAVE_LABEL,
    model_detail_button_label,
    persona_card,
    render_contribution_card,
    render_contribution_section_header,
    render_detail_expander,
    render_input_bubbles,
    render_json_expander,
    render_location_map,
    render_offline_weight_explanation,
    render_panel_banner,
    render_saved_records,
    render_scenario_header,
    render_soft_notice,
    render_subsection,
    step_card,
    style_feature_fig,
)
from core import rulebook, trainset
from utils.explanation import format_id, format_profile, get_nested, to_float

# 등급 텍스트 색과 캡슐 톤 — F1 What-If 팔레트와 동일 계열 (tone 0~3 순서)
TONE_COLORS = ("#16734f", "#8a5900", "#a8571a", "#8f1010")
TONE_CHIPS = (
    ("#eaf8f0", "#c7ead5"),
    ("#fff4db", "#f1d19a"),
    ("#ffe8d3", "#f0c49a"),
    ("#ffe0e0", "#f2b6b6"),
)
# persona_card risk_tone 클래스 매핑용 표준 라벨 (tone index 순서)
TONE_STD_LABELS = ("정상", "주의", "경고", "위험")

# 현재 시점 표시 색 — F1 [1] 말풍선의 연한 초록과 통일
SELECTED_LINE_COLOR = "#a3b285"


@dataclass(frozen=True)
class WhatIfMetric:
    """What-If VS 게이지 지표 정의 (F1 METRICS 구조와 동일)"""

    label: str
    unit: str
    bounds: tuple[float, float]
    step: float
    column: str
    fmt: str


@dataclass
class ScenarioView:
    """시나리오 하나의 화면 구성 정의 (값 출처는 core.rulebook → scenario_pipeline)"""

    scenario_id: str
    eyebrow: str
    title: str
    summary_html: str
    grade_name: str                                   # 등급 캡슐 명칭 (위험 등급, 코스 판정 등)
    stages: list[tuple[str, str]]                     # (점수 컬럼, 설명)
    rep_description: str
    label_tone_index: dict[str, int]                  # 라벨 -> tone(0~3)
    input_groups: Callable[[pd.Series], list[tuple[str, list[tuple]]]]
    timeseries_tabs: list[tuple[str, list[tuple[str, str]]]]  # (탭 라벨, [(컬럼, y축 라벨)])
    feature_description: str
    feature_cards: Callable[[pd.Series], list[dict[str, str]]]
    build_reasons: Callable[[pd.Series, dict], list[dict[str, str]]]
    steps: Callable[[pd.Series, dict], list[dict[str, Any]]]
    contributions: Callable[[pd.Series, dict], list[dict[str, Any]]]
    whatif_metrics: list[WhatIfMetric]
    personas: Callable[[pd.Series], list[dict[str, Any]]]
    persona_flow: tuple[tuple[str, str, str], tuple[str, str, str]]  # (배지, 제목, 설명) 2장
    persona_metric_label: str
    dto5_quads: Callable[[pd.Series, dict], list[tuple[str, list[tuple], bool]]]
    save_signal_columns: list[str]
    summary_columns: list[str]
    banner_texts: dict[int, tuple[str, str]] = field(default_factory=dict)


# ── 공통 헬퍼 ──────────────────────────────────────────────


def fmt(value: Any, digits: int = 2, suffix: str = "") -> str:
    try:
        if value is None or pd.isna(value):
            return "-"
        return f"{float(value):.{digits}f}{suffix}"
    except Exception:
        return str(value)


def _tone_index(view: ScenarioView, label: str) -> int:
    return view.label_tone_index.get(str(label), 0)


def _label_chip(view: ScenarioView, label: str) -> str:
    tone = _tone_index(view, label)
    color = TONE_COLORS[min(tone, 3)]
    bg, _border = TONE_CHIPS[min(tone, 3)]
    return f'<span class="whatif-chip" style="color:{color}; background:{bg};">{escape(str(label))}</span>'


def _risk_block(dto5: dict) -> dict:
    risk = dto5.get("risk")
    return risk if isinstance(risk, dict) else {}


def _status_line(view: ScenarioView, rep: Any, label: Any) -> str:
    rep_text = fmt(rep, 4)
    return (
        '<div class="whatif-side-status">'
        f'대표 위험도 <span class="whatif-chip">{rep_text}</span>'
        f'&nbsp;{escape(view.grade_name)} {_label_chip(view, label)}'
        '</div>'
    )


def user_info_items(row: pd.Series) -> list[tuple]:
    """사용자 정보 말풍선 항목 (F1 [1]과 동일 구성)"""
    uuid_value = row.get("uuid")
    if (uuid_value is None or (isinstance(uuid_value, float) and pd.isna(uuid_value))) and row.get("persona_name") is not None:
        uuid_value = row.get("persona_name")
    age_group_value = row.get("age_group")
    if age_group_value is None or (isinstance(age_group_value, float) and pd.isna(age_group_value)):
        age_group_value = trainset.display_age_group(row.get("age"))
    uuid_display, uuid_tooltip = format_id(uuid_value)
    uuid_block = ("세션 ID", uuid_display, uuid_tooltip) if uuid_tooltip else ("세션 ID", uuid_display)
    return [
        uuid_block,
        ("연령대", format_profile(age_group_value)),
        ("성별", format_profile(row.get("gender"))),
    ]


def _reason_text(view: ScenarioView, row: pd.Series, dto5: dict) -> str:
    risk = _risk_block(dto5)
    header = f"{view.grade_name}은 '{risk.get('label', '-')}'입니다."
    lines = [f"{idx}. {item['reason']}" for idx, item in enumerate(view.build_reasons(row, dto5), start=1)]
    return header + "\n\n" + "\n".join(lines)


# ── [제목] 시나리오 요약 ──────────────────────────────────


def render_title(view: ScenarioView) -> None:
    render_scenario_header(
        eyebrow=view.eyebrow,
        title=view.title,
        summary_html=view.summary_html,
    )


# ── [1] DTO-1 Input Panel ─────────────────────────────────


def render_dto1(view: ScenarioView, row: pd.Series, features: pd.DataFrame | None, dto5_sequence: list[dict] | None) -> None:
    number, (title, description) = 1, view.banner_texts.get(
        1, ("DTO-1 Input Panel", "워치, GPS, 환경 데이터가 모델에 들어가기 전 어떤 값으로 들어왔는지 확인하는 panel")
    )
    render_panel_banner(number, title, description)

    groups = view.input_groups(row)
    render_input_bubbles(groups, time_text=None)

    detail_rows: list[dict[str, Any]] = []
    for group_title, items in groups:
        for item in items:
            detail_rows.append({"구분": group_title, "항목": str(item[0]), "값": str(item[1])})
    render_detail_expander(detail_rows)

    if features is not None and not features.empty:
        render_timeseries_section(view, row, features, dto5_sequence or [])


def render_timeseries_section(view: ScenarioView, row: pd.Series, features: pd.DataFrame, dto5_sequence: list[dict]) -> None:
    """시간 흐름 그래프 — F1 [1] 하단 섹션과 동일 구성 (분 index 축)"""
    render_subsection("시간별 데이터 흐름 그래프")

    n = len(features)
    graph_df = features.iloc[:n].copy()
    graph_df["ts_kst"] = (
        graph_df["minute_idx"] if "minute_idx" in graph_df.columns else pd.Series(range(n))
    )
    x_axis_label = "산행 경과(분)"

    label_n = min(n, len(dto5_sequence))
    graph_df["risk_representative"] = [
        get_nested(x, ["risk", "representative"], 0) for x in dto5_sequence[:label_n]
    ] + [None] * (n - label_n)

    minute = row.get("minute_idx")
    selected_ts = None if minute is None or pd.isna(minute) else int(minute)
    axis_title = f"현재 시점: {selected_ts}분차" if selected_ts is not None else x_axis_label

    def add_selected_line(fig):
        if selected_ts is not None:
            fig.add_vline(x=selected_ts, line_dash="dash", line_color=SELECTED_LINE_COLOR)
        fig.update_xaxes(title_text=axis_title, title_font=dict(color=SELECTED_LINE_COLOR))
        return style_feature_fig(fig)

    tab_labels = [tab for tab, _cols in view.timeseries_tabs] + ["위험도"]
    tabs = st.tabs(tab_labels)

    for tab, (_label, columns) in zip(tabs[:-1], view.timeseries_tabs):
        with tab:
            available = [(col, y_label) for col, y_label in columns if col in graph_df.columns]
            if not available:
                st.caption("해당 신호 컬럼이 학습셋에 없습니다.")
                continue
            containers = st.columns(len(available)) if len(available) > 1 else [st.container()]
            for container, (col, y_label) in zip(containers, available):
                with container:
                    fig = px.line(
                        graph_df,
                        x="ts_kst",
                        y=col,
                        title=f"시간별 {y_label} 변화",
                        labels={"ts_kst": x_axis_label, col: y_label},
                    )
                    st.plotly_chart(add_selected_line(fig), use_container_width=True)

    with tabs[-1]:
        fig_risk = px.line(
            graph_df,
            x="ts_kst",
            y="risk_representative",
            title="시간별 대표 위험도 변화",
            labels={"ts_kst": x_axis_label, "risk_representative": "대표 위험도"},
        )
        st.plotly_chart(add_selected_line(fig_risk), use_container_width=True)


# ── [2] Feature Engineering Panel ─────────────────────────


def render_feature_engineering(view: ScenarioView, row: pd.Series, features: pd.DataFrame, dto5_sequence: list[dict]) -> None:
    title, description = view.banner_texts.get(
        2, ("Feature Engineering Panel", "입력값을 모델이 판단할 수 있는 1분 단위 feature로 변환하는 과정을 보여주는 panel")
    )
    render_panel_banner(2, title, description)

    render_subsection(f"{view.scenario_id} 시나리오에 사용되는 대표 Feature", first=True)
    st.markdown(f'<div class="panel-description">{view.feature_description}</div>', unsafe_allow_html=True)

    cols_html: list[str] = []
    for card in view.feature_cards(row):
        desc = card.get("desc", "")
        tooltip_html = (
            '<span class="dto1-tooltip" aria-label="설명 보기">i'
            f'<span class="dto1-tooltip-text">{escape(desc)}</span>'
            '</span>'
            if desc
            else ""
        )
        calc = str(card.get("calc", "-"))
        value = str(card.get("value", "-"))
        calc_html = escape(calc) if calc.startswith("미산출") else f"{escape(calc)} = {escape(value)}"
        cols_html.append(
            '<div class="feat2-col">'
            f'<div class="feat2-head">{escape(card["feature"])}</div>'
            '<div class="feat2-body">'
            f'<div class="feat2-sub">{escape(card["title"])}{tooltip_html}</div>'
            f'<div class="feat2-text">{escape(value)}</div>'
            '<div class="feat2-sub">공식</div>'
            f'<div class="feat2-text">{escape(card.get("formula", "-"))}</div>'
            '<div class="feat2-sub">현재 시점 계산</div>'
            f'<div class="feat2-text">{calc_html}</div>'
            '</div>'
            '</div>'
        )
    st.markdown(f'<div class="feat2-grid">{"".join(cols_html)}</div>', unsafe_allow_html=True)

    st.markdown('<div class="feature-table-gap"></div>', unsafe_allow_html=True)
    with st.expander("전체 feature table 보기"):
        st.dataframe(features, use_container_width=True)


# ── [3] Model Explanation Panel ───────────────────────────


def render_model_explanation(view: ScenarioView, row: pd.Series, dto5: dict, explanation: dict[str, Any] | None = None) -> None:
    title, description = view.banner_texts.get(
        3, ("Model Explanation Panel", "변환된 feature를 기반으로 위험도와 등급이 어떻게 계산되는지 보여주는 panel")
    )
    render_panel_banner(3, title, description)

    risk = _risk_block(dto5)
    scores = risk.get("scores") if isinstance(risk.get("scores"), dict) else {}
    rep = to_float(risk.get("representative"))
    label = str(risk.get("label", "-"))

    # 모델 단계 카드 (점수 2종 + 대표값 강조)
    cards: list[str] = []
    for score_col, description_text in view.stages:
        value = to_float(scores.get(score_col))
        cards.append(
            '<div class="model3-card">'
            f'<div class="model3-name">{escape(score_col)}</div>'
            f'<div class="model3-value">{value:.4f}</div>'
            f'<div class="model3-desc">{escape(description_text)}</div>'
            '</div>'
        )
    cards.append(
        '<div class="model3-card highlight">'
        '<div class="model3-name">representative</div>'
        f'<div class="model3-value">{rep:.4f}</div>'
        f'<div class="model3-desc">{escape(view.rep_description)}</div>'
        '</div>'
    )
    st.markdown(
        f'<div class="model3-grid" style="grid-template-columns: repeat({len(cards)}, minmax(0, 1fr));">'
        + "".join(cards)
        + '</div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    render_subsection("위험 등급 그래프")
    zone_names = " , ".join(["정상"] + [name for _cut, name in rulebook.zones(view.scenario_id)])
    st.markdown(
        f'<div class="panel-description">대표 위험도가 {zone_names} 중 어느 등급 구간에 위치하는지 표시합니다.</div>',
        unsafe_allow_html=True,
    )
    render_risk_gauge(rep, zones=rulebook.zones(view.scenario_id))
    st.markdown('<div style="height:14px;"></div>', unsafe_allow_html=True)

    # 판단 근거 카드 — F1 [3]과 동일 구성 (등급 캡슐 + 근거 목록 + i 툴팁)
    reason_lines: list[str] = []
    for idx, item in enumerate(view.build_reasons(row, dto5), start=1):
        hint = item.get("hint")
        hint_html = escape(hint).replace("\n", "<br/>") if hint else ""
        tooltip_html = (
            '<span class="dto1-tooltip" aria-label="설명 보기" style="margin-left:6px;">i'
            f'<span class="dto1-tooltip-text">{hint_html}</span>'
            '</span>'
            if hint
            else ""
        )
        reason_lines.append(f'<div style="margin:4px 0;">{idx}. {escape(item["reason"])}{tooltip_html}</div>')
    trigger = risk.get("trigger")
    trigger_html = (
        f'&nbsp;Trigger <span class="whatif-chip">{escape(str(trigger))}</span>' if trigger else ""
    )
    st.markdown(
        (
            '<div class="safe-card">'
            '<div class="whatif-side-status" style="margin-bottom:14px;">'
            f'{escape(view.grade_name)} {_label_chip(view, label)}{trigger_html}'
            '</div>'
            '<b style="color:#2e6b35;">판단 근거</b>'
            f'<div class="safe-muted" style="margin-top:4px;">{"".join(reason_lines)}</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )

    st.markdown('<div class="model-section-gap"></div>', unsafe_allow_html=True)
    run_key = f"model_run_visible_{view.scenario_id}_{row.get('session_id')}_{row.get('minute_idx')}"
    if st.button(model_detail_button_label(view.scenario_id), type="primary"):
        st.session_state[run_key] = True

    if st.session_state.get(run_key):
        render_subsection("모델 계산 단계")
        steps = view.steps(row, dto5)
        columns = st.columns(len(steps))
        for column, step in zip(columns, steps):
            with column:
                st.markdown(
                    step_card(step["title"], step["summary"], step["value"], step["rows"]),
                    unsafe_allow_html=True,
                )
        st.markdown('<div class="model-after-steps-gap"></div>', unsafe_allow_html=True)
        render_contribution_section_header()
        contribution_cards = view.contributions(row, dto5)
        columns = st.columns(len(contribution_cards))
        for column, card in zip(columns, contribution_cards):
            with column:
                render_contribution_card(
                    card["title"],
                    card["subtitle"],
                    card["items"],
                    bottom_label=card.get("bottom_label", "가중치 출처"),
                    bottom_text=card.get("bottom_text", "scenario_pipeline params 정의값"),
                )
        st.markdown('<div style="height:16px;"></div>', unsafe_allow_html=True)
        render_offline_weight_explanation(explanation, scenario_id=view.scenario_id)
    else:
        render_soft_notice("버튼을 누르면 점수 계산 단계와 항목별 기여도 분해, 학습 가중치 근거를 확인할 수 있습니다.")


# ── [4] What-If Simulating Panel ──────────────────────────


def _pct(value: float, lo: float, hi: float) -> float:
    if hi <= lo:
        return 0.0
    return max(0.0, min(1.0, (value - lo) / (hi - lo))) * 100


def render_whatif(view: ScenarioView, row: pd.Series, dto5: dict) -> None:
    title, description = view.banner_texts.get(
        4, ("What-If Simulating Panel", "입력값을 바꿨을 때 규칙 오라클 판정이 어떻게 달라지는지 확인하는 panel")
    )
    render_panel_banner(4, title, description)

    metrics = view.whatif_metrics
    current = {m.column: to_float(row.get(m.column), default=m.bounds[0]) for m in metrics}
    risk = _risk_block(dto5)
    current_rep = risk.get("representative")
    current_label = risk.get("label", "-")

    prefix = f"whatif_{view.scenario_id}"
    for m in metrics:
        clipped = min(max(float(current[m.column]), m.bounds[0]), m.bounds[1])
        st.session_state.setdefault(f"{prefix}::{m.column}", clipped)
    changed = {m.column: float(st.session_state[f"{prefix}::{m.column}"]) for m in metrics}

    # 규칙 오라클 재현 판정 (core.rulebook — 공식과 상수는 scenario_pipeline 단일 출처)
    whatif_result = rulebook.judge(view.scenario_id, row, overrides=changed)

    _hlab_l, head_l, _hgap, _hlab_r, head_r = st.columns(
        [0.26, 1.49, 0.12, 0.26, 1.49], vertical_alignment="top"
    )
    with head_l:
        st.markdown('<div class="whatif-side-title">현재 입력값</div>', unsafe_allow_html=True)
        st.markdown(_status_line(view, current_rep, current_label), unsafe_allow_html=True)
    with head_r:
        st.markdown('<div class="whatif-side-title">시뮬레이션 입력값</div>', unsafe_allow_html=True)
        st.markdown(_status_line(view, whatif_result["representative"], whatif_result["label"]), unsafe_allow_html=True)

    # 오른쪽 게이지 시각 주입 — F1 What-If와 동일한 색과 채움 방식
    gauge_styles = []
    for m in metrics:
        pct = _pct(changed[m.column], m.bounds[0], m.bounds[1])
        gauge_styles.append(
            f'.st-key-wfbar_{view.scenario_id}_{m.column} div[data-baseweb="slider"] > div:first-child::before {{'
            'content:""; position:absolute; left:2px; right:2px; top:calc(50% + 10px);'
            'transform:translateY(-50%); height:26px; border-radius:999px; z-index:0;'
            f'background: linear-gradient(to right, #c9d4bb 0 {pct:.1f}%, #ecefe2 {pct:.1f}% 100%);'
            '}'
        )
    st.markdown("<style>" + "".join(gauge_styles) + "</style>", unsafe_allow_html=True)

    for m in metrics:
        cur_val = min(max(float(current[m.column]), m.bounds[0]), m.bounds[1])
        new_val = changed[m.column]
        cur_pct = _pct(cur_val, m.bounds[0], m.bounds[1])
        unit_suffix = f" {m.unit}" if m.unit else ""

        lab_l, bar_l, v_l, _gap, lab_r, bar_r, v_r = st.columns(
            [0.26, 1.15, 0.34, 0.12, 0.26, 1.15, 0.34], vertical_alignment="center"
        )
        with lab_l:
            st.markdown(f'<div class="whatif-metric-label gray">{m.label}</div>', unsafe_allow_html=True)
        with bar_l:
            st.markdown(
                (
                    '<div class="whatif-track gray">'
                    f'<div class="whatif-fill gray" style="width:{cur_pct:.1f}%;"></div>'
                    '</div>'
                ),
                unsafe_allow_html=True,
            )
        with v_l:
            st.markdown(
                f'<div class="whatif-bar-value">{m.fmt.format(cur_val)}{unit_suffix}</div>',
                unsafe_allow_html=True,
            )
        with lab_r:
            st.markdown(f'<div class="whatif-metric-label">{m.label}</div>', unsafe_allow_html=True)
        with bar_r:
            with st.container(key=f"wfbar_{view.scenario_id}_{m.column}"):
                st.slider(
                    m.label,
                    min_value=m.bounds[0],
                    max_value=m.bounds[1],
                    step=m.step,
                    key=f"{prefix}::{m.column}",
                    label_visibility="collapsed",
                )
        with v_r:
            st.markdown(
                f'<div class="whatif-bar-value">{m.fmt.format(new_val)}{unit_suffix}</div>',
                unsafe_allow_html=True,
            )

    changes_text = ", ".join(
        f"{m.label} {m.fmt.format(min(max(float(current[m.column]), m.bounds[0]), m.bounds[1]))}→{m.fmt.format(changed[m.column])}"
        for m in metrics
    )
    whatif_reason = f"What-If 재판정: {changes_text}"

    st.markdown('<div style="height:20px;"></div>', unsafe_allow_html=True)
    render_subsection("What-If 결과 저장")
    if st.button("이 What-If 결과를 InferenceResult로 저장", key=f"{prefix}_save"):
        whatif_row = row.copy()
        for m in metrics:
            whatif_row[m.column] = changed[m.column]
        whatif_dto5 = {
            "risk": {
                "scores": whatif_result["scores"],
                "representative": whatif_result["representative"],
                "level": whatif_result["level"],
                "label": whatif_result["label"],
                "source": "rule_oracle_whatif",
            },
            "alerts": [],
        }
        record = flatten_for_save(view, whatif_row, whatif_dto5, whatif_reason, source="whatif")
        save_inference_result(view, record)
        st.success("What-If 결과를 InferenceResult에 저장했습니다. [7] 패널에서 실제 결과(actual)와 비교할 수 있습니다.")


# ── [5] Meta Learning 개인화 Panel ────────────────────────


def render_personalization(view: ScenarioView, row: pd.Series, dto5: dict) -> None:
    title, description = view.banner_texts.get(
        5, ("Meta Learning 개인화 Panel", "개인 특성을 반영하면 같은 입력도 다르게 판단될 수 있음을 비교하는 panel")
    )
    render_panel_banner(5, title, description)

    (flow1_badge, flow1_title, flow1_desc), (flow2_badge, flow2_title, flow2_desc) = view.persona_flow
    render_subsection("개인화 전후 흐름", first=True)
    st.markdown(
        (
            '<div class="maml-flow">'
            '<div class="maml-flow-card">'
            f'<span>{escape(flow1_badge)}</span>'
            f'<b>{escape(flow1_title)}</b>'
            f'<p>{escape(flow1_desc)}</p>'
            '</div>'
            '<div class="maml-flow-arrow">→</div>'
            '<div class="maml-flow-card">'
            f'<span>{escape(flow2_badge)}</span>'
            f'<b>{escape(flow2_title)}</b>'
            f'<p>{escape(flow2_desc)}</p>'
            '</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )

    render_subsection("동일 시점 위험도 비교")
    st.markdown(
        '<div class="panel-description">아래 카드는 같은 현재 입력을 개인 특성만 바꿔 규칙 오라클로 다시 판정한 결과입니다.</div>',
        unsafe_allow_html=True,
    )

    personas = view.personas(row)
    columns = st.columns(len(personas))
    detail_rows: list[dict[str, Any]] = []
    for column, persona in zip(columns, personas):
        result = rulebook.judge(view.scenario_id, row, overrides=persona.get("overrides") or {})
        tone_idx = _tone_index(view, result["label"])
        std_label = TONE_STD_LABELS[min(tone_idx, 3)]
        from components.panel_kit import risk_tone

        with column:
            st.markdown(
                persona_card(
                    title=persona["title"],
                    subtitle=persona["subtitle"],
                    metrics=[
                        (view.persona_metric_label, persona["metric_value"]),
                        ("대표 점수", fmt(result["representative"], 4)),
                    ],
                    risk_pill_class=risk_tone(std_label),
                    risk_pill_text=f"{view.grade_name}: {result['label']}",
                    state_pill_text="규칙 오라클 재판정",
                    interpretation=persona["interpretation"],
                    tone=persona.get("tone", "neutral"),
                ),
                unsafe_allow_html=True,
            )
        detail_rows.append(
            {
                "비교 대상": persona["title"],
                view.persona_metric_label: persona["metric_value"],
                "대표 점수": fmt(result["representative"], 4),
                view.grade_name: result["label"],
            }
        )

    st.markdown('<div class="maml-detail-gap"></div>', unsafe_allow_html=True)
    with st.expander("개인화 계산 상세 보기"):
        st.dataframe(pd.DataFrame(detail_rows), use_container_width=True, hide_index=True)


# ── [6] DTO-5 Output Panel ────────────────────────────────

BUBBLE_COLOR = "#a3b285"


def _bubble_block(label: str, value: object, tooltip: str | None = None, wide: bool = False) -> str:
    if tooltip:
        wide_class = " dto1-tooltip-wide" if wide else ""
        label_html = (
            '<div class="dto1-label-row">'
            f'<div class="dto1-label">{label}</div>'
            f'<span class="dto1-tooltip{wide_class}" aria-label="설명 보기">i'
            f'<span class="dto1-tooltip-text">{tooltip}</span>'
            '</span>'
            '</div>'
        )
    else:
        label_html = f'<div class="dto1-label">{label}</div>'
    return f'<div class="dto1-block">{label_html}<div class="dto1-value">{value}</div></div>'


def _quad_bubble(index: int, title: str, blocks_html: str, horizontal: bool = True) -> str:
    if horizontal:
        blocks_html = f'<div class="dto5-quad-row">{blocks_html}</div>'
    return (
        f'<div class="dto1-bubble dto5-quad-bubble" style="--bubble:{BUBBLE_COLOR};">'
        f'<div class="dto1-bubble-title">{title}</div>'
        f'{blocks_html}'
        '</div>'
    )


def render_dto5(view: ScenarioView, row: pd.Series, dto5: dict) -> None:
    title, description = view.banner_texts.get(
        6, ("DTO-5 Output Panel", "모델 판단 결과가 앱과 서버로 전달될 DTO-5 핵심 필드로 정리되는 과정을 보여주는 panel")
    )
    render_panel_banner(6, title, description)

    render_subsection("DTO-5 핵심 필드", first=True)
    quads_html: list[str] = []
    for index, (quad_title, blocks, horizontal) in enumerate(view.dto5_quads(row, dto5)):
        blocks_html = "".join(
            _bubble_block(
                block[0],
                block[1],
                block[2] if len(block) > 2 else None,
                block[3] if len(block) > 3 else False,
            )
            for block in blocks
        )
        quads_html.append(_quad_bubble(index, quad_title, blocks_html, horizontal))
    st.markdown('<div class="dto5-quad">' + "".join(quads_html) + '</div>', unsafe_allow_html=True)

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    render_json_expander(dto5, empty_text="정답 라벨 또는 Model DTO-5가 연결되면 JSON을 그대로 표시합니다.")

    user_lat = to_float(row.get("user_lat"), default=None)
    user_lon = to_float(row.get("user_lon"), default=None)
    if user_lat and user_lon:
        st.markdown('<div class="dto5-section-gap"></div>', unsafe_allow_html=True)
        render_subsection("현재 위치")
        render_location_map(
            points=[{"lat": user_lat, "lon": user_lon, "label": "현재 위치", "kind": "current"}],
            zoom=13.25,
            legend=[("dot-blue", "현재 위치")],
        )


# ── [7] InferenceResult 저장 Panel ────────────────────────


def _storage_key(view: ScenarioView) -> str:
    return f"{view.scenario_id.lower()}_inference_results"


def flatten_for_save(view: ScenarioView, row: pd.Series, dto5: dict, reason_text: str, source: str = "actual") -> dict:
    risk = _risk_block(dto5)
    scores = risk.get("scores") if isinstance(risk.get("scores"), dict) else {}
    record: dict[str, Any] = {
        "inference_id": str(uuid_module.uuid4()),
        "scenario": view.scenario_id,
        "source": source,
        "session_id": row.get("session_id"),
        "persona_name": row.get("persona_name"),
        "minute_idx": row.get("minute_idx"),
    }
    for column in view.save_signal_columns:
        record[column] = row.get(column)
    for score_col, value in scores.items():
        record[score_col] = value
    record.update(
        {
            "risk_representative": risk.get("representative"),
            "risk_level": risk.get("level"),
            "risk_label": risk.get("label"),
            "reason_text": reason_text,
            "dto5_json": json.dumps(dto5, ensure_ascii=False, default=str),
            "saved_at": datetime.now().isoformat(timespec="seconds"),
        }
    )
    return record


def save_inference_result(view: ScenarioView, record: dict) -> None:
    key = _storage_key(view)
    if key not in st.session_state:
        st.session_state[key] = []
    st.session_state[key].append(dict(record))


def render_inferenceresult(view: ScenarioView, row: pd.Series, dto5: dict, reason_text: str) -> None:
    title, description = view.banner_texts.get(
        7, ("InferenceResult 저장 Panel", "실제 분석 결과와 What-if 결과를 저장해 이후 비교 및 검증할 수 있도록 기록하는 panel")
    )
    render_panel_banner(7, title, description)

    render_soft_notice(
        "현재 화면 세션에서 실제 결과와 What-If 결과를 비교하고 CSV로 내려받으며, DB 저장은 추후 서버 REST API로 연결합니다."
    )

    st.markdown('<div class="infer-save-gap"></div>', unsafe_allow_html=True)
    if st.button(INFERENCE_SAVE_LABEL, type="primary", key=f"{view.scenario_id}_infer_save"):
        record = flatten_for_save(view, row, dto5, reason_text)
        save_inference_result(view, record)
        st.success("현재 시점의 InferenceResult를 화면 세션에 저장했습니다.")

    records = st.session_state.get(_storage_key(view), [])
    if not records:
        st.caption("아직 저장된 InferenceResult가 없습니다.")
        return

    render_saved_records(
        pd.DataFrame(records),
        summary_columns=view.summary_columns,
        file_prefix=f"{view.scenario_id.lower()}_inference_results",
        records=records,
        source_caption="source: actual은 실제 선택 시점 결과, whatif는 What-If Simulating 재분석 결과입니다.",
    )


# ── 페이지 공통 흐름 (F1 page.py와 동일 구성) ──────────────


def render_page(view: ScenarioView, payload, render_title_panel: Callable[[], None], panels: dict[str, Callable]) -> None:
    """F1 page.py의 앵커 순서와 간격을 그대로 따르는 공통 페이지 렌더러"""
    from components.sidebar import render_sidebar, render_sidebar_topbar
    from scenarios.common import (
        render_anchor,
        render_back_buttons,
        render_payload_messages,
        render_source_waiting_card,
        render_trainset_picker,
    )

    render_sidebar_topbar(f"?page=dashboard&scenario={view.scenario_id}")
    payload = render_trainset_picker(payload, view.scenario_id)

    selected_idx = render_sidebar(payload.features, payload.dto5_sequence, scenario_code=view.scenario_id)

    render_back_buttons()
    render_payload_messages(payload)

    if payload.item_count <= 0:
        render_anchor("dashboard-top")
        render_title_panel()
        render_source_waiting_card(payload, view.scenario_id)
        return

    row = payload.row_at(selected_idx)
    dto5 = payload.dto5_at(selected_idx)
    reason_text = _reason_text(view, row, dto5)

    render_anchor("dashboard-top")
    render_title_panel()
    st.markdown('<div style="height:44px;"></div>', unsafe_allow_html=True)

    render_anchor("dto1-input-panel")
    panels["dto1"](row, payload.features, payload.dto5_sequence)

    render_anchor("feature-engineering-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    panels["feature"](row, payload.features, payload.dto5_sequence)

    render_anchor("model-explanation-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    panels["model"](row, dto5, reason_text, explanation=payload.explanation)

    render_anchor("whatif-simulating-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    panels["whatif"](row, dto5)

    render_anchor("maml-personalization-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    panels["personalization"](row, dto5)

    render_anchor("dto5-output-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    panels["dto5"](row, dto5, reason_text)

    render_anchor("inferenceresult-save-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    panels["inference"](row, dto5, reason_text)
