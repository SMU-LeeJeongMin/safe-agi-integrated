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
    """scenario_pipeline 모듈 lazy import 및 캐시

    params 모듈은 하드코딩하지 않고 scenario_spec.REGISTRY에서 유도한다.
    시나리오 <SID>에 대해 <sid>_params.py가 있으면 자동으로 등록되므로,
    Input이 신규 시나리오를 추가할 때 이 파일을 고치지 않아도 된다.
    (F1은 전용 params 모듈이 없고 scenario_spec 상수를 직접 쓴다)
    """
    import importlib

    path_text = str(PIPELINE_DIR)
    if path_text not in sys.path:
        sys.path.insert(0, path_text)
    import scenario_spec

    modules: dict[str, Any] = {"spec": scenario_spec}
    for scenario_id in scenario_spec.REGISTRY:
        module_name = f"{scenario_id.lower()}_params"
        if not (PIPELINE_DIR / f"{module_name}.py").exists():
            continue
        try:
            modules[scenario_id.upper()] = importlib.import_module(module_name)
        except Exception:
            # params 모듈이 깨져 있어도 나머지 시나리오는 살린다
            continue
    return modules


def spec_module() -> Any:
    """scenario_spec 모듈 (F1 공통 상수 SPO2_REF, ACCU_REF_MIN 등 접근용)"""
    return _modules()["spec"]


def spec_registry() -> dict[str, Any]:
    return dict(_modules()["spec"].REGISTRY)


def params(scenario_id: str) -> Any:
    return _modules()[scenario_id.upper()]


# ── 시나리오별 정답 라벨 컬럼 규약 (window_features_generic 산출물 기준) ──
# ── 정답 라벨 컬럼 (유도 + 대조) ────────────────────────────
#
# scenario_spec.ScenarioSpec이 score_output_cols, rep_col, grades를 이미 들고 있으므로
# 라벨 컬럼 규약은 그 정의에서 유도한다. 하드코딩만 쓰면 Input이 시나리오를 추가해도
# 낡은 목록이 굳어 조용히 빠진다 (Role A 쪽 F2 누락 사례와 동일한 실패)
#
# 아래 EXPECTED_LABEL_COLUMNS는 대조용 기대값이며 동작에는 쓰지 않는다.
# 유도값과 다르면 wiring_report()가 차이를 보고한다.
EXPECTED_LABEL_COLUMNS: dict[str, dict[str, Any]] = {
    "A1": {"scores": ("y_a1", "y_a2"), "rep": "y_a1_rep",
           "level": "y_a1_level", "label": "y_a1_label"},
    "F4": {"scores": ("y_f4_course", "y_f4_combined"), "rep": "y_f4_rep",
           "level": "y_f4_action_code", "label": "y_f4_action"},
    "A2": {"scores": ("y_a2_zone", "y_a2_combined"), "rep": "y_a2_rep",
           "level": "y_a2_level", "label": "y_a2_label"},
    "E1": {"scores": ("y_er1", "y_er2"), "rep": "y_er_rep",
           "level": "y_e1_level", "label": "y_e1_action",
           "trigger": "y_e1_trigger", "nsig": "y_er_nsig"},
    "F2": {"scores": ("y_f2_risk", "y_f2_combined"), "rep": "y_f2_rep",
           "level": "y_f2_level", "label": "y_f2_label", "advice": "y_f2_advice"},
    "F3": {"scores": ("y_f3",), "rep": "y_f3_rep",
           "level": "y_f3_level", "label": "y_f3_action"},
    "A5": {"scores": ("y_a5_1", "y_a5_2"), "rep": "y_a5_rep",
           "level": "y_a5_level", "label": "y_a5_label"},
}

# 부가 라벨 컬럼명에서 화면이 쓰는 키를 뽑는 규칙
#   y_e1_trigger -> trigger,  y_f2_advice -> advice
#   score 컬럼 중 *_nsig는 점수가 아니라 부가 값이므로 분리한다
def _extra_key(column: str) -> str:
    return column.rsplit("_", 1)[-1]


