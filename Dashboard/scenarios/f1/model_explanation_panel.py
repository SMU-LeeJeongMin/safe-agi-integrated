# [3] Model Explanation Panel
# 모델이 해당 시점에서 특정 위험 등급과 피로 상태를 판단한 이유를 설명

from __future__ import annotations

import html
from typing import Any

import pandas as pd
import streamlit as st

from components.layout import render_risk_gauge
from components.panel_kit import (
    render_subsection,
    render_panel_banner,
    step_card,
)
from Model.f1_model import (
    ACCU_REF_MIN,
    HEAT_BASE,
    HEAT_RANGE,
    RATIO_HIKE_FLOOR,
    RATIO_CEILING,
    Z_BASE,
    Z_MAX,
    SPEED_BASELINE,
    SPO2_FLOOR_RANGE,
    SPO2_REF,
    STEP_BASELINE,
    W,
)
from utils.explanation import (
    HR_OVERLOAD_RATIO,
    build_feature_importance,
    RISK_CAUTION,
    RISK_DANGER,
    RISK_WARNING,
    to_bool,
    to_float,
)


def _clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(x)))


def _safe(value: object) -> str:
    return html.escape("" if value is None else str(value))


def _risk_zone_text(rep: float) -> str:
    if rep < RISK_CAUTION:
        return f"현재 대표 위험도 {rep:.4f}는 정상 구간입니다."
    if rep < RISK_WARNING:
        return f"현재 대표 위험도 {rep:.4f}는 주의 구간입니다."
    if rep < RISK_DANGER:
        return f"현재 대표 위험도 {rep:.4f}는 경고 구간입니다."
    return f"현재 대표 위험도 {rep:.4f}는 위험 구간입니다."


def _risk_zone_class(rep: float) -> str:
    if rep < RISK_CAUTION:
        return "risk-zone-normal"
    if rep < RISK_WARNING:
        return "risk-zone-caution"
    if rep < RISK_DANGER:
        return "risk-zone-warning"
    return "risk-zone-danger"


def _score_components(row: pd.Series) -> dict[str, float]:
    """model/f1_model.py와 같은 정규화 흐름을 화면 설명용으로 계산한다."""
    # 11차 확정(안 2) — 두 심박 축은 기준점 위 초과분만 잼.
    # 화면 설명이 모델과 다른 공식을 그리면 사용자는 모델이 하지 않은
    # 계산을 근거로 보게 됨 — f1_model과 같은 식 유지 (정본: hr_axis.py)
    hr_ratio = _clip((to_float(row.get("hr_ratio_maxhr")) - RATIO_HIKE_FLOOR)
                     / (RATIO_CEILING - RATIO_HIKE_FLOOR))
    spo2 = to_float(row.get("spo2_min_pct"))
    spo2_drop = _clip((SPO2_REF - spo2) / SPO2_FLOOR_RANGE) if spo2 else 0.0
    hr_z_norm = _clip((to_float(row.get("hr_z_personal")) - Z_BASE) / (Z_MAX - Z_BASE))

    step_drop = _clip((STEP_BASELINE - to_float(row.get("steps_1min"))) / STEP_BASELINE)
    speed_drop = _clip((SPEED_BASELINE - to_float(row.get("speed_mean_mpm"))) / SPEED_BASELINE)
    move = _clip(0.5 * step_drop + 0.5 * speed_drop)

    accu = _clip(to_float(row.get("cumulative_min")) / ACCU_REF_MIN)
    heat_index = to_float(row.get("heat_index"))
    heat = _clip((heat_index - HEAT_BASE) / HEAT_RANGE) if heat_index else 0.0
    accident_prior = _clip(to_float(row.get("accident_prior")))
    env = _clip(0.6 * heat + 0.4 * accident_prior)

    e1_calc = _clip(0.5 * hr_ratio + 0.3 * spo2_drop + 0.2 * hr_z_norm)
    e2_calc = _clip(W["bio"] * e1_calc + W["move"] * move + W["accu"] * accu + W["env"] * env)

    return {
        "hr_ratio": hr_ratio,
        "spo2_drop": spo2_drop,
        "hr_z_norm": hr_z_norm,
        "step_drop": step_drop,
        "speed_drop": speed_drop,
        "move": move,
        "accu": accu,
        "heat": heat,
        "accident_prior": accident_prior,
        "env": env,
        "e1_calc": e1_calc,
        "e2_calc": e2_calc,
    }


