# 판단 근거 설명 생성 유틸리티 (구 xAI.py)
# 규칙 기반 중요도와 판단 근거 문장
# 위험 등급 임계값, 개인 baseline 상수 등 화면 설명에 쓰는 공용 상수도 여기서 관리

from typing import Any

import pandas as pd

# 표시 및 What-if용 상수 — 출처를 model/ 모듈로 일원화 (drift 방지)
#   - HR_BASELINE / HR_STD: model/personal_baseline.py의 국건영 60대 실측 prior를 import
#   - RISK_* 컷오프: 규격 DTO_v1.2 주3 = model/dto5.py risk_level()과 동일
#     (등급 판정 자체는 risk_label_from_score()가 model.dto5.risk_level에 위임)
#   - MAX_HR_60S: Input/F1 baseline_reference의 활성 방식(MAX_HR_METHOD) 추종
from Model.personal_baseline import PRIOR_MEAN as HR_BASELINE  # 58.0
from Model.personal_baseline import PRIOR_STD as HR_STD        # 13.6
from Model.f1_model import K_PERSONAL_STD, Z_BASE, Z_MAX


def _load_max_hr_60s() -> float:
    """60대 대표 최대심박 — Input/F1/features/baseline_reference.py 단일 출처 추종.

    Fox(155)에서 Tanaka(163)로의 전환 등 방식 변경이 Input 쪽에서 일어나면
    대시보드 fallback 표시도 자동으로 따라가도록 값 복사 대신 직접 import한다.
    import 실패 시에만 Tanaka 60대 값(163)으로 폴백한다.
    """
    try:
        import sys
        from pathlib import Path

        features_dir = Path(__file__).resolve().parents[2] / "Input" / "F1" / "features"
        if str(features_dir) not in sys.path:
            sys.path.insert(0, str(features_dir))
        import baseline_reference

        return float(baseline_reference.MAX_HR["60s"])
    except Exception:
        return 163.0  # Tanaka 208 − 0.7×65 (baseline_reference 미접근 시 폴백)


MAX_HR_60S = _load_max_hr_60s()
HR_OVERLOAD_RATIO = 0.85  # 심박 과부하 임계 비율
SPO2_WARN = 95.0          # 미만이면 경고
SPO2_DANGER = 90.0        # 미만이면 위험
LOW_STEPS = 10.0          # 이동량 저하 기준 (보/분)
LOW_SPEED = 10.0          # 이동량 저하 기준 (m/min)
REST_CYCLE_MIN = 90       # 휴식 주기 (분)
HEAT_WARN = 28.0          # 고온 가중 기준

RISK_CAUTION = 0.50       # 이상이면 주의 (level 1)
RISK_WARNING = 0.65       # 이상이면 경고 (level 2)
RISK_DANGER = 0.85        # 이상이면 위험 (level 3)


def get_nested(data: dict[str, Any], keys: list[str], default: Any = None) -> Any:
    current = data

    for key in keys:
        if not isinstance(current, dict):
            return default
        current = current.get(key)
        if current is None:
            return default

    return current


def to_float(value: Any, default: float = 0.0) -> float:
    try:
        if pd.isna(value):
            return default
        return float(value)
    except Exception:
        return default


def to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value

    if isinstance(value, (int, float)):
        return value != 0

    if isinstance(value, str):
        return value.strip().lower() in ["true", "1", "yes", "y"]

    return False


def format_profile(value: Any) -> str:
    """프로필 항목(연령대, 성별) 표시값. DB 값이 null이면 '미등록'으로 표기한다.

    성별 코드는 한글로 변환한다 (F -> 여성, M -> 남성).
    """
    if value is None:
        return "미등록"
    try:
        import pandas as _pd
        if _pd.isna(value):
            return "미등록"
    except Exception:
        pass
    text = str(value).strip()
    if not text or text.lower() in ("nan", "none", "null"):
        return "미등록"
    gender_map = {"f": "여성", "m": "남성", "female": "여성", "male": "남성"}
    return gender_map.get(text.lower(), text)


