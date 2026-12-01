# 같은 연령대 비교 항목 조립 (시나리오별)
#
# 이 카드가 하는 일
#   "같은 연령대 및 성별 사용자 중 이 사용자가 몇 등인가"를 보여줌.
#   발표 피드백의 "60대 중에 몇등"이 화면의 목적이며, 그래서 모든 항목이
#   연령대 대조임 (실측 표준 분포 대조는 이 카드에서 다루지 않음)
#
# 항목을 고르는 기준
#   시나리오마다 3~4개만 두고, 그 시나리오 모델이 실제로 쓰는 입력값을 먼저 고름.
#   출처는 Input/scenario_pipeline/scenario_spec.py의 <시나리오>_DYNAMIC과 _CONTEXT임.
#   대조가 성립하지 않는 항목(모집단 표본 부족, 값 종류 부족)은 조용히 빠짐 —
#   "없다"를 화면에 적지 않음
#
# 모집단
#   전용 synth가 있는 시나리오(F1)는 그 학습셋을, 그 밖은 통합 학습셋 전량을
#   모집단으로 삼고 age_band와 gender로 걸러 씀. 합성 세션이므로 실측 대조가
#   아니며 카드 부제에 표본 수와 함께 밝힘

from __future__ import annotations

from bisect import bisect_left, bisect_right
from typing import Any

import pandas as pd
import streamlit as st

from core import refdist, trainset

# 상위 이 백분위 이상이면 경고 표기 (마커 굵기와 문구를 함께 바꿈)
PEER_ALERT_PCT = 75.0

# 대조가 성립하기 위한 모집단 최소 조건
#   값 종류를 2로 둔 이유: 사고 밀도나 무움직임 지속처럼 0이 대다수인 컬럼은
#   한 연령대 안에서 값 종류가 2가지(0과 발동값)뿐일 수 있음. 순위 계산은
#   그래도 성립하므로 3으로 막으면 A5, E1의 대표 항목이 조용히 사라짐
_MIN_ROWS = 30
_MIN_UNIQUE = 2
# 축 상단을 이 분위로 잘라 극단값 하나가 막대를 뭉개지 않게 함
_AXIS_HI_Q = 0.98