def _render_step_card(title: str, summary: str, value: object, formulas: list[tuple[str, str]]) -> None:
    st.markdown(step_card(title, summary, value, formulas), unsafe_allow_html=True)



def _fatigue_rule_text(row: pd.Series, fatigue_state: str) -> str:
    overload = to_bool(row.get("hr_overload_5min"))
    spo2_grade = str(row.get("spo2_grade"))
    rest_due = to_bool(row.get("rest_due_90min"))
    return (
        f"과부하 5분 지속 = {overload}\n"
        f"SpO2 등급 = {spo2_grade}\n"
        f"90분 휴식 주기 = {rest_due}"
    )


# 로드맵 길: 직선 구간 + 둥근 코너의 비탈길.
# 왼쪽 가장자리에서 들어와 -> 오른쪽 U턴 -> 왼쪽 U턴 -> 좁은 계단식 하강 -> 중앙 종점.
MODEL_STAGES = [
    {"name": "e1_biometric", "desc": "생체 신호만 반영한 위험 점수",
     "formula": "e1 = 0.5×심박 부담도 + 0.3×SpO2 저하 + 0.2×개인 편차"},
    {"name": "e2_combined", "desc": "생체, 이동량, 누적 시간, 환경을 반영한 종합 점수",
     "formula": "e2 = 0.55×e1 + 0.20×이동 저하 + 0.15×누적 + 0.10×환경"},
]

REP_FORMULA = "representative = max(e1_biometric, e2_combined)"

# DNN 모드용 카드 문구
#   제목에는 출처를 적지 않음 — 섹션 설명이 이미 DNN 출력임을 말하고 있어
#   카드마다 반복하면 군더더기가 됨. 근사 정확도는 제목 옆 i에 둠
#   (규칙 공식은 학습 라벨의 원천이라 툴팁에 함께 표기)
MODEL_STAGES_DNN = [
    {"name": "e1_biometric", "desc": "생체 신호 위험 점수",
     "formula": ("DNN 출력. 규칙 공식 e1(0.5×심박 부담 + 0.3×SpO2 저하 "
                 "+ 0.2×개인 편차)을 학습한 근사값 (test MAE 0.0152, 상관 0.980)")},
    {"name": "e2_combined", "desc": "종합 위험 점수",
     "formula": ("DNN 출력. 규칙 공식 e2(0.55×e1 + 0.20×이동 저하 "
                 "+ 0.15×누적 + 0.10×환경)를 학습한 근사값 (test MAE 0.0269)")},
]

REP_FORMULA_DNN = ("representative = max(e1, e2). 등급은 학습한 모델(DNN)이 냅니다. "
                   "다만 가장 높은 위험 등급만은 모델에 맡기지 않고, 확정 공식으로 "
                   "계산한 위험 점수가 0.85를 넘으면 위험으로 올립니다 "
                   "(학습 자료에 위험 사례가 없어 모델이 그 등급을 배우지 못했기 때문)")


def _formula_tooltip(formula: str | None) -> str:
    """제목 옆 i 아이콘에 원본 계산식(대입값 없음)을 표시하는 툴팁 HTML"""
    if not formula:
        return ""
    return (
        '<span class="dto1-tooltip" aria-label="계산식 보기" style="margin-left:6px;">i'
        f'<span class="dto1-tooltip-text">{_safe(formula)}</span>'
        '</span>'
    )


def _render_model_cards(values: dict[str, float], rep: float,
                        stages: list[dict] | None = None,
                        rep_formula: str | None = None) -> None:
    """모델 단계들을 카드 행으로 표현한다. 마지막 대표값 카드만 초록으로 강조.

    모델 추가 시 MODEL_STAGES에 항목 하나만 추가하면 열이 늘어난다.
    stages, rep_formula를 주면 카드 문구를 바꿔 쓸 수 있다 (DNN 모드)
    """
    cards: list[str] = []
    for stage in (stages or MODEL_STAGES):
        value = values.get(stage["name"], 0.0)
        cards.append(
            '<div class="model3-card">'
            f'<div class="model3-name">{stage["name"]}{_formula_tooltip(stage.get("formula"))}</div>'
            f'<div class="model3-value">{value:.4f}</div>'
            f'<div class="model3-desc">{stage["desc"]}</div>'
            '</div>'
        )
    cards.append(
        '<div class="model3-card highlight">'
        f'<div class="model3-name">representative{_formula_tooltip(rep_formula or REP_FORMULA)}</div>'
        f'<div class="model3-value">{rep:.4f}</div>'
        '<div class="model3-desc">e1과 e2 중 더 큰 값을 대표 위험도로 사용</div>'
        '</div>'
    )
    columns = len(cards)
    st.markdown(
        f'<div class="model3-grid" style="grid-template-columns: repeat({columns}, minmax(0, 1fr));">'
        + "".join(cards)
        + '</div>',
        unsafe_allow_html=True,
    )


