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

import grade_labels as GL      # 라벨 문자열 정본

_HERE = os.path.dirname(os.path.abspath(__file__))
_PARENT = os.path.dirname(_HERE)
for _p in (_HERE, _PARENT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# rule_ref (단일 출처 f1_model 의 검산 사본) 재사용
from rule_ref import compute_e1_e2, W, K_PERSONAL_STD, STEP_BASELINE, \
    SPEED_BASELINE, SPO2_REF, SPO2_FLOOR_RANGE, ACCU_REF_MIN, HEAT_BASE, HEAT_RANGE
import hr_axis as HA
import a1_params as AP
import f4_params as FP
import a2_params as AP2
import e1_params as EP
import f2_params as F2P
import f3_params as F3P
import a5_params as A5P
import e2_params as E2P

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


def _require_feats(scenario_id, rule_name, feats, *keys):
    """
    하드 룰이 요구하는 집계 컬럼이 실제로 있는지 확인한다.

    ⚠️ 8차 F3 사고 방지용. `if "x__min" in feats:` 형태의 관용구는 신호가 dynamic
    이 아니라 context 로 분류돼 __min/__max 가 아예 만들어지지 않을 때 **조용히
    아무 일도 하지 않는다**(하드룰 미발동). 엔진의 _check_columns 와 같은 원칙으로
    명시적으로 실패시킨다.
    """
    miss = [k for k in keys if k not in feats]
    if miss:
        raise KeyError(
            f"[{scenario_id}] 하드룰 '{rule_name}' 이 요구하는 집계 컬럼 없음: "
            f"{', '.join(miss)}\n"
            f"  → 해당 신호가 required_context(집계 last)로 분류돼 있지 않은지 확인. "
            f"__min/__max 를 쓰려면 required_dynamic 이어야 합니다."
        )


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
    # 11차 확정(안 2) — 두 심박 축은 **기준점 위 초과분**만 잰다. 정본: hr_axis.py
    hr_over   = _clipv((sig["hr_ratio_maxhr"] - HA.RATIO_HIKE_FLOOR)
                       / (HA.RATIO_CEILING - HA.RATIO_HIKE_FLOOR))
    # SpO2 미측정(NaN) → 기여 0. **f1_model.compute_e1_e2 의 기존 규약과 동일**
    #   spo2_drop = ... if spo2 is not None else 0.0
    # 실 DB 는 env='real' SpO2 가 0건이라 전 행이 미측정이다. 규약이 이미 있으므로
    # 여기서 새 결정을 내리는 것이 아니라 같은 규약을 벡터 경로에 옮긴 것이다.
    # 합성은 NaN 을 내지 않으므로 출력이 바뀌지 않는다.
    _spo2 = np.asarray(sig["spo2_min_pct"], float)
    spo2_drop = np.where(np.isnan(_spo2), 0.0,
                         _clipv((SPO2_REF - np.nan_to_num(_spo2, nan=SPO2_REF))
                                / SPO2_FLOOR_RANGE))
    hr_z      = _clipv((sig["hr_z_personal"] - HA.Z_BASE) / (HA.Z_MAX - HA.Z_BASE))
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


# ⚠️ [12차] F1 은 9종 중 **유일하게 params 라벨 딕트가 없는** 시나리오였다.
#    라벨 문자열과 컷오프가 둘 다 이 함수 본문에 박혀 있었고, 그래서
#    {정상·주의·경고·위험} 이 저장소에 5벌이 되는 마지막 한 벌이 여기였다.
#    라벨은 grade_labels 로 옮긴다. **컷오프 0.50/0.65/0.85 는 회의 확정값이므로
#    값을 바꾸지 않고 이름만 붙인다** — 소관은 Model/f1_model.py(B 영역)다.
F1_CUT_CAUTION, F1_CUT_WARNING, F1_CUT_DANGER = 0.50, 0.65, 0.85
# 피로 상태는 위험 등급과 다른 축이다 — 컷이 2개뿐이고 주의 대역이 없다.
F1_FATIGUE_CUT_REST, F1_FATIGUE_CUT_STOP = 0.65, 0.85


def _grade_risk(rep):
    normal, caution, warning, danger = GL.RISK4
    lab = np.full(rep.shape, normal, dtype=object)
    lab[rep >= F1_CUT_CAUTION] = caution
    lab[rep >= F1_CUT_WARNING] = warning
    lab[rep >= F1_CUT_DANGER] = danger
    return lab


def _grade_fatigue(rep):
    normal, rest, stop = GL.F1_FATIGUE
    lab = np.full(rep.shape, normal, dtype=object)
    lab[rep >= F1_FATIGUE_CUT_REST] = rest
    lab[rep >= F1_FATIGUE_CUT_STOP] = stop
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

    if AP.AGE_WEIGHT_MODE == "off":
        # 🔴 [12차 결정] 연령 가중 축 제거. 사유는 a1_params.AGE_WEIGHT_MODE 주석.
        #    가중치는 multiply 판을 그대로 쓰고 **연령 곱만 뺀다** — 가중을 재배분하면
        #    다른 축의 해석까지 바뀐다(컷오프가 경사 단위로 읽히는 것이 깨진다).
        w = AP.W_A1
        core = (w["proximity"] * prox + w["off_trail"] * off
                + w["slope"] * slope + w["density"] * dens)
    elif AP.AGE_WEIGHT_MODE == "multiply":
        w = AP.W_A1
        core = (w["proximity"] * prox + w["off_trail"] * off
                + w["slope"] * slope + w["density"] * (dens * agew))
    else:
        w = AP.W_A1_INDEPENDENT
        core = (w["proximity"] * prox + w["off_trail"] * off + w["slope"] * slope
                + w["density"] * dens + w["age"] * agew)
    a1 = _clipv(gate * core)

    bio = HA.bio_axis(sig["hr_z_personal"])         # 정상 산행 대역은 0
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

    if AP.HARD_RULE_AWAY_DOWNGRADE:
        _require_feats("A1", "approaching=false → 1단 하향", feats,
                       "approaching_flag__max")
        away = np.asarray(feats["approaching_flag__max"]) <= 0.0
        lv[away] = np.maximum(lv[away] - 1, 0)

    if AP.HARD_RULE_INNER_RADIUS:
        _require_feats("A1", "R_INNER 진입 → level 4", feats,
                       "dist_to_hazard_m__min")
        inner = np.asarray(feats["dist_to_hazard_m__min"]) <= AP.R_INNER
        if getattr(AP, "HARD_RULE_INNER_REQUIRES_OFFTRAIL", False):
            # [승인 대기 · a1_params 상단 참조] 실측 위험 표지는 등산로 **옆에**
            # 세워져 있어서, 정상 통행만으로 25m 안에 든다. A1 의 정의는
            # "지정로 이탈 후 위험 지점 접근" 이므로 이탈을 함께 본다.
            _require_feats("A1", "R_INNER 진입 + 지정로 이탈", feats,
                           "off_trail_dist_m__max")
            inner = inner & (np.asarray(feats["off_trail_dist_m__max"])
                             > AP.OFFTRAIL_MIN_M)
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
    # 체력 감쇠율: 기본은 상수 CAP_DECAY. 효준님 함수 확정 시 스위치로 교체(무회귀).
    if getattr(FP, "USE_CAP_DECAY_FN", False) and "age" in sig:
        decay = FP.cap_decay_rate(sig["age"], sig.get("gender", "M"), sig["past_load"])
    else:
        decay = FP.CAP_DECAY
    cap_eff = _clipv(fit * (1.0 - decay * accu))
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
    if FP.HARD_RULE_SPO2_DESCEND:
        _require_feats("F4", "SpO2 하한 → 하산 코스", feats, "spo2_min_pct__min")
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
    # 🔴 최근성은 **근접에 곱한다.** 더하면 안 된다.
    #    종전에는 가중합이라 1.2km 밖 목격이 1시간 전이면 rep 0.350 →
    #    level 1(주의)이 떴다. **거기 있지도 않은 사람에게 경보가 나간다.**
    #    '얼마나 최근인가' 는 '얼마나 가까운가' 위에서만 뜻이 있다 —
    #    멀면 최근성도 의미가 없다.
    #    (A1 의 approaching_flag 가 근접에 곱해지는 것과 같은 성격이다)
    recency = _clipv(1.0 - sig["sighting_recency_h"] / AP2.RECENCY_REF_H) * prox
    grade = _clipv(sig["animal_risk_grade"])
    night = _a2_night_weight(sig["hour_of_day"])
    w1 = AP2.W_A2_1
    a2_1 = _clipv(w1["proximity"] * prox + w1["recency"] * recency
                  + w1["grade"] * grade + w1["night"] * night)
    motion = _clipv(sig["motion_anomaly"] / AP2.MOTION_ANOMALY_REF)
    bio = HA.bio_axis(sig["hr_z_personal"])         # 정상 산행 대역은 0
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
    if AP2.HARD_RULE_SIGHT_RADIUS:
        _require_feats("A2", "출몰 반경 진입 → level ≥ 2", feats,
                       "dist_to_sighting_m__min")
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
    hr = HA.bio_axis(sig["hr_z_personal"])          # 정상 산행 대역은 0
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

    if EP.HARD_RULE_NO_RESPONSE:
        _require_feats("E1", "무응답 지속 → 에스컬레이션", feats,
                       "no_response_dur_min__max")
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


# ══════════════════════════════════════════════════════════════════
#  F2 · 위험 점수 임계 초과 → 회복 산행 유도  (상수: f2_params)
# ══════════════════════════════════════════════════════════════════
# f2_1 = 0.30·hr_over + 0.20·hr_z + 0.20·stress + 0.30·fatigue   (생체·심리·피로)
# f2_2 = 0.60·f2_1 + 0.22·heat + 0.18·alt, ×체력보정                (환경·수용력)
#        fatigue = 0.55·spo2_drop + 0.45·accu  (검증표 '피로도' 축 — 9차 추가)
# rep  = max(f2_1, f2_2) → risk level.  ※ y_e2(F1) 회피: y_f2_*
# ------------------------------------------------------------------
F2_DYNAMIC = ["hr_ratio_maxhr", "hr_z_personal", "stress_index", "spo2_min_pct"]
F2_CONTEXT = ["heat_index", "altitude_m", "fitness_level", "cumulative_min"]


def _f2_scores(sig):
    hr_over = _clipv((sig["hr_ratio_maxhr"] - F2P.HR_OVER_LO)
                     / (F2P.HR_OVER_HI - F2P.HR_OVER_LO))
    hr_z = HA.bio_axis(sig["hr_z_personal"])        # 정상 산행 대역은 0
    # 기기 규격 0~100 → 안정 상한(LO) 이하 0, 높음 하한(HI) 이상 1 포화
    stress = _clipv((sig["stress_index"] - F2P.STRESS_LO)
                    / (F2P.STRESS_HI - F2P.STRESS_LO))
    # 피로도 축 — F1 의 피로 정의에서 저산소·누적시간만 취한다(f2_params 참조)
    spo2_drop = _clipv((SPO2_REF - sig["spo2_min_pct"]) / SPO2_FLOOR_RANGE)
    accu = _clipv(sig["cumulative_min"] / ACCU_REF_MIN)
    wf = F2P.W_F2_FATIGUE
    fatigue = _clipv(wf["spo2"] * spo2_drop + wf["accu"] * accu)
    w1 = F2P.W_F2_1
    f2_1 = _clipv(w1["hr"] * hr_over + w1["z"] * hr_z + w1["stress"] * stress
                  + w1["fatigue"] * fatigue)

    heat = _clipv((sig["heat_index"] - F2P.HEAT_BASE) / F2P.HEAT_RANGE)
    alt = _clipv((sig["altitude_m"] - F2P.ALT_BASE) / F2P.ALT_SPAN)
    fit = _clipv(sig["fitness_level"])
    fit_gain = F2P.FIT_GAIN_HI - (F2P.FIT_GAIN_HI - F2P.FIT_GAIN_LO) * fit
    w2 = F2P.W_F2_2
    core = w2["bio"] * f2_1 + w2["heat"] * heat + w2["alt"] * alt
    f2_2 = _clipv(core * fit_gain)
    return {"y_f2_risk": _rnd4(f2_1), "y_f2_combined": _rnd4(f2_2)}


def _f2_rep(ws):
    return np.maximum(ws["y_f2_risk"], ws["y_f2_combined"])


def _f2_level(rep):
    lv = np.zeros(rep.shape, dtype=int)
    lv[rep >= F2P.CUT_CAUTION] = 1
    lv[rep >= F2P.CUT_WARNING] = 2
    lv[rep >= F2P.CUT_DANGER] = 3
    return lv


def _f2_label(rep):
    return np.vectorize(lambda v: F2P.LEVEL_LABEL[int(v)], otypes=[object])(_f2_level(rep))


def _f2_advice(rep):
    """행동 라벨. 프론트 검증표 통과 기준이 '위험 점수 초과 시 회복 산행 안내'이므로
    등급만으로 끝내지 않고 행동을 명시한다(F4 y_f4_action·F3 y_f3_action 과 동일 규약).
    ⚠️ f2_params.RECOVERY_ADVISE_LEVEL 이 8차부터 정의만 되고 미사용이었다 — 9차 Phase 2 연결."""
    lv = _f2_level(rep)
    return np.where(lv >= F2P.RECOVERY_ADVISE_LEVEL,
                    F2P.ADVICE_LABEL[1], F2P.ADVICE_LABEL[0]).astype(object)


F2 = ScenarioSpec(
    id="F2", score_fn=_f2_scores,
    score_output_cols=["y_f2_risk", "y_f2_combined"],
    rep_fn=_f2_rep,
    grades=[("y_f2_level", _f2_level), ("y_f2_label", _f2_label),
            ("y_f2_advice", _f2_advice)],
    required_dynamic=F2_DYNAMIC, required_context=F2_CONTEXT,
    rep_col="y_f2_rep",
    note=("복합 위험(심박·스트레스·기상·고도) → 회복 산행. y_e2(F1) 회피 위해 "
          f"y_f2_* 사용. 컷오프 v0 역산 대기(Phase 3). {F2P.F2_ANCHOR_STATUS} "
          f"({F2P.F2_PARAM_VERSION})."),
)


# ══════════════════════════════════════════════════════════════════
#  F3 · 일몰 임박 → 하산 권고  (상수: f3_params)  DTO-5 descent_warning
# ══════════════════════════════════════════════════════════════════
# margin = min_to_sunset − expected_descent_min
# f3 = 0.80·clip((BUFFER−margin)/SPAN) + 0.20·느린이동 ; 하드룰 margin≤0 → level≥2
# ------------------------------------------------------------------
# min_to_sunset·expected_descent_min 은 분마다 변하는 시변 신호이며, 하드룰이
# __min/__max 를 참조한다 → context(집계 last)가 아니라 dynamic 이어야 한다.
# (8차 v0 은 context 로 등록해 하드룰이 무동작했다. f3_params 상단 변경 이력 참조)
# margin 을 상류에서 신호로 방출받는다(E1 impact_latch 원칙 계승). 이유 2가지.
#  (a) 하드룰이 정확해진다 — feats 로 min(a)−max(b) 를 쓰면 min(a−b) 의 하한이라
#      위험 방향으로 과대 발동한다(창 13분에서 실측 146건). __min 이 곧 최악 분.
#  (b) 컬럼 낭비 제거 — min_to_sunset 은 창 안에서 기울기 −1 직선이라 mean/max/min
#      이 사실상 동일했다(실측 std 232.22 동일, |corr(y)| 0.283~0.284).
F3_DYNAMIC = ["descent_speed_mpm", "sunset_margin_min"]
# 원 신호는 context(last)로 유지 — margin 이 같아도 '늦은 시각'과 '먼 거리'는 다른
# 상황이므로 모델에 분리해 준다. hour_of_day 는 시각 맥락.
# ⚠️ required_context 를 빈 리스트로 두면 ScenarioSpec.signals() 의
#    `required_context or CONTEXT_SIGNALS` 때문에 F1 기본 context 를 조용히 요구한다.
F3_CONTEXT = ["min_to_sunset", "expected_descent_min", "hour_of_day"]


def _f3_scores(sig):
    # margin 은 상류 신호. min_to_sunset − expected_descent_min 을 여기서 다시
    # 계산하지 않는다(정의 이중화 금지 — 상류/오라클이 어긋나면 추적 불가).
    margin = sig["sunset_margin_min"]
    m_risk = _clipv((F3P.SAFETY_BUFFER_MIN - margin) / F3P.MARGIN_SPAN)
    slow = _clipv((F3P.DESCENT_SLOW_REF_MPM - sig["descent_speed_mpm"])
                  / F3P.DESCENT_SLOW_REF_MPM)
    w = F3P.W_F3
    f3 = _clipv(w["margin"] * m_risk + w["slow"] * slow)
    return {"y_f3": _rnd4(f3)}


def _f3_rep(ws):
    return ws["y_f3"]


def _f3_level(rep):
    lv = np.zeros(rep.shape, dtype=int)
    lv[rep >= F3P.CUT_CAUTION] = 1
    lv[rep >= F3P.CUT_WARNING] = 2
    lv[rep >= F3P.CUT_DANGER] = 3
    return lv


def _f3_action(rep):
    return np.vectorize(lambda v: F3P.LEVEL_LABEL[int(v)], otypes=[object])(_f3_level(rep))


def _f3_override(labels, rep, feats, win_scores):
    """
    하드 룰: 일몰 전 하산 불가(margin ≤ 0) → level ≥ 2(지금 하산).

    윈도우 내 **최악 분**을 기준으로 본다. margin 이 상류 신호이므로
    sunset_margin_min__min 이 곧 min(margin) — 근사 없는 정확식이다.
    """
    lv = np.asarray(labels["y_f3_level"], dtype=int).copy()
    if F3P.HARD_RULE_PAST_SUNSET:
        _require_feats("F3", "margin ≤ 0 → level ≥ 2", feats,
                       "sunset_margin_min__min")
        past = np.asarray(feats["sunset_margin_min__min"]) <= 0
        lv[past] = np.maximum(lv[past], 2)
    labels["y_f3_level"] = lv
    labels["y_f3_action"] = np.vectorize(
        lambda v: F3P.LEVEL_LABEL[int(v)], otypes=[object])(lv)
    return labels


F3 = ScenarioSpec(
    id="F3", score_fn=_f3_scores, score_output_cols=["y_f3"],
    rep_fn=_f3_rep,
    grades=[("y_f3_level", _f3_level), ("y_f3_action", _f3_action)],
    required_dynamic=F3_DYNAMIC, required_context=F3_CONTEXT,
    override_fn=_f3_override, rep_col="y_f3_rep",
    note=("일몰 여유(margin) 기반 하산 권고 → descent_warning. synth 방출 완료. "
          "일몰 정박점은 KASI API 미연결(PLACEHOLDER), 컷오프는 [제안]·승인 대기 "
          f"({F3P.F3_PARAM_VERSION})."),
)


# ══════════════════════════════════════════════════════════════════
#  A5 · 사고 다발 지역 진입  (상수: a5_params)  DTO-5 alerts[], location
# ══════════════════════════════════════════════════════════════════
# a5_1 = 0.45·proximity + 0.25·density + 0.20·slope + 0.10·severity
# a5_2 = 0.70·a5_1 + 0.20·env + 0.10·alt ; rep = max ; 하드룰 핵심반경 → level≥2
# ------------------------------------------------------------------
A5_DYNAMIC = ["dist_to_accident_cluster_m", "slope_deg"]
A5_CONTEXT = ["accident_cluster_density", "accident_severity", "heat_index", "altitude_m"]


def _a5_scores(sig):
    prox = _clipv(1.0 - sig["dist_to_accident_cluster_m"] / A5P.R_CLUSTER_OUTER)
    density = _clipv(sig["accident_cluster_density"])
    slope = _clipv((sig["slope_deg"] - A5P.SLOPE_LO) / (A5P.SLOPE_HI - A5P.SLOPE_LO))
    severity = _clipv(sig["accident_severity"])
    w1 = A5P.W_A5_1
    a5_1 = _clipv(w1["proximity"] * prox + w1["density"] * density
                  + w1["slope"] * slope + w1["severity"] * severity)

    heat = _clipv((sig["heat_index"] - A5P.HEAT_BASE) / A5P.HEAT_RANGE)
    alt = _clipv((sig["altitude_m"] - A5P.ALT_BASE) / A5P.ALT_SPAN)
    w2 = A5P.W_A5_2
    a5_2 = _clipv(w2["a5_1"] * a5_1 + w2["env"] * heat + w2["alt"] * alt)
    return {"y_a5_1": _rnd4(a5_1), "y_a5_2": _rnd4(a5_2)}


def _a5_rep(ws):
    return np.maximum(ws["y_a5_1"], ws["y_a5_2"])


def _a5_level(rep):
    lv = np.zeros(rep.shape, dtype=int)
    lv[rep >= A5P.CUT_CAUTION] = 1
    lv[rep >= A5P.CUT_WARNING] = 2
    lv[rep >= A5P.CUT_DANGER] = 3
    return lv


def _a5_label(rep):
    return np.vectorize(lambda v: A5P.LEVEL_LABEL[int(v)], otypes=[object])(_a5_level(rep))


def _a5_override(labels, rep, feats, win_scores):
    """하드 룰: 사고 클러스터 핵심 반경 진입 → level ≥ 2(경고)."""
    lv = np.asarray(labels["y_a5_level"], dtype=int).copy()
    if A5P.HARD_RULE_CLUSTER_RADIUS:
        _require_feats("A5", "클러스터 핵심 반경 진입 → level ≥ 2", feats,
                       "dist_to_accident_cluster_m__min")
        inner = np.asarray(feats["dist_to_accident_cluster_m__min"]) <= A5P.R_CLUSTER_INNER
        lv[inner] = np.maximum(lv[inner], 2)
    labels["y_a5_level"] = lv
    labels["y_a5_label"] = np.vectorize(
        lambda v: A5P.LEVEL_LABEL[int(v)], otypes=[object])(lv)
    return labels


A5 = ScenarioSpec(
    id="A5", score_fn=_a5_scores, score_output_cols=["y_a5_1", "y_a5_2"],
    rep_fn=_a5_rep,
    grades=[("y_a5_level", _a5_level), ("y_a5_label", _a5_label)],
    required_dynamic=A5_DYNAMIC, required_context=A5_CONTEXT,
    override_fn=_a5_override, rep_col="y_a5_rep",
    note=("사고 다발 클러스터 근접(A1 구조 계승). 소방청 31,526행 → 439 클러스터. "
          "10차 READY 전환 — 근접·밀도·심각도·경사·고도 5축이 모두 실측 정박이고 "
          "반경 2종은 쌍상관 밀도표에서 근거화, 컷오프는 역산 완료. "
          f"({A5P.A5_PARAM_VERSION})"),
)


# ══════════════════════════════════════════════════════════════════
#  E2 · 기상 급변 + 사용자 이상 동시 → E-Call   (상수: e2_params)
# ══════════════════════════════════════════════════════════════════
#  점수 컬럼은 y_ee1/y_ee2/y_ee_joint/y_ee_gate — y_e2 는 F1 소유이므로 재사용 금지.
#  동시성을 가중합이 아니라 곱(기하평균) 게이트로 표현한다(e2_params 판단 3).
#    user    = 0.50·hr_z_n + 0.50·no_motion_n        (E1 W_ER1 에서 impact 제거·재정규화)
#    weather = 0.75·weather_risk + 0.25·deterior_n   (E1 W_ER2 의 '지속' 항 0.25 계승)
#    joint   = sqrt(user · weather)                  ← 한쪽이 0 이면 0
#  낙뢰는 연속 점수에 넣지 않고 하드룰 전용(이중계상 회피 · 판단 4).
#  ⚠️ lightning_flag / weather_deterioration_dur_min 은 하드룰이 __max 를 참조하므로
#     반드시 required_dynamic 이어야 한다(context 로 분류하면 조용히 무동작 — F3 결함 ①).
# ------------------------------------------------------------------
E2_DYNAMIC = ["weather_risk_score", "weather_deterioration_dur_min",
              "lightning_flag", "hr_z_personal", "no_motion_dur_min"]
E2_CONTEXT = ["hour_of_day"]


def _e2_scores(sig):
    # 사용자 이상 축 — 원신호에서 다시 계산한다. F1 의 y_e1 컬럼을 읽지 않는다(순환참조).
    hr = HA.bio_axis(sig["hr_z_personal"])          # 정상 산행 대역은 0
    nomot = _clipv(sig["no_motion_dur_min"] / EP.NO_MOTION_REF_MIN)
    wu = E2P.W_E2_USER
    user = _clipv(wu["hr"] * hr + wu["no_motion"] * nomot)

    # 기상 축
    wxr = _clipv(sig["weather_risk_score"])
    wxd = _clipv(sig["weather_deterioration_dur_min"] / E2P.WX_DETERIOR_REF_MIN)
    ww = E2P.W_E2_WEATHER
    weather = _clipv(ww["risk"] * wxr + ww["duration"] * wxd)

    # 동시성 결합 — 분 단위 오라클로 계산해야 한다.
    # sqrt(max(u)·max(w)) ≠ max(sqrt(u·w)) 이므로 window max 는 joint 에 직접 걸어야 한다.
    joint = _clipv(np.sqrt(user * weather))

    # 축 발동 개수 — 하드룰(2축 동시)에서 쓰기 위해 점수로 내보내 window max 를 통과시킨다.
    gate = ((wxr >= E2P.WX_RISK_THRESHOLD).astype(float)
            + ((sig["hr_z_personal"] >= EP.HR_Z_THRESHOLD)
               | (sig["no_motion_dur_min"] >= EP.NO_MOTION_MIN_THRESHOLD)).astype(float))
    return {"y_ee1": _rnd4(user), "y_ee2": _rnd4(weather),
            "y_ee_joint": _rnd4(joint), "y_ee_gate": gate}


def _e2_rep(ws):
    # 대표값은 joint 단독. max(user, weather) 를 쓰면 단일 축 단독 발동이 되살아난다.
    return ws["y_ee_joint"]


def _e2_level(rep):
    lv = np.zeros(rep.shape, dtype=int)
    lv[rep >= E2P.CUT_L1] = 1
    lv[rep >= E2P.CUT_L2] = 2
    lv[rep >= E2P.CUT_L3] = 3
    return lv


def _e2_action(rep):
    return np.vectorize(lambda v: E2P.ESCALATION_LABEL[int(v)], otypes=[object])(
        _e2_level(rep))


def _e2_override(labels, rep, feats, win_scores):
    """
    적용 순서: 낙뢰 → 2축 동시.
      · 낙뢰 감지                    → level ≥ 2 (생체 무관 하산 권고)
      · 기상 급변 AND 사용자 이상     → level ≥ 3 (E-Call 조건 발동 = 검증표 통과 기준)
    descent_warning 은 F3 와 같은 DTO-5 필드이므로 라벨 스케일을 F3 체계로 사상하고
    reason 우선순위를 함께 내보낸다(정민님 인계).
    """
    lv = np.asarray(labels["y_ee_level"], dtype=int).copy()

    if E2P.HARD_RULE_LIGHTNING:
        _require_feats("E2", "낙뢰 감지 → 하산 권고", feats, "lightning_flag__max")
        lit = np.asarray(feats["lightning_flag__max"]) > 0
        lv[lit] = np.maximum(lv[lit], 2)

    if E2P.HARD_RULE_SIMULTANEOUS:
        gate = np.asarray(win_scores.get("y_ee_gate", np.zeros_like(rep)))
        both = gate >= E2P.MIN_AXES_FOR_ECALL
        lv[both] = np.maximum(lv[both], 3)

    labels["y_ee_level"] = lv
    labels["y_ee_action"] = np.vectorize(
        lambda v: E2P.ESCALATION_LABEL[int(v)], otypes=[object])(lv)
    labels["y_ee_descent"] = np.vectorize(
        lambda v: E2P.DESCENT_LABEL[int(v)], otypes=[object])(lv)
    labels["y_ee_descent_reason"] = np.where(
        lv >= E2P.DESCENT_REASON_PRIORITY_LEVEL, E2P.DESCENT_REASON, "")
    return labels


E2 = ScenarioSpec(
    id="E2", score_fn=_e2_scores,
    score_output_cols=["y_ee1", "y_ee2", "y_ee_joint", "y_ee_gate"],
    rep_fn=_e2_rep,
    grades=[("y_ee_level", _e2_level), ("y_ee_action", _e2_action),
            ("y_ee_descent", lambda rep: np.vectorize(
                lambda v: E2P.DESCENT_LABEL[int(v)], otypes=[object])(_e2_level(rep))),
            ("y_ee_descent_reason", lambda rep: np.where(
                _e2_level(rep) >= E2P.DESCENT_REASON_PRIORITY_LEVEL,
                E2P.DESCENT_REASON, ""))],
    required_dynamic=E2_DYNAMIC, required_context=E2_CONTEXT,
    override_fn=_e2_override, rep_col="y_ee_rep",
    note=("기상 급변 × 사용자 이상 동시성(곱 게이트). E1 의 하위 조건부가 아니다 — "
          f"충격·응답 신호를 쓰지 않는다. ⚠️ {E2P.E2_ANCHOR_STATUS}"),
)


REGISTRY = {"F1": F1, "A1": A1, "F4": F4, "A2": A2, "E1": E1,
            "F2": F2, "F3": F3, "A5": A5, "E2": E2}   # 9종 완성

# 정박점이 확보된(=모델 학습에 바로 쓸 수 있는) 시나리오만 추린 뷰
# ── 학습 투입 가능 ────────────────────────────────────────
# [11차] A2·E1 승격. 근거는 정박점 상태이지 신호 존재가 아니다.
#
#   A2  MEASURED:pois.cate_cd=700930 (곰·멧돼지·유기견·뱀 60점)
#       + MODELED:sighting_recency_h = 상시
#       표지판에는 시각이 없다. 값을 지어내지 않고 **성격을 바꿨다** —
#       상시 구역은 최근성 축에서 최악측이고, 최근성은 근접에 곱한다.
#       (a2_params · scenario_spec._a2_scores 참조)
#
#   E1  OUTCOME_PROXY:충격 임계 = 실측 정상 활동 p999 x 1.25
#       + MEASURED:emergency_triggers T-3 실측 1,272건
#       낙상 라벨은 여전히 0건이다. 정상 분포 상단에서 유도한 값이므로
#       `OUTCOME_PROXY` 이고, 낙상 실측이 오면 교체한다.
#
# E2 는 남는다. 기상 신호를 만들 수는 있으나(heat_index 와 같은 Open-Meteo
# archive) **극한 대역이 데이터에 없다** — WS p99 6.6 m/s < 강풍주의보 14.
# 정점 등급(하산 권고·E-Call)이 도달 불가인 채로 READY 에 올리면
# test_grade_reachability 가 막는 그 상태가 된다.
#   E2  OFFICIAL_DERIVED:기상청 특보 발령 기준
#       종전에는 "결합식 미확정 · 협의 대상" 이었다. 그 전제는 정박점이
#       **데이터에서만** 나온다는 것이었는데, 이 축에는 공인 기준이 이미 있다.
#       기상청 특보 임계(강풍 14/21 · 호우 20/30 · 한파 -12/-15 · 폭염 33/35)로
#       결합하면 `WX_RISK_THRESHOLD = 0.50` 이 곧 **'주의보 발령 수준'** 이다.
#       컷오프가 점수가 아니라 특보 단위로 읽힌다.
#
#       ⚠️ 음성 결과는 그대로 유효하다 — 산악사고는 평범한 날씨에 일어난다
#          (WS p99 6.6 m/s). 이 축은 **기상 자체의 위험도**를 재는 것이고,
#          사고 상관은 별개 문제다. 그 둘을 섞지 않는다.
READY = {"F1": F1, "A1": A1, "F4": F4, "F3": F3, "F2": F2, "A5": A5,
         "A2": A2, "E1": E1, "E2": E2}
STRUCTURAL_ONLY = {}
