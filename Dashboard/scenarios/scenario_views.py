# 시나리오별 화면 구성(ScenarioView) 정의 — A1, F4, A2, E1
# 공식 구조는 Input/scenario_pipeline/scenario_spec.py의 재현이며
# 상수는 core.rulebook을 통해 각 params 모듈에서만 읽음 (drift 방지)

from __future__ import annotations

from typing import Any

import pandas as pd

from core import rulebook
from scenarios.scenario_kit import ScenarioView, WhatIfMetric, fmt, user_info_items
from utils.explanation import to_float


def _clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(x)))


def _scores_of(dto5: dict) -> dict:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = risk.get("scores")
    return scores if isinstance(scores, dict) else {}


def _rep_of(dto5: dict) -> float:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    return to_float(risk.get("representative"))


# ══════════════════════════════════════════════════════════
#  A1 · 낭떠러지 및 낙석 위험 구역 접근
# ══════════════════════════════════════════════════════════


def _a1_components(row: pd.Series) -> dict[str, float]:
    p = rulebook.params("A1")
    dist = to_float(row.get("dist_to_hazard_m"), default=float(p.R_OUTER))
    prox = _clip(1.0 - dist / p.R_OUTER)
    off_raw = max(to_float(row.get("off_trail_dist_m")) - p.OFF_TRAIL_BUFFER, 0.0)
    off = _clip(off_raw / p.D_MAX)
    slope = _clip((to_float(row.get("slope_deg")) - p.SLOPE_LO) / (p.SLOPE_HI - p.SLOPE_LO))
    dens = _clip(to_float(row.get("accident_density")))
    agew = _clip(to_float(row.get("age_risk_weight")))
    gate = _clip(to_float(row.get("approaching_flag")))
    bio = _clip(to_float(row.get("hr_z_personal")) / p.Z_MAX)
    env = _clip((to_float(row.get("heat_index")) - p.HEAT_BASE) / p.HEAT_RANGE)
    return {
        "dist": dist, "prox": prox, "off": off, "slope": slope,
        "dens": dens, "agew": agew, "gate": gate, "bio": bio, "env": env,
    }


def _a1_input_groups(row: pd.Series) -> list[tuple[str, list[tuple]]]:
    return [
        ("사용자 정보", user_info_items(row)),
        (
            "현재 위치",
            [
                ("위도", fmt(row.get("user_lat"), 6)),
                ("경도", fmt(row.get("user_lon"), 6)),
                ("고도", fmt(row.get("altitude_m"), 1, " m")),
            ],
        ),
        (
            "위험 POI",
            [
                ("위험 유형", str(row.get("hazard_type") or "-"), "위험 POI 유형 (낭떠러지 cliff, 낙석 rockfall)"),
                ("위험 지점 거리", fmt(row.get("dist_to_hazard_m"), 1, " m"), "최근접 위험 POI까지의 거리"),
                ("접근 중", "접근" if to_float(row.get("approaching_flag")) > 0 else "멀어짐"),
                ("사고 밀도", fmt(row.get("accident_density"), 3), "주변 과거 사고 좌표 기반 밀도"),
            ],
        ),
        (
            "지형 및 보정 입력",
            [
                ("경사도", fmt(row.get("slope_deg"), 1, "°")),
                ("지정로 이탈", fmt(row.get("off_trail_dist_m"), 1, " m")),
                ("개인 심박 편차", fmt(row.get("hr_z_personal"), 2), "hr_z_personal — 생체 확신도 보조 입력"),
                ("연령 위험 가중", fmt(row.get("age_risk_weight"), 2), "연령대별 실족 및 추락 위험 가중치"),
            ],
        ),
    ]


def _a1_feature_cards(row: pd.Series) -> list[dict[str, str]]:
    p = rulebook.params("A1")
    c = _a1_components(row)
    return [
        {
            "feature": "proximity",
            "title": "위험 지점 근접도",
            "desc": "위험 POI에 가까울수록 1에 가까워지는 정규화 거리",
            "formula": f"1 − 거리 ÷ {p.R_OUTER:.0f}m (R_OUTER)",
            "calc": f"1 − {c['dist']:.0f} ÷ {p.R_OUTER:.0f}",
            "value": f"{c['prox']:.3f}",
        },
        {
            "feature": "off_trail",
            "title": "지정로 이탈 정도",
            "desc": f"GPS 오차 버퍼 {p.OFF_TRAIL_BUFFER:.0f}m를 뺀 뒤 {p.D_MAX:.0f}m로 정규화",
            "formula": f"(이탈 − {p.OFF_TRAIL_BUFFER:.0f}) ÷ {p.D_MAX:.0f}",
            "calc": f"({to_float(row.get('off_trail_dist_m')):.1f} − {p.OFF_TRAIL_BUFFER:.0f}) ÷ {p.D_MAX:.0f}",
            "value": f"{c['off']:.3f}",
        },
        {
            "feature": "slope_norm",
            "title": "경사 위험 정규화",
            "desc": f"{p.SLOPE_LO:.0f}°~{p.SLOPE_HI:.0f}° 구간을 0~1로 변환",
            "formula": f"(경사 − {p.SLOPE_LO:.0f}) ÷ ({p.SLOPE_HI:.0f} − {p.SLOPE_LO:.0f})",
            "calc": f"({to_float(row.get('slope_deg')):.1f} − {p.SLOPE_LO:.0f}) ÷ {p.SLOPE_HI - p.SLOPE_LO:.0f}",
            "value": f"{c['slope']:.3f}",
        },
        {
            "feature": "density × age",
            "title": "사고 밀도, 연령 가중",
            "desc": "과거 사고 밀도에 연령 위험 가중을 곱해 반영",
            "formula": "accident_density × age_risk_weight",
            "calc": f"{c['dens']:.3f} × {c['agew']:.2f}",
            "value": f"{c['dens'] * c['agew']:.3f}",
        },
    ]


def _a1_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("A1")
    c = _a1_components(row)
    candidates: list[tuple[float, dict[str, str]]] = []
    if c["gate"] <= 0:
        candidates.append((0.9, {
            "reason": "위험 지점에서 멀어지는 중이라 접근 게이트가 닫혀 공간 점수가 낮게 유지됩니다.",
            "hint": "approaching_flag=false면 하드 룰로 등급이 1단 하향",
        }))
    if c["dist"] <= p.R_INNER:
        candidates.append((1.0, {
            "reason": f"위험 지점 {c['dist']:.0f}m — 내부 반경 {p.R_INNER:.0f}m 진입으로 무조건 위험 판정입니다.",
            "hint": "R_INNER 진입은 생체 무관 안전 우선 하드 룰 (level 4)",
        }))
    if c["prox"] > 0:
        candidates.append((c["prox"], {
            "reason": f"위험 지점까지 {c['dist']:.0f}m로 외곽 반경({p.R_OUTER:.0f}m) 안에 있습니다.",
            "hint": "가까울수록 proximity 항이 커져 공간 점수가 상승",
        }))
    if c["off"] > 0:
        candidates.append((c["off"], {
            "reason": f"지정 등산로에서 {to_float(row.get('off_trail_dist_m')):.0f}m 이탈했습니다.",
            "hint": f"GPS 오차 {p.OFF_TRAIL_BUFFER:.0f}m 초과 이탈부터 반영",
        }))
    if c["slope"] > 0:
        candidates.append((c["slope"], {
            "reason": f"현재 경사도 {to_float(row.get('slope_deg')):.1f}°가 위험 경사 구간에 있습니다.",
            "hint": f"{p.SLOPE_LO:.0f}° 이상부터 경사 위험이 반영",
        }))
    if c["bio"] > 0.2:
        candidates.append((c["bio"], {
            "reason": f"개인 기준 대비 심박 상승(z={to_float(row.get('hr_z_personal')):.1f})이 확신도 보조로 반영됩니다.",
            "hint": "생체는 y_a2 보정 점수에만 20% 가중으로 반영",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "현재 시점은 위험 지점 접근 신호가 감지되지 않은 안정적인 상태입니다.",
            "hint": "공간 및 지형 위험 항목이 활성화되지 않은 상태",
        }))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [item for _score, item in candidates[:5]]


def _a1_steps(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("A1")
    c = _a1_components(row)
    scores = _scores_of(dto5)
    y_a1 = to_float(scores.get("y_a1"))
    y_a2 = to_float(scores.get("y_a2"))
    rep = _rep_of(dto5)
    w = p.W_A1
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    return [
        {
            "title": "Step 1. y_a1 (공간 점수)",
            "summary": "근접도, 이탈, 경사, 사고 밀도를 접근 게이트와 곱합니다.",
            "value": f"{y_a1:.4f}",
            "rows": [
                ("공식", f"접근 게이트 × ({w['proximity']:.2f}×근접 + {w['off_trail']:.2f}×이탈 + {w['slope']:.2f}×경사 + {w['density']:.2f}×밀도)"),
                ("대입", f"{c['gate']:.0f} × ({w['proximity']:.2f}×{c['prox']:.3f} + {w['off_trail']:.2f}×{c['off']:.3f} + {w['slope']:.2f}×{c['slope']:.3f} + {w['density']:.2f}×{c['dens'] * c['agew']:.3f})"),
            ],
        },
        {
            "title": "Step 2. y_a2 (보정 점수)",
            "summary": "공간 점수에 생체 확신도와 환경 보정을 더합니다.",
            "value": f"{y_a2:.4f}",
            "rows": [
                ("공식", f"{p.W_A2['a1']:.2f}×y_a1 + {p.W_A2['bio_confirm']:.2f}×생체 + {p.W_A2['env']:.2f}×환경"),
                ("대입", f"{p.W_A2['a1']:.2f}×{y_a1:.4f} + {p.W_A2['bio_confirm']:.2f}×{c['bio']:.3f} + {p.W_A2['env']:.2f}×{c['env']:.3f}"),
            ],
        },
        {
            "title": "Step 3. representative",
            "summary": "두 점수 중 더 큰 값을 최종 대표 위험도로 선택합니다.",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "max(y_a1, y_a2)"),
                ("대입", f"max({y_a1:.4f}, {y_a2:.4f}) = {rep:.4f}"),
            ],
        },
        {
            "title": "Step 4. 등급 및 하드 룰",
            "summary": "컷오프 판정 후 규격 하드 룰을 덮어씁니다.",
            "value": str(risk.get("label", "-")),
            "rows": [
                ("컷오프", f"주의 {p.CUT_CAUTION:.2f} / 경고 {p.CUT_WARNING:.2f} / 위험 {p.CUT_DANGER:.2f}"),
                ("하드 룰", f"R_INNER {p.R_INNER:.0f}m 진입 → 무조건 위험\n멀어지는 중 → 1단 하향\n현재 거리 {c['dist']:.0f}m, {'접근 중' if c['gate'] > 0 else '멀어짐'}"),
            ],
        },
    ]


