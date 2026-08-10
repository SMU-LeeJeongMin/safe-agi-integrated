# -*- coding: utf-8 -*-
"""
scenario_spec.py — 시나리오 레지스트리 (범용 엔진용)
====================================================
엔진(window_features_generic)이 순회하는 시나리오 정의.

F1 규칙 (기존, 변경 없음)
  분단위 e1/e2 (rule_ref.compute_e1_e2, round4)
    → 윈도우 내 max 대표(각 점수) → rep = max(y_e1, y_e2)
    → y_risk_level [0.50/0.65/0.85] · y_fatigue_state [0.65/0.85]

시나리오 다중화 확장 3가지
  1) required_dynamic / required_context
     시나리오가 요구하는 입력 신호를 스펙이 선언한다. 엔진은 스펙 합집합만
     로드하므로, A1 공간 신호를 추가해도 F1 전용 세션 CSV가 깨지지 않는다.
  2) override_fn
     점수와 무관한 '규격 하드 룰'을 등급에 덮어쓴다. rep 하나만 받던 grade_fn
     으로는 A1의 R_inner 무조건 위험·접근해제 1단 하향을 표현할 수 없었다.
  3) rep_col
     대표값을 학습셋에 남길 컬럼명(선택). 없으면 미출력.

⚠️ 점수/등급의 단일 출처는 각 시나리오 model 모듈(F1=f1_model, A1=a1_model)이다.
   여기 구현은 학습셋 정답 생성용 재현이며, 상수는 a1_params/rule_ref 에서만 읽는다.

새 시나리오 = ScenarioSpec 추가. 엔진 무수정.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Callable, Sequence, Optional
import os, sys
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_PARENT = os.path.dirname(_HERE)
for _p in (_HERE, _PARENT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# rule_ref (단일 출처 f1_model 의 검산 사본) 재사용
from rule_ref import compute_e1_e2, W, K_PERSONAL_STD, STEP_BASELINE, \
    SPEED_BASELINE, SPO2_REF, SPO2_FLOOR_RANGE, ACCU_REF_MIN, HEAT_BASE, HEAT_RANGE
import a1_params as AP
import f4_params as FP
import a2_params as AP2
import e1_params as EP

# F1 기본 신호 — 기존 코드 호환용으로 이름 유지
DYNAMIC_SIGNALS = ["hr_mean_bpm", "hr_ratio_maxhr", "hr_z_personal",
                   "spo2_min_pct", "steps_1min", "speed_mean_mpm"]
CONTEXT_SIGNALS = ["cumulative_min", "heat_index", "accident_prior"]

# A1 신규 공간 신호
A1_DYNAMIC = ["dist_to_hazard_m", "off_trail_dist_m", "slope_deg",
              "approaching_flag", "accident_density",
              "hr_mean_bpm", "hr_z_personal"]
A1_CONTEXT = ["heat_index", "age_risk_weight"]


def _clipv(x, lo=0.0, hi=1.0):
    return np.clip(x, lo, hi)


def _rnd4(a):
    """rule_ref 가 분단위 round4 후 반환하므로 동일 재현."""
    return np.vectorize(lambda v: round(float(v), 4))(a)


@dataclass
class ScenarioSpec:
    id: str
    score_fn: Callable                      # (dict of np array) -> {score_col: array(분단위)}
    score_output_cols: Sequence[str]        # 윈도우 max 로 내보낼 점수 컬럼
    rep_fn: Callable                        # {score_col: 윈도우max array} -> rep array
    grades: Sequence[tuple] = ()            # [(등급컬럼, grade_fn(rep)->라벨array), ...]
    required_dynamic: Sequence[str] = ()    # 5집계(mean/max/min/std/slope) 대상. 비우면 F1 기본
    required_context: Sequence[str] = ()    # last 대상. 비우면 F1 기본
    override_fn: Optional[Callable] = None  # (labels, rep, feats, win_scores) -> labels
    rep_col: Optional[str] = None           # 대표값 출력 컬럼명(선택)
    note: str = ""

    def signals(self):
        dyn = list(self.required_dynamic) or list(DYNAMIC_SIGNALS)
        ctx = list(self.required_context) or list(CONTEXT_SIGNALS)
        return dyn, ctx


# ══════════════════════════════════════════════════════════════════
#  F1 · 피로/심박 이상  (rule_ref verbatim, 벡터화) — 기존 구현과 동일
# ══════════════════════════════════════════════════════════════════
def _f1_scores(sig):
    hr_over   = _clipv(sig["hr_ratio_maxhr"])
    spo2_drop = _clipv((SPO2_REF - sig["spo2_min_pct"]) / SPO2_FLOOR_RANGE)
    hr_z      = _clipv(sig["hr_z_personal"] / K_PERSONAL_STD)
    e1 = _clipv(0.5 * hr_over + 0.3 * spo2_drop + 0.2 * hr_z)
    step_drop  = _clipv((STEP_BASELINE - sig["steps_1min"]) / STEP_BASELINE)
    speed_drop = _clipv((SPEED_BASELINE - sig["speed_mean_mpm"]) / SPEED_BASELINE)
    move = _clipv(0.5 * step_drop + 0.5 * speed_drop)
    accu = _clipv(sig["cumulative_min"] / ACCU_REF_MIN)
    heat = _clipv((sig["heat_index"] - HEAT_BASE) / HEAT_RANGE)
    env  = _clipv(0.6 * heat + 0.4 * sig["accident_prior"])
    e2 = _clipv(W["bio"] * e1 + W["move"] * move + W["accu"] * accu + W["env"] * env)
    return {"y_e1": _rnd4(e1), "y_e2": _rnd4(e2)}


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
    required_dynamic=DYNAMIC_SIGNALS, required_context=CONTEXT_SIGNALS,
    note="생체 주축. accident_prior 는 env 항으로만(효준님 F1 입력 v1 제외 별건).",
)


# ══════════════════════════════════════════════════════════════════
#  A1 · 낭떠러지·낙석 위험 구역 접근  (회의록 7/10 §5, 상수는 a1_params)
# ══════════════════════════════════════════════════════════════════
#  a1 = approaching_flag × (0.45·proximity + 0.25·off_trail
#                           + 0.20·slope + 0.10·accident_density)
#  a2 = 0.70·a1 + 0.20·bio_confirm + 0.10·env
#  rep = max(a1, a2)
#  하드 룰: R_inner 진입 → level 4 / approaching=false → 1단 하향
# ------------------------------------------------------------------
def _a1_scores(sig):
    # proximity — dist=inf(위험 POI 미확보)면 clip 으로 0이 되어 안전측
    prox = _clipv(1.0 - sig["dist_to_hazard_m"] / AP.R_OUTER)
    # off_trail — GPS 오차 버퍼를 뺀 뒤 정규화
    off_raw = np.maximum(sig["off_trail_dist_m"] - AP.OFF_TRAIL_BUFFER, 0.0)
    off = _clipv(off_raw / AP.D_MAX)
    slope = _clipv((sig["slope_deg"] - AP.SLOPE_LO) / (AP.SLOPE_HI - AP.SLOPE_LO))
    dens = _clipv(sig["accident_density"])
    agew = _clipv(sig["age_risk_weight"])
    gate = _clipv(sig["approaching_flag"])

    if AP.AGE_WEIGHT_MODE == "multiply":
        w = AP.W_A1
        core = (w["proximity"] * prox + w["off_trail"] * off
                + w["slope"] * slope + w["density"] * (dens * agew))
    else:
        w = AP.W_A1_INDEPENDENT
        core = (w["proximity"] * prox + w["off_trail"] * off + w["slope"] * slope
                + w["density"] * dens + w["age"] * agew)
    a1 = _clipv(gate * core)

    bio = _clipv(sig["hr_z_personal"] / AP.Z_MAX)
    env = _clipv((sig["heat_index"] - AP.HEAT_BASE) / AP.HEAT_RANGE)
    a2 = _clipv(AP.W_A2["a1"] * a1 + AP.W_A2["bio_confirm"] * bio
                + AP.W_A2["env"] * env)
    return {"y_a1": _rnd4(a1), "y_a2": _rnd4(a2)}


def _a1_rep(ws):
    return np.maximum(ws["y_a1"], ws["y_a2"])


def _a1_level(rep):
    """점수 기반 level 0~3 (F1과 동일 컷오프). 하드 룰은 override 에서."""
    lv = np.zeros(rep.shape, dtype=int)
    lv[rep >= AP.CUT_CAUTION] = 1
    lv[rep >= AP.CUT_WARNING] = 2
    lv[rep >= AP.CUT_DANGER] = 3
    return lv


def _a1_label_from_level(lv):
    return np.vectorize(lambda v: AP.LEVEL_LABEL.get(int(v), "정상"),
                        otypes=[object])(lv)


def _a1_label(rep):
    return _a1_label_from_level(_a1_level(rep))


def _a1_override(labels, rep, feats, win_scores):
    """
    규격 판정(judge_approach) 하드 룰 — 회의록 7/10.
    적용 순서가 중요: 하향을 먼저, 반경 진입을 나중에.
    반경 진입은 '생체 무관·안전 우선'이라 어떤 하향보다 우선한다.
    """
    lv = np.asarray(labels["y_a1_level"], dtype=int).copy()

    if AP.HARD_RULE_AWAY_DOWNGRADE and "approaching_flag__max" in feats:
        away = np.asarray(feats["approaching_flag__max"]) <= 0.0
        lv[away] = np.maximum(lv[away] - 1, 0)

    if AP.HARD_RULE_INNER_RADIUS and "dist_to_hazard_m__min" in feats:
        inner = np.asarray(feats["dist_to_hazard_m__min"]) <= AP.R_INNER
        lv[inner] = 4

    labels["y_a1_level"] = lv
    labels["y_a1_label"] = _a1_label_from_level(lv)
    return labels


A1 = ScenarioSpec(
    id="A1", score_fn=_a1_scores, score_output_cols=["y_a1", "y_a2"],
    rep_fn=_a1_rep,
    grades=[("y_a1_level", _a1_level), ("y_a1_label", _a1_label)],
    required_dynamic=A1_DYNAMIC, required_context=A1_CONTEXT,
    override_fn=_a1_override,
    rep_col="y_a1_rep",
    note=("공간·지형 주축, 생체는 확신도 보조. 상수 다수 회의 확정 대기 "
          f"(a1_params.A1_PARAM_VERSION={AP.A1_PARAM_VERSION})."),
)


# ══════════════════════════════════════════════════════════════════
#  F4 · 개인 체력 기반 코스 실시간 재추천  (상수: f4_params)
# ══════════════════════════════════════════════════════════════════
#  demand   = 0.50·slope + 0.30·remaining + 0.20·difficulty
#  cap_eff  = fitness_level × (1 − 0.40·accu)
#  f4_1     = clip(demand × (1.40 − 0.80·cap_eff))        코스 부담
#  f4_2     = 0.55·f4_1 + 0.30·strain + 0.15·accu         복합
#  rep      = max(f4_1, f4_2) → 유지 / 완화 코스 / 하산 코스
# ------------------------------------------------------------------
F4_DYNAMIC = ["slope_deg", "remaining_dist_m", "trail_difficulty",
              "hr_ratio_maxhr", "spo2_min_pct"]
F4_CONTEXT = ["cumulative_min", "fitness_level", "past_load"]


def _f4_scores(sig):
    slope = _clipv((sig["slope_deg"] - FP.SLOPE_LO) / (FP.SLOPE_HI - FP.SLOPE_LO))
    remain = _clipv(sig["remaining_dist_m"] / FP.REMAIN_REF_M)
    diff = _clipv(sig["trail_difficulty"])
    wd = FP.W_DEMAND
    demand = _clipv(wd["slope"] * slope + wd["remaining"] * remain
                    + wd["difficulty"] * diff)

    accu = _clipv(sig["cumulative_min"] / FP.ACCU_REF_MIN)
    # 과거 부하가 높으면 수용력이 깎인다(회복 미완)
    fit = _clipv(sig["fitness_level"] * (1.0 - 0.25 * _clipv(sig["past_load"])))
    cap_eff = _clipv(fit * (1.0 - FP.CAP_DECAY * accu))
    gain = FP.CAP_GAIN_HI - (FP.CAP_GAIN_HI - FP.CAP_GAIN_LO) * cap_eff
    f4_1 = _clipv(demand * gain)

    hr_over = _clipv((sig["hr_ratio_maxhr"] - FP.HR_OVER_LO)
                     / (FP.HR_OVER_HI - FP.HR_OVER_LO))
    spo2_drop = _clipv((FP.SPO2_REF - sig["spo2_min_pct"]) / FP.SPO2_FLOOR_RANGE)
    strain = _clipv(FP.W_STRAIN["hr"] * hr_over + FP.W_STRAIN["spo2"] * spo2_drop)

    wf = FP.W_F4
    f4_2 = _clipv(wf["course"] * f4_1 + wf["strain"] * strain + wf["accu"] * accu)
    return {"y_f4_course": _rnd4(f4_1), "y_f4_combined": _rnd4(f4_2)}


def _f4_rep(ws):
    return np.maximum(ws["y_f4_course"], ws["y_f4_combined"])


def _f4_action_code(rep):
    a = np.zeros(rep.shape, dtype=int)
    a[rep >= FP.CUT_EASE] = 1
    a[rep >= FP.CUT_DESCEND] = 2
    return a


def _f4_action(rep):
    return np.vectorize(lambda v: FP.ACTION_LABEL[int(v)], otypes=[object])(
        _f4_action_code(rep))


def _f4_override(labels, rep, feats, win_scores):
    """규격 하드 룰: SpO2 위험(90 미만)이면 완화가 아니라 하산."""
    code = np.asarray(labels["y_f4_action_code"], dtype=int).copy()
    if FP.HARD_RULE_SPO2_DESCEND and "spo2_min_pct__min" in feats:
        danger = np.asarray(feats["spo2_min_pct__min"]) < FP.SPO2_DANGER
        code[danger] = 2
    labels["y_f4_action_code"] = code
    labels["y_f4_action"] = np.vectorize(
        lambda v: FP.ACTION_LABEL[int(v)], otypes=[object])(code)
    return labels


F4 = ScenarioSpec(
    id="F4", score_fn=_f4_scores,
    score_output_cols=["y_f4_course", "y_f4_combined"],
    rep_fn=_f4_rep,
    grades=[("y_f4_action_code", _f4_action_code), ("y_f4_action", _f4_action)],
    required_dynamic=F4_DYNAMIC, required_context=F4_CONTEXT,
    override_fn=_f4_override, rep_col="y_f4_rep",
    note=("잔여 코스 부담 대비 개인 수용력. fitness_level 정박점(국민체력100) "
          f"확인 대기 ({FP.F4_PARAM_VERSION})."),
)


# ══════════════════════════════════════════════════════════════════
#  A2 · 야생동물 출몰 지역 진입  (상수: a2_params)
# ══════════════════════════════════════════════════════════════════
A2_DYNAMIC = ["dist_to_sighting_m", "motion_anomaly", "hr_z_personal"]
A2_CONTEXT = ["sighting_recency_h", "animal_risk_grade", "hour_of_day"]


def _a2_night_weight(hour):
    w = np.zeros(np.shape(hour), dtype=float)
    h = np.asarray(hour).astype(int)
    w[np.isin(h, AP2.DUSK_HOURS)] = AP2.DUSK_W
    w[np.isin(h, AP2.NIGHT_HOURS)] = AP2.NIGHT_W
    return w


def _a2_scores(sig):
    prox = _clipv(1.0 - sig["dist_to_sighting_m"] / AP2.R_SIGHT_OUTER)
    recency = _clipv(1.0 - sig["sighting_recency_h"] / AP2.RECENCY_REF_H)
    grade = _clipv(sig["animal_risk_grade"])
    night = _a2_night_weight(sig["hour_of_day"])
    w1 = AP2.W_A2_1
    a2_1 = _clipv(w1["proximity"] * prox + w1["recency"] * recency
                  + w1["grade"] * grade + w1["night"] * night)
    motion = _clipv(sig["motion_anomaly"] / AP2.MOTION_ANOMALY_REF)
    bio = _clipv(sig["hr_z_personal"] / AP2.Z_MAX)
    w2 = AP2.W_A2_2
    a2_2 = _clipv(w2["a2_1"] * a2_1 + w2["motion"] * motion + w2["bio"] * bio)
    return {"y_a2_zone": _rnd4(a2_1), "y_a2_combined": _rnd4(a2_2)}


def _a2_rep(ws):
    return np.maximum(ws["y_a2_zone"], ws["y_a2_combined"])


def _a2_level(rep):
    lv = np.zeros(rep.shape, dtype=int)
    lv[rep >= AP2.CUT_CAUTION] = 1
    lv[rep >= AP2.CUT_WARNING] = 2
    lv[rep >= AP2.CUT_DANGER] = 3
    return lv


def _a2_label(rep):
    return np.vectorize(lambda v: AP2.LEVEL_LABEL[int(v)], otypes=[object])(
        _a2_level(rep))


def _a2_override(labels, rep, feats, win_scores):
    """프론트 통과 기준: 출몰 반경 진입 시 알림 발생 → level ≥ 2(경고)."""
    lv = np.asarray(labels["y_a2_level"], dtype=int).copy()
    if AP2.HARD_RULE_SIGHT_RADIUS and "dist_to_sighting_m__min" in feats:
        inside = np.asarray(feats["dist_to_sighting_m__min"]) <= AP2.R_SIGHT_INNER
        lv[inside] = np.maximum(lv[inside], 2)
    labels["y_a2_level"] = lv
    labels["y_a2_label"] = np.vectorize(
        lambda v: AP2.LEVEL_LABEL[int(v)], otypes=[object])(lv)
    return labels


A2 = ScenarioSpec(
    id="A2", score_fn=_a2_scores,
    score_output_cols=["y_a2_zone", "y_a2_combined"],
    rep_fn=_a2_rep,
    grades=[("y_a2_level", _a2_level), ("y_a2_label", _a2_label)],
    required_dynamic=A2_DYNAMIC, required_context=A2_CONTEXT,
    override_fn=_a2_override, rep_col="y_a2_rep",
    note=f"⚠️ 정박점 미확보 — 구조 검증용. {AP2.A2_ANCHOR_STATUS}",
)


# ══════════════════════════════════════════════════════════════════
#  E1 · 복합 생체·물리 이상 + 무응답 → 자동 구조  (상수: e1_params)
# ══════════════════════════════════════════════════════════════════
#  점수 컬럼은 y_er1/y_er2 — y_e1 은 F1 소유이므로 절대 재사용 금지.
#  지속시간을 '신호'로 상류에서 계산해 받아 분단위 오라클 안에서 표현한다.
# ------------------------------------------------------------------
E1_DYNAMIC = ["impact_peak_g", "impact_recency_min",
              "no_motion_dur_min", "no_response_dur_min", "hr_z_personal"]
E1_CONTEXT = ["hour_of_day"]


def _e1_scores(sig):
    # 래치된 충격 크기 — 순간 g 를 그대로 쓰면 다음 분에 조건이 풀린다
    impact = _clipv(sig["impact_peak_g"] / EP.IMPACT_G_REF)
    nomot = _clipv(sig["no_motion_dur_min"] / EP.NO_MOTION_REF_MIN)
    hr = _clipv(sig["hr_z_personal"] / EP.Z_MAX)
    w1 = EP.W_ER1
    er1 = _clipv(w1["impact"] * impact + w1["no_motion"] * nomot + w1["hr"] * hr)
    noresp = _clipv(sig["no_response_dur_min"] / EP.T3_NO_RESPONSE_MIN)
    w2 = EP.W_ER2
    er2 = _clipv(w2["er1"] * er1 + w2["no_response"] * noresp)
    # 이상신호 개수 — 프론트 통과 기준 "2개 이상"을 하드 룰에서 쓰기 위해 점수로 내보냄
    nsig = ((sig["impact_recency_min"] <= EP.IMPACT_LATCH_MIN).astype(float)
            + (sig["no_motion_dur_min"] >= EP.NO_MOTION_MIN_THRESHOLD).astype(float)
            + (sig["hr_z_personal"] >= EP.HR_Z_THRESHOLD).astype(float))
    return {"y_er1": _rnd4(er1), "y_er2": _rnd4(er2), "y_er_nsig": nsig}


def _e1_rep(ws):
    return np.maximum(ws["y_er1"], ws["y_er2"])


def _e1_level(rep):
    lv = np.zeros(rep.shape, dtype=int)
    lv[rep >= EP.CUT_L1] = 1
    lv[rep >= EP.CUT_L2] = 2
    lv[rep >= EP.CUT_L3] = 3
    return lv


def _e1_action(rep):
    return np.vectorize(lambda v: EP.ESCALATION_LABEL[int(v)], otypes=[object])(
        _e1_level(rep))


def _e1_override(labels, rep, feats, win_scores):
    """
    규격 에스컬레이션 하드 룰. 적용 순서: 2개 이상 → 무응답 승격.
      · 이상신호 2개 이상        → level ≥ 2 (앱 팝업 = 긴급 단계 진입)
      · 위 + 무응답 ≥ T2        → level 3 (보호자 문자, trigger T-2)
      · 위 + 무응답 ≥ T3        → level 4 (구조 요청, trigger T-3)
    """
    lv = np.asarray(labels["y_e1_level"], dtype=int).copy()
    nsig = np.asarray(win_scores.get("y_er_nsig", np.zeros_like(rep)))
    multi = nsig >= EP.MIN_ABNORMAL_FOR_EMERGENCY

    if EP.HARD_RULE_TWO_SIGNALS:
        lv[multi] = np.maximum(lv[multi], 2)

    if EP.HARD_RULE_NO_RESPONSE and "no_response_dur_min__max" in feats:
        nr = np.asarray(feats["no_response_dur_min__max"])
        lv[multi & (nr >= EP.T2_NO_RESPONSE_MIN)] = 3
        lv[multi & (nr >= EP.T3_NO_RESPONSE_MIN)] = 4

    labels["y_e1_level"] = lv
    labels["y_e1_action"] = np.vectorize(
        lambda v: EP.ESCALATION_LABEL[int(v)], otypes=[object])(lv)
    labels["y_e1_trigger"] = np.vectorize(
        lambda v: EP.TRIGGER_TYPE[int(v)], otypes=[object])(lv)
    return labels


E1 = ScenarioSpec(
    id="E1", score_fn=_e1_scores,
    score_output_cols=["y_er1", "y_er2", "y_er_nsig"],
    rep_fn=_e1_rep,
    grades=[("y_e1_level", _e1_level), ("y_e1_action", _e1_action),
            ("y_e1_trigger", lambda rep: np.vectorize(
                lambda v: EP.TRIGGER_TYPE[int(v)], otypes=[object])(_e1_level(rep)))],
    required_dynamic=E1_DYNAMIC, required_context=E1_CONTEXT,
    override_fn=_e1_override, rep_col="y_er_rep",
    note=f"⚠️ 정박점 2겹 미확보 — 구조 검증용. {EP.E1_ANCHOR_STATUS}",
)


REGISTRY = {"F1": F1, "A1": A1, "F4": F4, "A2": A2, "E1": E1}

# 정박점이 확보된(=모델 학습에 바로 쓸 수 있는) 시나리오만 추린 뷰
READY = {"F1": F1, "A1": A1, "F4": F4}
STRUCTURAL_ONLY = {"A2": A2, "E1": E1}
