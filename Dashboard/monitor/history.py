# 알림 발송 로그 (수신 구간 기록 조회)
# 왼쪽 알림 시각 목록에서 선택하면 오른쪽에 발생 전 10분의 신체 신호를
# 같은 사용자의 정상 세션과 겹쳐 비교하는 차트를 표시

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components.panel_kit import render_panel_banner
from core.trainset import ALERT_LEVEL_BY_STATE, _risk_level_and_label, session_minute_labels
from core import trainset
from utils.explanation import to_float
from utils.time_utils import format_kst

# 비교 구간 길이 (알림 발생 전 10분)
ALERT_CONTEXT_MIN = 10
# 현재 산행 강조 색 (모니터링 공통 진초록)
LINE_CURRENT = "#2e6b35"
# 평소 산행 비교 라인과 알림 시점 점선 색 ([1] 그래프의 현재 시점 표시와 동일한 연한 초록)
LINE_NORMAL = "#a3b285"
# 과거 산행 라인 색: 실시간 모니터링 지표 라벨("심박수")과 동일한 회색을
# 연하게 표시 (현재 산행 선이 더 도드라지도록 투명도 적용)
LINE_PAST = "rgba(102, 112, 133, 0.45)"
# [1] 시간별 그래프와 동일한 눈금 글씨 색
AXIS_TICK_COLOR = "#2a3f5f"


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
    return f"{when}, {risk.get('label', '-')}, {fatigue.get('state', '-')}"


# 학습셋마다 사람을 가리키는 컬럼 이름이 다름.
#   Input/F1/synth (전용)      person_id      사람 1명당 세션 8개
#   scenario_pipeline (통합)   persona_name   사람 1명당 세션 1개
# 종전에는 person_id 만 찾아 통합 학습셋에서 과거 기록 조회가 통째로 건너뛰어졌음
PERSON_KEY_COLUMNS = ("person_id", "persona_name")


def _person_key_column(frame: pd.DataFrame) -> str | None:
    """이 표에서 사람을 가리키는 컬럼 이름. 없으면 None"""
    for column in PERSON_KEY_COLUMNS:
        if column in frame.columns:
            return column
    return None