def _a1_contributions(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("A1")
    c = _a1_components(row)
    scores = _scores_of(dto5)
    return [
        {
            "title": f"y_a1 기여도 분해 ({to_float(scores.get('y_a1')):.4f})",
            "subtitle": "공간 및 지형 항목으로 구성된 접근 위험 점수입니다. 접근 게이트가 닫히면 전체가 0이 됩니다.",
            "items": [
                ("위험 지점 근접도", p.W_A1["proximity"], c["prox"], "green"),
                ("지정로 이탈", p.W_A1["off_trail"], c["off"], ""),
                ("경사 위험", p.W_A1["slope"], c["slope"], "amber"),
                ("사고 밀도 (연령 가중)", p.W_A1["density"], c["dens"] * c["agew"], "gray"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": f"a1_params W_A1 ({p.A1_PARAM_VERSION})",
        },
        {
            "title": f"y_a2 기여도 분해 ({to_float(scores.get('y_a2')):.4f})",
            "subtitle": "공간 점수에 생체 확신도와 환경(체감더위) 보정을 더한 점수입니다.",
            "items": [
                ("공간 (y_a1)", p.W_A2["a1"], to_float(scores.get("y_a1")), "green"),
                ("생체 확신도 (hr_z)", p.W_A2["bio_confirm"], c["bio"], ""),
                ("환경 (체감더위)", p.W_A2["env"], c["env"], "gray"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": "a1_params W_A2 (0.70, 0.20, 0.10)",
        },
    ]


def _a1_personas(row: pd.Series) -> list[dict[str, Any]]:
    current = to_float(row.get("age_risk_weight"))
    return [
        {
            "title": "현재 사용자",
            "subtitle": "세션의 연령 위험 가중 그대로 판정",
            "overrides": {},
            "metric_value": f"{current:.2f}",
            "interpretation": "현재 연령대의 실족 및 추락 위험 가중이 그대로 반영된 결과입니다.",
            "tone": "neutral",
        },
        {
            "title": "저위험 연령 가중",
            "subtitle": "age_risk_weight 0.20 가정",
            "overrides": {"age_risk_weight": 0.20},
            "metric_value": "0.20",
            "interpretation": "연령 가중이 낮으면 사고 밀도 항의 기여가 줄어 같은 위치도 점수가 낮아질 수 있습니다.",
            "tone": "low",
        },
        {
            "title": "고위험 연령 가중",
            "subtitle": "age_risk_weight 0.90 가정",
            "overrides": {"age_risk_weight": 0.90},
            "metric_value": "0.90",
            "interpretation": "고연령 가중에서는 같은 사고 밀도도 더 큰 위험으로 해석됩니다. 하드 룰은 연령과 무관하게 유지됩니다.",
            "tone": "high",
        },
    ]


def _a1_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    label = str(risk.get("label", "-"))
    alert_on = isinstance(level, int) and level >= 2
    return [
        (
            "Alert",
            [
                ("type", "A1"),
                ("level", str(level)),
                ("label", label),
            ],
            True,
        ),
        (
            "Location",
            [
                ("lat", fmt(row.get("user_lat"), 6)),
                ("lon", fmt(row.get("user_lon"), 6)),
                ("hazard_type", str(row.get("hazard_type") or "-")),
            ],
            True,
        ),
        (
            "Scores",
            [
                ("y_a1", fmt(scores.get("y_a1"), 4), "공간 및 지형 접근 위험 점수"),
                ("y_a2", fmt(scores.get("y_a2"), 4), "생체 및 환경 보정 점수"),
                ("representative", fmt(risk.get("representative"), 4)),
            ],
            True,
        ),
        (
            "Message",
            [
                ("제목", "위험 구역 접근 경고" if alert_on else "현재 알림 없음"),
                ("메시지", f"위험 지점 {fmt(row.get('dist_to_hazard_m'), 0)}m 이내 접근 중입니다. 지정 등산로로 복귀하세요." if alert_on else "현재 사용자에게 전달할 A1 알림이 없습니다."),
            ],
            False,
        ),
    ]


A1_VIEW = ScenarioView(
    scenario_id="A1",
    eyebrow="A1 SCENARIO DASHBOARD",
    title="A1 시나리오: 낭떠러지 및 낙석 위험 구역 접근",
    summary_html=(
        "GPS 위치, 지정 등산로 이탈, 경사도, 위험 POI 근접도를 분 단위로 분석합니다.<br/>"
        "공간 및 지형 신호가 주축이며 생체 신호(개인 심박 편차)는 확신도 보조로만 반영합니다.<br/>"
        "내부 반경 진입 시 점수와 무관하게 무조건 위험으로 판정하는 안전 우선 하드 룰을 유지합니다."
    ),
    grade_name="위험 등급",
    stages=[
        ("y_a1", "공간 및 지형만 반영한 접근 위험 점수"),
        ("y_a2", "생체 확신도와 환경 보정을 더한 점수"),
    ],
    rep_description="y_a1과 y_a2 중 더 큰 값을 대표 위험도로 사용",
    label_tone_index={"정상": 0, "주의": 1, "경고": 2, "위험": 3},
    input_groups=_a1_input_groups,
    timeseries_tabs=[
        ("위험 지점 거리", [("dist_to_hazard_m", "위험 지점 거리(m)")]),
        ("지정로 이탈", [("off_trail_dist_m", "이탈 거리(m)")]),
        ("경사/심박", [("slope_deg", "경사도(°)"), ("hr_mean_bpm", "평균 심박수(bpm)")]),
    ],
    feature_description=(
        'A1은 "위험 지형에 실제로 접근하고 있는가"를 판단합니다. '
        "그래서 거리 원본값이 아니라 반경 대비 근접도와 이탈 및 경사 정규화 값으로 변환합니다."
    ),
    feature_cards=_a1_feature_cards,
    build_reasons=_a1_reasons,
    steps=_a1_steps,
    contributions=_a1_contributions,
    whatif_metrics=[
        WhatIfMetric("위험거리", "m", (0.0, 500.0), 1.0, "dist_to_hazard_m", "{:.0f}"),
        WhatIfMetric("이탈거리", "m", (0.0, 150.0), 1.0, "off_trail_dist_m", "{:.0f}"),
        WhatIfMetric("경사도", "°", (0.0, 60.0), 0.5, "slope_deg", "{:.1f}"),
        WhatIfMetric("접근여부", "", (0.0, 1.0), 1.0, "approaching_flag", "{:.0f}"),
    ],
    personas=_a1_personas,
    persona_flow=(
        ("기본 모델", "모든 사용자에게 같은 공간 판단 적용", "거리, 이탈, 경사 중심의 접근 위험 점수를 기본 결과로 사용합니다."),
        ("개인화 모델", "연령 위험 가중 반영", "연령대별 실족 및 추락 위험 가중으로 사고 밀도 항의 해석이 달라집니다."),
    ),
    persona_metric_label="연령 위험 가중",
    dto5_quads=_a1_dto5_quads,
    save_signal_columns=[
        "user_lat", "user_lon", "hazard_type", "dist_to_hazard_m",
        "off_trail_dist_m", "slope_deg", "approaching_flag",
    ],
    summary_columns=[
        "source", "minute_idx", "hazard_type", "dist_to_hazard_m",
        "off_trail_dist_m", "risk_representative", "risk_label",
    ],
    banner_texts={
        1: ("DTO-1 Input Panel", "사용자 위치, 워치 입력, 지형, 위험 POI가 모델에 들어가기 전 어떤 값으로 전달되었는지 확인하는 panel"),
        3: ("Model Explanation Panel", "공간 점수, 보정 점수, 대표값과 최종 판단 근거를 보여주는 panel"),
    },
)


# ══════════════════════════════════════════════════════════
#  F4 · 개인 체력 기반 코스 실시간 재추천
# ══════════════════════════════════════════════════════════


def _f4_components(row: pd.Series) -> dict[str, float]:
    p = rulebook.params("F4")
    slope = _clip((to_float(row.get("slope_deg")) - p.SLOPE_LO) / (p.SLOPE_HI - p.SLOPE_LO))
    remain = _clip(to_float(row.get("remaining_dist_m")) / p.REMAIN_REF_M)
    diff = _clip(to_float(row.get("trail_difficulty")))
    demand = _clip(p.W_DEMAND["slope"] * slope + p.W_DEMAND["remaining"] * remain + p.W_DEMAND["difficulty"] * diff)
    accu = _clip(to_float(row.get("cumulative_min")) / p.ACCU_REF_MIN)
    past = _clip(to_float(row.get("past_load")))
    fit = _clip(to_float(row.get("fitness_level")) * (1.0 - 0.25 * past))
    cap_eff = _clip(fit * (1.0 - p.CAP_DECAY * accu))
    gain = p.CAP_GAIN_HI - (p.CAP_GAIN_HI - p.CAP_GAIN_LO) * cap_eff
    hr_over = _clip((to_float(row.get("hr_ratio_maxhr")) - p.HR_OVER_LO) / (p.HR_OVER_HI - p.HR_OVER_LO))
    spo2_drop = _clip((p.SPO2_REF - to_float(row.get("spo2_min_pct"), default=100.0)) / p.SPO2_FLOOR_RANGE)
    strain = _clip(p.W_STRAIN["hr"] * hr_over + p.W_STRAIN["spo2"] * spo2_drop)
    return {
        "slope": slope, "remain": remain, "diff": diff, "demand": demand,
        "accu": accu, "past": past, "fit": fit, "cap_eff": cap_eff,
        "gain": gain, "hr_over": hr_over, "spo2_drop": spo2_drop, "strain": strain,
    }


def _f4_input_groups(row: pd.Series) -> list[tuple[str, list[tuple]]]:
    return [
        ("사용자 정보", user_info_items(row)),
        (
            "코스 상태",
            [
                ("잔여 거리", fmt(row.get("remaining_dist_m"), 0, " m")),
                ("코스 난이도", fmt(row.get("trail_difficulty"), 2), "0~1 정규화 난이도"),
                ("경사도", fmt(row.get("slope_deg"), 1, "°")),
            ],
        ),
        (
            "생체 부담",
            [
                ("심박 부담도", fmt(row.get("hr_ratio_maxhr"), 3), "기준 최대심박 대비 현재 심박 비율"),
                ("SpO2", fmt(row.get("spo2_min_pct"), 1, "%")),
            ],
        ),
        (
            "체력 및 누적",
            [
                ("체력 수준", fmt(row.get("fitness_level"), 2), "fitness_level — 국민체력100 정박점 확인 대기"),
                ("과거 부하", fmt(row.get("past_load"), 2), "최근 산행 누적 부하 (회복 미완 반영)"),
                ("누적 산행", fmt(row.get("cumulative_min"), 0, "분")),
            ],
        ),
    ]


def _f4_feature_cards(row: pd.Series) -> list[dict[str, str]]:
    p = rulebook.params("F4")
    c = _f4_components(row)
    return [
        {
            "feature": "demand",
            "title": "남은 코스 요구 부담",
            "desc": "경사, 잔여 거리, 난이도를 합성한 코스 요구량",
            "formula": f"{p.W_DEMAND['slope']:.2f}×경사 + {p.W_DEMAND['remaining']:.2f}×잔여 + {p.W_DEMAND['difficulty']:.2f}×난이도",
            "calc": f"{p.W_DEMAND['slope']:.2f}×{c['slope']:.3f} + {p.W_DEMAND['remaining']:.2f}×{c['remain']:.3f} + {p.W_DEMAND['difficulty']:.2f}×{c['diff']:.3f}",
            "value": f"{c['demand']:.3f}",
        },
        {
            "feature": "cap_eff",
            "title": "유효 수용 능력",
            "desc": f"체력에서 과거 부하와 누적 감쇠(CAP_DECAY {p.CAP_DECAY:.2f})를 뺀 현재 수용력",
            "formula": f"체력 × (1 − 0.25×과거 부하) × (1 − {p.CAP_DECAY:.2f}×누적)",
            "calc": f"{to_float(row.get('fitness_level')):.2f} × (1 − 0.25×{c['past']:.2f}) × (1 − {p.CAP_DECAY:.2f}×{c['accu']:.3f})",
            "value": f"{c['cap_eff']:.3f}",
        },
        {
            "feature": "strain",
            "title": "생체 부담",
            "desc": "심박 과부하 구간과 SpO2 저하를 합성",
            "formula": f"{p.W_STRAIN['hr']:.2f}×심박 과부하 + {p.W_STRAIN['spo2']:.2f}×SpO2 저하",
            "calc": f"{p.W_STRAIN['hr']:.2f}×{c['hr_over']:.3f} + {p.W_STRAIN['spo2']:.2f}×{c['spo2_drop']:.3f}",
            "value": f"{c['strain']:.3f}",
        },
        {
            "feature": "accu",
            "title": "누적 산행 정규화",
            "desc": f"누적 산행 시간을 {p.ACCU_REF_MIN:.0f}분 기준으로 정규화",
            "formula": f"누적 분 ÷ {p.ACCU_REF_MIN:.0f}",
            "calc": f"{to_float(row.get('cumulative_min')):.0f} ÷ {p.ACCU_REF_MIN:.0f}",
            "value": f"{c['accu']:.3f}",
        },
    ]


def _f4_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("F4")
    c = _f4_components(row)
    spo2 = to_float(row.get("spo2_min_pct"), default=100.0)
    candidates: list[tuple[float, dict[str, str]]] = []
    if spo2 < p.SPO2_DANGER:
        candidates.append((1.0, {
            "reason": f"SpO2 {spo2:.1f}%가 위험 구간({p.SPO2_DANGER:.0f}% 미만)이라 하산 코스가 하드 룰로 권고됩니다.",
            "hint": "SpO2 위험이면 완화가 아니라 무조건 하산 (규격 하드 룰)",
        }))
    if c["demand"] > 0.4:
        candidates.append((c["demand"], {
            "reason": f"남은 코스 요구 부담(demand)이 {c['demand']:.2f}로 높은 편입니다.",
            "hint": "경사, 잔여 거리, 난이도가 함께 반영된 값",
        }))
    if c["cap_eff"] < 0.5:
        candidates.append((1 - c["cap_eff"], {
            "reason": f"유효 수용 능력(cap_eff)이 {c['cap_eff']:.2f}로 낮아 같은 코스도 더 큰 부담으로 계산됩니다.",
            "hint": "체력, 과거 부하, 누적 산행 감쇠가 함께 반영된 값",
        }))
    if c["strain"] > 0.3:
        candidates.append((c["strain"], {
            "reason": f"심박 및 SpO2 기반 생체 부담(strain)이 {c['strain']:.2f}입니다.",
            "hint": f"심박 부담도 {p.HR_OVER_LO:.2f} 초과 구간부터 반영",
        }))
    if c["accu"] > 0.5:
        candidates.append((c["accu"], {
            "reason": f"누적 산행 {to_float(row.get('cumulative_min')):.0f}분으로 피로 누적이 반영되고 있습니다.",
            "hint": f"{p.ACCU_REF_MIN:.0f}분 기준 정규화",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "현재 체력 수용력 대비 남은 코스 부담이 크지 않은 안정적인 상태입니다.",
            "hint": "demand와 capacity가 균형을 이루는 상태",
        }))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [item for _score, item in candidates[:5]]


def _f4_steps(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("F4")
    c = _f4_components(row)
    scores = _scores_of(dto5)
    f4_1 = to_float(scores.get("y_f4_course"))
    f4_2 = to_float(scores.get("y_f4_combined"))
    rep = _rep_of(dto5)
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    return [
        {
            "title": "Step 1. y_f4_course",
            "summary": "코스 요구 부담을 수용력 역수 배율로 증폭합니다.",
            "value": f"{f4_1:.4f}",
            "rows": [
                ("공식", f"demand × ({p.CAP_GAIN_HI:.2f} − {p.CAP_GAIN_HI - p.CAP_GAIN_LO:.2f}×cap_eff)"),
                ("대입", f"{c['demand']:.3f} × {c['gain']:.3f} = {f4_1:.4f}"),
            ],
        },
        {
            "title": "Step 2. y_f4_combined",
            "summary": "코스 점수에 생체 부담과 누적을 더합니다.",
            "value": f"{f4_2:.4f}",
            "rows": [
                ("공식", f"{p.W_F4['course']:.2f}×course + {p.W_F4['strain']:.2f}×strain + {p.W_F4['accu']:.2f}×accu"),
                ("대입", f"{p.W_F4['course']:.2f}×{f4_1:.4f} + {p.W_F4['strain']:.2f}×{c['strain']:.3f} + {p.W_F4['accu']:.2f}×{c['accu']:.3f}"),
            ],
        },
        {
            "title": "Step 3. representative",
            "summary": "두 점수 중 더 큰 값을 코스 판정에 사용합니다.",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "max(y_f4_course, y_f4_combined)"),
                ("대입", f"max({f4_1:.4f}, {f4_2:.4f}) = {rep:.4f}"),
            ],
        },
        {
            "title": "Step 4. 코스 판정",
            "summary": "컷오프 판정 후 SpO2 하드 룰을 덮어씁니다.",
            "value": str(risk.get("label", "-")),
            "rows": [
                ("컷오프", f"완화 {p.CUT_EASE:.2f} / 하산 {p.CUT_DESCEND:.2f}"),
                ("하드 룰", f"SpO2 {p.SPO2_DANGER:.0f}% 미만 → 무조건 하산\n현재 SpO2 {to_float(row.get('spo2_min_pct'), default=100.0):.1f}%"),
            ],
        },
    ]


def _f4_contributions(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("F4")
    c = _f4_components(row)
    scores = _scores_of(dto5)
    return [
        {
            "title": f"demand 기여도 분해 ({c['demand']:.4f})",
            "subtitle": "남은 코스가 요구하는 부담입니다. 경사, 잔여 거리, 난이도 세 항목으로 구성됩니다.",
            "items": [
                ("경사 부담", p.W_DEMAND["slope"], c["slope"], "green"),
                ("잔여 거리", p.W_DEMAND["remaining"], c["remain"], ""),
                ("코스 난이도", p.W_DEMAND["difficulty"], c["diff"], "amber"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": f"f4_params W_DEMAND ({p.F4_PARAM_VERSION})",
        },
        {
            "title": f"y_f4_combined 기여도 분해 ({to_float(scores.get('y_f4_combined')):.4f})",
            "subtitle": "코스 부담 점수에 생체 부담과 누적 산행을 더한 종합 점수입니다.",
            "items": [
                ("코스 부담 (y_f4_course)", p.W_F4["course"], to_float(scores.get("y_f4_course")), "green"),
                ("생체 부담 (strain)", p.W_F4["strain"], c["strain"], ""),
                ("누적 산행 (accu)", p.W_F4["accu"], c["accu"], "amber"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": "f4_params W_F4 (0.55, 0.30, 0.15)",
        },
    ]


def _f4_personas(row: pd.Series) -> list[dict[str, Any]]:
    current = to_float(row.get("fitness_level"))
    return [
        {
            "title": "현재 사용자",
            "subtitle": "세션의 체력 수준 그대로 판정",
            "overrides": {},
            "metric_value": f"{current:.2f}",
            "interpretation": "현재 체력 수준과 과거 부하가 그대로 반영된 결과입니다.",
            "tone": "neutral",
        },
        {
            "title": "체력 낮은 사용자",
            "subtitle": "fitness_level 0.25 가정",
            "overrides": {"fitness_level": 0.25},
            "metric_value": "0.25",
            "interpretation": "수용력이 낮으면 같은 코스도 부담 배율이 커져 완화 및 하산 권고가 빨라집니다.",
            "tone": "low",
        },
        {
            "title": "체력 높은 사용자",
            "subtitle": "fitness_level 0.90 가정",
            "overrides": {"fitness_level": 0.90},
            "metric_value": "0.90",
            "interpretation": "수용력이 높으면 같은 코스 요구도 상대적으로 여유 있게 해석됩니다.",
            "tone": "high",
        },
    ]


def _f4_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    label = str(risk.get("label", "-"))
    changed = isinstance(level, int) and level >= 1
    return [
        (
            "Course Recommendation",
            [
                ("action_code", str(level)),
                ("action", label),
            ],
            True,
        ),
        (
            "Course 상태",
            [
                ("잔여 거리", fmt(row.get("remaining_dist_m"), 0, " m")),
                ("난이도", fmt(row.get("trail_difficulty"), 2)),
                ("누적 산행", fmt(row.get("cumulative_min"), 0, "분")),
            ],
            True,
        ),
        (
            "Scores",
            [
                ("y_f4_course", fmt(scores.get("y_f4_course"), 4), "코스 부담 점수"),
                ("y_f4_combined", fmt(scores.get("y_f4_combined"), 4), "생체 및 누적 보정 종합 점수"),
                ("representative", fmt(risk.get("representative"), 4)),
            ],
            True,
        ),
        (
            "Message",
            [
                ("제목", f"코스 재추천: {label}" if changed else "현재 알림 없음"),
                ("메시지", "남은 코스가 현재 체력 수용력을 초과합니다. 추천 코스로 변경하세요." if changed else "현재 코스를 유지해도 무리가 없는 상태입니다."),
            ],
            False,
        ),
    ]


F4_VIEW = ScenarioView(
    scenario_id="F4",
    eyebrow="F4 SCENARIO DASHBOARD",
    title="F4 시나리오: 산행 코스 재추천",
    summary_html=(
        "남은 코스의 요구 부담(demand)과 개인 체력 수용력(capacity)을 분 단위로 비교합니다.<br/>"
        "경사, 잔여 거리, 난이도가 요구 부담을 만들고 체력, 과거 부하, 누적 산행이 수용력을 깎습니다.<br/>"
        "SpO2 위험 구간에서는 점수와 무관하게 하산 코스를 권고하는 안전 우선 하드 룰을 유지합니다."
    ),
    grade_name="코스 판정",
    stages=[
        ("y_f4_course", "요구 부담 대비 수용력 기반 코스 부담 점수"),
        ("y_f4_combined", "생체 부담과 누적 산행을 더한 종합 점수"),
    ],
    rep_description="두 점수 중 더 큰 값을 코스 판정에 사용",
    label_tone_index={"유지": 0, "완화 코스 추천": 1, "하산 코스 추천": 3},
    input_groups=_f4_input_groups,
    timeseries_tabs=[
        ("잔여 거리", [("remaining_dist_m", "잔여 거리(m)")]),
        ("심박 부담", [("hr_ratio_maxhr", "심박 부담도")]),
        ("SpO2/난이도", [("spo2_min_pct", "SpO2(%)"), ("trail_difficulty", "코스 난이도")]),
    ],
    feature_description=(
        'F4는 "남은 코스가 이 사람 체력에 과한가"를 판단합니다. '
        "그래서 신호 원본값이 아니라 요구 부담(demand)과 수용력(capacity) 비율로 변환합니다."
    ),
    feature_cards=_f4_feature_cards,
    build_reasons=_f4_reasons,
    steps=_f4_steps,
    contributions=_f4_contributions,
    whatif_metrics=[
        WhatIfMetric("경사도", "°", (0.0, 45.0), 0.5, "slope_deg", "{:.1f}"),
        WhatIfMetric("잔여거리", "m", (0.0, 6000.0), 50.0, "remaining_dist_m", "{:.0f}"),
        WhatIfMetric("난이도", "", (0.0, 1.0), 0.05, "trail_difficulty", "{:.2f}"),
        WhatIfMetric("체력수준", "", (0.05, 1.0), 0.05, "fitness_level", "{:.2f}"),
    ],
    personas=_f4_personas,
    persona_flow=(
        ("기본 모델", "모든 사용자에게 같은 코스 부담 적용", "경사, 잔여 거리, 난이도 기반 요구 부담을 기본 결과로 사용합니다."),
        ("개인화 모델", "체력 수준과 과거 부하 반영", "같은 코스도 개인 수용력에 따라 유지, 완화, 하산 판정이 달라집니다."),
    ),
    persona_metric_label="체력 수준",
    dto5_quads=_f4_dto5_quads,
    save_signal_columns=[
        "slope_deg", "remaining_dist_m", "trail_difficulty",
        "hr_ratio_maxhr", "spo2_min_pct", "fitness_level", "past_load", "cumulative_min",
    ],
    summary_columns=[
        "source", "minute_idx", "remaining_dist_m", "fitness_level",
        "risk_representative", "risk_label",
    ],
    banner_texts={
        1: ("DTO-1 Input Panel", "코스 상태, 생체 부담, 체력 및 누적 입력이 모델에 들어가기 전 어떤 값으로 전달되었는지 확인하는 panel"),
        3: ("Model Explanation Panel", "코스 부담 점수와 종합 점수, 코스 판정 근거를 보여주는 panel"),
    },
)


# ══════════════════════════════════════════════════════════
#  A2 · 야생동물 출몰 지역 진입
# ══════════════════════════════════════════════════════════


def _a2_night_weight(hour: float) -> float:
    p = rulebook.params("A2")
    h = int(hour)
    if h in p.NIGHT_HOURS:
        return p.NIGHT_W
    if h in p.DUSK_HOURS:
        return p.DUSK_W
    return 0.0


def _a2_components(row: pd.Series) -> dict[str, float]:
    p = rulebook.params("A2")
    dist = to_float(row.get("dist_to_sighting_m"), default=float(p.R_SIGHT_OUTER))
    prox = _clip(1.0 - dist / p.R_SIGHT_OUTER)
    recency = _clip(1.0 - to_float(row.get("sighting_recency_h"), default=float(p.RECENCY_REF_H)) / p.RECENCY_REF_H)
    grade = _clip(to_float(row.get("animal_risk_grade")))
    night = _a2_night_weight(to_float(row.get("hour_of_day"), default=12.0))
    motion = _clip(to_float(row.get("motion_anomaly")) / p.MOTION_ANOMALY_REF)
    bio = _clip(to_float(row.get("hr_z_personal")) / p.Z_MAX)
    return {"dist": dist, "prox": prox, "recency": recency, "grade": grade,
            "night": night, "motion": motion, "bio": bio}


def _a2_input_groups(row: pd.Series) -> list[tuple[str, list[tuple]]]:
    return [
        ("사용자 정보", user_info_items(row)),
        (
            "출몰 정보",
            [
                ("출몰 지점 거리", fmt(row.get("dist_to_sighting_m"), 1, " m")),
                ("최근 출몰 경과", fmt(row.get("sighting_recency_h"), 1, "시간")),
                ("동물 위험 등급", fmt(row.get("animal_risk_grade"), 2), "0~1 정규화 등급 (곰, 멧돼지 고 / 들개, 독사 중 / 고라니 저)"),
            ],
        ),
        (
            "행동 및 생체",
            [
                ("이상행동 지수", fmt(row.get("motion_anomaly"), 2), "급정지, 회피 등 이동 패턴 이상 크기"),
                ("개인 심박 편차", fmt(row.get("hr_z_personal"), 2)),
            ],
        ),
        (
            "시간대",
            [
                ("현재 시각", fmt(row.get("hour_of_day"), 0, "시")),
                ("야간 가중", fmt(_a2_night_weight(to_float(row.get("hour_of_day"), default=12.0)), 2), "야간 및 여명 시간대 활동성 가중"),
            ],
        ),
    ]


def _a2_feature_cards(row: pd.Series) -> list[dict[str, str]]:
    p = rulebook.params("A2")
    c = _a2_components(row)
    return [
        {
            "feature": "proximity",
            "title": "출몰 지점 근접도",
            "desc": f"출몰 지점 {p.R_SIGHT_OUTER:.0f}m 반경 기준 정규화 근접도",
            "formula": f"1 − 거리 ÷ {p.R_SIGHT_OUTER:.0f}m",
            "calc": f"1 − {c['dist']:.0f} ÷ {p.R_SIGHT_OUTER:.0f}",
            "value": f"{c['prox']:.3f}",
        },
        {
            "feature": "recency",
            "title": "출몰 최근성",
            "desc": f"{p.RECENCY_REF_H:.0f}시간 이상 지난 출몰은 가중 0",
            "formula": f"1 − 경과 시간 ÷ {p.RECENCY_REF_H:.0f}h",
            "calc": f"1 − {to_float(row.get('sighting_recency_h')):.1f} ÷ {p.RECENCY_REF_H:.0f}",
            "value": f"{c['recency']:.3f}",
        },
        {
            "feature": "night_weight",
            "title": "야간 활동성 가중",
            "desc": "야간과 여명 시간대에 동물 활동성이 높아지는 효과",
            "formula": f"야간 {p.NIGHT_W:.2f} / 여명 {p.DUSK_W:.2f} / 주간 0",
            "calc": f"{to_float(row.get('hour_of_day')):.0f}시 기준",
            "value": f"{c['night']:.2f}",
        },
        {
            "feature": "motion_norm",
            "title": "이상행동 정규화",
            "desc": "급정지 및 회피 등 이동 패턴 이상을 정규화 (실측 정박점 확정 대기)",
            "formula": f"이상행동 ÷ {p.MOTION_ANOMALY_REF:.1f}",
            "calc": f"{to_float(row.get('motion_anomaly')):.2f} ÷ {p.MOTION_ANOMALY_REF:.1f}",
            "value": f"{c['motion']:.3f}",
        },
    ]


def _a2_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("A2")
    c = _a2_components(row)
    candidates: list[tuple[float, dict[str, str]]] = []
    if c["dist"] <= p.R_SIGHT_INNER:
        candidates.append((1.0, {
            "reason": f"출몰 지점 {c['dist']:.0f}m — 내부 반경 {p.R_SIGHT_INNER:.0f}m 진입으로 경고 이상이 하드 룰로 유지됩니다.",
            "hint": "출몰 반경 진입 시 무조건 경고 이상 (프론트 통과 기준)",
        }))
    if c["prox"] > 0:
        candidates.append((c["prox"], {
            "reason": f"야생동물 출몰 지점까지 {c['dist']:.0f}m로 반경({p.R_SIGHT_OUTER:.0f}m) 안에 있습니다.",
            "hint": "가까울수록 proximity 항이 커져 구역 점수가 상승",
        }))
    if c["recency"] > 0.4:
        candidates.append((c["recency"], {
            "reason": f"최근 {to_float(row.get('sighting_recency_h')):.0f}시간 안에 출몰 기록이 있습니다.",
            "hint": f"{p.RECENCY_REF_H:.0f}시간 기준으로 최근일수록 가중",
        }))
    if c["grade"] > 0.4:
        candidates.append((c["grade"], {
            "reason": f"해당 구역 동물 위험 등급이 {c['grade']:.2f}로 높은 편입니다.",
            "hint": "곰, 멧돼지 고위험 / 들개, 독사 중위험 / 고라니 저위험",
        }))
    if c["night"] > 0:
        candidates.append((c["night"], {
            "reason": f"{to_float(row.get('hour_of_day')):.0f}시는 동물 활동성이 높은 시간대입니다.",
            "hint": "야간과 여명 시간대 가중 반영",
        }))
    if c["motion"] > 0.3:
        candidates.append((c["motion"], {
            "reason": f"급정지 및 회피 등 이상행동 지수가 {to_float(row.get('motion_anomaly')):.2f}로 상승했습니다.",
            "hint": "동물 조우 시 나타나는 이동 패턴 반영",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "현재 시점은 야생동물 출몰 관련 위험 신호가 감지되지 않은 상태입니다.",
            "hint": "출몰 구역 밖이거나 출몰 기록이 오래된 상태",
        }))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [item for _score, item in candidates[:5]]


def _a2_steps(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("A2")
    c = _a2_components(row)
    scores = _scores_of(dto5)
    a2_1 = to_float(scores.get("y_a2_zone"))
    a2_2 = to_float(scores.get("y_a2_combined"))
    rep = _rep_of(dto5)
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    w1, w2 = p.W_A2_1, p.W_A2_2
    return [
        {
            "title": "Step 1. y_a2_zone",
            "summary": "근접도, 최근성, 등급, 야간 가중으로 구역 위험을 계산합니다.",
            "value": f"{a2_1:.4f}",
            "rows": [
                ("공식", f"{w1['proximity']:.2f}×근접 + {w1['recency']:.2f}×최근성 + {w1['grade']:.2f}×등급 + {w1['night']:.2f}×야간"),
                ("대입", f"{w1['proximity']:.2f}×{c['prox']:.3f} + {w1['recency']:.2f}×{c['recency']:.3f} + {w1['grade']:.2f}×{c['grade']:.3f} + {w1['night']:.2f}×{c['night']:.2f}"),
            ],
        },
        {
            "title": "Step 2. y_a2_combined",
            "summary": "구역 점수에 이상행동과 생체 반응을 더합니다.",
            "value": f"{a2_2:.4f}",
            "rows": [
                ("공식", f"{w2['a2_1']:.2f}×zone + {w2['motion']:.2f}×이상행동 + {w2['bio']:.2f}×생체"),
                ("대입", f"{w2['a2_1']:.2f}×{a2_1:.4f} + {w2['motion']:.2f}×{c['motion']:.3f} + {w2['bio']:.2f}×{c['bio']:.3f}"),
            ],
        },
        {
            "title": "Step 3. representative",
            "summary": "두 점수 중 더 큰 값을 최종 대표 위험도로 선택합니다.",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "max(y_a2_zone, y_a2_combined)"),
                ("대입", f"max({a2_1:.4f}, {a2_2:.4f}) = {rep:.4f}"),
            ],
        },
        {
            "title": "Step 4. 등급 및 하드 룰",
            "summary": "컷오프 판정 후 출몰 반경 하드 룰을 덮어씁니다.",
            "value": str(risk.get("label", "-")),
            "rows": [
                ("컷오프", f"주의 {p.CUT_CAUTION:.2f} / 경고 {p.CUT_WARNING:.2f} / 위험 {p.CUT_DANGER:.2f}"),
                ("하드 룰", f"출몰 지점 {p.R_SIGHT_INNER:.0f}m 진입 → 경고 이상\n현재 거리 {c['dist']:.0f}m"),
            ],
        },
    ]


def _a2_contributions(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("A2")
    c = _a2_components(row)
    scores = _scores_of(dto5)
    return [
        {
            "title": f"y_a2_zone 기여도 분해 ({to_float(scores.get('y_a2_zone')):.4f})",
            "subtitle": "출몰 구역 자체의 위험입니다. 근접도, 최근성, 동물 등급, 야간 가중으로 구성됩니다.",
            "items": [
                ("출몰 지점 근접도", p.W_A2_1["proximity"], c["prox"], "green"),
                ("출몰 최근성", p.W_A2_1["recency"], c["recency"], ""),
                ("동물 위험 등급", p.W_A2_1["grade"], c["grade"], "amber"),
                ("야간 활동성", p.W_A2_1["night"], c["night"], "gray"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": f"a2_params W_A2_1 ({p.A2_PARAM_VERSION})",
        },
        {
            "title": f"y_a2_combined 기여도 분해 ({to_float(scores.get('y_a2_combined')):.4f})",
            "subtitle": "구역 점수에 사용자의 이상행동과 생체 반응을 더한 종합 점수입니다.",
            "items": [
                ("구역 (y_a2_zone)", p.W_A2_2["a2_1"], to_float(scores.get("y_a2_zone")), "green"),
                ("이상행동", p.W_A2_2["motion"], c["motion"], ""),
                ("생체 반응 (hr_z)", p.W_A2_2["bio"], c["bio"], "gray"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": "a2_params W_A2_2 (0.70, 0.20, 0.10)",
        },
    ]


def _a2_personas(row: pd.Series) -> list[dict[str, Any]]:
    current = to_float(row.get("hr_z_personal"))
    return [
        {
            "title": "현재 사용자",
            "subtitle": "세션의 심박 반응 그대로 판정",
            "overrides": {},
            "metric_value": f"{current:.2f}",
            "interpretation": "현재 개인 심박 편차가 생체 반응 항에 그대로 반영된 결과입니다.",
            "tone": "neutral",
        },
        {
            "title": "심박 반응 없음",
            "subtitle": "hr_z_personal 0.0 가정",
            "overrides": {"hr_z_personal": 0.0},
            "metric_value": "0.00",
            "interpretation": "생체 반응이 없으면 구역 위험(출몰 정보)만으로 판정됩니다.",
            "tone": "low",
        },
        {
            "title": "심박 급상승",
            "subtitle": "hr_z_personal 6.0 가정",
            "overrides": {"hr_z_personal": 6.0},
            "metric_value": "6.00",
            "interpretation": "동물 조우로 심박이 급상승하면 종합 점수가 올라 경고 전환이 빨라집니다.",
            "tone": "high",
        },
    ]


def _a2_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    label = str(risk.get("label", "-"))
    alert_on = isinstance(level, int) and level >= 2
    return [
        (
            "Alert",
            [
                ("type", "A2"),
                ("level", str(level)),
                ("label", label),
            ],
            True,
        ),
        (
            "Sighting",
            [
                ("거리", fmt(row.get("dist_to_sighting_m"), 0, " m")),
                ("최근 출몰", fmt(row.get("sighting_recency_h"), 0, "시간 전")),
                ("위험 등급", fmt(row.get("animal_risk_grade"), 2)),
            ],
            True,
        ),
        (
            "Scores",
            [
                ("y_a2_zone", fmt(scores.get("y_a2_zone"), 4), "출몰 구역 위험 점수"),
                ("y_a2_combined", fmt(scores.get("y_a2_combined"), 4), "행동 및 생체 보정 종합 점수"),
                ("representative", fmt(risk.get("representative"), 4)),
            ],
            True,
        ),
        (
            "Message",
            [
                ("제목", "야생동물 출몰 지역 경고" if alert_on else "현재 알림 없음"),
                ("메시지", "야생동물 출몰 지역에 진입했습니다. 소리를 내며 신속히 통과하세요." if alert_on else "현재 사용자에게 전달할 A2 알림이 없습니다."),
            ],
            False,
        ),
    ]


A2_VIEW = ScenarioView(
    scenario_id="A2",
    eyebrow="A2 SCENARIO DASHBOARD",
    title="A2 시나리오: 야생동물 출몰 지역 진입",
    summary_html=(
        "야생동물 출몰 지점 근접도, 출몰 최근성, 동물 위험 등급, 야간 활동성을 분 단위로 분석합니다.<br/>"
        "사용자의 급정지 및 회피 등 이상행동과 심박 반응은 종합 점수 보정으로 반영합니다.<br/>"
        "출몰 데이터 정박점 확보 전까지 구조 검증용(STRUCTURAL_ONLY) 정의로 운영합니다."
    ),
    grade_name="위험 등급",
    stages=[
        ("y_a2_zone", "출몰 구역 자체의 위험 점수"),
        ("y_a2_combined", "이상행동과 생체 반응을 더한 종합 점수"),
    ],
    rep_description="두 점수 중 더 큰 값을 대표 위험도로 사용",
    label_tone_index={"정상": 0, "주의": 1, "경고": 2, "위험": 3},
    input_groups=_a2_input_groups,
    timeseries_tabs=[
        ("출몰 지점 거리", [("dist_to_sighting_m", "출몰 지점 거리(m)")]),
        ("이상행동", [("motion_anomaly", "이상행동 지수")]),
        ("심박 편차", [("hr_z_personal", "개인 심박 편차(z)")]),
    ],
    feature_description=(
        'A2는 "출몰 구역을 실제로 지나고 있는가"를 판단합니다. '
        "그래서 좌표 원본값이 아니라 반경 대비 근접도, 최근성, 시간대 가중으로 변환합니다."
    ),
    feature_cards=_a2_feature_cards,
    build_reasons=_a2_reasons,
    steps=_a2_steps,
    contributions=_a2_contributions,
    whatif_metrics=[
        WhatIfMetric("출몰거리", "m", (0.0, 600.0), 5.0, "dist_to_sighting_m", "{:.0f}"),
        WhatIfMetric("출몰경과", "h", (0.0, 96.0), 1.0, "sighting_recency_h", "{:.0f}"),
        WhatIfMetric("위험등급", "", (0.0, 1.0), 0.05, "animal_risk_grade", "{:.2f}"),
        WhatIfMetric("이상행동", "", (0.0, 4.0), 0.1, "motion_anomaly", "{:.1f}"),
    ],
    personas=_a2_personas,
    persona_flow=(
        ("기본 모델", "출몰 구역 정보만으로 판단", "근접도, 최근성, 동물 등급, 야간 가중 기반 구역 점수를 기본 결과로 사용합니다."),
        ("개인화 모델", "개인 심박 반응 반영", "같은 구역이라도 사용자 생체 반응에 따라 종합 점수가 달라집니다."),
    ),
    persona_metric_label="개인 심박 편차",
    dto5_quads=_a2_dto5_quads,
    save_signal_columns=[
        "dist_to_sighting_m", "sighting_recency_h", "animal_risk_grade",
        "motion_anomaly", "hr_z_personal", "hour_of_day",
    ],
    summary_columns=[
        "source", "minute_idx", "dist_to_sighting_m", "animal_risk_grade",
        "risk_representative", "risk_label",
    ],
    banner_texts={
        1: ("DTO-1 Input Panel", "출몰 정보, 행동 및 생체, 시간대 입력이 모델에 들어가기 전 어떤 값으로 전달되었는지 확인하는 panel"),
        3: ("Model Explanation Panel", "구역 점수와 종합 점수, 경고 판정 근거를 보여주는 panel"),
    },
)


# ══════════════════════════════════════════════════════════
#  E1 · 복합 생체 및 물리 이상 + 무응답 → 자동 구조
# ══════════════════════════════════════════════════════════


def _e1_components(row: pd.Series) -> dict[str, float]:
    p = rulebook.params("E1")
    impact = _clip(to_float(row.get("impact_peak_g")) / p.IMPACT_G_REF)
    nomot = _clip(to_float(row.get("no_motion_dur_min")) / p.NO_MOTION_REF_MIN)
    hr = _clip(to_float(row.get("hr_z_personal")) / p.Z_MAX)
    noresp = _clip(to_float(row.get("no_response_dur_min")) / p.T3_NO_RESPONSE_MIN)
    nsig = (
        (1.0 if to_float(row.get("impact_recency_min"), default=999.0) <= p.IMPACT_LATCH_MIN else 0.0)
        + (1.0 if to_float(row.get("no_motion_dur_min")) >= p.NO_MOTION_MIN_THRESHOLD else 0.0)
        + (1.0 if to_float(row.get("hr_z_personal")) >= p.HR_Z_THRESHOLD else 0.0)
    )
    return {"impact": impact, "nomot": nomot, "hr": hr, "noresp": noresp, "nsig": nsig}


def _e1_input_groups(row: pd.Series) -> list[tuple[str, list[tuple]]]:
    return [
        ("사용자 정보", user_info_items(row)),
        (
            "충격 감지",
            [
                ("낙상 충격 크기", fmt(row.get("impact_peak_g"), 2, " g"), "기준(2.5g)을 넘는 순간 충격을 15분 동안 유지해 판정에 쓰는 값 (impact_peak_g)"),
                ("충격 후 경과", fmt(row.get("impact_recency_min"), 0, "분"), "999는 최근 충격 없음"),
            ],
        ),
        (
            "무움직임 및 무응답",
            [
                ("무움직임 지속", fmt(row.get("no_motion_dur_min"), 1, "분")),
                ("무응답 지속", fmt(row.get("no_response_dur_min"), 1, "분"), "앱 및 워치 응답 요청에 무응답인 시간"),
            ],
        ),
        (
            "생체 및 시간대",
            [
                ("개인 심박 편차", fmt(row.get("hr_z_personal"), 2)),
                ("현재 시각", fmt(row.get("hour_of_day"), 0, "시")),
            ],
        ),
    ]


def _e1_feature_cards(row: pd.Series) -> list[dict[str, str]]:
    p = rulebook.params("E1")
    c = _e1_components(row)
    return [
        {
            "feature": "impact_norm",
            "title": "충격 크기 정규화",
            "desc": f"임계 {p.IMPACT_G_THRESHOLD:.1f}g 초과 충격을 {p.IMPACT_G_REF:.1f}g 기준으로 정규화",
            "formula": f"낙상 충격 ÷ {p.IMPACT_G_REF:.1f}g",
            "calc": f"{to_float(row.get('impact_peak_g')):.2f} ÷ {p.IMPACT_G_REF:.1f}",
            "value": f"{c['impact']:.3f}",
        },
        {
            "feature": "no_motion_norm",
            "title": "무움직임 정규화",
            "desc": f"무움직임 지속을 {p.NO_MOTION_REF_MIN:.0f}분 기준으로 정규화",
            "formula": f"지속 분 ÷ {p.NO_MOTION_REF_MIN:.0f}",
            "calc": f"{to_float(row.get('no_motion_dur_min')):.1f} ÷ {p.NO_MOTION_REF_MIN:.0f}",
            "value": f"{c['nomot']:.3f}",
        },
        {
            "feature": "no_response_norm",
            "title": "무응답 정규화",
            "desc": f"무응답 지속을 구조 요청 기준 {p.T3_NO_RESPONSE_MIN:.0f}분으로 정규화",
            "formula": f"지속 분 ÷ {p.T3_NO_RESPONSE_MIN:.0f}",
            "calc": f"{to_float(row.get('no_response_dur_min')):.1f} ÷ {p.T3_NO_RESPONSE_MIN:.0f}",
            "value": f"{c['noresp']:.3f}",
        },
        {
            "feature": "y_er_nsig",
            "title": "이상신호 개수",
            "desc": "충격, 무움직임, 심박 급변 중 활성화된 신호 수 (2개 이상이면 긴급 단계)",
            "formula": f"충격 {p.IMPACT_LATCH_MIN:.0f}분 내 + 무움직임 ≥{p.NO_MOTION_MIN_THRESHOLD:.0f}분 + 심박 z ≥{p.HR_Z_THRESHOLD:.0f}",
            "calc": "활성 신호 합산",
            "value": f"{c['nsig']:.0f}개",
        },
    ]


def _e1_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("E1")
    c = _e1_components(row)
    noresp = to_float(row.get("no_response_dur_min"))
    candidates: list[tuple[float, dict[str, str]]] = []
    if c["nsig"] >= p.MIN_ABNORMAL_FOR_EMERGENCY:
        candidates.append((0.95, {
            "reason": f"이상신호 {c['nsig']:.0f}개가 동시에 감지되어 긴급 단계에 진입했습니다.",
            "hint": "이상신호 2개 이상이면 하드 룰로 앱 팝업 이상 (프론트 통과 기준)",
        }))
    if to_float(row.get("impact_recency_min"), default=999.0) <= p.IMPACT_LATCH_MIN:
        candidates.append((c["impact"] + 0.5, {
            "reason": f"{to_float(row.get('impact_peak_g')):.1f}g 충격이 {to_float(row.get('impact_recency_min')):.0f}분 전에 감지되었습니다.",
            "hint": f"기준 {p.IMPACT_G_THRESHOLD:.1f}g을 넘는 충격은 {p.IMPACT_LATCH_MIN:.0f}분 동안 판정에 유지",
        }))
    if to_float(row.get("no_motion_dur_min")) >= p.NO_MOTION_MIN_THRESHOLD:
        candidates.append((c["nomot"] + 0.3, {
            "reason": f"움직임이 {to_float(row.get('no_motion_dur_min')):.0f}분째 감지되지 않고 있습니다.",
            "hint": f"{p.NO_MOTION_MIN_THRESHOLD:.0f}분 이상 무움직임부터 이상신호로 집계",
        }))
    if noresp >= p.T3_NO_RESPONSE_MIN:
        candidates.append((1.0, {
            "reason": f"무응답 {noresp:.0f}분 지속 — 구조 요청(T-3) 단계입니다.",
            "hint": f"무응답 {p.T3_NO_RESPONSE_MIN:.0f}분 이상이면 구조 요청 승격",
        }))
    elif noresp >= p.T2_NO_RESPONSE_MIN:
        candidates.append((0.85, {
            "reason": f"무응답 {noresp:.0f}분 지속 — 보호자 문자(T-2) 단계입니다.",
            "hint": f"무응답 {p.T2_NO_RESPONSE_MIN:.0f}분 이상이면 보호자 문자 승격",
        }))
    if to_float(row.get("hr_z_personal")) >= p.HR_Z_THRESHOLD:
        candidates.append((c["hr"], {
            "reason": f"개인 기준 대비 심박이 급변(z={to_float(row.get('hr_z_personal')):.1f})했습니다.",
            "hint": f"z ≥ {p.HR_Z_THRESHOLD:.0f}이면 이상신호로 집계",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "현재 시점은 충격, 무움직임, 무응답 등 이상 신호가 감지되지 않은 상태입니다.",
            "hint": "복합 이상 감지 조건이 활성화되지 않은 상태",
        }))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [item for _score, item in candidates[:5]]


def _e1_steps(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("E1")
    c = _e1_components(row)
    scores = _scores_of(dto5)
    er1 = to_float(scores.get("y_er1"))
    er2 = to_float(scores.get("y_er2"))
    rep = _rep_of(dto5)
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    return [
        {
            "title": "Step 1. y_er1",
            "summary": "충격, 무움직임, 심박 급변을 합성한 이상 점수입니다.",
            "value": f"{er1:.4f}",
            "rows": [
                ("공식", f"{p.W_ER1['impact']:.2f}×충격 + {p.W_ER1['no_motion']:.2f}×무움직임 + {p.W_ER1['hr']:.2f}×심박"),
                ("대입", f"{p.W_ER1['impact']:.2f}×{c['impact']:.3f} + {p.W_ER1['no_motion']:.2f}×{c['nomot']:.3f} + {p.W_ER1['hr']:.2f}×{c['hr']:.3f}"),
            ],
        },
        {
            "title": "Step 2. y_er2",
            "summary": "이상 점수에 무응답 지속을 더합니다.",
            "value": f"{er2:.4f}",
            "rows": [
                ("공식", f"{p.W_ER2['er1']:.2f}×er1 + {p.W_ER2['no_response']:.2f}×무응답"),
                ("대입", f"{p.W_ER2['er1']:.2f}×{er1:.4f} + {p.W_ER2['no_response']:.2f}×{c['noresp']:.3f}"),
            ],
        },
        {
            "title": "Step 3. representative",
            "summary": "두 점수 중 더 큰 값을 최종 대표 위험도로 선택합니다.",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "max(y_er1, y_er2)"),
                ("대입", f"max({er1:.4f}, {er2:.4f}) = {rep:.4f}"),
            ],
        },
        {
            "title": "Step 4. 에스컬레이션",
            "summary": "이상신호 개수와 무응답 지속으로 단계를 승격합니다.",
            "value": str(risk.get("label", "-")),
            "rows": [
                ("컷오프", f"워치 진동 {p.CUT_L1:.2f} / 앱 팝업 {p.CUT_L2:.2f} / 보호자 문자 {p.CUT_L3:.2f}"),
                ("하드 룰", f"이상신호 {p.MIN_ABNORMAL_FOR_EMERGENCY}개 이상 → 앱 팝업 이상\n무응답 {p.T2_NO_RESPONSE_MIN:.0f}분 → 보호자 문자 / {p.T3_NO_RESPONSE_MIN:.0f}분 → 구조 요청\n현재 이상신호 {c['nsig']:.0f}개, 무응답 {to_float(row.get('no_response_dur_min')):.0f}분"),
            ],
        },
    ]


def _e1_contributions(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("E1")
    c = _e1_components(row)
    scores = _scores_of(dto5)
    return [
        {
            "title": f"y_er1 기여도 분해 ({to_float(scores.get('y_er1')):.4f})",
            "subtitle": "낙상 등 물리 및 생체 이상만 반영한 점수입니다. 충격, 무움직임, 심박 급변으로 구성됩니다.",
            "items": [
                ("충격 크기", p.W_ER1["impact"], c["impact"], "green"),
                ("무움직임 지속", p.W_ER1["no_motion"], c["nomot"], ""),
                ("심박 급변", p.W_ER1["hr"], c["hr"], "amber"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": f"e1_params W_ER1 ({p.E1_PARAM_VERSION})",
        },
        {
            "title": f"y_er2 기여도 분해 ({to_float(scores.get('y_er2')):.4f})",
            "subtitle": "이상 점수에 무응답 지속을 더한 에스컬레이션 점수입니다.",
            "items": [
                ("이상 점수 (y_er1)", p.W_ER2["er1"], to_float(scores.get("y_er1")), "green"),
                ("무응답 지속", p.W_ER2["no_response"], c["noresp"], ""),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": "e1_params W_ER2 (0.75, 0.25)",
        },
    ]


def _e1_personas(row: pd.Series) -> list[dict[str, Any]]:
    current = to_float(row.get("hr_z_personal"))
    return [
        {
            "title": "현재 사용자",
            "subtitle": "세션의 심박 편차 그대로 판정",
            "overrides": {},
            "metric_value": f"{current:.2f}",
            "interpretation": "현재 개인 심박 편차가 이상신호 집계와 점수에 그대로 반영된 결과입니다.",
            "tone": "neutral",
        },
        {
            "title": "심박 반응 없음",
            "subtitle": "hr_z_personal 0.0 가정",
            "overrides": {"hr_z_personal": 0.0},
            "metric_value": "0.00",
            "interpretation": "심박 이상이 빠지면 이상신호 개수가 줄어 에스컬레이션이 늦어질 수 있습니다.",
            "tone": "low",
        },
        {
            "title": "심박 급변",
            "subtitle": "hr_z_personal 6.0 가정",
            "overrides": {"hr_z_personal": 6.0},
            "metric_value": "6.00",
            "interpretation": "심박 급변이 더해지면 이상신호 2개 이상 조건이 쉽게 충족되어 승격이 빨라집니다.",
            "tone": "high",
        },
    ]


def _e1_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    label = str(risk.get("label", "-"))
    trigger = risk.get("trigger") or "-"
    alert_on = isinstance(level, int) and level >= 2
    return [
        (
            "Escalation",
            [
                ("level", str(level)),
                ("action", label),
                ("trigger", str(trigger), "T-1 앱 팝업 / T-2 보호자 문자 / T-3 구조 요청"),
            ],
            True,
        ),
        (
            "Signals",
            [
                ("충격", fmt(row.get("impact_peak_g"), 1, " g")),
                ("무움직임", fmt(row.get("no_motion_dur_min"), 0, "분")),
                ("무응답", fmt(row.get("no_response_dur_min"), 0, "분")),
            ],
            True,
        ),
        (
            "Scores",
            [
                ("y_er1", fmt(scores.get("y_er1"), 4), "물리 및 생체 이상 점수"),
                ("y_er2", fmt(scores.get("y_er2"), 4), "무응답 반영 에스컬레이션 점수"),
                ("representative", fmt(risk.get("representative"), 4)),
            ],
            True,
        ),
        (
            "Message",
            [
                ("제목", f"긴급 이상 감지 ({label})" if alert_on else "현재 알림 없음"),
                ("메시지", "복합 이상이 감지되었습니다. 응답이 없으면 보호자 문자와 구조 요청으로 자동 승격됩니다." if alert_on else "현재 사용자에게 전달할 E1 알림이 없습니다."),
            ],
            False,
        ),
    ]


E1_VIEW = ScenarioView(
    scenario_id="E1",
    eyebrow="E1 SCENARIO DASHBOARD",
    title="E1 시나리오: 복합 이상 감지 + 무응답",
    summary_html=(
        "낙상 충격, 무움직임 지속, 심박 급변을 분 단위로 감시하고 이상신호 개수를 집계합니다.<br/>"
        "이상신호 2개 이상이면 긴급 단계에 진입하고 무응답 지속 시간에 따라 보호자 문자, 구조 요청으로 승격됩니다.<br/>"
        "낙상 실측과 앱 응답 로그 정박점 확보 전까지 구조 검증용(STRUCTURAL_ONLY) 정의로 운영합니다."
    ),
    grade_name="에스컬레이션",
    stages=[
        ("y_er1", "충격, 무움직임, 심박 급변 합성 이상 점수"),
        ("y_er2", "무응답 지속을 더한 에스컬레이션 점수"),
    ],
    rep_description="두 점수 중 더 큰 값을 에스컬레이션 판정에 사용",
    label_tone_index={"정상": 0, "워치 진동": 1, "앱 팝업": 2, "보호자 문자": 3, "구조 요청": 3},
    input_groups=_e1_input_groups,
    timeseries_tabs=[
        ("충격", [("impact_peak_g", "낙상 충격(g)")]),
        ("무움직임/무응답", [("no_motion_dur_min", "무움직임(분)"), ("no_response_dur_min", "무응답(분)")]),
        ("심박 편차", [("hr_z_personal", "개인 심박 편차(z)")]),
    ],
    feature_description=(
        'E1은 "쓰러진 뒤 응답이 없는가"를 판단합니다. '
        "그래서 한순간의 충격값이 아니라 일정 시간 유지한 충격 크기, 지속 시간 정규화, 이상신호 개수로 변환합니다."
    ),
    feature_cards=_e1_feature_cards,
    build_reasons=_e1_reasons,
    steps=_e1_steps,
    contributions=_e1_contributions,
    whatif_metrics=[
        WhatIfMetric("낙상충격", "g", (0.0, 6.0), 0.1, "impact_peak_g", "{:.1f}"),
        WhatIfMetric("무움직임", "분", (0.0, 15.0), 0.5, "no_motion_dur_min", "{:.1f}"),
        WhatIfMetric("무응답", "분", (0.0, 10.0), 0.5, "no_response_dur_min", "{:.1f}"),
        WhatIfMetric("심박편차", "z", (0.0, 8.0), 0.1, "hr_z_personal", "{:.1f}"),
    ],
    personas=_e1_personas,
    persona_flow=(
        ("기본 모델", "물리 신호만으로 판단", "충격과 무움직임 등 물리 신호 기반 이상 점수를 기본 결과로 사용합니다."),
        ("개인화 모델", "개인 심박 기준 반영", "개인 기준 대비 심박 급변 여부가 이상신호 집계에 더해집니다."),
    ),
    persona_metric_label="개인 심박 편차",
    dto5_quads=_e1_dto5_quads,
    save_signal_columns=[
        "impact_peak_g", "impact_recency_min", "no_motion_dur_min",
        "no_response_dur_min", "hr_z_personal", "hour_of_day",
    ],
    summary_columns=[
        "source", "minute_idx", "impact_peak_g", "no_response_dur_min",
        "risk_representative", "risk_label",
    ],
    banner_texts={
        1: ("DTO-1 Input Panel", "충격, 무움직임, 무응답, 생체 입력이 모델에 들어가기 전 어떤 값으로 전달되었는지 확인하는 panel"),
        3: ("Model Explanation Panel", "이상 점수와 에스컬레이션 점수, 승격 판정 근거를 보여주는 panel"),
        4: ("What-If Simulating Panel", "충격과 무응답 값을 바꿨을 때 에스컬레이션이 어떻게 달라지는지 확인하는 panel"),
    },
)


# ══════════════════════════════════════════════════════════
#  F3 · 일몰 시간 임박 → 하산 권고
# ══════════════════════════════════════════════════════════


def _f3_components(row: pd.Series) -> dict[str, float]:
    p = rulebook.params("F3")
    margin = to_float(row.get("sunset_margin_min"), default=999.0)
    m_risk = _clip((p.SAFETY_BUFFER_MIN - margin) / p.MARGIN_SPAN)
    speed = to_float(row.get("descent_speed_mpm"))
    slow = _clip((p.DESCENT_SLOW_REF_MPM - speed) / p.DESCENT_SLOW_REF_MPM)
    return {"margin": margin, "m_risk": m_risk, "speed": speed, "slow": slow}


def _f3_input_groups(row: pd.Series) -> list[tuple[str, list[tuple]]]:
    return [
        ("사용자 정보", user_info_items(row)),
        (
            "일몰 정보",
            [
                ("실효 잔여 주광", fmt(row.get("min_to_sunset"), 0, "분"),
                 "min_to_sunset — (시민박명 종료 − 지형 차폐 보정) − 현재 시각. KASI 출몰시각 정박점(연결 대기)"),
                ("현재 시각", fmt(row.get("hour_of_day"), 0, "시")),
            ],
        ),
        (
            "하산 정보",
            [
                ("예상 하산 시간", fmt(row.get("expected_descent_min"), 0, "분"),
                 "들머리 잔여거리 ÷ 개인 하산 속도 (GIS FLINK 보행속도 기반)"),
                ("하산 속도", fmt(row.get("descent_speed_mpm"), 1, " m/min"), "최근 구간 실측 이동 속도"),
                ("들머리 잔여 거리", fmt(row.get("descent_dist_m"), 0, " m")),
            ],
        ),
        (
            "여유 (margin)",
            [
                ("여유 시간", fmt(row.get("sunset_margin_min"), 0, "분"),
                 "margin = 실효 잔여 주광 − 예상 하산 시간. 0 이하면 일몰 전 하산 불가"),
                ("하드 룰", "발동 (margin ≤ 0)" if to_float(row.get("sunset_margin_min"), default=999.0) <= 0 else "미발동"),
            ],
        ),
    ]


def _f3_feature_cards(row: pd.Series) -> list[dict[str, str]]:
    p = rulebook.params("F3")
    c = _f3_components(row)
    return [
        {
            "feature": "sunset_margin_min",
            "title": "하산 여유 시간",
            "desc": "실효 잔여 주광에서 예상 하산 시간을 뺀 여유. 상류(세션)에서 신호로 방출",
            "formula": "실효 잔여 주광 − 예상 하산 시간",
            "calc": f"{to_float(row.get('min_to_sunset')):.0f} − {to_float(row.get('expected_descent_min')):.0f}",
            "value": f"{c['margin']:.0f}분",
        },
        {
            "feature": "m_risk",
            "title": "여유 소진 위험",
            "desc": f"안전 버퍼 {p.SAFETY_BUFFER_MIN:.0f}분 기준으로 여유 소진을 0~1 정규화",
            "formula": f"({p.SAFETY_BUFFER_MIN:.0f} − margin) ÷ {p.MARGIN_SPAN:.0f}",
            "calc": f"({p.SAFETY_BUFFER_MIN:.0f} − {c['margin']:.0f}) ÷ {p.MARGIN_SPAN:.0f}",
            "value": f"{c['m_risk']:.3f}",
        },
        {
            "feature": "slow",
            "title": "이동 지연 보조",
            "desc": f"{p.DESCENT_SLOW_REF_MPM:.0f} m/min 이하 급감속(주저앉음)을 조기 포착하는 보조 가중",
            "formula": f"({p.DESCENT_SLOW_REF_MPM:.0f} − 속도) ÷ {p.DESCENT_SLOW_REF_MPM:.0f}",
            "calc": f"({p.DESCENT_SLOW_REF_MPM:.0f} − {c['speed']:.1f}) ÷ {p.DESCENT_SLOW_REF_MPM:.0f}",
            "value": f"{c['slow']:.3f}",
        },
        {
            "feature": "expected_descent_min",
            "title": "예상 하산 시간",
            "desc": "들머리까지 잔여 거리를 개인 하산 속도로 나눈 값. 상류(세션)에서 신호로 방출",
            "formula": "들머리 잔여거리 ÷ 개인 하산 속도",
            "calc": "상류 신호 (세션 synth 방출)",
            "value": f"{to_float(row.get('expected_descent_min')):.0f}분",
        },
    ]


def _f3_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("F3")
    c = _f3_components(row)
    candidates: list[tuple[float, dict[str, str]]] = []
    if c["margin"] <= 0:
        candidates.append((1.0, {
            "reason": f"여유 시간 {c['margin']:.0f}분 — 일몰 전 하산이 불가능해 하드 룰로 지금 하산 이상이 발동됩니다.",
            "hint": "margin ≤ 0이면 점수와 무관하게 level 2 이상 (검증표 하드 룰)",
        }))
    elif c["margin"] < p.SAFETY_BUFFER_MIN:
        candidates.append((c["m_risk"], {
            "reason": f"하산 여유가 {c['margin']:.0f}분으로 안전 버퍼({p.SAFETY_BUFFER_MIN:.0f}분)를 밑돌고 있습니다.",
            "hint": "여유가 줄어들수록 m_risk 항이 커져 점수 상승",
        }))
    if c["slow"] > 0.3:
        candidates.append((c["slow"] * 0.5, {
            "reason": f"이동 속도가 {c['speed']:.1f} m/min로 느려 하산 지연 신호가 반영됩니다.",
            "hint": f"{p.DESCENT_SLOW_REF_MPM:.0f} m/min 이하부터 보조 가중 (최대 {p.W_F3['slow']:.2f})",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": f"하산 여유가 {c['margin']:.0f}분으로 충분해 일몰 관련 위험이 감지되지 않습니다.",
            "hint": f"안전 버퍼 {p.SAFETY_BUFFER_MIN:.0f}분 이상이면 여유 소진 위험 0",
        }))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [item for _score, item in candidates[:5]]


def _f3_steps(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("F3")
    c = _f3_components(row)
    scores = _scores_of(dto5)
    y_f3 = to_float(scores.get("y_f3"))
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    return [
        {
            "title": "Step 1. 여유 소진 위험",
            "summary": "안전 버퍼 대비 여유 시간 소진을 정규화합니다.",
            "value": f"{c['m_risk']:.3f}",
            "rows": [
                ("공식", f"clip(({p.SAFETY_BUFFER_MIN:.0f} − margin) ÷ {p.MARGIN_SPAN:.0f})"),
                ("대입", f"({p.SAFETY_BUFFER_MIN:.0f} − {c['margin']:.0f}) ÷ {p.MARGIN_SPAN:.0f} = {c['m_risk']:.3f}"),
            ],
        },
        {
            "title": "Step 2. y_f3",
            "summary": "여유 소진 위험에 이동 지연 보조를 더합니다.",
            "value": f"{y_f3:.4f}",
            "rows": [
                ("공식", f"{p.W_F3['margin']:.2f}×여유 소진 + {p.W_F3['slow']:.2f}×이동 지연"),
                ("대입", f"{p.W_F3['margin']:.2f}×{c['m_risk']:.3f} + {p.W_F3['slow']:.2f}×{c['slow']:.3f} = {y_f3:.4f}"),
            ],
        },
        {
            "title": "Step 3. 등급 컷오프",
            "summary": "컷오프가 여유 시간의 물리적 의미와 정렬되어 있습니다.",
            "value": str(risk.get("label", "-")),
            "rows": [
                ("컷오프", f"하산 준비 {p.CUT_CAUTION:.2f} / 지금 하산 {p.CUT_WARNING:.2f} / 즉시 하산 {p.CUT_DANGER:.2f}"),
                ("물리적 의미", "여유 11분 이하 / 0분 이하 / −19분 이하 (역산 근거, [제안] 승인 대기)"),
            ],
        },
        {
            "title": "Step 4. 하드 룰",
            "summary": "일몰 전 하산 불가면 점수와 무관하게 승격합니다.",
            "value": "발동" if c["margin"] <= 0 else "미발동",
            "rows": [
                ("규칙", "margin ≤ 0 → 지금 하산 이상 (level ≥ 2)"),
                ("현재", f"여유 {c['margin']:.0f}분, 하드 룰 {'발동' if c['margin'] <= 0 else '미발동'}"),
            ],
        },
    ]


def _f3_contributions(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("F3")
    c = _f3_components(row)
    scores = _scores_of(dto5)
    return [
        {
            "title": f"y_f3 기여도 분해 ({to_float(scores.get('y_f3')):.4f})",
            "subtitle": "여유(margin) 소진이 주축이고 이동 지연은 보조 가중입니다. 하산 준비 컷(0.25)이 이동 지연 단독 최대(0.20)보다 커서 정지만으로는 발동하지 않습니다.",
            "items": [
                ("여유 소진 위험 (m_risk)", p.W_F3["margin"], c["m_risk"], "green"),
                ("이동 지연 (slow)", p.W_F3["slow"], c["slow"], "amber"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": f"f3_params W_F3 ({p.F3_PARAM_VERSION}, 컷오프 [제안] 승인 대기)",
        },
    ]


def _f3_personas(row: pd.Series) -> list[dict[str, Any]]:
    current = to_float(row.get("descent_speed_mpm"))
    return [
        {
            "title": "현재 사용자",
            "subtitle": "세션의 하산 속도 그대로 판정",
            "overrides": {},
            "metric_value": f"{current:.1f} m/min",
            "interpretation": "현재 이동 속도가 이동 지연 보조 항에 그대로 반영된 결과입니다.",
            "tone": "neutral",
        },
        {
            "title": "느린 하산자",
            "subtitle": "descent_speed_mpm 12 가정",
            "overrides": {"descent_speed_mpm": 12.0},
            "metric_value": "12.0 m/min",
            "interpretation": "급감속(주저앉음)은 보조 가중으로만 반영되어 단독으로는 하산 준비가 발동하지 않습니다.",
            "tone": "low",
        },
        {
            "title": "빠른 하산자",
            "subtitle": "descent_speed_mpm 45 가정",
            "overrides": {"descent_speed_mpm": 45.0},
            "metric_value": "45.0 m/min",
            "interpretation": "이동이 원활하면 이동 지연 항이 0이 되고 여유 시간만으로 판정됩니다.",
            "tone": "high",
        },
    ]


def _f3_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    label = str(risk.get("label", "-"))
    warn_on = isinstance(level, int) and level >= 2
    return [
        (
            "Descent Warning",
            [
                ("required", "true" if warn_on else "false", "일몰 전 하산 불가 판단 여부"),
                ("level", str(level)),
                ("action", label),
            ],
            True,
        ),
        (
            "Time",
            [
                ("잔여 주광", fmt(row.get("min_to_sunset"), 0, "분")),
                ("예상 하산", fmt(row.get("expected_descent_min"), 0, "분")),
                ("여유", fmt(row.get("sunset_margin_min"), 0, "분")),
            ],
            True,
        ),
        (
            "Scores",
            [
                ("y_f3", fmt(scores.get("y_f3"), 4), "여유 소진과 이동 지연 합성 점수"),
                ("representative", fmt(risk.get("representative"), 4)),
            ],
            True,
        ),
        (
            "Message",
            [
                ("제목", f"하산 권고: {label}" if (isinstance(level, int) and level >= 1) else "현재 알림 없음"),
                ("메시지", "일몰 전 하산이 어렵습니다. 지금 바로 하산을 시작하세요." if warn_on
                 else ("일몰까지 여유가 줄고 있습니다. 하산을 준비하세요." if (isinstance(level, int) and level >= 1)
                       else "현재 사용자에게 전달할 F3 알림이 없습니다.")),
            ],
            False,
        ),
    ]


F3_VIEW = ScenarioView(
    scenario_id="F3",
    eyebrow="F3 SCENARIO DASHBOARD",
    title="F3 시나리오: 일몰 시간 임박",
    summary_html=(
        "실효 잔여 주광(시민박명 종료 기준, 지형 차폐 보정)과 예상 하산 시간을 비교해 여유(margin)를 분 단위로 감시합니다.<br/>"
        "여유가 줄수록 점수가 오르고 일몰 전 하산 불가(margin ≤ 0) 시 점수와 무관하게 지금 하산을 권고합니다.<br/>"
        "일몰 시각 정박점은 KASI(천문연) 출몰시각 API이며 연결 전까지 대표값(PLACEHOLDER)으로 운영합니다."
    ),
    grade_name="하산 권고",
    stages=[
        ("y_f3", "여유 소진과 이동 지연을 합성한 하산 권고 점수"),
    ],
    rep_description="y_f3 단일 점수를 대표값으로 사용",
    label_tone_index={"정상": 0, "하산 준비": 1, "지금 하산": 2, "즉시 하산": 3},
    input_groups=_f3_input_groups,
    timeseries_tabs=[
        ("여유 시간", [("sunset_margin_min", "여유 시간(분)")]),
        ("하산 속도", [("descent_speed_mpm", "하산 속도(m/min)")]),
        ("주광/예상 하산", [("min_to_sunset", "잔여 주광(분)"), ("expected_descent_min", "예상 하산(분)")]),
    ],
    feature_description=(
        'F3는 "일몰 전에 내려갈 수 있는가"를 판단합니다. '
        "그래서 시각 원본값이 아니라 잔여 주광 대비 하산 여유(margin)와 이동 지연 정규화 값으로 변환합니다."
    ),
    feature_cards=_f3_feature_cards,
    build_reasons=_f3_reasons,
    steps=_f3_steps,
    contributions=_f3_contributions,
    whatif_metrics=[
        WhatIfMetric("여유시간", "분", (-60.0, 180.0), 5.0, "sunset_margin_min", "{:.0f}"),
        WhatIfMetric("하산속도", "m/min", (0.0, 60.0), 1.0, "descent_speed_mpm", "{:.0f}"),
    ],
    personas=_f3_personas,
    persona_flow=(
        ("기본 모델", "여유 시간만으로 판단", "실효 잔여 주광과 예상 하산 시간의 차이(margin)를 기본 결과로 사용합니다."),
        ("개인화 모델", "개인 하산 속도 반영", "예상 하산 시간이 개인 속도로 계산되고 급감속은 보조 가중으로 조기 포착됩니다."),
    ),
    persona_metric_label="하산 속도",
    dto5_quads=_f3_dto5_quads,
    save_signal_columns=[
        "min_to_sunset", "expected_descent_min", "descent_speed_mpm",
        "sunset_margin_min", "hour_of_day",
    ],
    summary_columns=[
        "source", "minute_idx", "sunset_margin_min", "descent_speed_mpm",
        "risk_representative", "risk_label",
    ],
    banner_texts={
        1: ("DTO-1 Input Panel", "일몰 시각, 예상 하산 시간, 이동 속도가 모델에 들어가기 전 어떤 값으로 전달되었는지 확인하는 panel"),
        3: ("Model Explanation Panel", "여유 소진 점수와 하산 권고 판정 근거를 보여주는 panel"),
        4: ("What-If Simulating Panel", "여유 시간과 하산 속도를 바꿨을 때 하산 권고가 어떻게 달라지는지 확인하는 panel"),
    },
)


# ══════════════════════════════════════════════════════════
#  F2 · 위험 점수 임계치 초과 → 회복 산행
# ══════════════════════════════════════════════════════════


def _f2_components(row: pd.Series) -> dict[str, float]:
    p = rulebook.params("F2")
    spec = rulebook.spec_module()
    hr_over = _clip((to_float(row.get("hr_ratio_maxhr")) - p.HR_OVER_LO) / (p.HR_OVER_HI - p.HR_OVER_LO))
    hr_z = _clip(to_float(row.get("hr_z_personal")) / p.Z_MAX)
    stress = _clip((to_float(row.get("stress_index")) - p.STRESS_LO) / (p.STRESS_HI - p.STRESS_LO))
    spo2_drop = _clip((spec.SPO2_REF - to_float(row.get("spo2_min_pct"), default=100.0)) / spec.SPO2_FLOOR_RANGE)
    accu = _clip(to_float(row.get("cumulative_min")) / spec.ACCU_REF_MIN)
    fatigue = _clip(p.W_F2_FATIGUE["spo2"] * spo2_drop + p.W_F2_FATIGUE["accu"] * accu)
    heat = _clip((to_float(row.get("heat_index")) - p.HEAT_BASE) / p.HEAT_RANGE)
    alt = _clip((to_float(row.get("altitude_m")) - p.ALT_BASE) / p.ALT_SPAN)
    fit = _clip(to_float(row.get("fitness_level")))
    fit_gain = p.FIT_GAIN_HI - (p.FIT_GAIN_HI - p.FIT_GAIN_LO) * fit
    return {"hr_over": hr_over, "hr_z": hr_z, "stress": stress, "spo2_drop": spo2_drop,
            "accu": accu, "fatigue": fatigue, "heat": heat, "alt": alt, "fit": fit, "fit_gain": fit_gain}


def _f2_input_groups(row: pd.Series) -> list[tuple[str, list[tuple]]]:
    return [
        ("사용자 정보", user_info_items(row)),
        (
            "생체 및 심리",
            [
                ("심박 부담도", fmt(row.get("hr_ratio_maxhr"), 3), "기준 최대심박 대비 현재 심박 비율"),
                ("개인 심박 편차", fmt(row.get("hr_z_personal"), 2)),
                ("스트레스 지수", fmt(row.get("stress_index"), 0), "기기(워치) 산출 지표 0~100. 정박점 PLACEHOLDER — 밴드 경계만 기기 UI 규격 준용"),
                ("SpO2", fmt(row.get("spo2_min_pct"), 1, "%")),
            ],
        ),
        (
            "환경",
            [
                ("체감더위", fmt(row.get("heat_index"), 1)),
                ("고도", fmt(row.get("altitude_m"), 0, " m"), "기준 고도 이상에서 저산소, 기온 저하 부담 반영"),
            ],
        ),
        (
            "체력 및 누적",
            [
                ("체력 수준", fmt(row.get("fitness_level"), 2), "체력이 높을수록 복합 위험 완화 보정"),
                ("누적 산행", fmt(row.get("cumulative_min"), 0, "분")),
            ],
        ),
    ]


def _f2_feature_cards(row: pd.Series) -> list[dict[str, str]]:
    p = rulebook.params("F2")
    c = _f2_components(row)
    return [
        {
            "feature": "stress_norm",
            "title": "스트레스 정규화",
            "desc": f"기기 규격 0~100에서 안정 상한({p.STRESS_LO:.0f}) 이하 0, 높음 하한({p.STRESS_HI:.0f}) 이상 1 포화",
            "formula": f"(스트레스 − {p.STRESS_LO:.0f}) ÷ {p.STRESS_HI - p.STRESS_LO:.0f}",
            "calc": f"({to_float(row.get('stress_index')):.0f} − {p.STRESS_LO:.0f}) ÷ {p.STRESS_HI - p.STRESS_LO:.0f}",
            "value": f"{c['stress']:.3f}",
        },
        {
            "feature": "fatigue",
            "title": "피로도 축",
            "desc": "저산소(SpO2 저하)와 누적 산행 시간을 합성한 피로도 축 (9차 4축화로 신설)",
            "formula": f"{p.W_F2_FATIGUE['spo2']:.2f}×SpO2 저하 + {p.W_F2_FATIGUE['accu']:.2f}×누적",
            "calc": f"{p.W_F2_FATIGUE['spo2']:.2f}×{c['spo2_drop']:.3f} + {p.W_F2_FATIGUE['accu']:.2f}×{c['accu']:.3f}",
            "value": f"{c['fatigue']:.3f}",
        },
        {
            "feature": "hr_over",
            "title": "심박 과부하 구간",
            "desc": f"심박 부담도 {p.HR_OVER_LO:.2f}~{p.HR_OVER_HI:.2f} 구간을 0~1로 변환",
            "formula": f"(부담도 − {p.HR_OVER_LO:.2f}) ÷ {p.HR_OVER_HI - p.HR_OVER_LO:.2f}",
            "calc": f"({to_float(row.get('hr_ratio_maxhr')):.3f} − {p.HR_OVER_LO:.2f}) ÷ {p.HR_OVER_HI - p.HR_OVER_LO:.2f}",
            "value": f"{c['hr_over']:.3f}",
        },
        {
            "feature": "alt_norm",
            "title": "고도 부하",
            "desc": f"기준 고도 {p.ALT_BASE:.0f}m 이상에서 부담 증가, +{p.ALT_SPAN:.0f}m에서 포화",
            "formula": f"(고도 − {p.ALT_BASE:.0f}) ÷ {p.ALT_SPAN:.0f}",
            "calc": f"({to_float(row.get('altitude_m')):.0f} − {p.ALT_BASE:.0f}) ÷ {p.ALT_SPAN:.0f}",
            "value": f"{c['alt']:.3f}",
        },
    ]


def _f2_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    c = _f2_components(row)
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    advice = risk.get("advice")
    candidates: list[tuple[float, dict[str, str]]] = []
    if advice == "회복 산행 권고":
        candidates.append((0.9, {
            "reason": "복합 위험 점수가 임계를 초과해 회복 산행(강도를 낮춰 지속)이 권고됩니다.",
            "hint": "주의 등급 이상이면 회복 산행 안내 (프론트 통과 기준)",
        }))
    axis_items = [
        (c["hr_over"], f"심박 부담도가 과부하 구간에 {c['hr_over']:.2f}만큼 진입했습니다.",
         "단일 축 단독으로는 경고 미달 — 복합 합산으로만 초과 (4축화 불변식)"),
        (c["fatigue"], f"피로도 축(저산소, 누적)이 {c['fatigue']:.2f}입니다.",
         "SpO2 저하와 누적 산행 시간의 합성"),
        (c["stress"], f"기기 스트레스 지수가 {to_float(row.get('stress_index')):.0f}으로 상승 구간입니다.",
         "운동 부하 혼입 미검증 — 실측 수령 시 상관 재측정 예정"),
        (c["heat"], f"체감더위 {to_float(row.get('heat_index')):.1f}로 온열 부담이 반영됩니다.",
         "환경 축은 y_f2_combined 종합 점수에 반영"),
        (c["alt"], f"고도 {to_float(row.get('altitude_m')):.0f}m로 고도 부하가 반영됩니다.",
         "국내 저산에서는 대체로 기여 0"),
    ]
    for value, reason, hint in axis_items:
        if value > 0.15:
            candidates.append((value, {"reason": reason, "hint": hint}))
    if c["fit"] < 0.4:
        candidates.append((0.5, {
            "reason": f"체력 수준 {c['fit']:.2f}로 같은 복합 부하도 더 크게 보정됩니다 (×{c['fit_gain']:.2f}).",
            "hint": "체력 보정은 y_f2_combined에 배율로 반영",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "각 축의 부하가 낮아 복합 위험이 감지되지 않는 안정적인 상태입니다.",
            "hint": "F2는 개별 축이 경고 미달이어도 합산이 임계를 넘는 경우를 감지",
        }))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [item for _score, item in candidates[:5]]


def _f2_steps(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("F2")
    c = _f2_components(row)
    scores = _scores_of(dto5)
    f2_1 = to_float(scores.get("y_f2_risk"))
    f2_2 = to_float(scores.get("y_f2_combined"))
    rep = _rep_of(dto5)
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    w1, w2 = p.W_F2_1, p.W_F2_2
    return [
        {
            "title": "Step 1. y_f2_risk",
            "summary": "심박, 개인 편차, 스트레스, 피로도 4축을 합성합니다.",
            "value": f"{f2_1:.4f}",
            "rows": [
                ("공식", f"{w1['hr']:.2f}×심박 + {w1['z']:.2f}×편차 + {w1['stress']:.2f}×스트레스 + {w1['fatigue']:.2f}×피로도"),
                ("대입", f"{w1['hr']:.2f}×{c['hr_over']:.3f} + {w1['z']:.2f}×{c['hr_z']:.3f} + {w1['stress']:.2f}×{c['stress']:.3f} + {w1['fatigue']:.2f}×{c['fatigue']:.3f}"),
            ],
        },
        {
            "title": "Step 2. y_f2_combined",
            "summary": "환경(더위, 고도)을 더하고 체력으로 보정합니다.",
            "value": f"{f2_2:.4f}",
            "rows": [
                ("공식", f"({w2['bio']:.2f}×bio + {w2['heat']:.2f}×더위 + {w2['alt']:.2f}×고도) × 체력 보정"),
                ("대입", f"({w2['bio']:.2f}×{f2_1:.4f} + {w2['heat']:.2f}×{c['heat']:.3f} + {w2['alt']:.2f}×{c['alt']:.3f}) × {c['fit_gain']:.3f}"),
            ],
        },
        {
            "title": "Step 3. representative",
            "summary": "두 점수 중 더 큰 값을 최종 대표 위험도로 선택합니다.",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "max(y_f2_risk, y_f2_combined)"),
                ("대입", f"max({f2_1:.4f}, {f2_2:.4f}) = {rep:.4f}"),
            ],
        },
        {
            "title": "Step 4. 등급 및 회복 산행",
            "summary": "임계 초과 시 회복 산행을 안내합니다.",
            "value": str(risk.get("label", "-")),
            "rows": [
                ("컷오프", f"주의 {p.CUT_CAUTION:.2f} / 경고 {p.CUT_WARNING:.2f} / 위험 {p.CUT_DANGER:.2f} (역산 [제안], 승인 대기)"),
                ("회복 산행", f"주의 등급 이상 → 회복 산행 권고\n현재: {risk.get('advice', '-')}"),
            ],
        },
    ]


def _f2_contributions(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("F2")
    c = _f2_components(row)
    scores = _scores_of(dto5)
    return [
        {
            "title": f"y_f2_risk 기여도 분해 ({to_float(scores.get('y_f2_risk')):.4f})",
            "subtitle": "생체와 심리, 피로도 4축 복합 점수입니다. 단일 축 단독 최대(0.30)가 경고컷(0.38) 미만이라 복합으로만 초과합니다.",
            "items": [
                ("심박 과부하", p.W_F2_1["hr"], c["hr_over"], "green"),
                ("개인 심박 편차", p.W_F2_1["z"], c["hr_z"], ""),
                ("스트레스", p.W_F2_1["stress"], c["stress"], "amber"),
                ("피로도 (저산소, 누적)", p.W_F2_1["fatigue"], c["fatigue"], "gray"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": f"f2_params W_F2_1 ({p.F2_PARAM_VERSION}, 4축화)",
        },
        {
            "title": f"y_f2_combined 기여도 분해 ({to_float(scores.get('y_f2_combined')):.4f})",
            "subtitle": f"복합 점수에 환경을 더하고 체력으로 보정한 종합 점수입니다 (현재 체력 보정 ×{c['fit_gain']:.2f}).",
            "items": [
                ("생체 및 심리 (y_f2_risk)", p.W_F2_2["bio"], to_float(scores.get("y_f2_risk")), "green"),
                ("체감더위", p.W_F2_2["heat"], c["heat"], ""),
                ("고도 부하", p.W_F2_2["alt"], c["alt"], "amber"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": "f2_params W_F2_2 (0.60, 0.22, 0.18) + FIT_GAIN 체력 보정",
        },
    ]


def _f2_personas(row: pd.Series) -> list[dict[str, Any]]:
    current = to_float(row.get("fitness_level"))
    return [
        {
            "title": "현재 사용자",
            "subtitle": "세션의 체력 수준 그대로 판정",
            "overrides": {},
            "metric_value": f"{current:.2f}",
            "interpretation": "현재 체력 수준의 보정 배율이 그대로 반영된 결과입니다.",
            "tone": "neutral",
        },
        {
            "title": "체력 낮은 사용자",
            "subtitle": "fitness_level 0.20 가정",
            "overrides": {"fitness_level": 0.20},
            "metric_value": "0.20",
            "interpretation": "체력이 낮으면 같은 복합 부하도 배율이 커져 회복 산행 권고가 빨라집니다.",
            "tone": "low",
        },
        {
            "title": "체력 높은 사용자",
            "subtitle": "fitness_level 0.90 가정",
            "overrides": {"fitness_level": 0.90},
            "metric_value": "0.90",
            "interpretation": "체력이 높으면 종합 점수가 완화 보정되어 같은 조건도 여유 있게 해석됩니다.",
            "tone": "high",
        },
    ]


def _f2_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    label = str(risk.get("label", "-"))
    advice = str(risk.get("advice", "-"))
    advise_on = advice == "회복 산행 권고"
    return [
        (
            "Risk",
            [
                ("representative", fmt(risk.get("representative"), 4)),
                ("risk_label", label),
                ("risk_level", str(level)),
            ],
            True,
        ),
        (
            "Recovery",
            [
                ("advice", advice, "주의 등급 이상이면 회복 산행(강도를 낮춰 지속) 안내"),
                ("nearest_shelter", "없음 (POI 연계 대기)", "회복 산행 안내 시 가까운 쉼터를 함께 제공 예정"),
            ],
            True,
        ),
        (
            "Scores",
            [
                ("y_f2_risk", fmt(scores.get("y_f2_risk"), 4), "생체, 심리, 피로도 4축 복합 점수"),
                ("y_f2_combined", fmt(scores.get("y_f2_combined"), 4), "환경과 체력 보정 종합 점수"),
            ],
            True,
        ),
        (
            "Message",
            [
                ("제목", "회복 산행을 권장합니다" if advise_on else "현재 알림 없음"),
                ("메시지", "복합 위험 점수가 임계를 초과했습니다. 강도를 낮춰 산행을 지속하고 가까운 쉼터에서 휴식하세요." if advise_on
                 else "현재 사용자에게 전달할 F2 알림이 없습니다."),
            ],
            False,
        ),
    ]


F2_VIEW = ScenarioView(
    scenario_id="F2",
    eyebrow="F2 SCENARIO DASHBOARD",
    title="F2 시나리오: 위험 점수 임계치 초과",
    summary_html=(
        "심박, 개인 편차, 스트레스, 피로도 4축과 기상, 고도, 체력을 합성한 복합 위험 점수를 분 단위로 감시합니다.<br/>"
        "각 축이 개별로는 경고 미달이어도 합산이 임계를 넘는 경우를 감지하는 것이 F1과 구별되는 고유 영역입니다.<br/>"
        "임계 초과 시 회복 산행(강도를 낮춰 지속)을 안내하며, 스트레스 지수는 기기 산출 지표(정박점 PLACEHOLDER)입니다."
    ),
    grade_name="위험 등급",
    stages=[
        ("y_f2_risk", "심박, 심리, 피로도 4축 복합 점수"),
        ("y_f2_combined", "환경(더위, 고도)과 체력 보정 종합 점수"),
    ],
    rep_description="두 점수 중 더 큰 값을 대표 위험도로 사용",
    label_tone_index={"정상": 0, "주의": 1, "경고": 2, "위험": 3},
    input_groups=_f2_input_groups,
    timeseries_tabs=[
        ("스트레스", [("stress_index", "스트레스 지수")]),
        ("심박 부담", [("hr_ratio_maxhr", "심박 부담도")]),
        ("SpO2/고도", [("spo2_min_pct", "SpO2(%)"), ("altitude_m", "고도(m)")]),
    ],
    feature_description=(
        'F2는 "여러 축의 부담이 겹쳐 위험한가"를 판단합니다. '
        "그래서 신호 원본값이 아니라 축별 정규화 값과 피로도 합성 축으로 변환합니다."
    ),
    feature_cards=_f2_feature_cards,
    build_reasons=_f2_reasons,
    steps=_f2_steps,
    contributions=_f2_contributions,
    whatif_metrics=[
        WhatIfMetric("스트레스", "", (0.0, 100.0), 1.0, "stress_index", "{:.0f}"),
        WhatIfMetric("심박부담", "", (0.40, 1.00), 0.01, "hr_ratio_maxhr", "{:.2f}"),
        WhatIfMetric("체감더위", "", (20.0, 40.0), 0.5, "heat_index", "{:.1f}"),
        WhatIfMetric("체력수준", "", (0.05, 1.0), 0.05, "fitness_level", "{:.2f}"),
    ],
    personas=_f2_personas,
    persona_flow=(
        ("기본 모델", "모든 사용자에게 같은 복합 점수 적용", "4축 복합 점수와 환경 보정을 기본 결과로 사용합니다."),
        ("개인화 모델", "체력 수준 보정 반영", "같은 복합 부하도 개인 체력에 따라 회복 산행 권고 시점이 달라집니다."),
    ),
    persona_metric_label="체력 수준",
    dto5_quads=_f2_dto5_quads,
    save_signal_columns=[
        "hr_ratio_maxhr", "hr_z_personal", "stress_index", "spo2_min_pct",
        "heat_index", "altitude_m", "fitness_level", "cumulative_min",
    ],
    summary_columns=[
        "source", "minute_idx", "stress_index", "hr_ratio_maxhr",
        "risk_representative", "risk_label",
    ],
    banner_texts={
        1: ("DTO-1 Input Panel", "생체, 심리, 환경, 체력 입력이 모델에 들어가기 전 어떤 값으로 전달되었는지 확인하는 panel"),
        3: ("Model Explanation Panel", "복합 점수와 종합 점수, 회복 산행 권고 근거를 보여주는 panel"),
    },
)


VIEWS: dict[str, ScenarioView] = {
    "A1": A1_VIEW,
    "F4": F4_VIEW,
    "A2": A2_VIEW,
    "E1": E1_VIEW,
    "F2": F2_VIEW,
    "F3": F3_VIEW,
}