def ref_hr_baseline(row: pd.Series) -> dict[str, Any]:
    """
    행에 포함된 판정 기준값(ref_max_hr, ref_resting_hr, baseline_is_fallback)을 반환.
    Input 산출물(23컬럼)에 기준값이 없으면 기존 상수로 폴백한다.
    개인 변동폭(std)은 산출물에 컬럼이 없어 hr_z 역산으로 유도하고, 불가하면 상수 사용.
    """
    max_hr = to_float(row.get("ref_max_hr"), default=0.0)
    if not max_hr:
        # 통합 학습셋에는 ref_max_hr 컬럼이 없음. 같은 행의 심박 ÷ 심박 부담도로 역산하면
        #   파이프라인이 실제로 쓴 기준(Tanaka 208 − 0.7 × 실제 나이)이 그대로 나옴.
        #   종전처럼 60대 대표값(163)으로 폴백하면 30대 사용자 화면에
        #   "179.4 ÷ 163 = 0.959" 같은 맞지 않는 계산식이 표시되는 문제 발생
        hr_now = to_float(row.get("hr_mean_bpm"), default=0.0)
        ratio_now = to_float(row.get("hr_ratio_maxhr"), default=0.0)
        if hr_now > 0 and ratio_now > 0:
            derived_max = hr_now / ratio_now
            if 100.0 <= derived_max <= 230.0:
                max_hr = round(derived_max, 1)
    if not max_hr:
        # 역산이 불가하면 나이로 Tanaka 공식 적용, 나이도 없으면 60대 대표값
        age_now = to_float(row.get("age"), default=0.0)
        max_hr = round(208.0 - 0.7 * age_now, 1) if 10.0 <= age_now <= 100.0 else MAX_HR_60S
    rest_hr = to_float(row.get("ref_resting_hr"), default=0.0) or HR_BASELINE
    hr = to_float(row.get("hr_mean_bpm"))
    hr_z = to_float(row.get("hr_z_personal"))
    std = HR_STD
    if hr_z != 0 and hr > rest_hr:
        derived = (hr - rest_hr) / hr_z
        if 1.0 <= derived <= 60.0:
            std = derived
    fallback = row.get("baseline_is_fallback")
    is_fallback = bool(fallback) if fallback is not None and not (isinstance(fallback, float) and pd.isna(fallback)) else None
    return {"max_hr": max_hr, "rest_hr": rest_hr, "rest_std": std, "is_fallback": is_fallback}


def format_id(value: Any, head: int = 8, tail: int = 4, max_len: int = 16) -> tuple[str, str | None]:
    """긴 식별자(세션 uuid 등)를 카드 표시용으로 축약한다.

    반환: (표시 문자열, 전체값 툴팁 문구 또는 None).
    max_len 이하면 원본 그대로 반환하고 툴팁은 생략한다.
    """
    text = "" if value is None else str(value)
    if len(text) <= max_len:
        return text, None
    return f"{text[:head]}…{text[-tail:]}", f"전체 세션 ID: {text}"


def format_value(value: Any, digits: int = 2) -> str:
    try:
        if pd.isna(value):
            return "-"
        if isinstance(value, float):
            return f"{value:.{digits}f}"
        return str(value)
    except Exception:
        return "-"


def risk_label_from_score(score: float) -> tuple[int, str]:
    """대표 위험도 -> (level, label). model/dto5.py의 규격 판정 함수에 위임."""
    from Model.dto5 import risk_level
    return risk_level(score)