@lru_cache(maxsize=1)
def label_columns() -> dict[str, dict[str, Any]]:
    """scenario_spec.REGISTRY에서 유도한 시나리오별 라벨 컬럼 규약

    F1은 rep_col이 없고 등급 체계가 다르므로 제외한다 (전용 경로로 처리)
    """
    derived: dict[str, dict[str, Any]] = {}
    for scenario_id, spec in spec_registry().items():
        grade_columns = [column for column, _fn in spec.grades]
        if not spec.rep_col or len(grade_columns) < 2:
            continue
        score_columns = [c for c in spec.score_output_cols if not c.endswith("_nsig")]
        side_columns = [c for c in spec.score_output_cols if c.endswith("_nsig")]
        entry: dict[str, Any] = {
            "scores": tuple(score_columns),
            "rep": spec.rep_col,
            "level": grade_columns[0],
            "label": grade_columns[1],
        }
        for column in grade_columns[2:] + side_columns:
            entry[_extra_key(column)] = column
        derived[scenario_id.upper()] = entry
    return derived


def wiring_report() -> dict[str, Any]:
    """유도값과 기대값 대조 결과

    added    기대 목록에 없는데 유도된 시나리오 (Input이 새로 부착한 것)
    removed  기대 목록에 있는데 유도되지 않은 시나리오 (Input에서 빠진 것)
    changed  같은 시나리오인데 컬럼 규약이 달라진 것
    둘 중 하나라도 비어 있지 않으면 화면에 안내하고 기대 목록을 갱신할 것
    """
    derived = label_columns()
    expected = EXPECTED_LABEL_COLUMNS
    changed: dict[str, dict[str, Any]] = {}
    for scenario_id in sorted(set(derived) & set(expected)):
        left, right = derived[scenario_id], expected[scenario_id]
        diff = {
            key: (right.get(key), left.get(key))
            for key in set(left) | set(right)
            if tuple(left.get(key) or ()) != tuple(right.get(key) or ())
            or type(left.get(key)) is not type(right.get(key))
        }
        if diff:
            changed[scenario_id] = diff
    return {
        "added": sorted(set(derived) - set(expected)),
        "removed": sorted(set(expected) - set(derived)),
        "changed": changed,
        "derived": sorted(derived),
    }


# 기존 이름 호환 (이 상수를 직접 참조하는 코드는 없으나 외부 인용 대비)
LABEL_COLUMNS = EXPECTED_LABEL_COLUMNS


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
            # [승인 대기 · 기본값 꺼짐] 실측 위험 표지가 등산로 옆에 세워져 있어
            #   정상 통행만으로 R_INNER 안에 들어옴. A1의 정의가 "지정로 이탈 후
            #   위험 지점 접근"이므로 이탈을 함께 보는 조건이 Input에 제안돼 있음.
            #   플래그가 켜지면 화면 재현이 CSV 라벨과 조용히 갈라지므로 미리 맞춰 둠
            #   (scenario_spec._a1_override와 동일 판정)
            if getattr(p, "HARD_RULE_INNER_REQUIRES_OFFTRAIL", False):
                if sig.get("off_trail_dist_m", 0.0) > p.OFFTRAIL_MIN_M:
                    lv = 4
            else:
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
    elif sid == "E2":
        # 적용 순서는 scenario_spec._e2_override와 동일 (낙뢰 → 2축 동시)
        #   낙뢰 감지          → 생체와 무관하게 하산 권고 (level 2 이상)
        #   기상 급변 AND 이상  → E-Call 조건 발동 (level 3 이상)
        # 사용자 이상 축의 임계는 E2가 e1_params를 그대로 재사용하므로 여기서도 같이 참조함
        if getattr(p, "HARD_RULE_LIGHTNING", False) and sig.get("lightning_flag", 0.0) > 0.0:
            lv = max(lv, 2)
        if getattr(p, "HARD_RULE_SIMULTANEOUS", False):
            ep = params("E1")
            weather_on = sig.get("weather_risk_score", 0.0) >= p.WX_RISK_THRESHOLD
            user_on = (sig.get("hr_z_personal", 0.0) >= ep.HR_Z_THRESHOLD
                       or sig.get("no_motion_dur_min", 0.0) >= ep.NO_MOTION_MIN_THRESHOLD)
            if int(weather_on) + int(user_on) >= p.MIN_AXES_FOR_ECALL:
                lv = max(lv, 3)
    elif sid == "F3":
        # 일몰 전 하산 불가(margin ≤ 0) → 지금 하산 이상 (검증표 하드 룰)
        if getattr(p, "HARD_RULE_PAST_SUNSET", False) and sig.get("sunset_margin_min", 999.0) <= 0.0:
            lv = max(lv, 2)
    elif sid == "A5":
        # 사고 다발 핵심 반경(R_CLUSTER_INNER 50m) 진입 → 경고 이상
        if getattr(p, "HARD_RULE_CLUSTER_RADIUS", False):
            distance = sig.get("dist_to_accident_cluster_m", float("inf"))
            if distance <= p.R_CLUSTER_INNER:
                lv = max(lv, 2)
    return lv


