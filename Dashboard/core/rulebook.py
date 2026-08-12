# 시나리오 규칙 오라클 접근 모듈
# 점수 공식과 상수의 단일 출처는 Input/scenario_pipeline(params, scenario_spec)이며,
# 대시보드는 여기서 해당 모듈을 직접 import해 화면 설명과 What-If 재계산에 사용
# (상수 복사 금지 원칙 — params 값이 바뀌면 대시보드 표시도 자동 추종)

from __future__ import annotations

import sys
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd

from core.registry import REPO_ROOT

PIPELINE_DIR = REPO_ROOT / "Input" / "scenario_pipeline"


@lru_cache(maxsize=1)
def _modules() -> dict[str, Any]:
    """scenario_pipeline 모듈 lazy import 및 캐시"""
    path_text = str(PIPELINE_DIR)
    if path_text not in sys.path:
        sys.path.insert(0, path_text)
    import scenario_spec
    import a1_params
    import f4_params
    import a2_params
    import e1_params
    import f2_params
    import f3_params

    return {
        "spec": scenario_spec,
        "A1": a1_params,
        "F4": f4_params,
        "A2": a2_params,
        "E1": e1_params,
        "F2": f2_params,
        "F3": f3_params,
    }


def spec_module() -> Any:
    """scenario_spec 모듈 (F1 공통 상수 SPO2_REF, ACCU_REF_MIN 등 접근용)"""
    return _modules()["spec"]


def spec_registry() -> dict[str, Any]:
    return dict(_modules()["spec"].REGISTRY)


def params(scenario_id: str) -> Any:
    return _modules()[scenario_id.upper()]


# ── 시나리오별 정답 라벨 컬럼 규약 (window_features_generic 산출물 기준) ──
LABEL_COLUMNS: dict[str, dict[str, Any]] = {
    "A1": {"scores": ("y_a1", "y_a2"), "rep": "y_a1_rep",
           "level": "y_a1_level", "label": "y_a1_label"},
    "F4": {"scores": ("y_f4_course", "y_f4_combined"), "rep": "y_f4_rep",
           "level": "y_f4_action_code", "label": "y_f4_action"},
    "A2": {"scores": ("y_a2_zone", "y_a2_combined"), "rep": "y_a2_rep",
           "level": "y_a2_level", "label": "y_a2_label"},
    "E1": {"scores": ("y_er1", "y_er2"), "rep": "y_er_rep",
           "level": "y_e1_level", "label": "y_e1_action",
           "extra": {"trigger": "y_e1_trigger", "nsig": "y_er_nsig"}},
    "F2": {"scores": ("y_f2_risk", "y_f2_combined"), "rep": "y_f2_rep",
           "level": "y_f2_level", "label": "y_f2_label", "advice": "y_f2_advice"},
    "F3": {"scores": ("y_f3",), "rep": "y_f3_rep",
           "level": "y_f3_level", "label": "y_f3_action"},
}


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or pd.isna(value):
            return default
        return float(value)
    except Exception:
        return default