def _spo2_grade_item(row: pd.Series, spo2: float, grade: object) -> dict[str, str]:
    """spo2_grade 항목. 결측 원인에 따라 표기를 구분.

    - SpO2 원천값 자체가 없으면: 미산출 (SpO2 미수집)
    - SpO2는 있으나 grade 파생 컬럼이 산출물에 없으면: 미산출 (Input 산출물 미포함)
    """
    spo2_raw = row.get("spo2_min_pct")
    spo2_missing = spo2_raw is None or (isinstance(spo2_raw, float) and pd.isna(spo2_raw))
    grade_missing = grade is None or str(grade) in ("-", "nan", "None", "")
    formula = f"≥{SPO2_WARN:.0f} 정상 / {SPO2_DANGER:.0f}~{SPO2_WARN:.0f} 경고 / <{SPO2_DANGER:.0f} 위험"
    if spo2_missing:
        return {
            "feature": "spo2_grade",
            "원본 입력": "spo2_min_pct 미수집",
            "계산 과정": "미산출 (SpO2 미수집)",
            "값": "미산출",
            "해석": "SpO2 수집 시 등급이 산출됨",
        }
    if grade_missing:
        return {
            "feature": "spo2_grade",
            "원본 입력": f"spo2_min_pct {spo2:.1f}%",
            "계산 과정": "미산출 (Input 산출물 미포함)",
            "값": "미산출",
            "해석": f"SpO2 {spo2:.1f}% 수집됨, 등급 컬럼은 Input 산출물에 미포함",
        }
    return {
        "feature": "spo2_grade",
        "원본 입력": f"spo2_min_pct {spo2:.1f}%",
        "계산 과정": formula,
        "값": str(grade),
        "해석": f"SpO2 {spo2:.1f}% → {grade}",
    }


def build_feature_calculations(row: pd.Series) -> list[dict[str, str]]:
    """
    [2] Feature Engineering Panel용.
    선택 시점의 raw 값이 실제로 대입된 계산 과정을 행 단위로 반환.
    (원본 입력 -> 계산식 -> feature 값 -> 해석)
    """
    hr = to_float(row.get("hr_mean_bpm"))
    ratio = to_float(row.get("hr_ratio_maxhr"))
    z = to_float(row.get("hr_z_personal"))
    baseline = ref_hr_baseline(row)
    spo2 = to_float(row.get("spo2_min_pct"))
    grade = row.get("spo2_grade", "-")
    steps = to_float(row.get("steps_1min"))
    speed = to_float(row.get("speed_mean_mpm"))
    cum = to_float(row.get("cumulative_min"))
    rest_due = to_bool(row.get("rest_due_90min"))
    overload = to_bool(row.get("hr_overload_5min"))
    heat = to_float(row.get("heat_index"))
    prior = to_float(row.get("accident_prior"))
    missing = row.get("missing_flags")

    low_move = steps < LOW_STEPS or speed < LOW_SPEED

    return [
        {
            "feature": "hr_ratio_maxhr",
            "원본 입력": f"hr_mean_bpm {hr:.1f}",
            "계산 과정": f"{hr:.1f} ÷ {baseline['max_hr']:.1f} (기준 최대심박)",
            "값": f"{ratio:.3f}",
            "해석": (
                f"임계 {HR_OVERLOAD_RATIO:.2f} 초과 → 심박 과부하"
                if ratio >= HR_OVERLOAD_RATIO
                else f"임계 {HR_OVERLOAD_RATIO:.2f} 미만 → 여유"
            ),
        },
        {
            "feature": "hr_z_personal",
            "원본 입력": f"hr_mean_bpm {hr:.1f}",
            "계산 과정": f"({hr:.1f} − {HR_BASELINE:.0f}) ÷ {HR_STD}",
            "값": f"{z:.2f}",
            "해석": "개인 안정시 대비 표준화 점수 (클수록 평소보다 높음)",
        },
        {
            "feature": "hr_overload_5min",
            "원본 입력": "hr_ratio_maxhr 시퀀스",
            "계산 과정": f"ratio ≥ {HR_OVERLOAD_RATIO:.2f} 상태 5분 이상 지속 여부",
            "값": str(overload),
            "해석": "과부하 지속" if overload else "지속 없음",
        },
        _spo2_grade_item(row, spo2, grade),
        {
            "feature": "이동량 (steps/speed)",
            "원본 입력": f"steps_1min {steps:.0f}보, speed {speed:.1f} m/min",
            "계산 과정": f"걸음 <{LOW_STEPS:.0f}보 또는 속도 <{LOW_SPEED:.0f} m/min",
            "값": f"{steps:.0f}보 / {speed:.1f} m/min",
            "해석": "이동량 저하" if low_move else "정상 이동",
        },
        {
            "feature": "rest_due_90min",
            "원본 입력": f"cumulative_min {cum:.0f}분",
            "계산 과정": f"누적 산행 {REST_CYCLE_MIN}분 주기 도래 여부",
            "값": str(rest_due),
            "해석": "휴식 주기 도래" if rest_due else "주기 미도래",
        },
        {
            "feature": "heat_index",
            "원본 입력": "기상 데이터 (기온 및 습도)",
            "계산 과정": "체감 위험 보정값 산출",
            "값": f"{heat:.1f}",
            "해석": f"{HEAT_WARN:.0f} 이상 고온 가중" if heat >= HEAT_WARN else "고온 가중 없음",
        },
        {
            "feature": "accident_prior",
            "원본 입력": "산악사고 통계 (여름 및 탈진 비율)",
            "계산 과정": "사고 prior 보정값",
            "값": f"{prior:.2f}",
            "해석": "환경 위험 보정에 반영",
        },
        {
            "feature": "missing_flags",
            "원본 입력": "결측 보간 이력",
            "계산 과정": "-",
            "값": "-" if pd.isna(missing) else str(missing),
            "해석": "결측 없음" if pd.isna(missing) else "보간된 값 포함",
        },
    ]