def level_from_rep(scenario_id: str, rep_value: float) -> int:
    """대표 점수 -> 컷오프 기반 level (하드 룰 미적용)"""
    sid = scenario_id.upper()
    p = params(sid)
    rep_value = float(rep_value)
    if sid == "F4":
        cuts = [(p.CUT_DESCEND, 2), (p.CUT_EASE, 1)]
    elif sid in ("E1", "E2"):
        # E2는 E1과 같은 3단 상향 구조 (CUT_L1~L3)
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
    elif sid in ("E1", "E2"):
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
    if sid == "E2":
        # descent_warning은 F3와 공용 DTO-5 필드이므로 라벨과 사유를 함께 냄
        p = params(sid)
        result["descent"] = p.DESCENT_LABEL.get(level, "-")
        result["descent_reason"] = (
            p.DESCENT_REASON if level >= p.DESCENT_REASON_PRIORITY_LEVEL else ""
        )
    return result


def zones(scenario_id: str) -> list[tuple[float, str]]:
    """위험 게이지 축용 (컷오프, 등급명) 목록. params 값 단일 출처

    등급명을 여기 적지 않고 params 표에서 뽑는다.
      Input 12차에 라벨 문자열이 저장소에 5벌 있던 것이 grade_labels 정본
      한 벌로 모였고, params가 그것을 참조한다. 대시보드가 문자열을 베껴 쓰면
      그 사본이 6벌째가 되어 Input이 라벨을 고쳐도 화면만 낡는다 —
      이 프로젝트가 반복해 잡아 온 '한쪽만 고치는 것'과 같은 형태다
    """
    sid = scenario_id.upper()
    p = params(sid)
    if sid == "F4":
        # F4만 짧은 형태를 씀 — params는 "완화 코스 추천"이나 게이지 축 폭이 좁아
        #   두 칸이 겹침. 출처는 p.ACTION_LABEL이며 표기만 줄인 것임
        return [(p.CUT_EASE, "완화 코스"), (p.CUT_DESCEND, "하산 코스")]
    # 에스컬레이션 체계(E1, E2)는 ESCALATION_LABEL과 CUT_L1~L3,
    #   그 밖(A1, A2, A5, F2, F3)은 LEVEL_LABEL과 CUT_CAUTION~DANGER를 씀
    table = getattr(p, "ESCALATION_LABEL", None) or p.LEVEL_LABEL
    if sid in ("E1", "E2"):
        cuts = (p.CUT_L1, p.CUT_L2, p.CUT_L3)
    else:
        cuts = (p.CUT_CAUTION, p.CUT_WARNING, p.CUT_DANGER)
    return [(cut, table[level]) for level, cut in enumerate(cuts, start=1)]