# ── 규칙 기반 판정 설명 (LLM 미사용) ──────────────────────
#
# 통합 시나리오 8종은 scenarios/scenario_kit이 공용으로 붙이지만, F1은 통합 뷰
# 구조가 생기기 전에 만든 전용 페이지라 rulebook에 f1_params 모듈이 없음.
# 그래서 F1 판정 규칙(Model/dto5.risk_level)과 재계산 경로(build_whatif_features
# + infer_f1)를 훅으로 넘겨 같은 문장 생성기를 그대로 재사용함

# Model/dto5.risk_level의 컷오프와 동일. 값이 바뀌면 여기도 함께 고쳐야 함
_F1_ZONES = [(0.50, "주의"), (0.65, "경고"), (0.85, "위험")]
_F1_LEVEL_LABEL = {0: "정상", 1: "주의", 2: "경고", 3: "위험"}


def _f1_level(row: pd.Series, overrides: dict[str, float]) -> int:
    """F1 등급 재판정 (What-If 패널과 같은 재계산 경로 사용)"""
    from Model.f1_model import infer_f1
    from utils.explanation import build_whatif_features

    def _pick(column: str, default: float) -> float:
        if column in overrides:
            return float(overrides[column])
        return to_float(row.get(column), default)

    features = build_whatif_features(
        row=row,
        changed_hr=_pick("hr_mean_bpm", 120.0),
        changed_spo2=_pick("spo2_min_pct", 95.0),
        changed_steps=_pick("steps_1min", 30.0),
        changed_heat_index=_pick("heat_index", 28.0),
    )
    result = infer_f1(features)
    return int(result.get("risk", {}).get("level", 0))


def _render_f1_judgement_narrative(row: pd.Series, dto5: dict) -> None:
    """F1 판정 설명 카드"""
    from scenarios.f1.whatif_panel import METRICS as F1_WHATIF_METRICS
    from scenarios.scenario_kit import render_judgement_narrative_standalone

    render_judgement_narrative_standalone(
        "F1", row, dto5, F1_WHATIF_METRICS,
        zones_fn=lambda: _F1_ZONES,
        level_fn=_f1_level,
        level_label_fn=lambda level: _F1_LEVEL_LABEL.get(int(level), "-"),
    )