def build_threshold_checks(row: pd.Series, dto5: dict[str, Any]) -> list[dict[str, str]]:
    """
    [3] Model Explanation Panel용 판정 기준표 (규격 정의서 v0.3, judge_fatigue와 동일 규칙).
    각 feature의 현재값을 임계값과 나란히 놓고 충족 여부를 표시.
    """
    ratio = to_float(row.get("hr_ratio_maxhr"))
    spo2 = to_float(row.get("spo2_min_pct"))
    steps = to_float(row.get("steps_1min"))
    speed = to_float(row.get("speed_mean_mpm"))
    heat = to_float(row.get("heat_index"))
    overload = to_bool(row.get("hr_overload_5min"))
    rest_due = to_bool(row.get("rest_due_90min"))

    def mark(hit: bool) -> str:
        return "충족" if hit else "미충족"

    return [
        {
            "판정 항목": "심박 비율 과부하",
            "현재값": f"{ratio:.3f}",
            "기준": f"≥ {HR_OVERLOAD_RATIO:.2f}",
            "충족 여부": mark(ratio >= HR_OVERLOAD_RATIO),
        },
        {
            "판정 항목": "심박 과부하 5분 지속",
            "현재값": str(overload),
            "기준": "True",
            "충족 여부": mark(overload),
        },
        {
            "판정 항목": "SpO2 경고 구간",
            "현재값": f"{spo2:.1f}%",
            "기준": f"< {SPO2_WARN:.0f}%",
            "충족 여부": mark(spo2 < SPO2_WARN),
        },
        {
            "판정 항목": "이동량 저하",
            "현재값": f"{steps:.0f}보 / {speed:.1f} m/min",
            "기준": f"걸음 < {LOW_STEPS:.0f} 또는 속도 < {LOW_SPEED:.0f}",
            "충족 여부": mark(steps < LOW_STEPS or speed < LOW_SPEED),
        },
        {
            "판정 항목": "휴식 주기 도래",
            "현재값": f"누적 {to_float(row.get('cumulative_min')):.0f}분",
            "기준": f"{REST_CYCLE_MIN}분 주기",
            "충족 여부": mark(rest_due),
        },
        {
            "판정 항목": "고온 가중",
            "현재값": f"{heat:.1f}",
            "기준": f"≥ {HEAT_WARN:.0f}",
            "충족 여부": mark(heat >= HEAT_WARN),
        },
    ]