def _normal_session_frame(
    features: pd.DataFrame,
    scenario_id: str,
) -> tuple[pd.DataFrame | None, str | None]:
    """같은 사용자의 정상 situation 세션 프레임. 없으면 (None, 사유)."""
    key_column = None if features.empty else _person_key_column(features)
    if key_column is None:
        return None, "학습셋 외 소스는 정상 세션 비교를 지원하지 않음"
    person_id = str(features.iloc[0].get(key_column))
    current_sid = features.iloc[0].get("session_id")
    try:
        all_rows = trainset.sessions_frame(scenario_id)
    except Exception:
        return None, "학습셋 메타 조회 실패"
    if key_column not in all_rows.columns or "situation" not in all_rows.columns:
        return None, f"학습셋에 {key_column} 또는 situation 컬럼 없음"
    meta = all_rows[["session_id", key_column, "situation"]].drop_duplicates("session_id")
    subset = meta[
        (meta[key_column].astype(str) == person_id)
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


GRADE_LEVEL_LABEL = {0: "정상", 1: "주의", 2: "경고", 3: "위험"}


def _window_mean(frame: pd.DataFrame, column: str, lo: int, hi: int) -> float | None:
    """분차 [lo, hi] 구간 평균. 값이 없으면 None."""
    if hi < lo:
        return None
    vals = [v for v in _series_at(frame, column, list(range(lo, hi + 1))) if v is not None]
    return sum(vals) / len(vals) if vals else None


def _alert_window_stats(
    features: pd.DataFrame,
    normal_frame: pd.DataFrame | None,
    column: str,
    alert_idx: int,
    pos: int,
) -> dict[str, float | None]:
    """알림 기준 비교 값 3종.

    pre = 발송 전 10분([알림-10, 알림-1]) 평균,
    at = 발송 시점의 값,
    usual = 평소 산행(정상 세션)의 전 구간과 동일한 분차 구간 평균.
    """
    pre_lo, pre_hi = max(0, alert_idx - ALERT_CONTEXT_MIN), alert_idx - 1
    at_vals = _series_at(features, column, [alert_idx])
    stats = {
        "pre": _window_mean(features, column, pre_lo, pre_hi),
        "at": at_vals[0] if at_vals else None,
        "usual": _window_mean(normal_frame, column, pre_lo, pre_hi) if normal_frame is not None else None,
    }
    # 평소 산행(정상 세션) 부재 시 폴백: 이번 산행 수신 구간 전체 평균
    if stats["usual"] is None:
        stats["session_avg"] = _window_mean(features, column, 0, pos)
    return stats


def _render_alert_avg_bar(
    label: str,
    unit: str,
    stats: dict[str, float | None],
    key: str,
) -> None:
    """발송 전 10분 평균, 발송 시점 값, 평소 산행을 가로 막대로 비교.

    색: [2] 기여도 막대(STORY_BAR_COLORS)와 같은 계열로 배정
    (10분 평균 #a3b285, 알림 발송 #2e6b35, 산행 전체 평균 #688e5d, 평소 산행 #c3cfa8)
    라벨은 막대 안 오른쪽 끝, 전 막대 흰 글씨.
    """
    # 10분 평균은 값이 없어도 자리를 유지하고 "데이터 없음"으로 표기
    rows: list[tuple[str, float | None, str]] = []
    rows.append(("10분 평균", stats["pre"], "#a3b285"))
    if stats["at"] is not None:
        rows.append(("알림 발송", stats["at"], LINE_CURRENT))
    if stats["usual"] is not None:
        rows.append(("평소 산행", stats["usual"], "#c3cfa8"))
    if stats.get("session_avg") is not None:
        rows.append(("산행 전체 평균", stats["session_avg"], "#688e5d"))
    if not rows:
        return
    rows.reverse()  # 가로 막대는 아래에서 위로 그려지므로 10분 평균이 맨 위로
    cats = [r[0] for r in rows]
    vals = [r[1] if r[1] is not None else 0.0 for r in rows]
    colors = [r[2] for r in rows]
    text_colors = ["#ffffff" for _ in colors]
    # 라벨: 값이 없으면 "데이터 없음" 표기
    texts = [
        f"{r[1]:.0f} {unit}\u00a0\u00a0\u00a0\u00a0" if r[1] is not None else "데이터 없음\u00a0\u00a0"
        for r in rows
    ]
    real_vals = [r[1] for r in rows if r[1] is not None]
    span = (max(real_vals) - min(real_vals)) if real_vals else 1.0
    pad = max(span * 0.6, 1.0)
    # 값 있는 막대는 안쪽 우측 끝, 데이터 없음 표기만 막대 밖에 표시
    text_positions = ["inside" if r[1] is not None else "outside" for r in rows]
    fig = go.Figure(go.Bar(
        x=vals, y=cats, orientation="h",
        marker={"color": colors, "cornerradius": 14},
        text=texts,
        textposition=text_positions,
        insidetextanchor="end",
        insidetextfont={"size": 15, "color": text_colors},
        outsidetextfont={"size": 14, "color": "#8a8f8a"},
        constraintext="none",
    ))
    fig.update_layout(
        title={"text": f"알림 발송 {ALERT_CONTEXT_MIN}분 전 평균 {label} 비교", "font": {"size": 20}},
        height=300, margin={"l": 8, "r": 8, "t": 58, "b": 8},
        plot_bgcolor="#ffffff", showlegend=False, font={"size": 16},
    )
    fig.update_yaxes(tickfont={"size": 15})
    fig.update_xaxes(
        range=[0.0, (max(real_vals) + pad * 0.4) if real_vals else 1.0],
        gridcolor="#eef1ee", zeroline=False,
        tickfont={"size": 14, "color": "#8a8f8a"}, nticks=5,
        title_text=f"{label}({unit})", title_font={"size": 14, "color": "#8a8f8a"},
    )
    st.plotly_chart(fig, use_container_width=True, key=key, config={"displayModeBar": False})


def _dto5_level(dto5_sequence: list[dict[str, Any]], idx: int) -> int:
    item = dto5_sequence[idx] if idx < len(dto5_sequence) else {}
    try:
        return int((item.get("risk") or {}).get("level", 0))
    except (TypeError, ValueError):
        return 0


@st.cache_data(show_spinner=False, max_entries=64)
def _person_history_rows(scenario_id: str, person_id: str, current_sid: int) -> list[dict[str, Any]]:
    """관찰 대상의 다른 세션(과거 산행 기록) 요약 목록.

    회차별로 분당 등급 시퀀스(타임라인 띠), 최고 등급, 알림 횟수를 만든다.
    ts 미수집으로 날짜 대신 회차 표기 (ts 수집 시 날짜순 전환 예정).
    """
    all_rows = trainset.sessions_frame(scenario_id)
    if all_rows.empty:
        return []
    key_column = _person_key_column(all_rows)
    if key_column is None or "situation" not in all_rows.columns:
        return []
    meta = all_rows[["session_id", key_column, "situation"]].drop_duplicates("session_id")
    subset = meta[(meta[key_column].astype(str) == person_id) & (meta["session_id"] != current_sid)]
    records: list[dict[str, Any]] = []
    for order, (_, meta_row) in enumerate(subset.sort_values("session_id").iterrows(), start=1):
        sid = int(meta_row["session_id"])
        labels = session_minute_labels(scenario_id, sid)
        if labels.empty or "y_risk_level" not in labels.columns:
            continue
        # y_risk_level은 정수 또는 라벨 문자열(정상 등) 혼재 → 공용 변환기 사용
        levels = [(_risk_level_and_label(v)[0] or 0) for v in labels["y_risk_level"]]
        alert_count, prev_alert = 0, 0
        for state in labels.get("y_fatigue_state", []):
            cur_alert = ALERT_LEVEL_BY_STATE.get(None if pd.isna(state) else str(state), 0)
            if cur_alert > prev_alert:
                alert_count += 1
            prev_alert = cur_alert
        # 대표 위험도 시리즈: y_e1, y_e2 중 최댓값 (session_dto5 투영과 동일 기준)
        e1 = pd.to_numeric(labels.get("y_e1"), errors="coerce")
        e2 = pd.to_numeric(labels.get("y_e2"), errors="coerce")
        rep = pd.concat([e1, e2], axis=1).max(axis=1)
        risk_series = [None if pd.isna(v) else round(float(v), 4) for v in rep]
        records.append({
            "order": order,
            "situation": str(meta_row["situation"]),
            "levels": levels,
            "risk": risk_series,
            "peak": GRADE_LEVEL_LABEL.get(max(levels) if levels else 0, "-"),
            "alerts": alert_count,
            "minutes": len(levels),
        })
    return records


def _db_history_rows(current_sid: str) -> list[dict[str, Any]]:
    """실 DB에서 같은 사용자(hiking_sessions.user_id)의 다른 세션을 과거 기록으로 구성.

    학습셋 record와 동일 계약(order, situation, risk, peak, alerts, minutes) 유지.
    user_id 연결이 없는 세션은 비교 불가라 빈 목록 반환.
    세션마다 파이프라인 산출이 필요해 최근 5개로 상한 (산출 결과는 db_source가 캐시).
    """
    try:
        from core import db_source
        sessions = db_source.list_db_sessions()
    except Exception:
        return []
    current = next(
        (s for s in sessions if str(s.get("session_id")) == str(current_sid)), None
    )
    if current is None or current.get("user_id") in (None, ""):
        return []
    user_id = current.get("user_id")
    others = [
        s for s in sessions
        if s.get("user_id") == user_id and str(s.get("session_id")) != str(current_sid)
    ]
    others.sort(
        key=lambda s: (s.get("start_time") is not None, s.get("start_time")), reverse=True
    )
    rank = {"정상": 0, "주의": 1, "경고": 2, "위험": 3}
    records: list[dict[str, Any]] = []
    for order, meta in enumerate(others[:5], start=1):
        try:
            from core import db_source
            payload = db_source.build_db_payload(str(meta.get("session_id")))
        except Exception:
            continue
        sequence = payload.dto5_sequence or []
        if not sequence:
            continue
        risk_series: list[float | None] = []
        levels: list[int] = []
        labels: list[str] = []
        alert_count = 0
        for item in sequence:
            risk = item.get("risk") if isinstance(item.get("risk"), dict) else {}
            rep = risk.get("representative")
            risk_series.append(None if rep is None else round(float(rep), 4))
            label = str(risk.get("label") or "정상")
            labels.append(label)
            levels.append(rank.get(label, 0))
            if item.get("alerts"):
                alert_count += 1
        # 기록 목록은 알림 목록과 동일 시각 표기(KST, 년-월-일 시:분),
        # 차트 범례는 폭 절약을 위해 월-일 시:분 축약 표기 사용
        situation = format_kst(meta.get("start_time"))
        start = meta.get("start_time")
        short_label = start.strftime("%m-%d %H:%M") if hasattr(start, "strftime") else situation
        records.append({
            "order": order,
            "situation": situation,
            "short": short_label,
            "levels": levels,
            "risk": risk_series,
            "peak": max(labels, key=lambda l: rank.get(l, 0)) if labels else "-",
            "alerts": alert_count,
            "minutes": len(risk_series),
        })
    return records


def _render_risk_history_compare(
    dto5_sequence: list[dict[str, Any]],
    features: pd.DataFrame,
    pos: int,
    scenario_id: str,
    target: str,
) -> None:
    """과거 산행 기록과 현재 위험도 통합 비교.

    과거 기록이 있으면 현재 산행(등급 구간색)과 겹쳐 비교하고,
    없으면 현재 산행 추이만 표시한다 (목록 자리에 안내 문구).
    """
    if features.empty:
        return
    records: list[dict[str, Any]] = []
    key_column = _person_key_column(features)
    if key_column is not None and "session_id" in features.columns:
        person_id = str(features.iloc[0].get(key_column))
        current_sid = int(features.iloc[0].get("session_id"))
        records = _person_history_rows(scenario_id, person_id, current_sid)
    else:
        # 실 DB 세션: 같은 user_id의 다른 세션을 과거 기록으로 조회
        db_sid = st.session_state.get("_monitor_db_session_id")
        if db_sid:
            records = _db_history_rows(str(db_sid))
    render_panel_banner(2, "과거 산행 기록", "기록을 선택하면 현재 산행의 위험도 추이와 과거 산행 기록을 겹쳐 비교하는 panel")
    by_order = {r["order"]: r for r in records}
    record: dict[str, Any] | None = None
    list_col, chart_col = st.columns([0.95, 2.05], gap="medium")
    with list_col:
        if records:
            # 알림 목록과 동일 규격: "시각, 최고 등급, 알림 N건" (기록 번호 미표기)
            selected_order = st.radio(
                f"기록 목록 ({len(records)}건)",
                list(by_order.keys()),
                format_func=lambda o: (
                    f"{by_order[o]['situation']}, "
                    f"최고 {by_order[o]['peak']}, 알림 {by_order[o]['alerts']}건"
                ),
                key=f"monitor_history_sel::{scenario_id}::{target}",
            )
            record = by_order[int(selected_order)]
        else:
            st.markdown(
                '<div class="panel-description">과거 세션이 없습니다. '
                '이 사용자의 산행 기록이 쌓이면 여기서 비교할 수 있습니다.</div>',
                unsafe_allow_html=True,
            )
    with chart_col:
        xs_cur = list(range(0, pos + 1))
        ys_cur = [
            to_float((dto5_sequence[i].get("risk") or {}).get("representative"))
            if i < len(dto5_sequence) else None
            for i in xs_cur
        ]
        fig = go.Figure()
        if record is not None:
            fig.add_trace(go.Scatter(
                x=list(range(len(record["risk"]))), y=record["risk"], mode="lines",
                # 범례는 "과거 산행"만 표기 (날짜와 시각은 왼쪽 기록 목록에서 확인)
                name="과거 산행",
                line={"width": 2, "color": LINE_PAST},
            ))
        # 현재 산행 = [3] 대표 위험도 흐름과 동일하게 등급 구간색 선, 과거 기록 = 연한 회색
        def _zone_of(value):
            v = value or 0.0
            return 0 if v < 0.5 else 1 if v < 0.65 else 2 if v < 0.85 else 3

        ZONE_LINE = ("#b7d7c6", "#f2d98f", "#eec18c", "#e08282")
        runs: list[tuple[int, list[int], list[float | None]]] = []
        cur_zone: int | None = None
        run_x: list[int] = []
        run_y: list[float | None] = []
        for i in range(1, len(xs_cur)):
            z = _zone_of(ys_cur[i])
            if z != cur_zone:
                if run_x:
                    runs.append((cur_zone, run_x, run_y))
                cur_zone = z
                run_x = [xs_cur[i - 1]]
                run_y = [ys_cur[i - 1]]
            run_x.append(xs_cur[i])
            run_y.append(ys_cur[i])
        if run_x:
            runs.append((cur_zone, run_x, run_y))
        for z, rx, ry in runs:
            fig.add_trace(go.Scatter(
                x=rx, y=ry, mode="lines", showlegend=False,
                line={"width": 3, "color": ZONE_LINE[z or 0]},
                hovertemplate="%{x}분차 %{y:.4f}<extra></extra>",
            ))
        # 범례 전용 항목: 현재 등급의 구간색 표시
        legend_zone = _zone_of(ys_cur[-1] if ys_cur else None)
        fig.add_trace(go.Scatter(
            x=[None], y=[None], mode="lines", name="현재 산행",
            line={"width": 3, "color": ZONE_LINE[legend_zone]},
        ))
        # 알림 시점 세모 표시 — [3] 대표 위험도 흐름과 동일 (해당 등급 글씨색, 아래 방향 세모)
        grade_ink = ("#16734f", "#8a5900", "#a8571a", "#7a1f1f")
        alerts_idx, _ = _anomaly_indices(dto5_sequence[: pos + 1])
        by_zone: dict[int, list[int]] = {}
        for i in alerts_idx:
            by_zone.setdefault(_zone_of(ys_cur[i] if i < len(ys_cur) else 0.0), []).append(i)
        for zone, marks in by_zone.items():
            fig.add_trace(go.Scatter(
                x=marks, y=[(ys_cur[i] or 0.0) + 0.05 for i in marks], mode="markers",
                showlegend=False,
                marker={"size": 11, "color": grade_ink[zone], "symbol": "triangle-down"},
                hovertemplate="%{x}분차 알림<extra></extra>",
            ))
        # 현재 수신 시점 점선
        fig.add_vline(x=pos, line_dash="dash", line_color=LINE_NORMAL)
        fig.add_annotation(
            x=pos, y=1.0, yref="y", text="현재 시점", showarrow=False,
            yanchor="bottom", font={"size": 15, "color": LINE_NORMAL},
        )
        fig.update_layout(
            title={"text": "전체 산행 위험 등급 비교" if record is not None else "대표 위험도 흐름",
                   "font": {"size": 20}, "y": 0.97, "yanchor": "top"},
            height=340,
            # 위 여백은 제목, 범례, "현재 시점" 주석 세 층이 겹치지 않을 만큼 확보
            margin={"l": 8, "r": 8, "t": 106, "b": 8},
            plot_bgcolor="#ffffff", font={"size": 16},
            # 글씨 규격은 [1] 시간별 그래프(style_feature_fig)와 동일
            legend={
                # 범례를 그래프 위로 더 띄움 — y=1.0이면 "현재 시점" 주석과 같은 자리에 겹침
                "orientation": "h", "x": 0, "xanchor": "left", "y": 1.16, "yanchor": "bottom",
                "font": {"size": 15},
                # 항목 사이 간격은 항목 폭으로 확보 (이름 끝 공백은 렌더 시 무시됨)
                "entrywidth": 112, "entrywidthmode": "pixels",
            },
        )
        # 축 글씨: [1] 그래프와 동일 (눈금 14, 축 제목 16, 현재 시점 표기는 연초록)
        fig.update_xaxes(gridcolor="#eef1ee", zeroline=False,
                         title_text=f"현재 시점: {pos}분차",
                         tickfont={"size": 14, "color": AXIS_TICK_COLOR},
                         title_font={"size": 16, "color": LINE_NORMAL})
        fig.update_yaxes(gridcolor="#eef1ee", zeroline=False, range=[0, 1],
                         tickfont={"size": 14, "color": AXIS_TICK_COLOR})
        st.plotly_chart(fig, use_container_width=True,
                        key=f"risk_history::{scenario_id}::{target}",
                        config={"displayModeBar": False})


def _render_alert_context_chart(
    features: pd.DataFrame,
    normal_frame: pd.DataFrame | None,
    alert_idx: int,
    pos: int,
    key: str,
) -> None:
    """지표 탭별 알림 전후 평균 비교 (가로 막대, 전체 폭)."""
    tabs = st.tabs([label for label, _, _ in ALERT_METRICS])
    for tab, (label, unit, column) in zip(tabs, ALERT_METRICS):
        with tab:
            stats = _alert_window_stats(features, normal_frame, column, alert_idx, pos)
            _render_alert_avg_bar(label, unit, stats, key=f"{key}::bar::{column}")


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
    render_panel_banner(1, "알림 발송 로그", "알림 시각을 선택하면 발송 전 10분의 신체 신호를 같은 사용자의 평소 산행과 비교하는 panel")
    alerts_idx, _ = _anomaly_indices(dto5_sequence[: pos + 1])
    if not alerts_idx:
        st.markdown(
            '<div class="panel-description">지금까지 수신한 구간에 발송된 알림이 없습니다.</div>',
            unsafe_allow_html=True,
        )
        return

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
        # 상단: 지표 탭 (알림 전후, 평소 산행 평균 가로 막대)
        _render_alert_context_chart(
            features, normal_frame, int(selected_idx), pos,
            key=f"alert_context::{scenario_id}::{target}",
        )