def _sig_arrays(scenario_id: str, source: pd.Series | pd.DataFrame | dict) -> dict[str, np.ndarray]:
    """행(Series), 프레임(DataFrame), dict를 score_fn 입력(신호명 -> ndarray)으로 변환.
    누락 신호는 0으로 채워 안전측 처리 (proximity 등은 clip으로 0이 되는 구조)"""
    spec = spec_registry()[scenario_id.upper()]
    dyn, ctx = spec.signals()
    sig: dict[str, np.ndarray] = {}
    for name in list(dyn) + list(ctx):
        if isinstance(source, pd.DataFrame):
            if name in source.columns:
                values = pd.to_numeric(source[name], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            else:
                values = np.zeros(len(source), dtype=float)
        elif isinstance(source, pd.Series):
            values = np.asarray([_to_float(source.get(name))], dtype=float)
        else:
            values = np.asarray([_to_float(source.get(name))], dtype=float)
        sig[name] = values
    return sig


def minute_scores(scenario_id: str, source: pd.Series | pd.DataFrame | dict) -> dict[str, np.ndarray]:
    """분 단위 점수 (scenario_spec.score_fn 그대로 실행)"""
    spec = spec_registry()[scenario_id.upper()]
    return spec.score_fn(_sig_arrays(scenario_id, source))


def representative(scenario_id: str, scores: dict[str, np.ndarray]) -> np.ndarray:
    spec = spec_registry()[scenario_id.upper()]
    return spec.rep_fn(scores)


def _hard_rules_single(scenario_id: str, level: int, sig: dict[str, float], nsig: float) -> int:
    """단일 시점 하드 룰 재현 (window 집계 없이 현재 값으로 판정)
    scenario_spec의 override_fn과 동일 규칙, 대상은 1개 시점"""
    sid = scenario_id.upper()
    p = params(sid)
    lv = int(level)
    if sid == "A1":
        if getattr(p, "HARD_RULE_AWAY_DOWNGRADE", False) and sig.get("approaching_flag", 0.0) <= 0.0:
            lv = max(lv - 1, 0)
        if getattr(p, "HARD_RULE_INNER_RADIUS", False) and sig.get("dist_to_hazard_m", float("inf")) <= p.R_INNER:
            lv = 4
    elif sid == "F4":
        if getattr(p, "HARD_RULE_SPO2_DESCEND", False) and sig.get("spo2_min_pct", 100.0) < p.SPO2_DANGER:
            lv = 2
    elif sid == "A2":
        if getattr(p, "HARD_RULE_SIGHT_RADIUS", False) and sig.get("dist_to_sighting_m", float("inf")) <= p.R_SIGHT_INNER:
            lv = max(lv, 2)
    elif sid == "E1":
        multi = nsig >= p.MIN_ABNORMAL_FOR_EMERGENCY
        if getattr(p, "HARD_RULE_TWO_SIGNALS", False) and multi:
            lv = max(lv, 2)
        if getattr(p, "HARD_RULE_NO_RESPONSE", False) and multi:
            no_response = sig.get("no_response_dur_min", 0.0)
            if no_response >= p.T3_NO_RESPONSE_MIN:
                lv = 4
            elif no_response >= p.T2_NO_RESPONSE_MIN:
                lv = 3
    elif sid == "F3":
        # 일몰 전 하산 불가(margin ≤ 0) → 지금 하산 이상 (검증표 하드 룰)
        if getattr(p, "HARD_RULE_PAST_SUNSET", False) and sig.get("sunset_margin_min", 999.0) <= 0.0:
            lv = max(lv, 2)
    return lv


def level_from_rep(scenario_id: str, rep_value: float) -> int:
    """대표 점수 -> 컷오프 기반 level (하드 룰 미적용)"""
    sid = scenario_id.upper()
    p = params(sid)
    rep_value = float(rep_value)
    if sid == "F4":
        cuts = [(p.CUT_DESCEND, 2), (p.CUT_EASE, 1)]
    elif sid == "E1":
        cuts = [(p.CUT_L3, 3), (p.CUT_L2, 2), (p.CUT_L1, 1)]
    else:
        cuts = [(p.CUT_DANGER, 3), (p.CUT_WARNING, 2), (p.CUT_CAUTION, 1)]
    for threshold, level in cuts:
        if rep_value >= threshold:
            return level
    return 0


def level_label(scenario_id: str, level: int) -> str:
    sid = scenario_id.upper()
    p = params(sid)
    if sid == "F4":
        table = p.ACTION_LABEL
    elif sid == "E1":
        table = p.ESCALATION_LABEL
    else:
        table = p.LEVEL_LABEL
    return table.get(int(level), "-")


def judge(scenario_id: str, row: pd.Series | dict, overrides: dict[str, float] | None = None) -> dict[str, Any]:
    """단일 시점 규칙 오라클 재현 판정. What-If 재계산 공용.

    반환: {"scores": {점수컬럼: float}, "representative": float,
           "level": int, "label": str, "trigger": str | None}
    """
    sid = scenario_id.upper()
    base = row.to_dict() if isinstance(row, pd.Series) else dict(row)
    if overrides:
        base.update(overrides)
    scores = minute_scores(sid, base)
    rep_value = float(representative(sid, scores)[0])
    sig_values = {k: _to_float(base.get(k)) for k in base}
    nsig = float(scores.get("y_er_nsig", np.zeros(1))[0]) if sid == "E1" else 0.0
    level = _hard_rules_single(sid, level_from_rep(sid, rep_value), sig_values, nsig)
    result: dict[str, Any] = {
        "scores": {k: round(float(v[0]), 4) for k, v in scores.items()},
        "representative": round(rep_value, 4),
        "level": level,
        "label": level_label(sid, level),
    }
    if sid == "E1":
        result["trigger"] = params(sid).TRIGGER_TYPE.get(level, "")
    if sid == "F2":
        p = params(sid)
        result["advice"] = p.ADVICE_LABEL[1 if level >= p.RECOVERY_ADVISE_LEVEL else 0]
    return result


def zones(scenario_id: str) -> list[tuple[float, str]]:
    """위험 게이지 축용 (컷오프, 등급명) 목록. params 값 단일 출처"""
    sid = scenario_id.upper()
    p = params(sid)
    if sid == "F4":
        return [(p.CUT_EASE, "완화 코스"), (p.CUT_DESCEND, "하산 코스")]
    if sid == "E1":
        return [(p.CUT_L1, "워치 진동"), (p.CUT_L2, "앱 팝업"), (p.CUT_L3, "보호자 문자")]
    if sid == "F3":
        return [(p.CUT_CAUTION, "하산 준비"), (p.CUT_WARNING, "지금 하산"), (p.CUT_DANGER, "즉시 하산")]
    return [(p.CUT_CAUTION, "주의"), (p.CUT_WARNING, "경고"), (p.CUT_DANGER, "위험")]