def build_pipeline_summary(row: pd.Series, dto5: dict[str, Any]) -> list[dict[str, str]]:
    """상단 파이프라인 요약 스트립용 단계별 핵심 값."""
    hr = to_float(row.get("hr_mean_bpm"))
    spo2 = to_float(row.get("spo2_min_pct"))
    ratio = to_float(row.get("hr_ratio_maxhr"))
    z = to_float(row.get("hr_z_personal"))

    e2 = get_nested(dto5, ["risk", "e2_combined"], "-")
    rep = get_nested(dto5, ["risk", "representative"], "-")
    level = get_nested(dto5, ["risk", "level"], "-")
    label = get_nested(dto5, ["risk", "label"], "-")
    state = get_nested(dto5, ["fatigue", "state"], "-")

    shelter = get_nested(dto5, ["fatigue", "nearest_shelter"], None)
    if isinstance(shelter, dict):
        # 반올림 0분은 "0분" 대신 "1분 미만"으로 표기
        est = shelter.get('est_min')
        est_text = "1분 미만" if isinstance(est, (int, float)) and est <= 0 else f"{est}분"
        shelter_text = f"{shelter.get('name')}, {shelter.get('distance_m')}m, {est_text}"
    else:
        shelter_text = "없음"

    alerts = dto5.get("alerts") or []
    alert_text = alerts[0].get("title") if alerts else "알림 없음"

    return [
        {"stage": "Input", "main": f"HR {hr:.1f} bpm", "sub": f"SpO2 {spo2:.1f}%"},
        {"stage": "Feature", "main": f"ratio {ratio:.3f}", "sub": f"z {z:.2f}"},
        {"stage": "Model", "main": f"e2 {e2}", "sub": f"대표 {rep}"},
        {"stage": "Decision", "main": f"{label} (level {level})", "sub": f"{state}"},
        {"stage": "Output", "main": alert_text, "sub": shelter_text},
    ]


def build_feature_importance(row: pd.Series, dto5: dict[str, Any]) -> list[dict[str, Any]]:
    """
    현재 F1 모델 계산식 기준의 판단 근거 Top 5입니다.
    추후 Azure ML 또는 SHAP 기반 explanation이 연결되면 이 함수만 교체하면 됩니다.
    """
    candidates = []

    hr_ratio = to_float(row.get("hr_ratio_maxhr"))
    if hr_ratio > 0:
        candidates.append({
            "feature": "hr_ratio_maxhr",
            "importance": min(hr_ratio, 1.0),
            "reason": f"심박수가 개인 최대심박수의 {hr_ratio * 100:.0f}% 수준",
            "hint": "값이 높을수록 심장에 걸리는 부담이 큰 상태를 의미\n(85% 이상이면 과부하 구간)"
        })

    hr_z = to_float(row.get("hr_z_personal"))
    if hr_z > 0:
        candidates.append({
            "feature": "hr_z_personal",
            # 11차 확정(안 2) — 기준점 위 초과분만 중요도로 반영.
            # 종전 z/8은 산행 중이라는 사실만으로 0.5가 나와 중요도가 늘 높게 보임
            "importance": max(0.0, min((hr_z - Z_BASE) / (Z_MAX - Z_BASE), 1.0)),
            "reason": f"평소 안정 시보다 심박이 표준편차의 {hr_z:.1f}배만큼 높음",
            "hint": f"정상 산행 대역(기준점 {Z_BASE:.2f} 이하)은 기여 0\n({Z_MAX:.2f} 이상이면 최대)"
        })

    if to_bool(row.get("hr_overload_5min")):
        candidates.append({
            "feature": "hr_overload_5min",
            "importance": 0.95,
            "reason": "심박 과부하 상태가 5분 이상 이어짐",
            "hint": "지속 시간이 길수록 즉시 휴식이 필요한 강한 위험 신호를 의미"
        })

    spo2_grade = row.get("spo2_grade")
    if spo2_grade == "위험":
        candidates.append({
            "feature": "spo2_grade",
            "importance": 0.90,
            "reason": "혈중 산소포화도(SpO2)가 90% 미만 위험 구간",
            "hint": "값이 낮을수록 산소 공급이 부족한 상태를 의미\n(95% 이상이 정상)"
        })
    elif spo2_grade == "경고":
        candidates.append({
            "feature": "spo2_grade",
            "importance": 0.75,
            "reason": "혈중 산소포화도(SpO2)가 90~95% 경고 구간",
            "hint": "값이 낮을수록 산소 공급이 부족한 상태를 의미\n(95% 이상이 정상)"
        })

    if to_bool(row.get("rest_due_90min")):
        candidates.append({
            "feature": "rest_due_90min",
            "importance": 0.65,
            "reason": "쉬지 않고 90분 이상 산행을 이어와 휴식 시점 경과",
            "hint": "누적 시간이 길수록 피로가 쌓이기 쉬운 상태를 의미"
        })

    steps = to_float(row.get("steps_1min"), default=999.0)
    if steps < LOW_STEPS:
        candidates.append({
            "feature": "steps_1min",
            "importance": 0.62,
            "reason": f"최근 1분 걸음 수 {steps:.0f}보",
            "hint": "값이 낮을수록 지쳐서 걸음이 줄었을 가능성을 의미\n(10보 미만이면 이동량 저하)"
        })

    speed = to_float(row.get("speed_mean_mpm"), default=999.0)
    if speed < LOW_SPEED:
        candidates.append({
            "feature": "speed_mean_mpm",
            "importance": 0.58,
            "reason": f"평균 이동 속도 {speed:.1f}m/min",
            "hint": "값이 낮을수록 체력 저하로 이동이 느려졌음을 의미\n(10m/min 미만이면 이동량 저하)"
        })

    heat_index = to_float(row.get("heat_index"))
    if heat_index >= HEAT_WARN:
        candidates.append({
            "feature": "heat_index",
            "importance": min((heat_index - 20) / 15, 1.0),
            "reason": f"체감온도 지수 {heat_index:.1f}",
            "hint": "값이 높을수록 더위로 같은 활동이 더 힘들게 느껴지는 조건을 의미\n(28 이상이면 고온 가중)"
        })

    accident_prior = to_float(row.get("accident_prior"))
    if accident_prior > 0:
        candidates.append({
            "feature": "accident_prior",
            "importance": min(accident_prior, 1.0),
            "reason": f"이 구간의 과거 탈진, 탈수 사고 위험 지수 {accident_prior:.2f}",
            "hint": "값이 높을수록 과거 탈진, 탈수 사고가 잦았던 구간임을 의미"
        })

    if not candidates:
        candidates.append({
            "feature": "normal_range",
            "importance": 0.10,
            "reason": "현재 시점은 위험 신호가 특별히 감지되지 않은 안정적인 상태",
            "hint": "주요 위험 feature가 활성화되지 않은 안정 상태를 의미"
        })

    candidates = sorted(candidates, key=lambda x: x["importance"], reverse=True)
    return candidates[:5]


