# 알림 발송 로그 (수신 구간 기록 조회)
# 왼쪽 알림 시각 목록에서 선택하면 오른쪽에 발생 전 10분의 신체 신호를
# 같은 사용자의 정상 세션과 겹쳐 비교하는 차트를 표시

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components.panel_kit import render_subsection, style_feature_fig
from core import trainset
from utils.explanation import to_float
from utils.time_utils import format_kst

# 비교 구간 길이 (알림 발생 전 10분)
ALERT_CONTEXT_MIN = 10
# 이번 산행 라인 색 (모니터링 공통 진초록)
LINE_CURRENT = "#2e6b35"
# 평소 산행 비교 라인과 알림 시점 점선 색 ([1] 그래프의 현재 시점 표시와 동일한 연한 초록)
LINE_NORMAL = "#a3b285"

# 범례 문구 (세션 대신 산행 용어 사용)
LABEL_CURRENT = "이번 산행"
LABEL_NORMAL = "평소 산행"

# 비교 지표: (표시명, 단위, 컬럼)
ALERT_METRICS = [
    ("심박수", "bpm", "hr_mean_bpm"),
    ("SpO2", "%", "spo2_min_pct"),
    ("걸음 수", "보", "steps_1min"),
]


def _anomaly_indices(dto5_sequence: list[dict[str, Any]]) -> tuple[list[int], list[int]]:
    """(알림 발동 index 목록, 주의 이상 index 목록)을 반환한다."""
    alerts: list[int] = []
    cautions: list[int] = []
    for i, item in enumerate(dto5_sequence or []):
        if item.get("alerts"):
            alerts.append(i)
        try:
            if int((item.get("risk") or {}).get("level", 0)) >= 1:
                cautions.append(i)
        except (TypeError, ValueError):
            continue
    return alerts, cautions


def _alert_option_label(dto5_sequence: list[dict[str, Any]], idx: int) -> str:
    """왼쪽 목록 표기: 발생 시각(또는 분차), 위험 등급, 피로 상태."""
    item = dto5_sequence[idx] if idx < len(dto5_sequence) else {}
    risk = item.get("risk") or {}
    fatigue = item.get("fatigue") or {}
    if item.get("ts") is not None:
        when = format_kst(item.get("ts"))
    else:
        minute = item.get("minute")
        when = f"{int(minute)}분차" if minute is not None else f"{idx}분차"
    return f"{when} · {risk.get('label', '-')} · {fatigue.get('state', '-')}"


def _normal_session_frame(
    features: pd.DataFrame,
    scenario_id: str,
) -> tuple[pd.DataFrame | None, str | None]:
    """같은 사용자의 정상 situation 세션 프레임. 없으면 (None, 사유)."""
    if features.empty or "person_id" not in features.columns:
        return None, "학습셋 외 소스는 정상 세션 비교를 지원하지 않음"
    person_id = str(features.iloc[0].get("person_id"))
    current_sid = features.iloc[0].get("session_id")
    try:
        all_rows = trainset.sessions_frame(scenario_id)
    except Exception:
        return None, "학습셋 메타 조회 실패"
    if "person_id" not in all_rows.columns or "situation" not in all_rows.columns:
        return None, "학습셋에 person_id 또는 situation 컬럼 없음"
    meta = all_rows[["session_id", "person_id", "situation"]].drop_duplicates("session_id")
    subset = meta[
        (meta["person_id"].astype(str) == person_id)
        & (meta["situation"].astype(str) == "정상")
        & (meta["session_id"] != current_sid)
    ]
    if subset.empty:
        return None, "이 사용자의 정상 세션이 학습셋에 없음"
    normal_sid = int(subset["session_id"].min())
    frame = trainset.session_frame(scenario_id, normal_sid)
    if frame.empty:
        return None, "정상 세션 데이터를 읽지 못함"
    return frame, None


def _series_at(frame: pd.DataFrame, column: str, xs: list[int]) -> list[float | None]:
    """분차 index 목록에 해당하는 값 시리즈. 범위를 벗어나면 None."""
    if column not in frame.columns:
        return [None] * len(xs)
    if "minute_idx" in frame.columns:
        lookup = {int(m): v for m, v in zip(frame["minute_idx"], frame[column]) if not pd.isna(m)}
        return [to_float(lookup[i]) if i in lookup else None for i in xs]
    return [to_float(frame.iloc[i].get(column)) if i < len(frame) else None for i in xs]


