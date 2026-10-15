# F1 시나리오

from __future__ import annotations

import streamlit as st

from core.contracts import ScenarioDefinition, ScenarioPayload
from scenarios.common import (
    render_anchor,
    render_back_buttons,
    render_payload_messages,
    render_source_waiting_card,
    render_trainset_picker,
)

# F1이 선택된 뒤에만 import된다.
from components.sidebar import render_sidebar, render_sidebar_topbar
from scenarios.f1.title_panel import render_title_panel
from scenarios.f1.dto1_input_panel import render_dto1_input_panel
from scenarios.f1.feature_engineering_panel import render_feature_engineering_panel
from scenarios.f1.model_explanation_panel import render_model_explanation_panel
from scenarios.f1.whatif_panel import render_whatif_panel
from scenarios.f1.personalization_panel import render_personalization_panel
from scenarios.f1.dto5_panel import render_dto5_panel
from scenarios.f1.inferenceresult_panel import render_inferenceresult_panel
from utils.explanation import make_reason_text


# 피로 상태 → 알림 레벨 (core.trainset.ALERT_LEVEL_BY_STATE 와 같은 규약)
_ALERT_LEVEL_BY_STATE = {"휴식 권고": 1, "즉시 중단": 2}


def _active_alert(sequence: list | None, index: int) -> dict | None:
    """선택 시점에 유지 중인 가장 최근 알림과 그 발송 분

    알림은 피로 상태가 올라가는 분에만 alerts[] 에 기록됨 (알림 트래픽 억제 규약).
    그래서 위험도가 가장 높은 분(기본 선택 시점)에는 alerts[] 가 비어 있어
    DTO-5 패널이 "현재 알림 없음"으로 보이는 문제가 있었음.
    상태가 내려가지 않은 동안은 직전 발송 알림이 유효하므로 그것을 찾아 반환함.
    DTO-5 원본(JSON)은 바꾸지 않고 화면 표시에만 씀
    """
    if not sequence or index is None:
        return None
    last = None
    for minute_index, item in enumerate(sequence[: int(index) + 1]):
        if not isinstance(item, dict):
            continue
        state = (item.get("fatigue") or {}).get("state")
        state_level = _ALERT_LEVEL_BY_STATE.get(str(state), 0)
        fired = item.get("alerts") or []
        if fired:
            last = {"alert": fired[0], "index": minute_index, "minute": item.get("minute")}
        elif last is not None and state_level < int(last["alert"].get("level") or 0):
            last = None  # 상태가 알림 레벨 아래로 내려가면 알림 해제
    return last


def render(payload: ScenarioPayload, definition: ScenarioDefinition) -> None:
    del definition

    # 학습셋(Input/F1/synth)이 있으면 사이드바에서 관찰 대상(사용자, 상황)을
    # 선택하게 하고, 선택된 세션으로 payload를 교체한다.
    render_sidebar_topbar("?page=dashboard&scenario=F1")
    payload = render_trainset_picker(payload, "F1")

    selected_idx = render_sidebar(
        payload.features,
        payload.dto5_sequence,
        scenario_code="F1",
    )

    render_back_buttons()
    render_payload_messages(payload)

    if payload.item_count <= 0:
        render_anchor("dashboard-top")
        render_title_panel(row=None, dto5=None, report=payload.report)
        render_source_waiting_card(payload, "F1")
        return

    row = payload.row_at(selected_idx)
    dto5 = payload.dto5_at(selected_idx)
    reason_text = make_reason_text(row, dto5)

    render_anchor("dashboard-top")
    render_title_panel(row=row, dto5=dto5, report=payload.report)
    st.markdown('<div style="height:44px;"></div>', unsafe_allow_html=True)

    render_anchor("dto1-input-panel")
    render_dto1_input_panel(row, payload.features, payload.dto5_sequence)

    render_anchor("feature-engineering-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    render_feature_engineering_panel(row, payload.features, payload.dto5_sequence)

    render_anchor("model-explanation-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    # [3] 라이브 중계용 현재 세션 데이터 (세션, 사용자 변경 시 함께 갱신)
    st.session_state["_broadcast_feed"] = (payload.features, payload.dto5_sequence)
    render_model_explanation_panel(row, dto5, reason_text, explanation=payload.explanation)

    render_anchor("whatif-simulating-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    render_whatif_panel(row, dto5)

    render_anchor("maml-personalization-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    render_personalization_panel(row, dto5)

    render_anchor("dto5-output-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    render_dto5_panel(row, dto5, reason_text,
                      active_alert=_active_alert(payload.dto5_sequence, selected_idx))

    render_anchor("inferenceresult-save-panel")
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    render_inferenceresult_panel(row, dto5, reason_text)