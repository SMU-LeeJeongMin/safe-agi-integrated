# -*- coding: utf-8 -*-
"""
scenario_spec.py — 시나리오 레지스트리 (범용 엔진용)
====================================================
엔진(window_features_generic)이 순회하는 시나리오 정의.
스키마·rule_ref·window_features_fast 역추적으로 확정한 F1 규칙:

  분단위 e1/e2 (rule_ref.compute_e1_e2, round4)
    → 윈도우 내 max 대표(각 점수)
    → rep = max(y_e1, y_e2)
    → y_risk_level = risk_level(rep) [0.50/0.65/0.85]
    → y_fatigue_state = [0.65/0.85]  (정상/휴식 권고/즉시 중단)

검증: rep=max(e1,e2) 로 y_risk_level·y_fatigue_state 실데이터 100% 재현 확인.
새 시나리오 = ScenarioSpec 추가. 엔진 무수정.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Callable, Sequence
import os, sys
import numpy as np

# rule_ref (단일 출처 f1_model 의 검산 사본) 재사용
_HERE = os.path.dirname(os.path.abspath(__file__))
_PARENT = os.path.dirname(_HERE)
for _p in (_HERE, _PARENT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from rule_ref import compute_e1_e2, W, K_PERSONAL_STD, STEP_BASELINE, \
    SPEED_BASELINE, SPO2_REF, SPO2_FLOOR_RANGE, ACCU_REF_MIN, HEAT_BASE, HEAT_RANGE

DYNAMIC_SIGNALS = ["hr_mean_bpm", "hr_ratio_maxhr", "hr_z_personal",
                   "spo2_min_pct", "steps_1min", "speed_mean_mpm"]
CONTEXT_SIGNALS = ["cumulative_min", "heat_index", "accident_prior"]


def _clipv(x, lo=0.0, hi=1.0):
    return np.clip(x, lo, hi)


@dataclass
class ScenarioSpec:
    id: str
    score_fn: Callable            # sig(dict of np array) -> {score_col: array(분단위)}
    score_output_cols: Sequence[str]   # 윈도우 max 로 내보낼 점수 컬럼
    rep_fn: Callable              # {score_col: 윈도우max array} -> rep array
    grades: Sequence[tuple] = ()  # [(등급컬럼, grade_fn(rep)->라벨array), ...]
    note: str = ""


# ══════════════════════════════════════════════════════════════════
#  F1 · 피로/심박 이상  (rule_ref verbatim, 벡터화)
# ══════════════════════════════════════════════════════════════════
def _f1_scores(sig):
    hr_over  = _clipv(sig["hr_ratio_maxhr"])
    spo2_drop= _clipv((SPO2_REF - sig["spo2_min_pct"]) / SPO2_FLOOR_RANGE)
    hr_z     = _clipv(sig["hr_z_personal"] / K_PERSONAL_STD)
    e1 = _clipv(0.5*hr_over + 0.3*spo2_drop + 0.2*hr_z)
    step_drop = _clipv((STEP_BASELINE - sig["steps_1min"]) / STEP_BASELINE)
    speed_drop= _clipv((SPEED_BASELINE - sig["speed_mean_mpm"]) / SPEED_BASELINE)
    move = _clipv(0.5*step_drop + 0.5*speed_drop)
    accu = _clipv(sig["cumulative_min"] / ACCU_REF_MIN)
    heat = _clipv((sig["heat_index"] - HEAT_BASE) / HEAT_RANGE)
    env  = _clipv(0.6*heat + 0.4*sig["accident_prior"])
    e2 = _clipv(W["bio"]*e1 + W["move"]*move + W["accu"]*accu + W["env"]*env)
    # rule_ref 은 분단위 round4 후 반환 → 동일 재현 위해 round4
    rnd = np.vectorize(lambda v: round(float(v), 4))
    return {"y_e1": rnd(e1), "y_e2": rnd(e2)}
    
def _f1_rep(ws):
    return np.maximum(ws["y_e1"], ws["y_e2"])

def _grade_risk(rep):
    lab = np.full(rep.shape, "정상", dtype=object)
    lab[rep >= 0.50] = "주의"; lab[rep >= 0.65] = "경고"; lab[rep >= 0.85] = "위험"
    return lab

def _grade_fatigue(rep):
    lab = np.full(rep.shape, "정상", dtype=object)
    lab[rep >= 0.65] = "휴식 권고"; lab[rep >= 0.85] = "즉시 중단"
    return lab

F1 = ScenarioSpec(
    id="F1", score_fn=_f1_scores, score_output_cols=["y_e1", "y_e2"],
    rep_fn=_f1_rep,
    grades=[("y_risk_level", _grade_risk), ("y_fatigue_state", _grade_fatigue)],
    note="생체 주축. accident_prior 는 env 항으로만(효준님 F1 입력 v1 제외 별건).",
)

# ── 확장 스텁 (규칙만 채우면 엔진 자동 순회) ──────────────────
# A1 = ScenarioSpec("A1", _a1_scores, ["y_a1"], _a1_rep,
#     grades=[("y_a1_level", _grade_risk)], note="age_risk_weight·지형. 공식 확정 후.")
# A2/F4/E1 동일 패턴.

REGISTRY = {"F1": F1}