def render_model_explanation_panel(
    row: pd.Series,
    dto5: dict,
    reason_text: str,
    explanation: dict[str, Any] | None = None,
) -> None:
    render_panel_banner(3, "Model Explanation Panel", "변환된 feature를 기반으로 위험도와 피로 상태가 어떻게 계산되는지 보여주는 panel")

    risk = dto5.get("risk", {})
    fatigue = dto5.get("fatigue", {})
    fatigue_state = fatigue.get("state", "-")
    comp = _score_components(row)

    # [3]의 판정 값은 DNN 출력이 정본 (점수 e1, e2와 등급).
    # 엔진(torch, 학습 산출물)이 없는 환경에서는 규칙 공식 값으로 강등하고 안내
    from core import engine_bridge

    dnn = engine_bridge.predict_minute(row, "F1")
    if dnn is not None:
        e1 = to_float(dnn.get("e1"))
        e2 = to_float(dnn.get("e2"))
        rep = max(e1, e2)
        dnn_label = str(dnn.get("risk_level", "-"))
        confidence = to_float(dnn.get("confidence"))
        override = bool(dnn.get("rule_override"))
    else:
        e1 = to_float(risk.get("e1_biometric"))
        e2 = to_float(risk.get("e2_combined"))
        rep = to_float(risk.get("representative"))
        dnn_label, confidence, override = None, None, False

    _render_model_cards(
        {"e1_biometric": e1, "e2_combined": e2}, rep,
        stages=(MODEL_STAGES_DNN if dnn is not None else None),
        rep_formula=(REP_FORMULA_DNN if dnn is not None else None),
    )
    if dnn is None:
        st.markdown(
            '<div class="safe-muted" style="margin-top:6px;">DNN 엔진 미연결 '
            '(torch 또는 학습 산출물 없음) — 규칙 공식 값으로 표시 중입니다.</div>',
            unsafe_allow_html=True,
        )

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    render_subsection("위험 등급 그래프")
    st.markdown(
        '<div class="panel-description">대표 위험도가 정상, 주의, 경고, 위험 중 어느 등급 구간에 위치하는지 표시합니다.</div>',
        unsafe_allow_html=True,
    )
    render_risk_gauge(rep)
    st.markdown('<div style="height:14px;"></div>', unsafe_allow_html=True)
    # 판정의 근거 카드: 등급/상태 캡슐 요약을 먼저, 그 아래 근거 목록 (해석은 i 툴팁)
    del reason_text  # 판단 근거는 아래에서 구조화된 형태로 직접 그린다
    from scenarios.f1.whatif_panel import GRADE_CHIP_TONES, GRADE_COLORS

    # 등급은 DNN 출력 (미연결 시 규칙 등급으로 강등)
    risk_label = dnn_label if dnn_label is not None else str(risk.get("label", "-"))
    chip_color = GRADE_COLORS.get(risk_label, "#16734f")
    chip_bg, _chip_border = GRADE_CHIP_TONES.get(risk_label, ("#eef1e8", "#dfe6d6"))
    reason_lines: list[str] = []
    if override:
        # 이중 안전장치 발동 분이라도 DNN 점수 자체가 이미 위험 구간이면 모델 판정과 같은 결론임.
        #   종전 문구("모델 판정 대신")는 이 경우에도 규칙이 판정을 대신한 것처럼 읽혀 정정함.
        #   학습셋 실측: 안전장치 발동 112분 전부 DNN 점수가 이미 0.85 이상
        from Model.dto5 import risk_level as _v15_level

        if _v15_level(rep)[0] >= 3:
            reason_lines.append(
                f'<div class="story-item"><span>모델(DNN) 위험 점수는 {rep:.4f}로 위험 구간(0.85 이상)이며, '
                '확정 공식 점수도 0.85를 넘어 이중 안전장치와 같은 결론입니다</span></div>'
            )
        else:
            reason_lines.append(
                '<div class="story-item"><span>확정 공식으로 계산한 위험 점수가 0.85를 넘어, '
                '모델 판정 대신 위험 등급을 적용했습니다</span></div>'
            )
    for item in build_feature_importance(row, dto5):
        hint = item.get("hint")
        # hint 내 개행은 툴팁 줄바꿈으로 변환 (괄호 보충 설명을 다음 줄에 배치)
        hint_html = _safe(hint).replace("\n", "<br/>") if hint else ""
        tooltip_html = (
            '<span class="dto1-tooltip" aria-label="설명 보기" style="margin-left:6px;">i'
            f'<span class="dto1-tooltip-text">{hint_html}</span>'
            '</span>'
            if hint
            else ""
        )
        reason_lines.append(
            f'<div class="story-item"><span>{_safe(item["reason"])}{tooltip_html}</span></div>'
        )
    st.markdown(
        (
            '<div class="safe-card">'
            '<div class="whatif-side-status" style="margin-bottom:14px;">'
            f'위험 등급 <span class="whatif-chip" style="color:{chip_color}; background:{chip_bg};">{_safe(risk_label)}</span>'
            + (f'&nbsp;모델 신뢰도 <span class="whatif-chip">{confidence:.0%}</span>'
               if confidence is not None else "")
            + f'&nbsp;피로 상태 <span class="whatif-chip">{_safe(fatigue_state)}</span>'
            '</div>'
            '<b style="color:#374151; font-size:1.06rem; font-weight:800;">판정의 근거</b>'
            f'<div class="safe-muted" style="margin-top:4px;">{"".join(reason_lines)}</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )

    # 판정 설명 카드 미표시 (2026-08-21) — 사유는 scenario_kit.py의 같은 자리 주석 참조
    # _render_f1_judgement_narrative(row, dto5)

    # 기준 분포 대조. F1은 ScenarioView를 쓰지 않는 전용 페이지라 view가 없음.
    # None을 넘기면 시나리오 ID가 F1로 잡히며 peer_ref가 F1 항목 구성을 고름
    from scenarios.scenario_kit import render_peer_comparison

    render_peer_comparison(None, row, dto5)

    # 계산 단계 카드는 라이브 중계(모델 계산 과정)로 대체되어 미표시
    # (모델 코드 수령 후 이 아래에 모델 기준 기여도 섹션 추가 예정)
    del explanation

    # 모델 학습 과정 동적 목업 (교수님 요청 — 모델 코드 확정 시 실제 로그로 교체)
    from components.panel_kit import render_training_progress_mockup

    render_training_progress_mockup("F1")