def complete_f1_inputs(row: pd.Series) -> dict[str, Any]:
    """Model.f1_model 입력 계약(judge_fatigue 필수 키 3종)을 보완한 dict 사본.

    학습셋(Input/<ID>/synth) 세션에는 규칙 파생 플래그
    (hr_overload_5min, spo2_grade, rest_due_90min)가 없다.
    payload.features 원본은 바꾸지 않고, 모델 호출 직전에만 정의서 v0.3
    규칙으로 보완한다. 값이 이미 있으면 원본을 그대로 쓴다.
    (monitor/injection.py가 주입 데모에서 쓰는 방식과 동일한 선례이며,
    Input이 파생 플래그를 산출물에 포함하면 이 보완은 자연히 무시된다.)

    - spo2_grade: 95 이상 정상, 90~94 경고, 90 미만 위험 (정의서 v0.3)
    - rest_due_90min: 누적 90분 배수 도래 시점 (90분마다 휴식 권고)
    - hr_overload_5min: 원본 플래그가 없으면 MaxHR 0.6~0.8 구간 여부로 근사.
      "5분 이상 지속" 조건은 단일 행에서 판정할 수 없으므로 Input 산출
      플래그가 정본이다 (Input 담당에게 파생 플래그 포함 요청 예정).
    """
    f = dict(row.to_dict())

    if f.get("spo2_grade") is None or (isinstance(f.get("spo2_grade"), float) and pd.isna(f.get("spo2_grade"))):
        spo2 = to_float(f.get("spo2_min_pct"), default=100.0)
        if spo2 >= SPO2_WARN:
            f["spo2_grade"] = "정상"
        elif spo2 >= SPO2_DANGER:
            f["spo2_grade"] = "경고"
        else:
            f["spo2_grade"] = "위험"

    if f.get("rest_due_90min") is None or (isinstance(f.get("rest_due_90min"), float) and pd.isna(f.get("rest_due_90min"))):
        cumulative = to_float(f.get("cumulative_min"))
        f["rest_due_90min"] = cumulative > 0 and int(cumulative) % REST_CYCLE_MIN == 0

    if f.get("hr_overload_5min") is None or (isinstance(f.get("hr_overload_5min"), float) and pd.isna(f.get("hr_overload_5min"))):
        ratio = to_float(f.get("hr_ratio_maxhr"))
        f["hr_overload_5min"] = 0.6 <= ratio <= 0.8

    # DTO 식별 필드: 학습셋에는 uuid, ts가 없으므로 세션 식별자로 보완한다 (표기용)
    if f.get("uuid") is None or (isinstance(f.get("uuid"), float) and pd.isna(f.get("uuid"))):
        session_id = f.get("session_id")
        persona = f.get("persona_name")
        try:
            f["uuid"] = f"synth{int(session_id):02d}_{persona}" if session_id is not None else None
        except (TypeError, ValueError):
            f["uuid"] = None
    if "ts" not in f:
        f["ts"] = None

    return f