# ── 항목 규격 ─────────────────────────────────────────────
#
# 키 -> (표시명, 세션 컬럼, 표기 형식, 단위, 높을수록 위험한가, 각주)
#   높을수록 위험한가(False)면 순위 문구를 뒤집어 읽어 줌
#   (예: 위험 지점까지 거리는 가까울수록 위험하므로 "하위 8%"가 경고임)
ITEM_SPECS: dict[str, dict[str, Any]] = {
    # ── 생체 (여러 시나리오 공용) ──
    "hr_mean_bpm": {
        "label": "심박수", "fmt": "{:.0f}", "unit": "bpm", "high_bad": True,
        "ref": ("activity", refdist.HIKING_ACTIVITY),
        "bad": "심장이 그만큼 더 일하고 있어",
        "good": "심장이 무리 없이 뛰고 있어",
    },
    "hr_ratio_maxhr": {
        "label": "최대심박 대비", "fmt": "{:.0%}", "unit": "", "high_bad": True,
        "bad": "개인 최대심박에 가까워지고 있어",
        "good": "개인 최대심박까지 아직 여유가 있어",
    },
    "hr_z_personal": {
        "label": "개인 기준 대비 심박", "fmt": "{:+.2f}", "unit": "z", "high_bad": True,
        "bad": "평소 자기 기준보다 크게 올라가 있어",
        "good": "평소 자기 기준과 가까운 상태라",
    },
    "spo2_min_pct": {
        "label": "산소포화도", "fmt": "{:.1f}", "unit": "%", "high_bad": False,
        "ref": ("dist", "SPO2_NONEEG"),
        "bad": "숨이 차 산소가 덜 공급되고 있어",
        "good": "호흡이 안정적으로 유지되고 있어",
    },
    "stress_index": {
        "label": "스트레스 지수", "fmt": "{:.1f}", "unit": "", "high_bad": True,
        "bad": "몸에 걸리는 부담이 쌓이고 있어",
        "good": "몸에 걸리는 부담이 낮게 유지되고 있어",
    },
    "heat_index": {
        "label": "열지수", "fmt": "{:.1f}", "unit": "", "high_bad": True,
        "bad": "더위로 체온 조절이 어려운 환경이라",
        "good": "더위 부담이 적은 환경이라",
    },
    # ── A1 위험 지점 접근 ──
    "dist_to_hazard_m": {
        "label": "위험 지점까지 거리", "fmt": "{:,.0f}", "unit": "m", "high_bad": False,
        "bad": "위험 지점이 그만큼 가까워졌고 몇 걸음 차이로 닿을 거리라",
        "good": "위험 지점이 충분히 떨어져 있어 접근으로 볼 거리가 아니라",
    },
    "off_trail_dist_m": {
        "label": "지정로 이탈 거리", "fmt": "{:.1f}", "unit": "m", "high_bad": True,
        "bad": "지정된 등산로에서 그만큼 벗어나 있어 길을 잃을 여지가 커지고",
        "good": "지정된 등산로를 벗어나지 않고 따라가고 있어",
    },
    "accident_density": {
        "label": "사고 밀도", "fmt": "{:.3f}", "unit": "", "high_bad": True,
        "bad": "과거 사고가 자주 난 구역을 지나고 있어",
        "good": "과거 사고 기록이 드문 구역이라",
    },
    # ── A2 야생동물 ──
    "dist_to_sighting_m": {
        "label": "목격 지점까지 거리", "fmt": "{:,.0f}", "unit": "m", "high_bad": False,
        "bad": "야생동물 목격 지점이 가까워 마주칠 여지가 있고",
        "good": "야생동물 목격 지점에서 충분히 떨어져 있어",
    },
    "motion_anomaly": {
        "label": "움직임 이상도", "fmt": "{:.2f}", "unit": "", "high_bad": True,
        "bad": "걸음이 평소 리듬을 벗어나 흔들리고 있어",
        "good": "걸음이 평소 리듬을 유지하고 있어",
    },
    "animal_risk_grade": {
        "label": "동물 위험 등급", "fmt": "{:.2f}", "unit": "", "high_bad": True,
        "bad": "위험도가 높은 동물이 출몰하는 구역이라",
        "good": "출몰 동물의 위험도가 낮은 구역이라",
    },
    # ── A5 사고 다발 구간 ──
    "dist_to_accident_cluster_m": {
        "label": "사고 다발 구역까지 거리", "fmt": "{:,.0f}", "unit": "m", "high_bad": False,
        "bad": "사고 다발 구역이 그만큼 가까워졌고 곧 진입할 거리라",
        "good": "사고 다발 구역에서 충분히 떨어져 있어",
    },
    "accident_cluster_density": {
        "label": "사고 다발 밀도", "fmt": "{:.3f}", "unit": "", "high_bad": True,
        "bad": "이 지점에 사고가 특히 몰려 있어",
        "good": "이 지점에는 사고가 몰려 있지 않아",
    },
    "accident_severity": {
        "label": "사고 심각도", "fmt": "{:.3f}", "unit": "", "high_bad": True,
        "bad": "이 구역 사고가 크게 다치는 유형에 가까워",
        "good": "이 구역 사고는 경상 비중이 커",
    },
    "altitude_m": {
        "label": "현재 고도", "fmt": "{:,.0f}", "unit": "m", "high_bad": True,
        "bad": "고도가 높아 기온과 산소가 함께 낮아지는 구간이라",
        "good": "고도가 낮아 환경 부담이 적은 구간이라",
    },
    # ── E1 낙상 및 무응답 ──
    "impact_peak_g": {
        "label": "충격 최대치", "fmt": "{:.2f}", "unit": "g", "high_bad": True,
        "bad": "넘어짐이나 충돌로 볼 만한 충격이 잡혀",
        "good": "충격으로 볼 만한 흔들림이 잡히지 않아",
    },
    "no_motion_dur_min": {
        "label": "무움직임 지속", "fmt": "{:.0f}", "unit": "분", "high_bad": True,
        "bad": "그만큼 오래 움직임이 멈춰 있어",
        "good": "계속 움직이고 있어",
    },
    "no_response_dur_min": {
        "label": "무응답 지속", "fmt": "{:.0f}", "unit": "분", "high_bad": True,
        "bad": "알림에 그만큼 오래 응답이 없어",
        "good": "알림에 응답이 이어지고 있어",
    },
    # ── F2 복합 부하 ──
    "cumulative_min": {
        "label": "누적 산행 시간", "fmt": "{:.0f}", "unit": "분", "high_bad": True,
        "bad": "그만큼 오래 걸어 피로가 쌓여 있고",
        "good": "아직 산행 초반이라 피로가 쌓이기 전이고",
    },
    # ── F3 일몰 ──
    "sunset_margin_min": {
        "label": "일몰 여유", "fmt": "{:.0f}", "unit": "분", "high_bad": False,
        "bad": "해가 지기 전에 내려올 여유가 얼마 없어",
        "good": "해가 지기 전에 내려올 여유가 넉넉해",
    },
    "min_to_sunset": {
        "label": "일몰까지 남은 시간", "fmt": "{:.0f}", "unit": "분", "high_bad": False,
        "bad": "일몰이 가까워 남은 시간이 얼마 없고",
        "good": "일몰까지 시간이 넉넉히 남아",
    },
    "descent_speed_mpm": {
        "label": "현재 이동 속도", "fmt": "{:.1f}", "unit": "m/분", "high_bad": False,
        "bad": "하산이 느려 해가 지기 전에 못 내려올 수 있어",
        "good": "이동 속도가 충분해 해가 지기 전에 내려올 수 있어",
    },
    "expected_descent_min": {
        "label": "예상 하산 소요", "fmt": "{:.0f}", "unit": "분", "high_bad": True,
        "bad": "내려오는 데 오래 걸리는 코스라",
        "good": "빠르게 내려올 수 있는 코스라",
    },
    # ── F4 과부하 코스 ──
    "remaining_dist_m": {
        "label": "잔여 거리", "fmt": "{:,.0f}", "unit": "m", "high_bad": True,
        "bad": "남은 거리가 길어 앞으로 쌓일 부담이 크고",
        "good": "남은 거리가 짧아 앞으로 쌓일 부담이 적고",
    },
    "trail_difficulty": {
        "label": "코스 난이도", "fmt": "{:.2f}", "unit": "", "high_bad": True,
        "bad": "험한 구간이 많은 코스라",
        "good": "완만한 구간이 많은 코스라",
    },
    "fitness_level": {
        "label": "체력 수준", "fmt": "{:.2f}", "unit": "", "high_bad": False,
        "bad": "체력이 이 코스를 감당하기에 부족해",
        "good": "체력이 이 코스를 감당할 만큼 있어",
    },
}


