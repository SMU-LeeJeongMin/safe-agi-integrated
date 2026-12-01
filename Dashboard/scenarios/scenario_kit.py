# 시나리오 공용 패널 키트 — F1 패널 디자인을 그대로 따르는 범용 렌더러
# 각 시나리오 폴더의 panel 파일은 F1과 동일한 파일명, 동일한 시그니처를 유지하고
# 실제 렌더링은 이 키트에 ScenarioView 설정을 넘겨 수행 (디자인 단일화 목적)

from __future__ import annotations

import json
import math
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
    persona_card,
    render_detail_expander,
    render_input_bubbles,
    render_adaptation_mockup,
    render_json_expander,
    render_location_map,
    render_panel_banner,
    render_saved_records,
    render_scenario_header,
    render_soft_notice,
    render_subsection,
    render_training_progress_mockup,
    step_card,
    style_feature_fig,
)
from core import rulebook, trainset
from scenarios import peer_ref
from utils.explanation import format_id, format_profile, get_nested, to_float

# 등급 텍스트 색과 캡슐 톤 — F1 What-If 팔레트와 동일 계열 (tone 0~3 순서)
# 등급 캡슐 색 = 위험 등급 그래프와 동일 (배경 = 구간색, 글씨 = 마커 글씨색)
TONE_COLORS = ("#16734f", "#8a5900", "#a8571a", "#7a1f1f")
TONE_CHIPS = (
    ("#ddeee6", "#ddeee6"),
    ("#fbecc4", "#fbecc4"),
    ("#f9dcbc", "#f9dcbc"),
    ("#eda6a6", "#eda6a6"),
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


@dataclass(frozen=True)
class MapTarget:
    """[6] 지도에 시나리오별로 표시할 대상 정의.

    파이프라인은 대상까지의 거리만 제공하고 대상 좌표는 주지 않는다.
    따라서 지점 마커를 임의 좌표로 찍지 않고, 현재 위치를 중심으로
    실거리를 반지름으로 하는 원을 그려 "대상은 이 원 위 어딘가"로 표기한다.

    label           대상 명칭 (소제목, 범례, 설명 문구 공용)
    radius_column   현재 위치에서 대상까지의 실거리 컬럼. None이면 원 미표시
    pending_note    거리 또는 좌표 미수신 사유 (radius_column이 None일 때 안내)
    """

    label: str
    radius_column: str | None = None
    pending_note: str | None = None
    # 실측 앵커 대조 종류
    #   hazard     위험 POI (A1)           data/hazard_poi.json
    #   cluster    사고 클러스터 중심 (A5)  data/accident_cluster_anchor.json
    #   sighting   야생동물 출몰 POI (A2)   data/sighting_poi.json
    #   trailhead  들머리 POI (F3, F4)      data/trailhead_poi.json
    # Input 갱신(2026-08-23)으로 앵커가 실측 좌표가 되어, 파이프라인 거리와
    # 앵커 좌표를 대조해 거리가 일치하는 지점을 특정할 수 있게 됨.
    # None이거나 대조 실패 시 기존 원 표시로 동작
    anchor_kind: str | None = None
    # 앵커를 고르는 방법
    #   "distance"  파이프라인 거리와 직선거리가 일치하는 앵커 (기본)
    #   "nearest"   현재 위치에서 가장 가까운 앵커
    # 등산로를 따라 잰 거리(F3 descent_dist_m, F4 remaining_dist_m)는 직선거리보다
    # 길어서 "distance" 대조가 구조적으로 실패함. 그 경우 기준점 자체는 하나로
    # 정해져 있으므로(descent_ref = 실측 들머리) 최근접으로 찍고, 원의 반지름이
    # 등산로 거리라는 것을 문구로 밝힘
    anchor_match: str = "distance"
    # 대상 좌표를 파이프라인 거리 없이 직접 구할 수 있는 경우
    #   "shelter"  core.trainset.nearest_shelter (규격 5.6 F2, F1)
    # radius_column 이 없어도 지점을 찍을 수 있으므로 pending 안내를 대체함
    point_source: str | None = None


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
    # [2] 하단 설명 카드 — (row) -> 스토리 dict (없으면 카드 미표시)
    story: Callable[[pd.Series], dict[str, Any]] | None = None
    # [6] 지도 대상 — 시나리오가 알려야 할 지점 (없으면 현재 위치만 표시)
    map_target: MapTarget | None = None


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
        1, ("DTO-1 Input Panel", "산에 있는 사람의 워치와 GPS, 주변 환경에서 방금 들어온 값 (심박, 위치, 걸음 등)")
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
                    legend_html, note = _decorate_series_fig(view, col, fig, graph_df, row,
                                                             dto5_sequence)
                    st.plotly_chart(add_selected_line(fig), use_container_width=True)
                    if legend_html:
                        # 띠 이름과 거리는 그래프 안 글씨 대신 그래프 바로 아래 범례로 표기
                        #   (좁은 띠에서는 글씨가 띠 밖으로 삐져나와 축 숫자와 겹침)
                        st.markdown(legend_html, unsafe_allow_html=True)
                    if note:
                        st.markdown(f'<div class="series-band-note">{escape(note)}</div>',
                                    unsafe_allow_html=True)

    with tabs[-1]:
        fig_risk = px.line(
            graph_df,
            x="ts_kst",
            y="risk_representative",
            title="시간별 대표 위험도 변화",
            labels={"ts_kst": x_axis_label, "risk_representative": "대표 위험도"},
        )
        st.plotly_chart(add_selected_line(fig_risk), use_container_width=True)


# 그래프 알림 단계 띠 색 (주의, 경고, 위험). 등급 캡슐 색(TONE_CHIPS)과 같은 계열
_BAND_FILL = {1: "#fbecc4", 2: "#f9dcbc", 3: "#eda6a6"}


def _distance_bands(scenario_id: str, row: pd.Series, column: str,
                    max_m: float, step_m: float = 1.0) -> list[tuple[float, float, int]]:
    """거리 축 알림 단계 띠 (시작 m, 끝 m, 단계)

    거리만 바꿔 가며 판정 규칙(rulebook.judge)을 그대로 돌려 단계가 바뀌는 거리를 찾음.
    거리 기준을 화면에 따로 적어 두지 않으므로 규칙이나 컷오프가 바뀌면 띠도 따라감.
    나머지 입력(사고 밀도, 심각도, 경사 등)은 지금 보고 있는 시점의 값을 씀
    """
    bands: list[tuple[float, float, int]] = []
    current_level, start = None, 0.0
    d = 0.0
    while d <= max_m + 1e-9:
        try:
            level = int(rulebook.judge(scenario_id, row, {column: float(d)})["level"])
        except Exception:
            return []
        if level != current_level:
            if current_level is not None and current_level > 0:
                bands.append((start, d, current_level))
            current_level, start = level, d
        d += step_m
    if current_level is not None and current_level > 0:
        bands.append((start, max_m, current_level))
    return bands


# 거리 띠를 그리는 (시나리오, 거리 컬럼) → (바깥 경계 상수 이름, 대상 이름, 단계가 달라지는 요인)
_DISTANCE_BAND_SPECS = {
    ("A1", "dist_to_hazard_m"): ("R_OUTER", "위험 지점", "이탈 거리, 경사, 접근 여부 등 다른 값"),
    ("A2", "dist_to_sighting_m"): ("R_SIGHT_OUTER", "출몰 지점", "동물 위험 등급, 출몰 후 지난 시간, 시간대 등 다른 값"),
    ("A5", "dist_to_accident_cluster_m"): ("R_CLUSTER_OUTER", "사고 다발 구역",
                                           "그 구역의 사고 밀도"),
}


def _decorate_series_fig(view: "ScenarioView", column: str, fig, graph_df: pd.DataFrame,
                         row: pd.Series, dto5_sequence: list[dict]) -> tuple[str, str]:
    """시간별 그래프에 알림 단계 띠와 구간 음영을 얹음. (그래프 위 범례 HTML, 그래프 아래 안내 문구) 반환

    거리 그래프(A1 위험 지점, A2 출몰 지점, A5 사고 지점): 거리 구간을 주의, 경고, 위험
      띠로 칠함 (1027 보고서 피드백 7번, 12/1 A1, A2까지 확대)
    A5 사고 밀도와 심각도 그래프: 사고 다발 구역을 지나간 시간 구간을 음영 처리 (1차 수정 9번)
    """
    sid = str(getattr(view, "scenario_id", "") or "").upper()
    spec = _DISTANCE_BAND_SPECS.get((sid, column))
    if spec is not None:
        # 거리가 판정에 영향을 주는 범위는 근접 정규화 바깥 경계까지. 그 밖은 근접도가
        #   0으로 고정되어 거리로 단계가 바뀌지 않으므로 띠를 그리지 않음
        outer_param, what, depends = spec
        outer = float(getattr(rulebook.params(sid), outer_param, 300.0))
        # 4단계(A1 하드 룰)는 화면 등급이 위험(L3)으로 합쳐지므로 띠도 3단계로 묶음
        bands = []
        for y0, y1, level in _distance_bands(sid, row, column, outer, step_m=1.0):
            level = min(int(level), 3)
            if bands and bands[-1][2] == level and abs(bands[-1][1] - y0) < 1e-6:
                bands[-1] = (bands[-1][0], y1, level)
            else:
                bands.append((y0, y1, level))
        for y0, y1, level in bands:
            fig.add_hrect(
                y0=y0, y1=min(y1, outer), fillcolor=_BAND_FILL.get(level, "#fbecc4"),
                opacity=0.75, line_width=0, layer="below",
            )
        if not bands:
            return "", ""
        # 범례: 가까운 거리(위험)부터 차례로
        chips = "".join(
            '<span class="series-band-chip">'
            f'<i style="background:{_BAND_FILL.get(level, "#fbecc4")};"></i>'
            f'<b style="color:{TONE_COLORS[min(level, 3)]};">'
            f'{escape(rulebook.level_label(sid, level))} (L{level})</b> '
            f'{y0:,.0f} ~ {y1:,.0f} m</span>'
            for y0, y1, level in bands
        )
        legend_html = f'<div class="series-band-legend">{chips}</div>'
        minute = row.get("minute_idx")
        when = (f"지금 보고 있는 {int(minute)}분차" if minute is not None and pd.notna(minute)
                else "지금 보고 있는 시점")
        return legend_html, ("띠는 이 거리 안에 들어오면 앱 알림이 몇 단계로 가는지 보여 줍니다. "
                f"단계별 거리는 {depends}에 따라 달라지며, {when}의 값 기준입니다. "
                f"{outer:,.0f} m 밖은 {what}에서 멀어 거리로 단계가 바뀌지 않아 띠를 그리지 않았습니다.")
    if sid != "A5":
        return "", ""
    if column in ("accident_cluster_density", "accident_severity"):
        # 사고 다발 구역 통과 구간: 값이 0보다 큰 시간 (구역 안에서만 그 구역 값이 유지되고
        #   반경 밖에서는 0으로 처리되므로, 0보다 큰 구간이 곧 구역 통과 시간)
        minutes = list(graph_df["ts_kst"])
        values = list(pd.to_numeric(graph_df[column], errors="coerce").fillna(0.0))
        spans: list[tuple[float, float]] = []
        start = None
        for i, (minute, value) in enumerate(zip(minutes, values)):
            if value > 0 and start is None:
                start = minute
            if value <= 0 and start is not None:
                spans.append((float(start), float(minutes[i - 1])))
                start = None
        if start is not None and minutes:
            spans.append((float(start), float(minutes[-1])))
        for x0, x1 in spans:
            fig.add_vrect(x0=x0 - 0.5, x1=x1 + 0.5, fillcolor="#eda6a6", opacity=0.28,
                          line_width=0, layer="below",
                          annotation_text=f"사고 다발 구역 통과 {x0:.0f}~{x1:.0f}분",
                          annotation_position="top left",
                          annotation_font=dict(size=12, color="#7a1f1f"))
        if spans:
            outer = float(getattr(rulebook.params(sid), "R_CLUSTER_OUTER", 300.0))
            return "", (f"붉은 음영은 사고 다발 구역(사고가 몰린 곳 반경 {outer:,.0f} m) 안을 지나간 시간입니다. "
                    "구역 안에서는 그 구역의 값이 유지되고, 밖에서는 0으로 처리됩니다.")
        return "", ""
    return "", ""


# ── [2] 하단 설명 카드 (기여도 + 측정값과 판단 기준) ──

# 기여 막대 구간 색 (진한 순서)
# 기여도 막대 색: 실시간 모니터링 알림 로그 막대와 동일 계열
# (#2e6b35 알림 발송, #a3b285 평소 산행 + 중간 톤 #688e5d,
#  마지막은 #a3b285보다 살짝 연한 #c3cfa8 — 흰 배경에서도 보이는 밝기)
# 인접 색 구분은 색각 시뮬레이션 기준 ΔE 9.4 이상, 세그먼트 사이 2px 틈으로 보조
STORY_BAR_COLORS = ("#2e6b35", "#688e5d", "#a3b285", "#c3cfa8")


class ShareList(list):
    """기여 비중 목록. weight_fallback이 True면 점수 0으로 가중치 비중을 표시한 상태"""

    weight_fallback: bool = False


def story_shares(items: list[tuple[str, float, float]]) -> ShareList:
    """(이름, 가중치, 항값) 목록 -> (이름, 점유율) 목록.

    점유율 = 가중치×항값의 비중. 전 항이 0이면 가중치 비중으로 폴백
    (정상 구간에서도 막대가 구조를 보여주도록). 폴백 여부는
    반환 목록의 weight_fallback 속성으로 전달되어 카드 설명 문구가 분기됨.
    """
    contributions = [(name, weight * max(value, 0.0)) for name, weight, value in items]
    total = sum(amount for _name, amount in contributions)
    if total <= 0:
        total = sum(weight for _name, weight, _value in items) or 1.0
        shares = ShareList((name, weight / total) for name, weight, _value in items)
        shares.weight_fallback = True
        return shares
    return ShareList((name, amount / total) for name, amount in contributions)


def render_story_card(story: dict[str, Any], label: str, tone_index: int) -> None:
    """[2] 하단 설명 블록 렌더링.

    카드 상자 없이 패널 소제목(panel-subsection)과 설명 문구(panel-description)
    디자인을 그대로 사용해 두 섹션을 구성한다.
      1) 각 feature의 OO 점수 기여도 — 공식 분해 안내, 기여 막대, 범례, 결론 한 줄
      2) 측정값과 판단 기준 — 헤드라인, 값 항목, 판단 원리, 고정 규칙

    story 구성:
      headline      이유 섹션 헤드라인 HTML (story-hl 강조 포함 가능)
      items         [(HTML 문장, why 여부)]
      shares        [(이름, 점유율 0~1)] — 기여 막대와 범례
      score_name    점수 이름 (예: 위험 점수, 코스 부담 점수)
      badge         기여도 소제목 오른쪽 배지 문구 (예: "규칙 기준, 84분차")
      conclusion    기여도 막대의 결론 한 줄 (기여도 범례 아래)

    conclusion만 살린 경위 (2026-08-21)
      두 문장을 각 시나리오가 계산해 두고도 화면에 내보내지 않고 있었음. 기여도 막대를
      닫는 conclusion만 범례 아래에 붙임. extra(안전 우선 고정 규칙)는 상자로 넣었다가
      되돌림 — 값 목록 아래 상자가 하나 더 생기면 카드가 무거워지므로 표시하지 않음.
      story dict에는 그대로 남아 있어 필요할 때 다시 꺼낼 수 있음
    """
    del label, tone_index

    # 문장을 span 하나로 감싼다 — story-item이 flex라 굵은 글씨(<b>)가
    # 별도 flex 항목으로 쪼개져 줄바꿈이 어색해지는 문제 방지
    item_lines = "".join(
        f'<div class="story-item{" why" if is_why else ""}"><span>{text}</span></div>'
        for text, is_why in story.get("items", [])
    )
    # 기여 0%인 축은 막대에서 생략하고 범례에서는 흐리게 남긴다
    # (막대에 폭 0 세그먼트를 그리면 색만 어른거려 오해를 준다)
    # 세그먼트 안에 비중 %를 표기 (7% 미만 좁은 구간은 겹침 방지를 위해 생략)
    segments = "".join(
        (
            f'<span style="width:{share * 100:.1f}%; background:{STORY_BAR_COLORS[min(i, 3)]}; color:#ffffff;">'
            + (f'{share * 100:.0f}%' if share >= 0.07 else "")
            + '</span>'
        )
        for i, (_name, share) in enumerate(story.get("shares", []))
        if share >= 0.005
    )
    # 범례는 이름만 표기 (비중 %는 그래프 세그먼트 안에 표시)
    legend = "".join(
        (
            f'<span><i style="background:{STORY_BAR_COLORS[min(i, 3)]};"></i>{escape(name)}</span>'
            if share >= 0.005
            else f'<span style="opacity:0.55;"><i style="background:#d5dbc9;"></i>{escape(name)}</span>'
        )
        for i, (name, share) in enumerate(story.get("shares", []))
    )
    # 어떤 점수인지 시나리오가 지정한 이름으로 표기 (예: 위험 점수, 코스 부담 점수)
    score_name = str(story.get("score_name", "위험 점수"))
    # 기여도 막대 아래 결론 한 줄("가장 큰 몫은 ...")은 막대와 점수 표기가
    # 같은 정보를 이미 담고 있어 중복이라 표기하지 않음 (2026-08-23)
    # 시나리오별 conclusion 문자열 자체는 유지 — 되살릴 때 이 줄만 복원
    conclusion_html = ""
    st.markdown(
        (
            '<div class="panel-subsection story-subsection">'
            f'<span>각 Feature의 {score_name} 기여도</span>'
            f'<span class="story-badge">{escape(str(story.get("badge", "규칙 기준")))}</span>'
            '</div>'
            '<div class="panel-description">현재 scenario_pipeline에 확정된 판정 공식을 분해해 각 feature가 model 점수에 얼마나 기여했는지 비율을 보여줍니다.</div>'
            f'<div class="story-wbar">{segments}</div>'
            f'<div class="story-legend">{legend}</div>'
            f'{conclusion_html}'
            '<div class="panel-subsection story-subsection"><span>측정값과 판단 기준</span></div>'
            '<div class="panel-description">선택한 시점의 측정값이 무엇이고, 이 시나리오가 그 값을 어떤 기준으로 읽는지 설명합니다.</div>'
            f'<div class="story-head">{story.get("headline", "")}</div>'
            f'{item_lines}'
        ),
        unsafe_allow_html=True,
    )


# ── [2] Feature Engineering Panel ─────────────────────────


def render_feature_engineering(view: ScenarioView, row: pd.Series, features: pd.DataFrame, dto5_sequence: list[dict]) -> None:
    title, description = view.banner_texts.get(
        2, ("Feature Engineering Panel", '들어온 값을 "위험 지점까지 31 m", "평소보다 심박 20% 높음"처럼 바로 판단할 수 있는 숫자로 바꾸는 단계')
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

    # 설명 카드 — 기여도와 측정값과 판단 기준 (전체 테이블보다 위)
    if view.story is not None:
        story = view.story(row)
        render_story_card(story, story.get("label", "-"), _tone_index(view, story.get("label", "-")))

    st.markdown('<div class="feature-table-gap"></div>', unsafe_allow_html=True)
    with st.expander("전체 feature table 보기"):
        st.dataframe(features, use_container_width=True)


# ── [3] Model Explanation Panel ───────────────────────────


# ── [3] 규칙 기반 판정 설명 (LLM 미사용) ──────────────────
#
# 값에서 문장을 유도하므로 데이터가 바뀌면 문장도 따라 바뀐다.
# LLM API를 쓰지 않는 이유
#   폐쇄망에서 외부 호출이 막히고, 같은 입력에 다른 문장이 나오면 회귀 검증이 불가능함
#   판정 근거를 설명하는 문장은 규칙으로 충분히 유도되며 그 편이 재현 가능함
#
# 문장 구성
#   1) 지금 등급이 무엇이고 대표 점수가 컷오프 대비 어디인지
#   2) 무엇이 점수를 밀어올렸는지 (기여도 1위와 2위)
#   3) 무엇이 얼마나 달라지면 등급이 바뀌는지 (What-If 지표를 역산)

_NARRATIVE_STEPS = 24        # 역산 이분 탐색 횟수


def _has_final(word: str) -> bool | None:
    """마지막 글자에 받침이 있는지 (한글이 아니면 None)"""
    if not word:
        return None
    char = word[-1]
    if not ("가" <= char <= "힣"):
        return None
    return (ord(char) - 0xAC00) % 28 != 0


def _subject_particle(word: str) -> str:
    """주격 조사 (받침 있으면 이, 없으면 가). 한글이 아니면 가"""
    final = _has_final(word)
    return "이" if final else "가"


def _to_particle(word: str) -> str:
    """방향 조사 (받침 있으면 으로, 없거나 ㄹ 받침이면 로)"""
    if not word:
        return "로"
    char = word[-1]
    if not ("가" <= char <= "힣"):
        return "로"
    jong = (ord(char) - 0xAC00) % 28
    return "로" if jong in (0, 8) else "으로"
_NARRATIVE_ENV_COLUMNS = (
    ("heat_index", "체감 온도", "도", 28.0, "더위 부담이 있는"),
    ("hour_of_day", "현재 시각", "시", None, None),
)


def _level_of(scenario_id: str, row: pd.Series, overrides: dict[str, float] | None = None) -> int:
    try:
        return int(rulebook.judge(scenario_id, row, overrides or {})["level"])
    except Exception:
        return -1


# 판정 규칙 접근 훅
#
# 통합 시나리오 8종은 rulebook(= Input params 모듈 단일 출처)이 판정을 재현한다.
# F1은 전용 params 모듈이 없고 Dashboard/Model 쪽 재현 구현을 쓰므로
# 뷰가 자기 판정 함수를 들고 오면 그것을 쓰도록 한 곳에서 갈라놓는다
def _hook_zones(view) -> list[tuple[float, str]]:
    """(컷오프, 등급명) 목록"""
    fn = getattr(view, "zones_fn", None)
    if fn is not None:
        return list(fn())
    try:
        return rulebook.zones(view.scenario_id)
    except Exception:
        return []


def _hook_level(view, row: pd.Series, overrides: dict[str, float] | None = None) -> int:
    """해당 값 조합에서의 등급 정수 (판정 불가면 -1)"""
    fn = getattr(view, "level_fn", None)
    if fn is not None:
        try:
            return int(fn(row, overrides or {}))
        except Exception:
            return -1
    return _level_of(view.scenario_id, row, overrides)


def _hook_level_label(view, level: int) -> str:
    """등급 정수의 표시 이름"""
    fn = getattr(view, "level_label_fn", None)
    if fn is not None:
        try:
            return str(fn(int(level)))
        except Exception:
            return "-"
    try:
        return rulebook.level_label(view.scenario_id, level)
    except Exception:
        return "-"


def _lever_threshold(view: ScenarioView, row: pd.Series, metric: WhatIfMetric,
                     base_level: int) -> tuple[float, int] | None:
    """이 지표를 어디까지 움직이면 등급이 달라지는지 역산

    반환: (임계값, 바뀐 등급). 범위 안에서 등급이 바뀌지 않으면 None
    """
    current = to_float(row.get(metric.column), default=None)
    if current is None:
        return None
    low, high = float(metric.bounds[0]), float(metric.bounds[1])
    for endpoint in (low, high):
        end_level = _hook_level(view, row, {metric.column: endpoint})
        if end_level < 0 or end_level == base_level:
            continue
        # 현재값과 끝점 사이에서 등급이 바뀌는 지점을 찾는다
        near, far = current, endpoint
        for _ in range(_NARRATIVE_STEPS):
            mid = (near + far) / 2.0
            if _hook_level(view, row, {metric.column: mid}) == base_level:
                near = mid
            else:
                far = mid
        # 끝점 등급이 아니라 임계 직후 값의 등급을 쓴다 (중간 등급을 건너뛰지 않게)
        return round(far, 2), _hook_level(view, row, {metric.column: far})
    return None


def _judgement_narrative(view: ScenarioView, row: pd.Series, dto5: dict) -> list[str]:
    """규칙 기반 판정 설명 문장 목록 (HTML 허용, 값 유도)"""
    risk = _risk_block(dto5)
    rep = to_float(risk.get("representative"))
    label = str(risk.get("label", "-"))
    base_level = int(risk.get("level") or 0)
    zones = _hook_zones(view)
    lines: list[str] = []

    # 1) 등급과 컷오프 위치 (컷오프 목록이 없으면 만들지 않음)
    next_cut = next((cut for cut, _name in zones if rep < cut), None)
    if not zones:
        pass
    elif next_cut is not None:
        gap = next_cut - rep
        upper = next((name for cut, name in zones if cut == next_cut), "다음 등급")
        # 숫자 뒤 조사는 읽는 방식에 따라 로/으로가 갈려 쉼표로 끊음
        lines.append(
            f'지금은 <b>{escape(label)}</b> 등급입니다. 위험 점수 <b>{rep:.2f}</b>, '
            f'{escape(upper)} 기준({next_cut:.2f})까지 <b>{gap:.2f}</b> 남았습니다.'
        )
    else:
        top_cut = zones[-1][0] if zones else 0.0
        lines.append(
            f'지금은 <b>{escape(label)}</b> 등급입니다. 위험 점수 <b>{rep:.2f}</b>, '
            f'가장 높은 기준({top_cut:.2f})을 넘었습니다.'
        )

    # 2) 무엇이 점수를 밀어올렸는지 (기여도 1, 2위)
    try:
        blocks = view.contributions(row, dto5)
    except Exception:
        blocks = []
    weighted: list[tuple[float, str]] = []
    for block in blocks:
        for item in block.get("items", []):
            if len(item) < 3:
                continue
            name, weight, value = item[0], to_float(item[1]), to_float(item[2])
            weighted.append((weight * max(value, 0.0), str(name)))
    weighted.sort(reverse=True)
    if weighted and weighted[0][0] > 0:
        total = sum(amount for amount, _ in weighted) or 1.0
        first = weighted[0]
        share = first[0] / total * 100
        if len(weighted) > 1 and weighted[1][0] > 0:
            second = weighted[1]
            lines.append(
                f'점수를 가장 많이 끌어올린 것은 <b>{escape(first[1])}</b>({share:.0f}%)이고, '
                f'그다음이 <b>{escape(second[1])}</b>({second[0] / total * 100:.0f}%)입니다.'
            )
        else:
            lines.append(
                f'점수를 끌어올린 것은 <b>{escape(first[1])}</b>({share:.0f}%) 하나입니다.'
            )
    elif blocks:
        # 기여도 섹션이 있는데 값이 전부 0인 경우 — 실제로 평온한 시점임
        lines.append('현재 시점은 점수를 끌어올린 항목이 없어 판정 근거가 비어 있는 상태입니다.')
    # blocks 자체가 비어 있으면 (F1처럼 기여도 섹션 미정의) 이 문장을 생략함.
    # 값이 0인 것과 정의가 없는 것을 같은 문장으로 쓰면 사실과 어긋남

    # 3) 무엇이 얼마나 달라지면 등급이 바뀌는지 (범위 대비 변화폭이 가장 작은 지표)
    candidates: list[tuple[float, str]] = []
    for metric in view.whatif_metrics:
        found = _lever_threshold(view, row, metric, base_level)
        if found is None:
            continue
        threshold, new_level = found
        current = to_float(row.get(metric.column), default=None)
        new_label = _hook_level_label(view, new_level)
        if current is None:
            continue
        span = abs(float(metric.bounds[1]) - float(metric.bounds[0])) or 1.0
        effort = abs(threshold - current) / span
        direction = "올라가면" if threshold > current else "내려가면"
        unit = f" {metric.unit}" if metric.unit else ""
        candidates.append((
            effort,
            f'<b>{escape(metric.label)}</b>{_subject_particle(metric.label)} '
            f'{metric.fmt.format(current)}{unit}에서 '
            f'{metric.fmt.format(threshold)}{unit}까지 {direction} '
            f'등급이 <b>{escape(new_label)}</b>{_to_particle(new_label)} 바뀝니다.',
        ))
    if candidates:
        candidates.sort()
        lines.append(candidates[0][1])

    # 4) 환경 조건 (있을 때만)
    heat = to_float(row.get("heat_index"), default=None)
    hour = to_float(row.get("hour_of_day"), default=None)
    env_bits: list[str] = []
    if heat is not None and heat >= 28.0:
        env_bits.append(f'체감 온도 <b>{heat:.1f}도</b>로 더위 부담이 있는 조건')
    if hour is not None and (hour >= 18 or hour <= 5):
        env_bits.append(f'<b>{hour:.0f}시</b>로 시야와 기온이 불리한 시간대')
    if env_bits:
        lines.append(' 그리고 '.join(env_bits) + '입니다. 같은 신호라도 평소보다 위험도가 올라갑니다.')

    return lines


class _StandaloneView:
    """ScenarioView가 없는 전용 페이지(F1)에서 판정 설명만 쓰기 위한 최소 대체본

    F1은 통합 시나리오 뷰 구조가 생기기 전에 손으로 만든 페이지라 VIEWS에 없다.
    판정 설명이 실제로 쓰는 것은 scenario_id, whatif_metrics, contributions
    세 가지뿐이므로 그만 채워 넘긴다. 기여도 섹션은 F1에 아직 정의가 없어
    빈 목록을 돌려주고, 그러면 기여도 문장이 생략된다
    """

    def __init__(self, scenario_id: str, metrics, zones_fn=None,
                 level_fn=None, level_label_fn=None) -> None:
        self.scenario_id = scenario_id
        self.whatif_metrics = tuple(
            m if isinstance(m, WhatIfMetric) else WhatIfMetric(*m) for m in metrics
        )
        # 훅을 준 경우에만 속성을 달아 rulebook 기본 경로와 갈라짐
        if zones_fn is not None:
            self.zones_fn = zones_fn
        if level_fn is not None:
            self.level_fn = level_fn
        if level_label_fn is not None:
            self.level_label_fn = level_label_fn

    def contributions(self, row: pd.Series, dto5: dict) -> list:
        return []


def render_judgement_narrative_standalone(scenario_id: str, row: pd.Series, dto5: dict,
                                          metrics, zones_fn=None, level_fn=None,
                                          level_label_fn=None) -> None:
    """전용 페이지용 판정 설명 카드

    metrics    F1 METRICS 튜플 목록 그대로 허용
    zones_fn   () -> [(컷오프, 등급명)]. 미지정 시 rulebook.zones 사용
    level_fn   (row, overrides) -> 등급 정수. 미지정 시 rulebook.judge 사용
    level_label_fn (등급 정수) -> 표시 이름
    """
    view = _StandaloneView(scenario_id, metrics, zones_fn, level_fn, level_label_fn)
    render_judgement_narrative(view, row, dto5)




# ── [3] 기준 분포 대조 ────────────────────────────────────
#
# 발표 피드백의 "60대 중 몇등", "힘들어했던 부분 빨강 표시",
# "도표 표현 등 할 수 있는 디스플레이는 다 넣기"에 대응함
#
# 개편 전 카드는 건강 항목만 그렸음. 시나리오마다 모델이 쓰는 값이
# 달라(A5는 사고 클러스터, F4는 잔여 거리) 건강 전용 카드가 맞지 않았으므로
# 이름과 항목 구성을 함께 바꿈. 항목 결정은 scenarios/peer_ref.py가 담당하고
# 이 파일은 그림만 그림
#
# 대조 기준을 나눈 이유
#   KNHANES HE_mPLS는 검진 시 안정 맥박(중앙값 55~57 bpm)이라 산행 중
#   심박(90~130 bpm)과 직접 견주면 전원이 상위 5%로 나옴. 그래서 산행 중 심박은
#   활동별 분포(PAMAP2 걷기)와 견주고 안정 심박은 보류 상태로 사유만 밝힘
#
# 경고 기준은 상위 25% (백분위 75 이상). 값은 peer_ref.PEER_ALERT_PCT에 있음


def _tick_text(value: float, fmt: str | None = None) -> str:
    """눈금 숫자 표기

    항목이 값 표기에 쓰는 형식(fmt)을 눈금에도 그대로 씀. 값은 "53%"인데 눈금은
    0.5061로 나오는 어긋남을 막으려는 것임. fmt이 없으면 크기별 기본 표기를 씀
    ("{:,.3g}"는 3,030을 3.03e+03으로 만들어 쓸 수 없음)
    """
    number = float(value)
    if fmt:
        try:
            return fmt.format(number)
        except (ValueError, KeyError, IndexError):
            pass
    if abs(number) >= 10:
        return f"{number:,.0f}"
    if abs(number) >= 1:
        return f"{number:,.2f}".rstrip("0").rstrip(".")
    return f"{number:.3g}"


def _peer_meter(item: dict[str, Any]) -> str:
    """같은 연령대 비교 한 항목

    구성
      이름 줄        항목 이름(소제목과 같은 글씨) + 순위 문구
      게이지         마커 위에 값 표기, 막대 안에 가운데 50% 띠와 중앙값 눈금
      눈금 줄        25 / 50 / 75 분위 (위험 등급 그래프 눈금과 같은 크기와 색)

    형태를 막대 그래프가 아니라 게이지로 잡은 이유
      값 하나를 알려진 분포와 견주는 것이므로 "범위 안 위치"가 읽혀야 함.
      막대 길이 비교는 여러 값을 견줄 때 쓰는 형태라 여기서는 맞지 않음

    축을 중앙값 기준 대칭으로 잡으므로 중앙값 눈금은 언제나 막대 가운데에 옴
    (peer_ref._build_item이 축을 그렇게 계산함)

    위험 방향 색 표시 (1027 보고서 6번, 11/30 피드백으로 빨강 적용)
      막대 바탕을 안전한 쪽 초록에서 위험한 쪽 빨강으로 바뀌게 칠함. 방향은 항목마다
      다름 (거리는 값이 낮을수록, 심박은 높을수록 위험). 위험한 쪽 바깥 25%
      (25분위 미만 또는 75분위 초과)는 더 진한 빨강 빗금으로 표시하고, 내 값이 그
      구간에 들면 마커와 값 글씨도 빨강으로 바꿈. 색만으로 구분하지 않도록 양 끝의
      "위험한 쪽", "안전한 쪽" 문구와 아래 해석 문구를 함께 둠 (적록 색약 대비)
    """
    scale = item["scale"]
    lo, hi = float(scale["lo"]), float(scale["hi"])
    span = (hi - lo) or 1.0

    def pos(value: float) -> float:
        return max(0.0, min(100.0, (float(value) - lo) / span * 100.0))

    # 순위 문구는 오른쪽 위가 아니라 내 값 표시 바로 위에 둠 (1027 보고서 피드백 6번)
    rank = peer_ref.count_label(float(item["pct"]))
    mark_pos = pos(item["raw"])
    # 문구가 길어 막대 양 끝에서는 가운데 정렬 시 잘리므로 끝쪽은 한쪽 정렬
    if mark_pos < 22.0:
        align_cls = " peer-mark-label-left"
    elif mark_pos > 78.0:
        align_cls = " peer-mark-label-right"
    else:
        align_cls = ""
    # 막대 양 끝 위험한 쪽, 안전한 쪽 표시 (값이 클수록 위험한 항목은 오른쪽이 위험)
    high_bad = bool(item["high_bad"])
    left_end, right_end = ("안전한 쪽", "위험한 쪽") if high_bad else ("위험한 쪽", "안전한 쪽")
    ends = (
        '<div class="peer-ends">'
        f'<span class="{"peer-end-safe" if high_bad else "peer-end-risk"}">← {left_end}</span>'
        f'<span class="{"peer-end-risk" if high_bad else "peer-end-safe"}">{right_end} →</span>'
        '</div>'
    )

    # 위험 방향 바탕색과 위험한 쪽 바깥 25% 구간
    high_bad_dir = bool(item["high_bad"])
    track_style = (
        "background: linear-gradient(to {}, #dfeed6 0%, #eef0e4 50%, #f8dada 100%);"
        .format("right" if high_bad_dir else "left")
    )
    danger_zone = ""
    in_danger = False
    try:
        if high_bad_dir:
            z_left = pos(scale["p75"])
            danger_zone = (f'<div class="peer-danger" style="left:{z_left:.2f}%; right:0;"></div>')
            in_danger = float(item["raw"]) > float(scale["p75"])
        else:
            z_right = 100.0 - pos(scale["p25"])
            danger_zone = (f'<div class="peer-danger" style="left:0; right:{z_right:.2f}%;"></div>')
            in_danger = float(item["raw"]) < float(scale["p25"])
    except (KeyError, TypeError, ValueError):
        danger_zone = ""
    mark_cls = " danger" if in_danger else ""

    band = "" if item.get("degenerate") else (
        f'<div class="peer-band" style="left:{pos(scale["p25"]):.2f}%; '
        f'right:{100 - pos(scale["p75"]):.2f}%;"></div>')
    median = "" if item.get("degenerate") else (
        f'<div class="peer-median" style="left:{pos(scale["p50"]):.2f}%;"></div>')

    # 눈금 세 개(25 / 50 / 75 분위)는 마커와 겹치든 말든 모두 그림
    #
    # 지우던 규칙을 두 번에 걸쳐 걷어낸 경위
    #   17차 — 마커 위치와 8% 이내면 지웠음. 그런데 축이 중앙값 기준 대칭이라
    #          마커가 가운데 근처에 오는 흔한 경우에 중앙값 눈금이 통째로 사라졌음.
    #          설명 문구가 "가운데 50%"와 "중앙값"을 가리키는데 기준 숫자가 없어져
    #          막대를 읽을 수 없게 됨 (50대 남성 4항목 전량 누락 확인)
    #   19차 — 숫자가 글자까지 같을 때만 지우게 좁혔음
    #   20차 — 그 경우에도 적기로 확정함. 눈금은 막대의 축 표기이므로 마커 값과
    #          우연히 같아도 자리마다 숫자가 있어야 읽힘. 마커 값은 막대 위,
    #          눈금은 막대 아래라 겹치지도 않음
    #
    # 남긴 한 경우
    #   눈금끼리 6%보다 가까울 때 — 0이 대다수인 컬럼은 50분위와 90분위가 같은
    #   자리에 겹쳐 글씨가 포개짐. 이것만 뒤쪽을 지움
    fmt = item.get("fmt")
    tick_parts: list[str] = []
    drawn: list[float] = []
    for key in ("t1", "t2", "t3"):
        at = pos(scale[key])
        if any(abs(at - before) < 6.0 for before in drawn):
            continue
        drawn.append(at)
        tick_parts.append(
            f'<span class="peer-tick" style="left:{at:.2f}%;">'
            f'{escape(_tick_text(scale[key], fmt))}</span>'
        )
    ticks = "".join(tick_parts)
    # 눈금 설명 문구는 두지 않음. 다만 0이 대다수인 컬럼은 가운데 구간이 그려지지
    # 않아 막대가 비어 보이므로 그 사유만 남김
    source = ""
    if item.get("degenerate"):
        share = float(item.get("zero_share") or 0.0)
        source = (f'<div class="peer-source">모집단의 {share:.0f}%가 0이라 '
                  '가운데 구간을 그리지 않음</div>')
    meaning = f'<div class="peer-meaning">{escape(peer_ref.meaning_text(item))}</div>'

    return (
        '<div class="peer-item">'
        '<div class="peer-head">'
        f'<span class="peer-name">{escape(item["label"])}</span>'
        '</div>'
        '<div class="peer-gauge-wrap peer-gauge-wrap-rank">'
        f'<div class="peer-mark-label{align_cls}{mark_cls}" style="left:{mark_pos:.2f}%;">'
        f'<span class="peer-mark-rank">{escape(rank)}</span>'
        f'<span class="peer-mark-value">{escape(item["value"])}</span></div>'
        f'<div class="peer-track" style="{track_style}">'
        f'{danger_zone}{band}{median}'
        f'<div class="peer-mark{mark_cls}" style="left:{mark_pos:.2f}%;"></div>'
        '</div>'
        f'<div class="peer-axis">{ticks}</div>'
        f'{ends}'
        f'{meaning}{source}'
        '</div></div>'
    )


def render_peer_comparison(view: ScenarioView | None, row: pd.Series, dto5: dict) -> None:
    """같은 연령대 비교 (소제목 + 설명 문구 + 게이지 4개)

    카드 상자를 쓰지 않고 [2] 하단 설명과 같은 패널 소제목(panel-subsection)과
    설명 문구(panel-description) 디자인을 그대로 씀

    화면의 목적이 "60대 중에 몇등"이므로 모든 항목이 연령대 대조임. 항목 구성은
    scenarios/peer_ref.py가 시나리오 ID로 결정하며 그 시나리오 모델이 실제로
    쓰는 입력값을 3~4개만 고름. 대조가 성립하지 않는 항목은 조용히 빠짐 —
    없는 항목을 나열하면 카드가 "못 하는 것 목록"이 되어 읽는 사람이 지침
    """
    del dto5
    scenario_id = getattr(view, "scenario_id", None) or "F1"
    built = peer_ref.build(scenario_id, row)
    items = built["items"]
    if not items:
        return

    who = built["who"] or "같은 조건"
    title = f'{who} 중 나의 위치 ({who} 세션 {int(built["sample"]):,}건 기준)'
    st.markdown(
        (
            f'<div class="panel-subsection"><span>{escape(title)}</span></div>'
            '<div class="panel-description">'
            '같은 연령대, 같은 성별 사람들과 견줬을 때 이 사람의 값이 어디쯤인지 보여 줍니다. '
            '진한 구간에 절반의 사람이 들어 있고, 흰 눈금이 한가운데 값입니다. '
            '막대는 안전한 쪽 초록에서 위험한 쪽 빨강으로 칠했고, 빨간 빗금은 위험한 쪽 바깥 25%입니다.</div>'
            + "".join(_peer_meter(item) for item in items)
        ),
        unsafe_allow_html=True,
    )


def render_judgement_narrative(view: ScenarioView, row: pd.Series, dto5: dict) -> None:
    """규칙 기반 판정 설명 카드"""
    lines = _judgement_narrative(view, row, dto5)
    if not lines:
        return
    items = "".join(f'<div class="story-item"><span>{line}</span></div>' for line in lines)
    st.markdown(
        (
            '<div class="safe-card" style="margin-top:14px;">'
            '<b style="color:#374151; font-size:1.06rem; font-weight:800;">판정 설명</b>'
            '<div class="safe-muted" style="margin-top:2px; font-size:0.92rem;">'
            '현재 값에서 규칙으로 유도한 문장입니다 (생성 모델 미사용)</div>'
            f'<div class="safe-muted" style="margin-top:8px;">{items}</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


def render_model_explanation(view: ScenarioView, row: pd.Series, dto5: dict, explanation: dict[str, Any] | None = None) -> None:
    title, description = view.banner_texts.get(
        3, ("Model Explanation Panel", "어떤 숫자 때문에 위험 단계가 정해졌는지 보여 줌")
    )
    render_panel_banner(3, title, description)

    risk = _risk_block(dto5)
    scores = risk.get("scores") if isinstance(risk.get("scores"), dict) else {}
    rep = to_float(risk.get("representative"))
    label = str(risk.get("label", "-"))

    # 점수별 원본 계산식 수집 (대입값 없는 공식) — 계산 단계 정의에서 추출
    formulas: dict[str, str] = {}
    rep_formula: str | None = None
    for step in view.steps(row, dto5):
        formula = next((v for k, v in step.get("rows", []) if str(k) == "공식"), None)
        if not formula:
            continue
        title = str(step.get("title", ""))
        if "representative" in title:
            rep_formula = str(formula)
        for score_col, _desc in view.stages:
            if score_col in title:
                formulas[score_col] = str(formula)

    def _formula_tooltip(formula: str | None) -> str:
        if not formula:
            return ""
        body = escape(formula).replace("\n", "<br/>")
        return (
            '<span class="dto1-tooltip" aria-label="계산식 보기" style="margin-left:6px;">i'
            f'<span class="dto1-tooltip-text">{body}</span>'
            '</span>'
        )

    # 모델 단계 카드 (점수 2종 + 대표값 강조, 제목 옆 i에 원본 계산식)
    cards: list[str] = []
    for score_col, description_text in view.stages:
        value = to_float(scores.get(score_col))
        cards.append(
            '<div class="model3-card">'
            f'<div class="model3-name">{escape(score_col)}{_formula_tooltip(formulas.get(score_col))}</div>'
            f'<div class="model3-value">{value:.4f}</div>'
            f'<div class="model3-desc">{escape(description_text)}</div>'
            '</div>'
        )
    cards.append(
        '<div class="model3-card highlight">'
        f'<div class="model3-name">representative{_formula_tooltip(rep_formula)}</div>'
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

    # 판정의 근거 카드 — F1 [3]과 동일 구성 (등급 캡슐 + 근거 목록 + i 툴팁)
    reason_lines: list[str] = []
    for item in view.build_reasons(row, dto5):
        hint = item.get("hint")
        hint_html = escape(hint).replace("\n", "<br/>") if hint else ""
        tooltip_html = (
            '<span class="dto1-tooltip" aria-label="설명 보기" style="margin-left:6px;">i'
            f'<span class="dto1-tooltip-text">{hint_html}</span>'
            '</span>'
            if hint
            else ""
        )
        reason_lines.append(f'<div class="story-item"><span>{escape(item["reason"])}{tooltip_html}</span></div>')
    trigger = risk.get("trigger")
    # DTO-1 트리거(T-1 낙상, T-2 심박 급변, T-3 장시간 정지)와 이름이 겹치므로
    # E1 에스컬레이션 단계임을 표기로 구분 (v1.5 용어 충돌 대응)
    trigger_html = (
        f'&nbsp;에스컬레이션 단계 <span class="whatif-chip">{escape(str(trigger))}</span>'
        if trigger
        else ""
    )
    st.markdown(
        (
            '<div class="safe-card">'
            '<div class="whatif-side-status" style="margin-bottom:14px;">'
            f'{escape(view.grade_name)} {_label_chip(view, label)}{trigger_html}'
            '</div>'
            '<b style="color:#374151; font-size:1.06rem; font-weight:800;">판정의 근거</b>'
            f'<div class="safe-muted" style="margin-top:4px;">{"".join(reason_lines)}</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )

    # 판정 설명 카드는 표시하지 않음 (2026-08-21)
    #   이름이 바로 위 "판단 근거"와 한국어로 거의 같은 말이라 화면만 보고 둘을
    #   구분할 수 없었음. 그리고 네 문장이 각각 짝을 화면 다른 곳에 두고 있었음
    #     1) 등급과 다음 등급까지 남은 값 → 바로 위 위험 등급 그래프가 그리는 것
    #     2) 기여도 1, 2위와 비중        → 기여도 그래프가 그리는 것
    #     3) 무엇이 얼마나 달라지면 등급이 바뀌는지 → [4] What-If가 손으로 하게 하는 것
    #     4) 환경 조건                   → 조건 충족 시에만 나오던 문장
    #   문장을 만드는 _judgement_narrative와 _lever_threshold는 지우지 않고 남겨 둠.
    #   1번과 3번을 각자의 짝 옆으로 옮겨 붙이는 것이 다음 작업임
    # render_judgement_narrative(view, row, dto5)

    # 같은 연령대 비교 (60대 중 몇 등 표시)
    render_peer_comparison(view, row, dto5)

    # 계산 단계 카드는 라이브 중계(모델 계산 과정)로 대체되어 미표시
    # (모델 코드 수령 후 이 아래에 모델 기준 기여도 섹션 추가 예정)
    del explanation

    # 모델 계산 과정 라이브 중계 (교수님 요청 — 모델 코드 확정 시 실기록 연결)
    render_training_progress_mockup(view.scenario_id)


# ── [4] What-If Simulating Panel ──────────────────────────


def _is_binary(m: "WhatIfMetric") -> bool:
    """0과 1 두 값만 갖는 입력인지 (범위 0~1, 간격 1). 막대 대신 체크 상자로 표시"""
    return float(m.bounds[0]) == 0.0 and float(m.bounds[1]) == 1.0 and float(m.step) == 1.0


def _binary_words(m: "WhatIfMetric") -> tuple[str, str]:
    """이진 입력의 켜짐, 꺼짐 문구. "접근여부"면 ("접근 중", "접근 아님")"""
    base = m.label[:-2] if m.label.endswith("여부") else m.label
    return f"{base} 중", f"{base} 아님"


def _binary_box_html(on: bool, m: "WhatIfMetric") -> str:
    """보기 전용 체크 상자 (현재 입력값 쪽). 오른쪽 조작용 체크 상자와 같은 모양"""
    on_word, off_word = _binary_words(m)
    mark = "✓" if on else ""
    return (
        '<div class="whatif-check">'
        f'<span class="whatif-check-box{" on" if on else ""}">{mark}</span>'
        f'<span class="whatif-check-text">{escape(on_word if on else off_word)}</span>'
        '</div>'
    )


def _pct(value: float, lo: float, hi: float) -> float:
    if hi <= lo:
        return 0.0
    return max(0.0, min(1.0, (value - lo) / (hi - lo))) * 100


def render_whatif(view: ScenarioView, row: pd.Series, dto5: dict) -> None:
    title, description = view.banner_texts.get(
        4, ("What-If Simulating Panel", "거리나 심박 같은 값을 직접 바꿔 보면서 판단이 어떻게 달라지는지 실험")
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
        if _is_binary(m):
            # 이진 입력은 체크 상자로 조작 (1027 보고서 피드백 3번, 11/30 디자인 통일)
            st.session_state.setdefault(f"{prefix}::{m.column}::cb", clipped >= 0.5)
            st.session_state[f"{prefix}::{m.column}"] = (
                1.0 if st.session_state[f"{prefix}::{m.column}::cb"] else 0.0)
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
        if _is_binary(m):
            continue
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
        if _is_binary(m):
            # 이진 입력: 왼쪽은 보기 전용 체크 상자, 오른쪽은 같은 모양의 조작용 체크 상자
            with bar_l:
                st.markdown(_binary_box_html(cur_val >= 0.5, m), unsafe_allow_html=True)
            with lab_r:
                st.markdown(f'<div class="whatif-metric-label">{m.label}</div>', unsafe_allow_html=True)
            with bar_r:
                on_word, off_word = _binary_words(m)
                with st.container(key=f"wfcheck_{view.scenario_id}_{m.column}"):
                    st.checkbox(
                        on_word if st.session_state[f"{prefix}::{m.column}::cb"] else off_word,
                        key=f"{prefix}::{m.column}::cb",
                    )
            continue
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
    if st.button("이 What-If 결과를 InferenceResult로 저장", type="primary", key=f"{prefix}_save"):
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
        5, ("Meta Learning 개인화 Panel", "평소 체력과 심박이 다르면 같은 값이어도 위험도가 다르게 나옴을 비교")
    )
    render_panel_banner(5, title, description)

    (flow1_badge, flow1_title, flow1_desc), (flow2_badge, flow2_title, flow2_desc) = view.persona_flow
    render_subsection("개인화 전후 흐름", first=True)
    # [3] 상단 점수 카드와 동일 규격: 기본 모델 = 연초록, 개인화 모델 = 진초록 강조
    st.markdown(
        (
            '<div class="maml-flow">'
            '<div class="model3-card">'
            f'<div class="model3-name">{escape(flow1_badge)}</div>'
            f'<div class="model3-value text">{escape(flow1_title)}</div>'
            f'<div class="model3-desc">{escape(flow1_desc)}</div>'
            '</div>'
            '<div class="maml-flow-arrow">→</div>'
            '<div class="model3-card highlight">'
            f'<div class="model3-name">{escape(flow2_badge)}</div>'
            f'<div class="model3-value text">{escape(flow2_title)}</div>'
            f'<div class="model3-desc">{escape(flow2_desc)}</div>'
            '</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )

    # 동일 시점 위험도 비교 섹션은 개인화 중계로 대체 예정이라 삭제

    # 개인화 중계 (F1 계열 심박 데이터가 있는 세션에서만 표시)
    render_adaptation_mockup(view.scenario_id, row)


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


# 격자 열 수 판정에 쓰는 값 길이 기준
#   카드 폭이 고정이라 긴 값이 있으면 열을 줄여야 줄바꿈이 안 생김.
#   "POI 연계 대기"가 8자이고 3열에서는 열 폭이 약 120px이라 두 줄로 접힘
_QUAD_LONG_VALUE_CHARS = 8


def _quad_columns(field_count: int, longest_value: int = 0) -> int:
    """카드 안 필드 수와 값 길이로 격자 열 수를 정함

    flex 배치는 값 길이에 따라 다음 줄 필드명의 시작 위치가 밀려 위아래가 어긋남.
    열 수를 고정한 격자를 쓰면 모든 줄이 같은 열 폭을 공유해 필드명이 정렬됨
    (DTO-6 [6] Output 카드에 먼저 적용한 것과 같은 규칙)

    긴 값이 섞여 있으면 열을 하나 줄임 — 정렬은 지키면서 줄바꿈을 막기 위함
    """
    if field_count >= 5:
        return 2 if longest_value > _QUAD_LONG_VALUE_CHARS else 3
    if field_count == 4:
        return 2
    return max(1, field_count)


# 열을 균등 분할해도 줄바꿈이 생기지 않는 값 길이 상한 (열 수별)
#   카드 안쪽 폭이 약 441px이므로 2열은 열당 약 204px, 3열은 약 125px임
#   한글은 글자당 약 17px이라 2열 12자, 3열 7자까지 한 줄에 들어감
_QUAD_FILL_MAX_CHARS = {2: 12, 3: 7}


def _quad_bubble(index: int, title: str, blocks_html: str, horizontal: bool = True,
                 field_count: int = 0, longest_value: int = 0) -> str:
    if horizontal:
        if field_count > 0:
            columns = _quad_columns(field_count, longest_value)
            # 값이 짧으면 균등 분할로 카드 폭을 채움 (DTO-6 카드와 같은 폭감)
            fill = longest_value <= _QUAD_FILL_MAX_CHARS.get(columns, 0)
            classes = f'dto5-quad-grid{" fill" if fill else ""} cols-{columns}'
            blocks_html = f'<div class="{classes}">{blocks_html}</div>'
        else:
            blocks_html = f'<div class="dto5-quad-row">{blocks_html}</div>'
    return (
        f'<div class="dto1-bubble dto5-quad-bubble" style="--bubble:{BUBBLE_COLOR};">'
        f'<div class="dto1-bubble-title">{title}</div>'
        f'{blocks_html}'
        '</div>'
    )


def render_dto5(view: ScenarioView, row: pd.Series, dto5: dict) -> None:
    title, description = view.banner_texts.get(
        6, ("DTO-5 Output Panel", "사용자 앱에 뜨는 알림과 서버로 보내는 결과")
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
        longest = max((len(str(block[1])) for block in blocks), default=0)
        quads_html.append(
            _quad_bubble(index, quad_title, blocks_html, horizontal, len(blocks), longest)
        )
    st.markdown('<div class="dto5-quad">' + "".join(quads_html) + '</div>', unsafe_allow_html=True)

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    user_lat = to_float(row.get("user_lat"), default=None)
    user_lon = to_float(row.get("user_lon"), default=None)
    # DTO-5 최상위 필드 user_location 표시 (v1.5 규격 — row 좌표를 규격 위치로 승격)
    display_dto5 = dto5
    if isinstance(dto5, dict) and dto5 and user_lat and user_lon:
        display_dto5 = {"user_location": {"lat": user_lat, "lon": user_lon}, **dto5}
    render_json_expander(display_dto5, empty_text="정답 라벨 또는 Model DTO-5가 연결되면 JSON을 그대로 표시합니다.")

    if user_lat and user_lon:
        st.markdown('<div class="dto5-section-gap"></div>', unsafe_allow_html=True)
        render_target_map(view, row, user_lat, user_lon)


# ── [6] 시나리오별 지도 ────────────────────────────────────

# 지도 폭 기준값과 원이 화면에서 차지할 비율 (줌 산출용)
_MAP_WIDTH_PX = 700.0
_CIRCLE_SCREEN_RATIO = 0.6
_DEFAULT_ZOOM = 13.25


@st.cache_resource(show_spinner=False)
def _geo_anchors(kind: str) -> list[dict[str, Any]]:
    """실측 지오 앵커 적재 (Input 산출물. 없으면 빈 목록 — 원 표시로 동작)

    hazard     data/hazard_poi.json           실측 위험 POI (700910, 700920, 700940, 700950)
    cluster    data/accident_cluster_anchor.json  joint의 클러스터 중심 (DBSCAN 439개)
    sighting   data/sighting_poi.json         야생동물 출몰 POI (700930, 60점)
    trailhead  data/trailhead_poi.json        들머리 POI (100000) — F3, F4의 descent_ref

    정박점 폴더는 세트별로 나뉘어 있음 (data_bukhan 정본, data 공용).
    다른 산의 앵커가 조용히 들어오지 않도록 정본을 먼저 보고 하나만 씀
    """
    import json

    from core.trainset import anchor_dirs

    # 원본 세트 폴더(data_bukhan, data) 다음에 배포 스냅샷(Dashboard/assets/anchors_bukhan).
    #   스냅샷에는 사고 클러스터 좌표가 없으므로 배포판 A5는 반경 원 표시 유지
    roots = list(anchor_dirs())

    def _load(filename: str):
        for root in roots:
            path = root / filename
            if path.is_file():
                with open(path, encoding="utf-8") as fh:
                    return json.load(fh)
        return None

    try:
        if kind == "hazard":
            rows = _load("hazard_poi.json") or []
            return [{"lat": float(r["lat"]), "lon": float(r["lon"]),
                     "name": str(r.get("poi_name") or r.get("hazard_type") or "위험 지점")}
                    for r in rows]
        if kind == "cluster":
            data = _load("accident_cluster_anchor.json") or {}
            # DBSCAN 클러스터 중심은 고유 이름이 있는 장소가 아님 —
            #   이름을 비워 두면 범례가 대상 명칭만 적어 같은 말이 겹치지 않음
            return [{"lat": float(r["center_lat"]), "lon": float(r["center_lon"]),
                     "name": ""}
                    for r in data.get("joint", [])
                    if r.get("center_lat") is not None]
        if kind == "sighting":
            rows = _load("sighting_poi.json") or []
            out = []
            for r in rows:
                if r.get("lat") is None or r.get("lon") is None:
                    continue
                # 종 미상(species None)은 억지로 배정하지 않고 그대로 표기
                species = r.get("species")
                name = str(r.get("poi_name") or "").strip()
                out.append({"lat": float(r["lat"]), "lon": float(r["lon"]),
                            "name": name or (str(species) if species else "야생동물 출몰 지점")})
            return out
        if kind == "trailhead":
            data = _load("trailhead_poi.json") or {}
            return [{"lat": float(r["lat"]), "lon": float(r["lon"]),
                     "name": str(r.get("poi_name") or "들머리")}
                    for r in data.get("trailheads", [])
                    if r.get("lat") is not None and r.get("lon") is not None]
    except Exception:
        return []
    return []


def _anchor_caption(label: str, name: str) -> str:
    """대상 명칭에 앵커 지점 이름을 덧붙임. 이름이 없거나 명칭과 겹치면 생략

    클러스터 중심처럼 고유 이름이 없는 앵커에서 "과거 사고 다발 지점
    사고 다발 구역 중심" 처럼 같은 말이 두 번 적히던 것을 막음
    """
    name = (name or "").strip()
    if not name or name in label or label in name:
        return label
    return f"{label} {name}"


def _resolve_anchor_point(kind: str, user_lat: float, user_lon: float,
                          distance_m: float,
                          match: str = "distance") -> dict[str, Any] | None:
    """실측 앵커 좌표에서 대상 지점을 특정

    match="distance"  사용자 위치에서 각 앵커까지의 직선거리를 재고, 파이프라인이
                      준 거리와의 차이가 허용 오차(30m 또는 거리의 15% 중 큰 값)
                      이내인 최적 지점. 세션이 실측 앵커 기준으로 합성되므로
                      일치하는 지점이 곧 그 대상임
    match="nearest"   현재 위치에서 가장 가까운 앵커. 파이프라인 거리가 등산로를
                      따라 잰 값이라 직선거리와 체계적으로 다를 때 씀
                      (그 경우 대조로는 절대 일치하지 않음)
    앵커가 없으면 None (기존 원 표시 유지)
    """
    from core.poi_ref import haversine_m

    anchors = _geo_anchors(kind)
    if not anchors:
        return None

    from core.trainset import FRAME_MAX_M

    if match == "nearest":
        best, best_d = None, float("inf")
        for point in anchors:
            d = haversine_m(user_lat, user_lon, point["lat"], point["lon"])
            if d < best_d:
                best, best_d = point, d
        if best is None:
            return None
        # 프레임 검사 — 세션 좌표와 앵커가 다른 산이면 찍지 않고 사유를 실어 보냄
        if best_d > FRAME_MAX_M:
            return {"frame_mismatch_m": best_d}
        # 직선거리를 함께 실어 화면이 "등산로 거리와 직선거리는 다르다"를 말할 수 있게 함
        return {**best, "straight_m": best_d}

    best, best_gap, best_d = None, float("inf"), None
    nearest_d = float("inf")
    for point in anchors:
        d = haversine_m(user_lat, user_lon, point["lat"], point["lon"])
        nearest_d = min(nearest_d, d)
        gap = abs(d - distance_m)
        if gap < best_gap:
            best, best_gap, best_d = point, gap, d
    if nearest_d > FRAME_MAX_M:
        return {"frame_mismatch_m": nearest_d}
    tolerance = max(30.0, distance_m * 0.15)
    if best is not None and best_gap <= tolerance:
        return {**best, "gap_m": best_gap}
    return None


def _shelter_point(row: pd.Series, user_lat: float, user_lon: float) -> dict[str, Any] | None:
    """규격 5.6 nearest_shelter 좌표. 정박점이나 위치가 없으면 None

    DTO-5 에 이미 실려 있으면 그것을 쓰고(화면과 응답이 어긋나지 않게),
    없으면 현재 위치로 직접 조회함
    """
    from core.trainset import nearest_shelter

    payload = row.get("nearest_shelter") if hasattr(row, "get") else None
    if isinstance(payload, dict) and payload.get("lat") is not None:
        return payload
    return nearest_shelter(user_lat, user_lon)


def _render_direct_point(target: MapTarget, point: dict[str, Any],
                         user_lat: float, user_lon: float) -> None:
    """대상 좌표가 실값인 경우의 지도 (원 없이 지점 두 개)"""
    name = str(point.get("name") or target.label)
    distance = point.get("distance_m")
    render_subsection(f"현재 위치 (user_location)와 {target.label}")
    detail = f"거리 {distance:,.0f} m" if isinstance(distance, (int, float)) else "거리 미산출"
    caveat = ""
    if point.get("name_usable") is False:
        caveat = " 이 지점은 고유 이름이 없어 유형명으로 표기합니다."
    if point.get("open_hours_known") is False:
        caveat += (" 개방 여부와 운영 시간은 pois에 없어, 위치는 실측이지만 "
                   "지금 이용 가능한지는 알 수 없습니다.")
    st.markdown(
        (
            '<div class="panel-description">'
            f'{escape(target.label)}은 실측 POI 좌표라 원이 아니라 지점으로 표시합니다 '
            f'({escape(detail)}).{escape(caveat)}'
            '</div>'
        ),
        unsafe_allow_html=True,
    )
    render_location_map(
        points=[
            {"lat": user_lat, "lon": user_lon, "label": "현재 위치", "kind": "current"},
            {"lat": float(point["lat"]), "lon": float(point["lon"]),
             "label": "", "kind": "shelter", "marker": "house", "color": [37, 99, 235, 240],
             "tooltip": f"{name} ({detail})"},
        ],
        zoom=zoom_for_radius(user_lat, float(distance) if isinstance(distance, (int, float)) else 0.0),
        legend=[("dot-blue", "현재 위치"), ("icon:#2563eb:house", target.label)],
    )


def _dashed(a: list[float], b: list[float], color: list[int], width: int,
            tooltip: str, dashes: int = 28) -> list[dict[str, Any]]:
    """두 점 사이를 짧은 조각으로 나눈 점선 (PathLayer는 점선을 지원하지 않아 조각으로 그림)

    조각 수를 길이와 상관없이 고정해(기본 28칸, 선 14개) 지도를 얼마나 확대하든
    촘촘한 점선으로 보이게 함
    """
    pieces = max(4, int(dashes))
    out = []
    for i in range(0, pieces, 2):
        t0, t1 = i / pieces, min(1.0, (i + 1) / pieces)
        out.append({
            "path": [[a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0],
                     [a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1]],
            "color": color, "width": width, "tooltip": tooltip,
        })
    return out


def _fit_view(coords: list[list[float]], screen_ratio: float = 0.5) -> tuple[tuple[float, float], float]:
    """선 전체가 지도 폭의 약 절반을 차지하도록 중심(위도, 경도)과 줌을 계산

    짧은 거리(수십 m)도 선이 잘 보이도록 최대 19.5까지 확대함
    """
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    c_lat = (min(lats) + max(lats)) / 2.0
    c_lon = (min(lons) + max(lons)) / 2.0
    m_per_deg_lat = 110_540.0
    m_per_deg_lon = 111_320.0 * math.cos(math.radians(c_lat))
    extent_m = max((max(lats) - min(lats)) * m_per_deg_lat,
                   (max(lons) - min(lons)) * m_per_deg_lon, 20.0)
    meters_per_px = extent_m / (_MAP_WIDTH_PX * screen_ratio)
    base = 156543.03392 * math.cos(math.radians(c_lat))
    zoom = math.log2(base / meters_per_px)
    return (c_lat, c_lon), max(12.0, min(19.5, zoom))


def _route_paths(user_lat: float, user_lon: float, h_lat: float, h_lon: float,
                 straight_m: float) -> dict[str, Any]:
    """현재 위치와 대상 지점을 잇는 지도 선 (1027 보고서 피드백 5번, 12/1 보정)

    등산로를 따라 이을 수 있으면 현재 위치에서 길을 따라 지점까지 빨간 굵은 실선 하나로
    그림 (DTO-6 코스 지도와 같은 굵기). 직선 거리는 회색 촘촘한 점선으로 함께 그려
    위험 판정에 쓰는 거리임을 보여 줌. 화면 표시 전용이며 위험 판정 값은 바꾸지 않음
    반환: {"paths", "label_point", "route_m", "center", "zoom"}
    """
    from monitor.trail_ref import trail_paths_near, trail_route

    red = [200, 62, 62, 235]
    gray = [110, 120, 140, 230]
    user = [float(user_lon), float(user_lat)]
    hazard = [float(h_lon), float(h_lat)]
    straight_tip = f"직선 {straight_m:,.0f} m (위험 판정에 쓰는 거리)"

    # 주변 등산로를 옅게 깔아 길의 모양이 보이게 함
    paths: list[dict[str, Any]] = [
        {**p, "color": [104, 142, 93, 130], "width": 3}
        for p in trail_paths_near(user_lat, user_lon,
                                  radius_m=max(400.0, float(straight_m) * 2.5))
    ]

    route = trail_route(float(user_lat), float(user_lon), float(h_lat), float(h_lon))
    # 길 따라 거리가 직선의 4배를 넘으면 산을 크게 돌아가는 길이라 보여 주지 않음
    if route is not None and route["total_m"] <= max(4.0 * float(straight_m), 300.0):
        route_m = float(route["total_m"])
        tip = f"길 따라 약 {route_m:,.0f} m"
        # 현재 위치 → 등산로 → 지점까지 끊김 없는 실선 하나
        line = [user] + list(route["path"]) + [hazard]
        paths.append({"path": line, "color": red, "width": 7, "tooltip": tip})
        mid = line[len(line) // 2]
        label = f"{route_m:,.0f} m"
    else:
        route_m = None
        tip = straight_tip
        line = [user, hazard]
        paths.append({"path": line, "color": red, "width": 7, "tooltip": straight_tip})
        mid = [(user[0] + hazard[0]) / 2.0, (user[1] + hazard[1]) / 2.0]
        label = f"{straight_m:,.0f} m"
    # 직선은 빨간 실선 위에 회색 촘촘한 점선으로 겹쳐 그림
    paths += _dashed(user, hazard, gray, 4, straight_tip)
    # 거리 글씨: 투명 점 위에 숫자만 표기 (지도 글씨는 영문, 숫자만 그려짐)
    label_point = {"lat": float(mid[1]), "lon": float(mid[0]), "label": label,
                   "kind": "label", "color": [0, 0, 0, 0], "size": 1, "tooltip": tip}
    center, zoom = _fit_view(line + [user, hazard])
    return {"paths": paths, "label_point": label_point, "route_m": route_m,
            "center": center, "zoom": zoom}


def zoom_for_radius(lat: float, radius_m: float) -> float:
    """반경 원이 지도 폭의 약 60%를 차지하도록 줌 레벨을 산출한다.

    웹 메르카토르 기준 1픽셀 거리 = 156543 × cos(위도) / 2^zoom (미터)
    """
    if not radius_m or radius_m <= 0:
        return _DEFAULT_ZOOM
    target_px = _MAP_WIDTH_PX * _CIRCLE_SCREEN_RATIO
    meters_per_px = (2.0 * radius_m) / target_px
    base = 156543.03392 * math.cos(math.radians(lat))
    zoom = math.log2(base / meters_per_px)
    # 과도한 확대, 축소 방지 (전국 단위로 빠지거나 건물 단위로 붙는 것을 막음)
    return max(9.0, min(16.0, zoom))


def render_target_map(view: ScenarioView, row: pd.Series, user_lat: float, user_lon: float) -> None:
    """현재 위치와 시나리오 대상까지의 거리 반경 원을 표시한다.

    대상 좌표가 파이프라인에 없으므로 지점 마커를 임의로 찍지 않는다.
    거리는 실값이므로 반경 원으로 표기하고, 방향을 알 수 없음을 문구로 명시한다.
    """
    target = view.map_target
    if target is None:
        render_subsection("현재 위치 (user_location)")
        st.markdown(
            '<div class="panel-description">DTO-5 최상위 필드 user_location의 좌표입니다.</div>',
            unsafe_allow_html=True,
        )
        render_location_map(
            points=[{"lat": user_lat, "lon": user_lon, "label": "현재 위치", "kind": "current"}],
            zoom=_DEFAULT_ZOOM,
            legend=[("dot-blue", "현재 위치")],
        )
        return

    distance = to_float(row.get(target.radius_column), default=None) if target.radius_column else None

    # 대상 좌표를 직접 구할 수 있는 경우 — 거리 반경 대신 지점을 찍음
    if target.point_source == "shelter":
        direct = _shelter_point(row, user_lat, user_lon)
        if direct is not None:
            _render_direct_point(target, direct, user_lat, user_lon)
            return

    if distance is None or distance <= 0:
        render_subsection(f"현재 위치 (user_location)와 {target.label}")
        note = target.pending_note or f"{target.label} 위치와 거리가 아직 연결되지 않았습니다."
        if target.point_source == "shelter":
            from core.trainset import frame_mismatch_m

            gap = frame_mismatch_m(user_lat, user_lon)
            if gap is not None:
                # 정박점이 없는 것이 아니라 다른 산의 정박점임 — 사유를 바꿔 적음
                note = (f"쉼터 기준 자료이 현재 위치에서 {gap / 1000.0:,.0f} km 떨어져 있어 "
                        "같은 산의 자료가 아닙니다. 학습셋 좌표는 세션을 합성한 시점의 "
                        "기준 자료에서 나오므로, POI 파일만 새 산으로 바꾸면 위치는 옛 산에 "
                        "남습니다. POI와 학습셋을 같은 기준 자료 세트로 함께 재생성해야 "
                        "합니다 (build_anchor_sets.py).")
        st.markdown(
            f'<div class="panel-description">현재 위치 좌표는 실값입니다. {escape(note)}</div>',
            unsafe_allow_html=True,
        )
        render_location_map(
            points=[{"lat": user_lat, "lon": user_lon, "label": "현재 위치", "kind": "current"}],
            zoom=_DEFAULT_ZOOM,
            legend=[("dot-blue", "현재 위치")],
        )
        return

    # 실측 앵커 대조 — 성공하면 원 대신 실제 지점을 찍음
    resolved = (_resolve_anchor_point(target.anchor_kind, user_lat, user_lon, distance,
                                      target.anchor_match)
                if target.anchor_kind else None)

    render_subsection(f"현재 위치 (user_location)와 {target.label}까지 거리")
    if resolved and "frame_mismatch_m" in resolved:
        # 학습셋 좌표와 POI가 다른 산 — POI 파일만 새로 만들고 학습셋을 재생성하지
        #   않았을 때 생김. 엉뚱한 지점을 찍지 않고 사유를 그대로 적음
        gap_km = float(resolved["frame_mismatch_m"]) / 1000.0
        st.markdown(
            (
                '<div class="panel-description">'
                f'{escape(target.label)} 기준 자료이 현재 위치에서 {gap_km:,.0f} km 떨어져 있어 '
                '<b>같은 산의 자료가 아닙니다.</b> 학습셋 좌표는 세션을 합성한 시점의 기준 자료에서 '
                '나오므로, POI 파일만 새 산으로 바꾸면 위치는 옛 산에 남습니다. '
                'POI와 학습셋을 같은 기준 자료 세트로 함께 재생성해야 합니다 '
                '(build_anchor_sets.py). 잘못된 지점을 찍지 않고 거리 원만 표시합니다.'
                '</div>'
            ),
            unsafe_allow_html=True,
        )
        render_location_map(
            points=[{"lat": user_lat, "lon": user_lon, "label": "현재 위치", "kind": "current"}],
            zoom=zoom_for_radius(user_lat, distance),
            legend=[("dot-blue", "현재 위치"),
                    ("circle", f"{target.label}까지 {distance:,.0f} m (기준 자료 산 불일치)")],
        )
        return
    if resolved and "straight_m" in resolved:
        # 최근접 모드 — 거리는 등산로를 따라 잰 값이라 직선거리와 다름을 밝힘
        st.markdown(
            (
                '<div class="panel-description">'
                f'{escape(target.label)}은 실측 POI로 좌표가 정해져 있어 지점으로 표시합니다. '
                f'거리 {distance:,.0f} m는 등산로를 따라 잰 값이고, '
                f'지도 위 직선거리는 {resolved["straight_m"]:,.0f} m입니다 '
                '(등산로가 굽어 있어 두 값이 다른 것이 정상입니다).'
                '</div>'
            ),
            unsafe_allow_html=True,
        )
        render_location_map(
            points=[
                {"lat": user_lat, "lon": user_lon, "label": "현재 위치", "kind": "current"},
                {"lat": resolved["lat"], "lon": resolved["lon"], "label": "",
                 "kind": "hazard", "marker": "▲", "color": [200, 62, 62, 235],
                 "tooltip": (f"{_anchor_caption(target.label, resolved['name'])}, "
                             f"등산로 거리 {distance:,.0f} m "
                             f"(직선 {resolved['straight_m']:,.0f} m)")},
            ],
            zoom=zoom_for_radius(user_lat, max(float(resolved["straight_m"]), 1.0)),
            legend=[
                ("dot-blue", "현재 위치"),
                ("icon:#c83e3e:▲",
                 f"{_anchor_caption(target.label, resolved['name'])} "
                 f"(등산로 {distance:,.0f} m, 실측 POI)"),
            ],
        )
        return
    elif resolved:
        caption = _anchor_caption(target.label, resolved["name"])
        h_lat, h_lon = float(resolved["lat"]), float(resolved["lon"])
        drawn = _route_paths(user_lat, user_lon, h_lat, h_lon, distance)
        paths, label_point, route_m = drawn["paths"], drawn["label_point"], drawn["route_m"]
        if route_m is not None:
            route_text = (f'지도의 빨간 선은 등산로를 따라 간 길로, 약 {route_m:,.0f} m입니다. '
                          '회색 점선은 직선 거리입니다. ')
        else:
            route_text = ('주변 등산로 자료로 길을 이을 수 없어 빨간 직선으로 이었습니다. ')
        st.markdown(
            (
                '<div class="panel-description">'
                f'지금 위치에서 {escape(caption)}까지 <b>직선 {distance:,.0f} m</b>입니다. '
                '위험 단계는 이 직선 거리로 정합니다. '
                f'{escape(route_text)}'
                f'지점 위치는 실제 조사된 좌표입니다 (거리 대조 오차 {resolved["gap_m"]:,.0f} m).'
                '</div>'
            ),
            unsafe_allow_html=True,
        )
        legend = [
            ("dot-blue", "현재 위치"),
            ("icon:#c83e3e:▲", caption),
            ("br", ""),
        ]
        if route_m is not None:
            legend.append(("icon:#c83e3e:━", f"길 따라 약 {route_m:,.0f} m"))
        legend.append(("icon:#6e788c:┅", f"직선 {distance:,.0f} m (위험 판정에 쓰는 거리)"))
        points = [
            {"lat": user_lat, "lon": user_lon, "label": "현재 위치", "kind": "current"},
            {"lat": h_lat, "lon": h_lon, "label": "",
             "kind": "hazard", "marker": "▲", "color": [200, 62, 62, 235],
             "tooltip": f"{caption}, 직선 {distance:,.0f} m"},
        ]
        if label_point is not None:
            points.append(label_point)
        render_location_map(
            points=points,
            zoom=drawn["zoom"],
            legend=legend,
            paths=paths,
            center=drawn["center"],
        )
        return

    st.markdown(
        (
            '<div class="panel-description">'
            f'원의 반지름은 현재 위치에서 {escape(target.label)}까지의 실제 거리 '
            f'{distance:,.0f} m입니다. 파이프라인이 거리만 제공하고 대상 좌표는 주지 않으므로 '
            f'{escape(target.label)}은 이 원 위 어딘가에 있으며 방향은 알 수 없습니다. '
            'DTO-3 POI 좌표가 연계되면 이 자리에 실제 지점을 표시합니다.'
            '</div>'
        ),
        unsafe_allow_html=True,
    )
    render_location_map(
        points=[{"lat": user_lat, "lon": user_lon, "label": "현재 위치", "kind": "current"}],
        zoom=zoom_for_radius(user_lat, distance),
        legend=[
            ("dot-blue", "현재 위치"),
            ("dot-red", f"{target.label}까지 {distance:,.0f} m (원 위 어딘가, 방향 미상)"),
        ],
        circle={"lat": user_lat, "lon": user_lon, "radius": distance},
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
        7, ("InferenceResult 저장 Panel", "지금 결과와 실험한 결과를 기록으로 남기고 비교")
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
    # [3] 라이브 중계용 현재 세션 데이터 (세션, 사용자 변경 시 함께 갱신)
    st.session_state["_broadcast_feed"] = (payload.features, payload.dto5_sequence)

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