def make_reason_text(row: pd.Series, dto5: dict[str, Any]) -> str:
    risk_label = get_nested(dto5, ["risk", "label"], "알 수 없음")
    fatigue_state = get_nested(dto5, ["fatigue", "state"], "알 수 없음")
    top_features = build_feature_importance(row, dto5)

    header = f"위험 등급은 '{risk_label}', 피로 상태는 '{fatigue_state}'입니다."

    reason_lines = []
    for idx, item in enumerate(top_features, start=1):
        reason_lines.append(f"{idx}. {item['reason']}")

    return header + "\n\n" + "\n".join(reason_lines)


def build_whatif_features(
    row: pd.Series,
    changed_hr: float,
    changed_spo2: float,
    changed_steps: float,
    changed_heat_index: float,
) -> dict[str, Any]:
    """
    What-if 슬라이더 값 4개 → infer_f1용 feature dict 변환.
    슬라이더 입력에 딸린 파생 컬럼(hr_ratio_maxhr, hr_z_personal,
    hr_overload_5min, spo2_grade, speed_mean_mpm)을 함께 재계산한다.
    """
    baseline = ref_hr_baseline(row)
    hr_ratio = changed_hr / baseline["max_hr"]
    hr_z = (changed_hr - baseline["rest_hr"]) / baseline["rest_std"]

    if changed_spo2 >= SPO2_WARN:
        spo2_grade = "정상"
    elif changed_spo2 >= SPO2_DANGER:
        spo2_grade = "경고"
    else:
        spo2_grade = "위험"

    return {
        "uuid": row.get("uuid"),
        "ts": row.get("ts"),
        "user_lat": to_float(row.get("user_lat")),
        "user_lon": to_float(row.get("user_lon")),
        # 슬라이더 입력 4개
        "hr_mean_bpm": changed_hr,
        "spo2_min_pct": changed_spo2,
        "steps_1min": changed_steps,
        "heat_index": changed_heat_index,
        # 재계산 파생 컬럼
        "hr_ratio_maxhr": hr_ratio,
        "hr_z_personal": hr_z,
        # 5분 지속 플래그는 단일 시점이라 근사: 임계 비율 초과 여부로 대체
        "hr_overload_5min": hr_ratio >= HR_OVERLOAD_RATIO,
        "spo2_grade": spo2_grade,
        # 걸음 수에 연동해 재계산 (모델 baseline 비율: 52 m/min ÷ 90 보/분)
        "speed_mean_mpm": changed_steps * (52.0 / 90.0),
        # 슬라이더와 무관 → row 값 유지
        "cumulative_min": to_float(row.get("cumulative_min")),
        "rest_due_90min": to_bool(row.get("rest_due_90min")),
        "accident_prior": to_float(row.get("accident_prior")),
        "hr_max_bpm": changed_hr,
        "age_group": row.get("age_group"),
        "gender": row.get("gender"),
        "missing_flags": row.get("missing_flags"),
    }