# ── 시나리오별 항목 (모델 입력값 우선, 3~4개) ────────────────
#
# 출처: Input/scenario_pipeline/scenario_spec.py
#   A1_DYNAMIC = dist_to_hazard_m, off_trail_dist_m, slope_deg, approaching_flag,
#                accident_density, hr_mean_bpm, hr_z_personal
#   A2_DYNAMIC = dist_to_sighting_m, motion_anomaly, hr_z_personal
#   A5_DYNAMIC = dist_to_accident_cluster_m, slope_deg
#     A5_CONTEXT = accident_cluster_density, accident_severity, heat_index, altitude_m
#   E1_DYNAMIC = impact_peak_g, impact_recency_min, no_motion_dur_min,
#                no_response_dur_min, hr_z_personal
#   F2_DYNAMIC = hr_ratio_maxhr, hr_z_personal, stress_index, spo2_min_pct
#   F3_DYNAMIC = descent_speed_mpm, sunset_margin_min
#     F3_CONTEXT = min_to_sunset, expected_descent_min, hour_of_day
#   F4_DYNAMIC = slope_deg, remaining_dist_m, trail_difficulty, hr_ratio_maxhr,
#                spo2_min_pct
#
# slope_deg는 모든 시나리오에서 빼 두었음 — 합성값이 사실상 상수라
# (전 세션 p25 5.64 / p50 5.69 / p75 5.71) 순위가 뜻을 갖지 못함.
# Role A가 DEM을 붙이면 목록에 넣으면 됨
SCENARIO_ITEMS: dict[str, tuple[str, ...]] = {
    "F1": ("hr_mean_bpm", "hr_ratio_maxhr", "hr_z_personal", "spo2_min_pct"),
    "F2": ("hr_ratio_maxhr", "hr_z_personal", "stress_index", "spo2_min_pct"),
    "F3": ("sunset_margin_min", "min_to_sunset", "descent_speed_mpm", "expected_descent_min"),
    "F4": ("remaining_dist_m", "trail_difficulty", "hr_ratio_maxhr", "fitness_level"),
    "A1": ("dist_to_hazard_m", "off_trail_dist_m", "accident_density", "hr_z_personal"),
    "A2": ("dist_to_sighting_m", "motion_anomaly", "animal_risk_grade", "hr_z_personal"),
    "A5": ("dist_to_accident_cluster_m", "accident_cluster_density",
           "accident_severity", "altitude_m"),
    "E1": ("impact_peak_g", "no_motion_dur_min", "no_response_dur_min", "hr_z_personal"),
    "E2": ("heat_index", "hr_mean_bpm", "hr_z_personal", "spo2_min_pct"),
}