def _render_alert_context_chart(
    features: pd.DataFrame,
    normal_frame: pd.DataFrame | None,
    alert_idx: int,
    key: str,
) -> None:
    """알림 발생 전 10분 구간을 평소 산행과 겹쳐 보는 비교 차트.

    [1] 시간대별 그래프와 동일한 형식: 지표 탭으로 하나씩 선택해 보고,
    라인 및 점선 색, 축 서체는 style_feature_fig 공통 규격을 따름.
    """
    start = max(0, alert_idx - ALERT_CONTEXT_MIN)
    xs = list(range(start, alert_idx + 1))
    tabs = st.tabs([label for label, _, _ in ALERT_METRICS])
    for tab, (label, unit, column) in zip(tabs, ALERT_METRICS):
        with tab:
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=xs, y=_series_at(features, column, xs),
                mode="lines+markers", name=LABEL_CURRENT,
            ))
            if normal_frame is not None:
                fig.add_trace(go.Scatter(
                    x=xs, y=_series_at(normal_frame, column, xs),
                    mode="lines+markers", name=LABEL_NORMAL,
                ))
            fig.update_layout(
                title=f"알림 발송 전 {ALERT_CONTEXT_MIN}분 {label} 비교",
                yaxis_title=f"{label}({unit})",
                # 범례를 제목 바로 아래 좌측에 가로로 배치 (그래프 우측 여백 제거)
                legend={"orientation": "h", "yanchor": "bottom", "y": 1.02,
                        "xanchor": "left", "x": 0},
                margin={"l": 20, "r": 20, "t": 96, "b": 34},
            )
            # 알림 발생 시점 점선과 x축 제목: [1]의 현재 시점 표시 방식과 동일
            fig.add_vline(x=alert_idx, line_dash="dash", line_color=LINE_NORMAL)
            fig.update_xaxes(
                title_text=f"알림 발생: {alert_idx}분차",
                title_font=dict(color=LINE_NORMAL),
            )
            style_feature_fig(fig)
            # style_feature_fig가 공통 margin을 다시 지정하므로 범례 자리를 위해 상단 여백 복원
            fig.update_layout(margin={"l": 20, "r": 20, "t": 96, "b": 34})
            # style_feature_fig가 전체 trace를 진초록으로 칠하므로 비교 라인만 연한 초록으로 복원
            for trace in fig.data:
                if trace.name == LABEL_NORMAL:
                    trace.line.color = LINE_NORMAL
                    trace.marker.color = LINE_NORMAL
            st.plotly_chart(fig, use_container_width=True, key=f"{key}::{column}",
                            config={"displayModeBar": False})


def _render_alert_log(
    dto5_sequence: list[dict[str, Any]],
    features: pd.DataFrame,
    pos: int,
    scenario_id: str,
    target: str,
) -> None:
    """알림 발송 로그: 왼쪽 시각 목록 + 오른쪽 발생 전 10분 비교 차트.

    수신 전체(0~pos) 범위의 알림을 대상으로 하며, 선택한 알림 기준으로
    직전 10분의 심박, SpO2, 걸음 수를 같은 사용자의 정상 세션과 비교한다.
    """
    render_subsection("알림 발송 로그")
    alerts_idx, _ = _anomaly_indices(dto5_sequence[: pos + 1])
    if not alerts_idx:
        st.markdown(
            '<div class="panel-description">지금까지 수신한 구간에 발송된 알림이 없습니다.</div>',
            unsafe_allow_html=True,
        )
        return
    st.markdown(
        '<div class="panel-description">알림 시각을 선택하면 발송 전 10분의 신체 신호를 '
        '같은 사용자의 평소 산행과 비교합니다.</div>',
        unsafe_allow_html=True,
    )

    list_col, chart_col = st.columns([0.95, 2.05], gap="medium")
    with list_col:
        selected_idx = st.radio(
            f"알림 목록 ({len(alerts_idx)}건)",
            alerts_idx,
            index=len(alerts_idx) - 1,
            format_func=lambda i: _alert_option_label(dto5_sequence, i),
            key=f"monitor_alert_sel::{scenario_id}::{target}",
        )
    with chart_col:
        normal_frame, reason = _normal_session_frame(features, scenario_id)
        if normal_frame is None:
            st.caption(f"평소 산행 비교 미표시: {reason}")
        _render_alert_context_chart(
            features, normal_frame, int(selected_idx),
            key=f"alert_context::{scenario_id}::{target}",
        )