_DEFAULT_ITEMS = ("hr_mean_bpm", "hr_ratio_maxhr", "spo2_min_pct")


# ── 모집단 ────────────────────────────────────────────────

def _to_float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if out != out else out


@st.cache_data(show_spinner=False, max_entries=64)
def _cohort_values(scenario_id: str, column: str, condition: str) -> tuple[float, ...]:
    """같은 연령대 및 성별 세션에서 한 컬럼의 정렬된 값 전량

    분위수 몇 개가 아니라 값 전량을 두는 이유
      무움직임 지속이나 사고 밀도처럼 0이 대다수인 컬럼은 p25와 p75가 모두 0이라
      분위수 보간으로는 순위가 나오지 않음. 순위(자기보다 작은 값의 비율)로 세면
      어떤 분포에서도 성립함
    """
    sid = str(scenario_id or "").upper()
    frame = (trainset.sessions_frame(sid)
             if trainset.sessions_csv(sid) is not None
             else trainset.all_pipeline_sessions())
    if frame.empty or column not in frame.columns:
        return ()
    if "age_band" not in frame.columns or "gender" not in frame.columns:
        return ()
    band, _, sex = condition.partition("|")
    subset = frame[(frame["age_band"] == band) & (frame["gender"] == sex)]
    series = pd.to_numeric(subset[column], errors="coerce").dropna()
    if len(series) < _MIN_ROWS or series.nunique() < _MIN_UNIQUE:
        return ()
    return tuple(float(v) for v in series.sort_values().to_numpy())


def _rank_percentile(values: tuple[float, ...], value: float) -> float:
    """모집단에서 value의 백분위 (같은 값이 여럿이면 그 구간의 가운데)"""
    left, right = bisect_left(values, value), bisect_right(values, value)
    return (left + right) / 2.0 / len(values) * 100.0


def _quantile(values: tuple[float, ...], q: float) -> float:
    if not values:
        return 0.0
    position = q * (len(values) - 1)
    low = int(position)
    high = min(low + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (position - low)


# ── 항목 조립 ─────────────────────────────────────────────



def _build_item(scenario_id: str, key: str, row: pd.Series,
                condition: str, who: str) -> dict[str, Any] | None:
    spec = ITEM_SPECS.get(key)
    if spec is None:
        return None
    value = _to_float(row.get(key))
    if value is None:
        return None
    values = _cohort_values(scenario_id, key, condition)
    if not values:
        return None

    # 축은 중앙값을 정확히 가운데 두도록 좌우 같은 폭으로 잡음.
    # 반쪽 폭은 (중앙값에서 가장 먼 표시 대상까지의 거리)로 정함 —
    #   아래쪽 모집단 최소, 위쪽 98분위(극단값 하나가 막대를 뭉개지 않게 자름),
    #   그리고 현재 값. 세 후보 중 최댓값
    p50 = _quantile(values, 0.50)
    upper = max(_quantile(values, _AXIS_HI_Q), value)
    half = max(p50 - values[0], upper - p50, abs(value - p50))
    if half <= 0:
        # 모집단과 현재 값이 모두 한 점이면 순위가 뜻을 갖지 못함
        half = max(values[-1] - p50, p50 - values[0])
    if half <= 0:
        return None
    # 여유 8%를 둠 — 현재 값이 축 끝점과 같아지면 마커가 막대의 둥근 끝에 걸려
    # 절반이 잘려 괄호처럼 보임 (overflow:hidden 때문). 축은 표시 범위일 뿐이라
    # 넓혀도 순위 계산에는 영향이 없음
    half *= 1.08
    axis_lo, axis_hi = p50 - half, p50 + half

    pct = _rank_percentile(values, value)
    unit = spec.get("unit") or ""
    p25, p75 = _quantile(values, 0.25), _quantile(values, 0.75)
    # 0이 대다수인 컬럼(무움직임 지속, 사고 밀도 등)은 p25와 p75가 모두 0이라
    # 가운데 50% 띠가 폭 0이 되고 눈금 세 개가 한 점에 겹침.
    # 이때는 띠를 그리지 않고 눈금을 50 / 90 / 99 분위로 바꿔 위쪽 꼬리를 보여줌
    degenerate = p75 <= p25
    ticks = ((p50, _quantile(values, 0.90), _quantile(values, 0.99))
             if degenerate else (p25, p50, p75))
    zero_share = _rank_percentile(values, 0.0) if degenerate else None
    item = {
        "key": key,
        "label": spec["label"],
        "value": spec["fmt"].format(value) + (f" {unit}" if unit else ""),
        "raw": value, "unit": unit, "high_bad": bool(spec.get("high_bad", True)),
        "fmt": spec["fmt"],
        "scale": {
            "lo": axis_lo, "hi": axis_hi,
            "p25": p25, "p50": p50, "p75": p75,
            "t1": ticks[0], "t2": ticks[1], "t3": ticks[2],
        },
        "tick_labels": ("50분위", "90분위", "99분위") if degenerate else ("25분위", "50분위", "75분위"),
        "degenerate": degenerate, "zero_share": zero_share,
        "pct": pct, "sample": len(values), "who": who,
        "bad": spec.get("bad"), "good": spec.get("good"),
    }

    return item


def cohort_label(condition: str) -> str:
    """조건 키를 "60대 남성" 표기로"""
    band, _, sex = condition.partition("|")
    return f"{band.rstrip('s+')}대 {'남성' if sex == 'M' else '여성'}"


def rank_phrase(pct: float, high_bad: bool) -> tuple[str, bool]:
    """순위 문구와 경고 여부

    high_bad가 False인 항목(거리, 일몰 여유 등)은 값이 낮을수록 위험하므로
    경고 판정을 뒤집음. 문구는 언제나 실제 위치를 그대로 적음

    표기는 "값이 높은 쪽 N%"와 "값이 낮은 쪽 N%" 두 형태만 씀
      종전에는 "상위 N%", "하위 N%"로 적었는데 오독이 확인됨 (2026-08-24).
      심박수 117 bpm이 "상위 18%"로 나왔을 때, 상위를 등수가 좋은 쪽으로 읽어
      "심박이 높으니 하위여야 하지 않나"는 지적이 나왔음. 값이 큰 쪽을 뜻한
      표기였으나 상위와 하위에는 좋고 나쁨의 뜻이 붙어 읽힘.
      그래서 크기만 가리키는 표현으로 바꿈. 좋고 나쁨은 meaning_text가 말함

      숫자는 1% 아래로 내려가지 않게 함. 0.2%는 1% 안에 드는 값이므로
      "1%"는 사실과 어긋나지 않음
    """
    upper = 100.0 - pct
    alert = (pct >= PEER_ALERT_PCT) if high_bad else (upper >= PEER_ALERT_PCT)
    if upper <= 50.0:
        return f"값이 높은 쪽 {max(1, int(round(upper)))}%", alert
    return f"값이 낮은 쪽 {max(1, int(round(pct)))}%", alert


def count_phrase(pct: float) -> tuple[int, bool]:
    """"100명 중 N명보다 높음(낮음)" 표기용 (N, 높음 여부)

    1027 보고서 피드백 6번. "값이 낮은 쪽 98%"는 처음 보는 사람이 뜻을 바로
    읽지 못함. 같은 연령대 100명을 세워 놓고 몇 명보다 높은지(낮은지)로 바꿈
    pct는 내 값보다 낮은 사람 비율(0~100). 절반 이상보다 높으면 "높음"으로,
    아니면 내 값보다 높은 사람 비율로 "낮음"을 적음. N은 1~99로 묶음
    """
    upper = 100.0 - float(pct)
    if upper <= 50.0:
        return min(99, max(1, int(round(float(pct))))), True
    return min(99, max(1, int(round(upper)))), False


def count_label(pct: float) -> str:
    """막대 위 내 값 표시 위에 붙는 문구 (예: 같은 연령대 100명 중 98명보다 낮음)"""
    n, higher = count_phrase(pct)
    return f"같은 연령대 100명 중 {n}명보다 {'높음' if higher else '낮음'}"


def meaning_text(item: dict[str, Any]) -> str:
    """게이지 아래 한 줄 해석 — "그래서 좋은 건가 나쁜 건가"에 답함

    문장을 세 조각으로 짜맞춤
      ① 같은 연령대에서 어느 위치인지 (순위)
      ② 그 값이 몸이나 상황에서 무엇을 뜻하는지 (항목별 bad, good 문구)
      ③ 그래서 어떻게 봐야 하는지 (판단)

    ②를 항목마다 연결형으로 적어 둔 이유
      "여유가 있습니다. 여유가 있습니다"처럼 ③과 겹쳐 두 번 말하는 문장이 되지
      않게 하려는 것임. ②는 이유를, ③은 결론을 맡음
    """
    pct = float(item["pct"])
    high_bad = bool(item["high_bad"])
    who = item.get("who") or "같은 연령대"
    danger = pct if high_bad else (100.0 - pct)
    # 순위는 "100명 중 N명보다 높음(낮음)"으로 적음 (1027 보고서 피드백 6번)
    n, higher = count_phrase(pct)
    rank = f"{who} 100명 중 {n}명보다 {'높습니다' if higher else '낮습니다'}"

    if danger >= PEER_ALERT_PCT:
        clause = item.get("bad")
        tail = (f"{clause} 부담이 큰 쪽으로 봐야 합니다"
                if clause else "부담이 큰 쪽으로 봐야 합니다")
        return f"{rank}. {tail}"
    if danger <= 100.0 - PEER_ALERT_PCT:
        clause = item.get("good")
        tail = (f"{clause} 부담이 적은 쪽입니다"
                if clause else "부담이 적은 쪽입니다")
        return f"{rank}. {tail}"
    rank_mid = f"{who} 100명 중 {n}명보다 {'높아' if higher else '낮아'}"
    return f"{rank_mid}, 같은 연령대의 평소 범위에서 크게 벗어나지 않습니다"


def build(scenario_id: str, row: pd.Series) -> dict[str, Any]:
    """같은 연령대 비교 재료 조립

    반환
      items       게이지 항목 (3~4개, 성립하지 않는 항목은 빠짐)
      who         "60대 남성" 표기 (조건 미확보 시 None)
      sample      모집단 표본 수 (항목 중 최대)
      prevalence  같은 연령대 및 성별 집단 유병률
    """
    sid = str(scenario_id or "").upper()
    condition = refdist.condition_key(row.get("age_band"), row.get("gender"))
    if not condition:
        return {"items": [], "who": None, "sample": 0, "prevalence": []}

    who = cohort_label(condition)
    keys = SCENARIO_ITEMS.get(sid, _DEFAULT_ITEMS)
    items = [it for it in (_build_item(sid, key, row, condition, who) for key in keys) if it]
    sample = max((int(it["sample"]) for it in items), default=0)
    return {"items": items, "who": who, "sample": sample,
            "prevalence": refdist.prevalence_all(condition)}
