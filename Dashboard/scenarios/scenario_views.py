# 시나리오별 화면 구성(ScenarioView) 정의 — A1, F4, A2, E1
# 공식 구조는 Input/scenario_pipeline/scenario_spec.py의 재현이며
# 상수는 core.rulebook을 통해 각 params 모듈에서만 읽음 (drift 방지)

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from core import rulebook
from core import dto5_spec
from core import trainset
from dto6 import spec as dto6_spec
from scenarios.scenario_kit import MapTarget, ScenarioView, WhatIfMetric, fmt, user_info_items
from utils.explanation import to_float


def _clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(x)))


def _bio_axis(z: float, p) -> float:
    # 생체축 정규화: 파이프라인 hr_axis.bio_axis와 동일식
    #   기준점(Z_BASE, 정상 산행 하단) 도입 반영 — (z - Z_BASE) / (Z_MAX - Z_BASE)
    #   Z_BASE가 없는 구버전 params에서는 0으로 두어 기존 z / Z_MAX와 동일하게 동작
    z_base = float(getattr(p, "Z_BASE", 0.0))
    return _clip((float(z) - z_base) / (float(p.Z_MAX) - z_base))


def _bio_axis_text(p) -> tuple[str, str]:
    # (수식 표기, 기준점 설명) — 화면 formula 문구용
    z_base = float(getattr(p, "Z_BASE", 0.0))
    if z_base > 0:
        return (f"(z − {z_base:.2f}) ÷ {float(p.Z_MAX) - z_base:.2f}",
                "정상 산행 대역(기준점 이하)은 기여 0")
    return (f"개인 심박 편차(z) ÷ {float(p.Z_MAX):.0f}", "")


def _scores_of(dto5: dict) -> dict:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = risk.get("scores")
    return scores if isinstance(scores, dict) else {}


def _rep_of(dto5: dict) -> float:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    return to_float(risk.get("representative"))


# ══════════════════════════════════════════════════════════
#  A1, 낭떠러지 및 낙석 위험 구역 접근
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
    bio = _bio_axis(to_float(row.get("hr_z_personal")), p)
    env = _clip((to_float(row.get("heat_index")) - p.HEAT_BASE) / p.HEAT_RANGE)
    # 연령 가중이 라벨에 실제로 곱해지는지는 a1_params.AGE_WEIGHT_MODE 가 정함.
    #   12차에 "off"로 내려갔고 14차에도 그대로임(연령이 생체축의 Tanaka와
    #   KNHANES에 이미 두 번 들어가 이중 계상이 되는 문제는 데이터로 안 풀림).
    #   화면이 곱셈을 그리면 라벨 생성기가 하지 않는 계산을 보여 주게 되므로
    #   파라미터를 따라가는 배수(agew_mul)를 쓰고, 원값(agew)은 표기용으로 남김
    age_mode = str(getattr(p, "AGE_WEIGHT_MODE", "off")).lower()
    agew_mul = agew if age_mode == "multiply" else 1.0
    return {
        "dist": dist, "prox": prox, "off": off, "slope": slope,
        "dens": dens, "agew": agew, "agew_mul": agew_mul,
        "age_mode": age_mode, "gate": gate, "bio": bio, "env": env,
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
                ("연령 위험 가중", fmt(row.get("age_risk_weight"), 2),
                 "age_risk_weight — 연령대별 사고율(사고 점유율 ÷ 노출 점유율, "
                 "노출 = 인구 × 등산 참여율)로 정박된 학습셋 컬럼. "
                 "A1 룰에서는 연령이 생체축(최대심박 Tanaka, 안정심박 KNHANES)에 "
                 "이미 반영되어 있어 이중 계상을 피하려 쓰지 않음"),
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
        } if c["age_mode"] == "multiply" else {
            "feature": "density",
            "title": "사고 밀도",
            "desc": "주변 과거 사고 좌표 기반 밀도를 그대로 반영 "
                    "(연령 가중은 생체축과 이중 계상이라 곱하지 않음)",
            "formula": "accident_density",
            "calc": f"{c['dens']:.3f}",
            "value": f"{c['dens']:.3f}",
        },
    ]


def _a1_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("A1")
    c = _a1_components(row)
    candidates: list[tuple[float, dict[str, str]]] = []
    if c["gate"] <= 0:
        candidates.append((0.9, {
            "reason": "위험 지점에서 멀어지는 중이라 접근 게이트가 닫혀 공간 점수가 낮게 유지됨",
            "hint": "approaching_flag=false면 하드 룰로 등급이 1단 하향",
        }))
    if c["dist"] <= p.R_INNER:
        candidates.append((1.0, {
            "reason": f"위험 지점 {c['dist']:.0f}m — 내부 반경 {p.R_INNER:.0f}m 진입으로 무조건 위험 판정",
            "hint": "R_INNER 진입은 생체 무관 안전 우선 하드 룰 (level 4)",
        }))
    if c["prox"] > 0:
        candidates.append((c["prox"], {
            "reason": f"위험 지점까지 {c['dist']:.0f}m로 외곽 반경({p.R_OUTER:.0f}m) 안",
            "hint": "가까울수록 proximity 항이 커져 공간 점수가 상승",
        }))
    if c["off"] > 0:
        candidates.append((c["off"], {
            "reason": f"지정 등산로에서 {to_float(row.get('off_trail_dist_m')):.0f}m 이탈",
            "hint": f"GPS 오차 {p.OFF_TRAIL_BUFFER:.0f}m 초과 이탈부터 반영",
        }))
    if c["slope"] > 0:
        candidates.append((c["slope"], {
            "reason": f"현재 경사도 {to_float(row.get('slope_deg')):.1f}°로 위험 경사 구간에 해당",
            "hint": f"{p.SLOPE_LO:.0f}° 이상부터 경사 위험이 반영",
        }))
    if c["bio"] > 0.2:
        candidates.append((c["bio"], {
            "reason": f"개인 기준 대비 심박 상승(z={to_float(row.get('hr_z_personal')):.1f})이 확신도 보조로 반영",
            "hint": "생체는 y_a2 보정 점수에만 20% 가중으로 반영",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "현재 시점은 위험 지점 접근 신호가 감지되지 않은 안정적인 상태",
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
            "summary": "근접도, 이탈, 경사, 사고 밀도를 접근 게이트와 곱한 공간 점수",
            "value": f"{y_a1:.4f}",
            "rows": [
                ("공식", f"접근 게이트 × ({w['proximity']:.2f}×근접 + {w['off_trail']:.2f}×이탈 + {w['slope']:.2f}×경사 + {w['density']:.2f}×밀도)"),
                ("대입", f"{c['gate']:.0f} × ({w['proximity']:.2f}×{c['prox']:.3f} + {w['off_trail']:.2f}×{c['off']:.3f} + {w['slope']:.2f}×{c['slope']:.3f} + {w['density']:.2f}×{c['dens'] * c['agew_mul']:.3f})"),
            ],
        },
        {
            "title": "Step 2. y_a2 (보정 점수)",
            "summary": "공간 점수에 생체 확신도와 환경 보정을 더한 종합 점수",
            "value": f"{y_a2:.4f}",
            "rows": [
                ("공식", f"{p.W_A2['a1']:.2f}×y_a1 + {p.W_A2['bio_confirm']:.2f}×생체 + {p.W_A2['env']:.2f}×환경"),
                ("대입", f"{p.W_A2['a1']:.2f}×{y_a1:.4f} + {p.W_A2['bio_confirm']:.2f}×{c['bio']:.3f} + {p.W_A2['env']:.2f}×{c['env']:.3f}"),
            ],
        },
        {
            "title": "Step 3. representative",
            "summary": "두 점수 중 더 큰 값을 최종 대표 위험도로 선택",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "max(y_a1, y_a2)"),
                ("대입", f"max({y_a1:.4f}, {y_a2:.4f}) = {rep:.4f}"),
            ],
        },
        {
            "title": "Step 4. 등급 및 하드 룰",
            "summary": "컷오프 판정 후 안전 우선 고정 규칙을 우선 적용",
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
                ("사고 밀도 (연령 가중)" if c["age_mode"] == "multiply" else "사고 밀도",
                 p.W_A1["density"], c["dens"] * c["agew_mul"], "gray"),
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
    """A1 What-If 축

    종전에는 age_risk_weight를 0.20과 0.90으로 흔들었음. 그러나
    a1_params.AGE_WEIGHT_MODE가 "off"라 그 값을 바꿔도 판정이 전혀 움직이지
    않아 세 카드가 같은 결과를 보였음 (죽은 입력).
    축을 지정로 이탈 거리로 바꿈 — 14차에 A1_OFFTRAIL_PRIMARY와
    HARD_RULE_INNER_REQUIRES_OFFTRAIL이 켜져 A1의 주 축이 된 값임
    """
    p = rulebook.params("A1")
    current = to_float(row.get("off_trail_dist_m"))
    buffer_m = float(getattr(p, "OFF_TRAIL_BUFFER", 0.0))
    inner_min = float(getattr(p, "OFFTRAIL_MIN_M", 10.0))
    return [
        {
            "title": "현재 사용자",
            "subtitle": "세션의 지정로 이탈 거리 그대로 판정",
            "overrides": {},
            "metric_value": f"{current:.0f} m",
            "interpretation": "관측된 이탈 거리가 그대로 반영된 결과",
            "tone": "neutral",
        },
        {
            "title": "지정로 위",
            "subtitle": "off_trail_dist_m 0 가정",
            "overrides": {"off_trail_dist_m": 0.0},
            "metric_value": "0 m",
            "interpretation": (f"이탈이 없으면 이탈 항이 0이 되고, 하드 룰의 이탈 조건"
                              f"({inner_min:.0f} m 초과)도 성립하지 않아 근접만으로는 "
                              "최고 등급으로 올라가지 않음"),
            "tone": "low",
        },
        {
            "title": "이탈 확대",
            "subtitle": f"off_trail_dist_m {buffer_m + 40:.0f} 가정",
            "overrides": {"off_trail_dist_m": buffer_m + 40.0},
            "metric_value": f"{buffer_m + 40:.0f} m",
            "interpretation": ("완충 구간을 넘어선 이탈은 이탈 항을 키우고 하드 룰의 "
                               "이탈 조건도 충족시켜, 같은 위치에서도 등급이 올라가는 효과"),
            "tone": "high",
        },
    ]


def _a1_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    label = str(risk.get("label", "-"))
    alert_on = isinstance(level, int) and level >= 2
    # DTO v1.5 5.7.2 확정 문구: 위험 유형(낙석 lv2, 낭떠러지 lv3)에 따라 분기
    spec = dto5_spec.a1_alert_phrase(row.get("hazard_type"))
    if alert_on and spec is not None:
        alert_type, alert_level, title, message = spec
    else:
        alert_type, alert_level = "A1", None
        title = dto5_spec.NO_ALERT_TITLE
        message = dto5_spec.no_alert_message("A1")
    return [
        (
            "Alert",
            [
                ("type", alert_type if alert_on else "A1"),
                (
                    "level",
                    str(alert_level) if alert_on and alert_level is not None else "-",
                    "alerts[].level 기준 등급 (낙석 lv2, 낭떠러지 lv3. risk.level 미사용)",
                ),
                ("label", label),
            ],
            True,
        ),
        (
            # 규격 5.7.2의 alerts[].location은 위험 지점 POI의 좌표임
            #   예시가 {"poi_id": 70091, "lat": 37.4421, "lon": 127.0573}이고
            #   사용자 현재 위치는 별도로 최상위 user_location 필드에 있음
            #
            # 여기에 user_lat, user_lon(현재 위치)을 넣고 있었던 것을 고침 —
            # 현재 위치 좌표에 "위험 지점"이라는 이름표가 붙어 있었음
            #
            # 파이프라인은 dist_to_hazard_m(거리)만 제공하고 위험 지점 좌표는
            # 주지 않으므로 lat, lon은 연계 대기로 둔다. 실 POI로 대신 채우지
            # 않는 이유는 아래 검증 결과 때문임
            #   세션 좌표(청계산 37.4445, 127.0710)에서 파이프라인 위험 거리는
            #   78.6 m인데 실 위험 POI 최근접은 2,743 m임. 합성 앵커가 실 POI와
            #   무관하므로 가까운 POI를 골라 채우면 없는 대응 관계를 만드는 셈이 됨
            "Location",
            [
                (
                    "lat",
                    "POI 연계 대기",
                    "규격 필드: 위험 지점 위도\n"
                    "파이프라인이 거리만 제공하고 위험 지점 좌표는 주지 않음\n"
                    "사용자 현재 위치는 최상위 user_location 필드에 있음",
                ),
                (
                    "lon",
                    "POI 연계 대기",
                    "규격 필드: 위험 지점 경도\n"
                    "파이프라인이 거리만 제공하고 위험 지점 좌표는 주지 않음",
                ),
                (
                    "distance_m",
                    fmt(row.get("dist_to_hazard_m"), 0, " m"),
                    "규격 외 참고값: 현재 위치에서 위험 지점까지의 실거리\n"
                    "좌표가 없어 지도에는 이 거리를 반지름으로 하는 원으로 표기",
                ),
                ("hazard_type", str(row.get("hazard_type") or "-")),
                (
                    "poi_id",
                    str(row.get("hazard_poi_id") or "POI 연계 대기"),
                    "규격 필드: 위험 지점 POI 식별자\n"
                    "앵커 스키마에 poi_id 자리가 없어 스키마 추가가 선행 필요",
                ),
                (
                    "detour_available",
                    str(row.get("detour_available") or "경로 연계 대기"),
                    "규격 필드: 우회 경로 존재 여부\n"
                    "POI 좌표와 DTO-2 링크 정합 방침 확정 후 산출 가능",
                ),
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
                ("제목", title),
                ("메시지", message),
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
        ("기본 모델", "모든 사용자에게 같은 공간 판단 적용", "거리, 이탈, 경사 중심의 접근 위험 점수를 기본 결과로 사용"),
        ("개인화 모델", "연령 위험 가중 반영", "연령대별 실족 및 추락 위험 가중에 따라 사고 밀도 항의 해석이 달라지는 구성"),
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
        1: ("DTO-1 Input Panel", "산에 있는 사람의 위치와 워치 값, 그리고 근처 위험 지형(낭떠러지, 낙석 구간)까지의 거리"),
        3: ("Model Explanation Panel", "위험 지형까지의 거리와 주변 조건 중 무엇 때문에 위험 단계가 정해졌는지 보여 줌"),
    },
    # [6] 지도: 실측 위험 POI(hazard_poi.json)와 거리 대조로 실제 지점 표기, 실패 시 반경 원 대체
    map_target=MapTarget(label="위험 지점 (낙석, 낭떠러지)", radius_column="dist_to_hazard_m",
                         anchor_kind="hazard"),
)


# ══════════════════════════════════════════════════════════
#  F4, 개인 체력 기반 코스 실시간 재추천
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
                ("체력 수준", fmt(row.get("fitness_level"), 2), "fitness_level — 국민체력100 기준 자료 확인 대기"),
                ("과거 부하", fmt(row.get("past_load"), 2), "최근 산행 누적 부하 (회복 미완 반영)"),
                ("누적 산행", fmt(row.get("cumulative_min"), 0, "분")),
            ],
        ),
    ]


def _f4_feature_cards(row: pd.Series) -> list[dict[str, str]]:
    # 기여도 그래프의 축(slope_norm, remaining_norm, trail_difficulty)과 동일 구성, 동일 순서
    p = rulebook.params("F4")
    c = _f4_components(row)
    return [
        {
            "feature": "slope_norm",
            "title": "경사 부담 정규화",
            "desc": f"{p.SLOPE_LO:.0f}도~{p.SLOPE_HI:.0f}도 구간을 0~1로 변환",
            "formula": f"(경사 − {p.SLOPE_LO:.0f}) ÷ ({p.SLOPE_HI:.0f} − {p.SLOPE_LO:.0f})",
            "calc": f"({to_float(row.get('slope_deg')):.1f} − {p.SLOPE_LO:.0f}) ÷ {p.SLOPE_HI - p.SLOPE_LO:.0f}",
            "value": f"{c['slope']:.3f}",
        },
        {
            "feature": "remaining_norm",
            "title": "남은 거리 정규화",
            "desc": f"남은 코스 거리를 기준 거리 {p.REMAIN_REF_M:.0f}m로 정규화",
            "formula": f"남은 거리 ÷ {p.REMAIN_REF_M:.0f}m",
            "calc": f"{to_float(row.get('remaining_dist_m')):.0f} ÷ {p.REMAIN_REF_M:.0f}",
            "value": f"{c['remain']:.3f}",
        },
        {
            "feature": "trail_difficulty",
            "title": "코스 난이도",
            "desc": "코스 자체의 난이도 (0~1 정규화 제공값)",
            "formula": "제공된 난이도 값을 그대로 사용 (0~1 범위 제한)",
            "calc": f"{to_float(row.get('trail_difficulty')):.2f} 그대로 사용",
            "value": f"{c['diff']:.3f}",
        },
    ]


def _f4_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("F4")
    c = _f4_components(row)
    spo2 = to_float(row.get("spo2_min_pct"), default=100.0)
    candidates: list[tuple[float, dict[str, str]]] = []
    if spo2 < p.SPO2_DANGER:
        candidates.append((1.0, {
            "reason": f"SpO2 {spo2:.1f}%가 위험 구간({p.SPO2_DANGER:.0f}% 미만)이라 하산 코스가 하드 룰로 권고",
            "hint": "SpO2 위험이면 완화가 아니라 무조건 하산 (규격 하드 룰)",
        }))
    if c["demand"] > 0.4:
        candidates.append((c["demand"], {
            "reason": f"남은 코스 요구 부담(demand) {c['demand']:.2f}로 높은 편",
            "hint": "경사, 잔여 거리, 난이도가 함께 반영된 값",
        }))
    if c["cap_eff"] < 0.5:
        candidates.append((1 - c["cap_eff"], {
            "reason": f"유효 수용 능력(cap_eff) {c['cap_eff']:.2f}로 낮아 같은 코스도 더 큰 부담으로 계산됨",
            "hint": "체력, 과거 부하, 누적 산행 감쇠가 함께 반영된 값",
        }))
    if c["strain"] > 0.3:
        candidates.append((c["strain"], {
            "reason": f"심박 및 SpO2 기반 생체 부담(strain) {c['strain']:.2f}",
            "hint": f"심박 부담도 {p.HR_OVER_LO:.2f} 초과 구간부터 반영",
        }))
    if c["accu"] > 0.5:
        candidates.append((c["accu"], {
            "reason": f"누적 산행 {to_float(row.get('cumulative_min')):.0f}분으로 피로 누적이 반영되는 중",
            "hint": f"{p.ACCU_REF_MIN:.0f}분 기준 정규화",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "현재 체력 수용력 대비 남은 코스 부담이 크지 않은 안정적인 상태",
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
            "summary": "코스 요구 부담을 남은 체력에 따라 증폭한 점수",
            "value": f"{f4_1:.4f}",
            "rows": [
                ("공식", f"demand × ({p.CAP_GAIN_HI:.2f} − {p.CAP_GAIN_HI - p.CAP_GAIN_LO:.2f}×cap_eff)"),
                ("대입", f"{c['demand']:.3f} × {c['gain']:.3f} = {f4_1:.4f}"),
            ],
        },
        {
            "title": "Step 2. y_f4_combined",
            "summary": "코스 점수에 생체 부담과 누적 산행을 더한 종합 점수",
            "value": f"{f4_2:.4f}",
            "rows": [
                ("공식", f"{p.W_F4['course']:.2f}×course + {p.W_F4['strain']:.2f}×strain + {p.W_F4['accu']:.2f}×accu"),
                ("대입", f"{p.W_F4['course']:.2f}×{f4_1:.4f} + {p.W_F4['strain']:.2f}×{c['strain']:.3f} + {p.W_F4['accu']:.2f}×{c['accu']:.3f}"),
            ],
        },
        {
            "title": "Step 3. representative",
            "summary": "두 점수 중 더 큰 값을 코스 판정에 사용",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "max(y_f4_course, y_f4_combined)"),
                ("대입", f"max({f4_1:.4f}, {f4_2:.4f}) = {rep:.4f}"),
            ],
        },
        {
            "title": "Step 4. 코스 판정",
            "summary": "컷오프 판정 후 혈중산소 고정 규칙을 우선 적용",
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
            "interpretation": "현재 체력 수준과 과거 부하가 그대로 반영된 결과",
            "tone": "neutral",
        },
        {
            "title": "체력 낮은 사용자",
            "subtitle": "fitness_level 0.25 가정",
            "overrides": {"fitness_level": 0.25},
            "metric_value": "0.25",
            "interpretation": "남은 체력이 낮으면 같은 코스도 부담 배율이 커져 완화, 하산 권고가 빨라지는 효과",
            "tone": "low",
        },
        {
            "title": "체력 높은 사용자",
            "subtitle": "fitness_level 0.90 가정",
            "overrides": {"fitness_level": 0.90},
            "metric_value": "0.90",
            "interpretation": "남은 체력이 높으면 같은 코스 요구도 상대적으로 여유 있게 해석",
            "tone": "high",
        },
    ]


def _f4_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    label = str(risk.get("label", "-"))
    changed = isinstance(level, int) and level >= 1
    # 규격 5.4: course_recommendation.top3_courses[] (course_id, name, score,
    # distance_m, est_min, difficulty). 코스 DB 연계 전이라 예시 값으로 구조 정합 표시
    if changed:
        top3 = dto6_spec.sample_top3_courses(
            to_float(row.get("remaining_dist_m"), default=None),
            to_float(row.get("trail_difficulty"), default=None),
        )
        course_blocks = [
            (
                f"{rank}위 {course['name']}",
                dto6_spec.course_line(course),
                "예시 코스 (코스 DB 연계 대기), 구조는 규격 top3_courses 정합",
                True,
            )
            for rank, course in enumerate(top3, start=1)
        ]
    else:
        course_blocks = [
            (
                "top3_courses",
                "null (현재 코스 유지)",
                "재추천 발동 시 추천 코스 3건(course_id, name, score, distance_m, est_min, difficulty) 제공",
                True,
            )
        ]
    return [
        (
            "Course Recommendation",
            course_blocks,
            False,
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
            # DTO v1.5 5.7.1 확정 문구: F4 lv1
            [
                ("제목", dto5_spec.alert_phrase("F4", 1)[0] if changed else dto5_spec.NO_ALERT_TITLE),
                ("메시지", dto5_spec.alert_phrase("F4", 1)[1] if changed else "현재 코스를 유지해도 무리가 없는 상태입니다."),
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
        ("기본 모델", "모든 사용자에게 같은 코스 부담 적용", "경사, 남은 거리, 난이도 기반 요구 부담을 기본 결과로 사용"),
        ("개인화 모델", "체력 수준과 과거 부하 반영", "같은 코스도 개인 체력에 따라 유지, 완화, 하산 판정이 달라지는 구성"),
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
        1: ("DTO-1 Input Panel", "지금 걷는 코스의 상태와 이 사람의 심박, 체력, 지금까지 걸은 양"),
        3: ("Model Explanation Panel", "지금 코스가 이 사람에게 얼마나 버거운지, 그래서 다른 코스를 권할지 정한 이유를 보여 줌"),
    },
    # [6] 지도: 대상 좌표 미제공이라 거리 반경 원으로 표기
    # remaining_dist_m도 anchor_map에서 descent_ref(실측 들머리)에 기댐 —
    #   F3과 같은 기준점이므로 같은 앵커를 씀
    map_target=MapTarget(label="코스 목표 지점", radius_column="remaining_dist_m",
                         anchor_kind="trailhead", anchor_match="nearest"),
)


# ══════════════════════════════════════════════════════════
#  A2, 야생동물 출몰 지역 진입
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
    # 최근성은 근접에 곱함 — 파이프라인 갱신(멀면 최근성도 의미 없음, A1의
    #   approaching_flag가 근접에 곱해지는 것과 같은 성격)과 동일식
    recency = _clip(1.0 - to_float(row.get("sighting_recency_h"), default=float(p.RECENCY_REF_H)) / p.RECENCY_REF_H) * prox
    grade = _clip(to_float(row.get("animal_risk_grade")))
    night = _a2_night_weight(to_float(row.get("hour_of_day"), default=12.0))
    motion = _clip(to_float(row.get("motion_anomaly")) / p.MOTION_ANOMALY_REF)
    bio = _bio_axis(to_float(row.get("hr_z_personal")), p)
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
            "desc": f"{p.RECENCY_REF_H:.0f}시간 이상 지난 출몰은 가중 0. 근접도에 곱해 멀리서는 반영되지 않음",
            "formula": f"(1 − 경과 시간 ÷ {p.RECENCY_REF_H:.0f}h) × 근접도",
            "calc": f"(1 − {to_float(row.get('sighting_recency_h')):.1f} ÷ {p.RECENCY_REF_H:.0f}) × {c['prox']:.3f}",
            "value": f"{c['recency']:.3f}",
        },
        {
            "feature": "animal_risk_grade",
            "title": "동물 위험 등급",
            "desc": "출몰 동물의 위험 등급 0~1 정규화 값 (곰, 멧돼지 고 / 들개, 독사 중 / 고라니 저)",
            "formula": "제공된 위험 등급 값을 그대로 사용 (0~1 범위 제한)",
            "calc": f"{to_float(row.get('animal_risk_grade')):.2f} 그대로 사용",
            "value": f"{c['grade']:.3f}",
        },
        {
            "feature": "night_weight",
            "title": "야간 활동성 가중",
            "desc": "야간과 여명 시간대에 동물 활동성이 높아지는 효과",
            "formula": f"야간 {p.NIGHT_W:.2f} / 여명 {p.DUSK_W:.2f} / 주간 0",
            "calc": f"{to_float(row.get('hour_of_day')):.0f}시 기준",
            "value": f"{c['night']:.2f}",
        },
    ]


def _a2_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("A2")
    c = _a2_components(row)
    candidates: list[tuple[float, dict[str, str]]] = []
    if c["dist"] <= p.R_SIGHT_INNER:
        candidates.append((1.0, {
            "reason": f"출몰 지점 {c['dist']:.0f}m — 내부 반경 {p.R_SIGHT_INNER:.0f}m 진입으로 경고 이상이 하드 룰로 유지됨",
            "hint": "출몰 반경 진입 시 무조건 경고 이상 (프론트 통과 기준)",
        }))
    if c["prox"] > 0:
        candidates.append((c["prox"], {
            "reason": f"야생동물 출몰 지점까지 {c['dist']:.0f}m로 반경({p.R_SIGHT_OUTER:.0f}m) 안",
            "hint": "가까울수록 proximity 항이 커져 구역 점수가 상승",
        }))
    if c["recency"] > 0.4:
        candidates.append((c["recency"], {
            "reason": f"최근 {to_float(row.get('sighting_recency_h')):.0f}시간 안에 출몰 기록 있음",
            "hint": f"{p.RECENCY_REF_H:.0f}시간 기준으로 최근일수록 가중",
        }))
    if c["grade"] > 0.4:
        candidates.append((c["grade"], {
            "reason": f"해당 구역 동물 위험 등급 {c['grade']:.2f}로 높은 편",
            "hint": "곰, 멧돼지 고위험 / 들개, 독사 중위험 / 고라니 저위험",
        }))
    if c["night"] > 0:
        candidates.append((c["night"], {
            "reason": f"{to_float(row.get('hour_of_day')):.0f}시로 동물 활동성이 높은 시간대",
            "hint": "야간과 여명 시간대 가중 반영",
        }))
    if c["motion"] > 0.3:
        candidates.append((c["motion"], {
            "reason": f"급정지 및 회피 등 이상행동 지수 {to_float(row.get('motion_anomaly')):.2f}로 상승",
            "hint": "동물 조우 시 나타나는 이동 패턴 반영",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "현재 시점은 야생동물 출몰 관련 위험 신호가 감지되지 않은 상태",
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
            "summary": "근접도, 최근성, 등급, 야간 가중을 합성한 구역 위험 점수",
            "value": f"{a2_1:.4f}",
            "rows": [
                ("공식", f"{w1['proximity']:.2f}×근접 + {w1['recency']:.2f}×최근성 + {w1['grade']:.2f}×등급 + {w1['night']:.2f}×야간"),
                ("대입", f"{w1['proximity']:.2f}×{c['prox']:.3f} + {w1['recency']:.2f}×{c['recency']:.3f} + {w1['grade']:.2f}×{c['grade']:.3f} + {w1['night']:.2f}×{c['night']:.2f}"),
            ],
        },
        {
            "title": "Step 2. y_a2_combined",
            "summary": "구역 점수에 이상행동과 생체 반응을 더한 종합 점수",
            "value": f"{a2_2:.4f}",
            "rows": [
                ("공식", f"{w2['a2_1']:.2f}×zone + {w2['motion']:.2f}×이상행동 + {w2['bio']:.2f}×생체"),
                ("대입", f"{w2['a2_1']:.2f}×{a2_1:.4f} + {w2['motion']:.2f}×{c['motion']:.3f} + {w2['bio']:.2f}×{c['bio']:.3f}"),
            ],
        },
        {
            "title": "Step 3. representative",
            "summary": "두 점수 중 더 큰 값을 최종 대표 위험도로 선택",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "max(y_a2_zone, y_a2_combined)"),
                ("대입", f"max({a2_1:.4f}, {a2_2:.4f}) = {rep:.4f}"),
            ],
        },
        {
            "title": "Step 4. 등급 및 하드 룰",
            "summary": "컷오프 판정 후 출몰 반경 고정 규칙을 우선 적용",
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
            "interpretation": "현재 개인 심박 편차가 생체 반응 항에 그대로 반영된 결과",
            "tone": "neutral",
        },
        {
            "title": "심박 반응 없음",
            "subtitle": "hr_z_personal 0.0 가정",
            "overrides": {"hr_z_personal": 0.0},
            "metric_value": "0.00",
            "interpretation": "생체 반응이 없으면 구역 위험(출몰 정보)만으로 판정",
            "tone": "low",
        },
        {
            "title": "심박 급상승",
            "subtitle": "hr_z_personal 6.0 가정",
            "overrides": {"hr_z_personal": 6.0},
            "metric_value": "6.00",
            "interpretation": "동물 조우로 심박이 급상승하면 종합 점수가 올라 경고 전환이 빨라지는 효과",
            "tone": "high",
        },
    ]


def _a2_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    label = str(risk.get("label", "-"))
    alert_on = isinstance(level, int) and level >= 2
    # DTO v1.5 5.7.2 확정 문구: A2 lv2(출몰 구간 진입), lv3(평소와 다른 움직임 감지)
    if alert_on:
        a2_title, a2_message = dto5_spec.alert_phrase("A2", min(int(level), 3))
    else:
        a2_title = dto5_spec.NO_ALERT_TITLE
        a2_message = dto5_spec.no_alert_message("A2")
    return [
        (
            "Alert",
            [
                ("type", "A2"),
                (
                    "level",
                    str(min(int(level), 3)) if alert_on else "-",
                    "alerts[].level 기준 등급 (risk.level은 v1.2에서 제거되어 일원화)",
                ),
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
                (
                    "poi_id",
                    str(row.get("sighting_poi_id") or "POI 연계 대기"),
                    "규격 필드: 출몰 지점 POI 식별자",
                ),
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
                ("제목", a2_title),
                ("메시지", a2_message),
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
        "출몰 데이터 기준 자료 확보 전까지 구조만 검증하는 정의로 운영합니다."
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
        ("기본 모델", "출몰 구역 정보만으로 판단", "근접도, 최근성, 동물 등급, 야간 가중 기반 구역 점수를 기본 결과로 사용"),
        ("개인화 모델", "개인 심박 반응 반영", "같은 구역이라도 사용자 생체 반응에 따라 종합 점수가 달라지는 구성"),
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
        1: ("DTO-1 Input Panel", "야생동물이 나타났던 곳까지의 거리, 이 사람의 움직임과 심박, 지금 시간대"),
        3: ("Model Explanation Panel", "야생동물이 나타났던 곳까지의 거리와 시간대 중 무엇 때문에 경고 단계가 정해졌는지 보여 줌"),
    },
    # [6] 지도: 대상 좌표 미제공이라 거리 반경 원으로 표기
    # 지점 대조를 하지 않음 — dist_to_sighting_m 이 실측 POI 기준이 아님.
    #   a2_params 주석은 "POI 700930 실측으로 정박했다"고 적고 있으나,
    #   실제 신호를 만드는 scenario_synth._session_sighting 은 세션 경로 주변에
    #   무작위로 한 점을 놓고 그 거리를 씀 ("⚠️ 출몰 데이터 확보 전 대체 정박점").
    #   그 거리를 실측 POI와 대조하면 우연히 맞은 엉뚱한 지점을 찍게 되므로
    #   반경 원으로만 표기함. 신호가 실측 POI 기준으로 바뀌면
    #   anchor_kind="sighting" 한 줄로 켜짐 (_geo_anchors 는 이미 대응)
    map_target=MapTarget(label="야생동물 출몰 지점", radius_column="dist_to_sighting_m"),
)


# ══════════════════════════════════════════════════════════
#  E1, 복합 생체 및 물리 이상 + 무응답 → 자동 구조
# ══════════════════════════════════════════════════════════


def _e1_components(row: pd.Series) -> dict[str, float]:
    p = rulebook.params("E1")
    impact = _clip(to_float(row.get("impact_peak_g")) / p.IMPACT_G_REF)
    nomot = _clip(to_float(row.get("no_motion_dur_min")) / p.NO_MOTION_REF_MIN)
    hr = _bio_axis(to_float(row.get("hr_z_personal")), p)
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


def _e1_impact_anchor_note() -> str:
    """충격 임계의 근거 문장을 값에서 만듦

    Input 14차에 낙상 쪽 앵커(손목 착용 문헌 임계 밴드)가 들어와 E1_impact 가
    OUTCOME_PROXY 에서 EXTERNAL_ANCHORED 로 올라감. e1_params 가 임계와 판정을
    함께 들고 오므로 그것을 읽음 — 문장을 화면에 적어 두면 임계를 옮길 때
    어긋남. 구버전 e1_params(판정 함수 없음)에서는 종전 표현을 유지함
    """
    p = rulebook.params("E1")
    check = getattr(p, "impact_threshold_check", None)
    if not callable(check):
        return "근거는 실측 정상 활동 p999 의 1.25배임 (낙상 라벨이 없는 대리 지표)"
    try:
        ok, why = check()
    except Exception:
        return ""
    band = getattr(p, "WRIST_FALL_THRESHOLD_BAND_G", None)
    min_peak = getattr(p, "REAL_FALL_MIN_PEAK_G", None)
    why = _anchor_text(why).rstrip(".")
    head = f"근거 — {why}." if ok else f"근거 미충족 — {why}."
    tail = ""
    if band:
        tail += (" 밴드는 손목 착용 낙상 문헌 임계"
                 f"(Gjoreski 2016 {band[0]}g, Khojasteh 2018 {band[1]}g)임.")
    if min_peak:
        tail += (f" 실낙상은 시뮬레이션보다 약해 최저 peak {float(min_peak):.1f}g"
                 " 아래는 놓치므로 무응답 지속과 함께 판정함.")
    return head + tail


def _e1_feature_cards(row: pd.Series) -> list[dict[str, str]]:
    p = rulebook.params("E1")
    c = _e1_components(row)
    return [
        {
            "feature": "impact_norm",
            "title": "충격 크기 정규화",
            "desc": (f"임계 {p.IMPACT_G_THRESHOLD:.2f}g 초과 충격을 "
                     f"{p.IMPACT_G_REF:.1f}g 기준으로 정규화. "
                     + _e1_impact_anchor_note()),
            "formula": f"낙상 충격 ÷ {p.IMPACT_G_REF:.1f}g",
            "calc": f"{to_float(row.get('impact_peak_g')):.2f} ÷ {p.IMPACT_G_REF:.1f}",
            "value": f"{c['impact']:.3f}",
        },
        {
            "feature": "no_motion_norm",
            "title": "움직임 없음 정규화",
            "desc": f"움직임 없는 지속 시간을 {p.NO_MOTION_REF_MIN:.0f}분 기준으로 정규화",
            "formula": f"지속 분 ÷ {p.NO_MOTION_REF_MIN:.0f}",
            "calc": f"{to_float(row.get('no_motion_dur_min')):.1f} ÷ {p.NO_MOTION_REF_MIN:.0f}",
            "value": f"{c['nomot']:.3f}",
        },
        {
            "feature": "hr_z_norm",
            "title": "심박 급변 정규화",
            "desc": "개인 기준 대비 심박 상승(표준화 점수)을 0~1로 정규화한 값",
            "formula": _bio_axis_text(p)[0],
            "calc": f"z {to_float(row.get('hr_z_personal')):.2f} 적용, {_bio_axis_text(p)[1]}",
            "value": f"{c['hr']:.3f}",
        },
    ]


def _e1_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("E1")
    c = _e1_components(row)
    noresp = to_float(row.get("no_response_dur_min"))
    candidates: list[tuple[float, dict[str, str]]] = []
    if c["nsig"] >= p.MIN_ABNORMAL_FOR_EMERGENCY:
        candidates.append((0.95, {
            "reason": f"이상신호 {c['nsig']:.0f}개가 동시에 감지되어 긴급 단계 진입",
            "hint": "이상신호 2개 이상이면 하드 룰로 앱 팝업 이상 (프론트 통과 기준)",
        }))
    if to_float(row.get("impact_recency_min"), default=999.0) <= p.IMPACT_LATCH_MIN:
        candidates.append((c["impact"] + 0.5, {
            "reason": f"{to_float(row.get('impact_peak_g')):.1f}g 충격이 {to_float(row.get('impact_recency_min')):.0f}분 전에 감지됨",
            "hint": f"기준 {p.IMPACT_G_THRESHOLD:.2f}g을 넘는 충격은 {p.IMPACT_LATCH_MIN:.0f}분 동안 판정에 유지",
        }))
    if to_float(row.get("no_motion_dur_min")) >= p.NO_MOTION_MIN_THRESHOLD:
        candidates.append((c["nomot"] + 0.3, {
            "reason": f"움직임이 {to_float(row.get('no_motion_dur_min')):.0f}분째 감지되지 않는 중",
            "hint": f"{p.NO_MOTION_MIN_THRESHOLD:.0f}분 이상 무움직임부터 이상신호로 집계",
        }))
    if noresp >= p.T3_NO_RESPONSE_MIN:
        candidates.append((1.0, {
            "reason": f"무응답 {noresp:.0f}분 지속 — 구조 요청(T-3) 단계",
            "hint": f"무응답 {p.T3_NO_RESPONSE_MIN:.0f}분 이상이면 구조 요청 승격",
        }))
    elif noresp >= p.T2_NO_RESPONSE_MIN:
        candidates.append((0.85, {
            "reason": f"무응답 {noresp:.0f}분 지속 — 보호자 문자(T-2) 단계",
            "hint": f"무응답 {p.T2_NO_RESPONSE_MIN:.0f}분 이상이면 보호자 문자 승격",
        }))
    if to_float(row.get("hr_z_personal")) >= p.HR_Z_THRESHOLD:
        candidates.append((c["hr"], {
            "reason": f"개인 기준 대비 심박 급변 (z={to_float(row.get('hr_z_personal')):.1f})",
            "hint": f"z ≥ {p.HR_Z_THRESHOLD:.0f}이면 이상신호로 집계",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "현재 시점은 충격, 무움직임, 무응답 등 이상 신호가 감지되지 않은 상태",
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
            "summary": "충격, 움직임 없음, 심박 급변을 합성한 이상 점수",
            "value": f"{er1:.4f}",
            "rows": [
                ("공식", f"{p.W_ER1['impact']:.2f}×충격 + {p.W_ER1['no_motion']:.2f}×무움직임 + {p.W_ER1['hr']:.2f}×심박"),
                ("대입", f"{p.W_ER1['impact']:.2f}×{c['impact']:.3f} + {p.W_ER1['no_motion']:.2f}×{c['nomot']:.3f} + {p.W_ER1['hr']:.2f}×{c['hr']:.3f}"),
            ],
        },
        {
            "title": "Step 2. y_er2",
            "summary": "이상 점수에 무응답 지속을 더한 에스컬레이션 점수",
            "value": f"{er2:.4f}",
            "rows": [
                ("공식", f"{p.W_ER2['er1']:.2f}×er1 + {p.W_ER2['no_response']:.2f}×무응답"),
                ("대입", f"{p.W_ER2['er1']:.2f}×{er1:.4f} + {p.W_ER2['no_response']:.2f}×{c['noresp']:.3f}"),
            ],
        },
        {
            "title": "Step 3. representative",
            "summary": "두 점수 중 더 큰 값을 최종 대표 위험도로 선택",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "max(y_er1, y_er2)"),
                ("대입", f"max({er1:.4f}, {er2:.4f}) = {rep:.4f}"),
            ],
        },
        {
            "title": "Step 4. 에스컬레이션",
            "summary": "이상신호 개수와 무응답 지속에 따른 단계 승격",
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
            "interpretation": "현재 개인 심박 편차가 이상신호 집계와 점수에 그대로 반영된 결과",
            "tone": "neutral",
        },
        {
            "title": "심박 반응 없음",
            "subtitle": "hr_z_personal 0.0 가정",
            "overrides": {"hr_z_personal": 0.0},
            "metric_value": "0.00",
            "interpretation": "심박 이상이 빠지면 이상신호 개수가 줄어 에스컬레이션이 늦어지는 효과",
            "tone": "low",
        },
        {
            "title": "심박 급변",
            "subtitle": "hr_z_personal 6.0 가정",
            "overrides": {"hr_z_personal": 6.0},
            "metric_value": "6.00",
            "interpretation": "심박 급변이 더해지면 이상신호 2개 이상 조건이 쉽게 충족되어 승격이 빨라지는 효과",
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
    # DTO v1.5 5.7.1 확정 문구: E1 lv2(응답 확인), lv3(보호자 연락), lv4(119 신고)
    # 에스컬레이션 단계(T-1 앱 팝업, T-2 보호자 문자, T-3 구조 요청)를 규격 레벨로 사상
    trigger_to_alert_level = {"T-1": 2, "T-2": 3, "T-3": 4}
    if alert_on:
        e1_title, e1_message = dto5_spec.alert_phrase(
            "E1", trigger_to_alert_level.get(str(trigger), 2)
        )
    else:
        e1_title = dto5_spec.NO_ALERT_TITLE
        e1_message = dto5_spec.no_alert_message("E1")
    # 알림 등급은 alerts[].level 기준으로 표시 (risk.level 제거 — v1.2 일원화)
    alert_level = trigger_to_alert_level.get(str(trigger), 2) if alert_on else None
    # DTO-1 트리거(T-1 낙상, T-2 심박 급변, T-3 장시간 정지)와 이름이 겹치므로
    # "에스컬레이션 단계"로 구분 표기 (v1.5 용어 충돌 대응)
    escalation_names = {"T-1": "앱 팝업", "T-2": "보호자 문자", "T-3": "구조 요청"}
    escalation_text = (
        f"{trigger} ({escalation_names.get(str(trigger), '-')})" if trigger != "-" else "-"
    )
    return [
        (
            "Escalation",
            [
                (
                    "alert_level",
                    str(alert_level) if alert_level is not None else "-",
                    "alerts[].level 기준 등급 (risk.level은 v1.2에서 제거되어 일원화)",
                ),
                ("action", label),
                (
                    "에스컬레이션 단계",
                    escalation_text,
                    "T-1 앱 팝업 / T-2 보호자 문자 / T-3 구조 요청\nDTO-1 트리거(T-1 낙상 등)와 다른 개념",
                ),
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
                ("제목", e1_title),
                ("메시지", e1_message),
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
        "낙상 실측과 앱 응답 로그 기준 자료 확보 전까지 구조만 검증하는 정의로 운영합니다."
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
        ("기본 모델", "물리 신호만으로 판단", "충격과 움직임 없음 등 물리 신호 기반 이상 점수를 기본 결과로 사용"),
        ("개인화 모델", "개인 심박 기준 반영", "개인 기준 대비 심박 급변 여부를 이상신호 집계에 추가"),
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
        1: ("DTO-1 Input Panel", "넘어짐 같은 충격, 움직임이 멈춘 시간, 알림에 응답이 없는 시간, 심박"),
        3: ("Model Explanation Panel", "이상 신호가 몇 개 겹쳤는지, 그래서 보호자나 구조 요청까지 단계를 올릴지 정한 이유를 보여 줌"),
        4: ("What-If Simulating Panel", "충격 세기나 무응답 시간을 직접 바꿔 보면서 구조 요청 단계가 어떻게 달라지는지 실험"),
    },
    # [6] 지도: 대상 좌표 미제공이라 거리 반경 원으로 표기
    # E1은 구조적으로 대상 지점이 없음 — 연계로 해소되는 항목이 아님
    map_target=MapTarget(label="구조 요청 전송 위치",
                        pending_note="E1은 대상 지점이 따로 없고 현재 위치 자체가 보호자와 119로 전송되는 값이라, 지도에 찍을 다른 지점이 없는 것이 정상입니다. 전송 이력은 서버 영역입니다."),
)


# ══════════════════════════════════════════════════════════
#  F3, 일몰 시간 임박 → 하산 권고
# ══════════════════════════════════════════════════════════


def _f3_components(row: pd.Series) -> dict[str, float]:
    p = rulebook.params("F3")
    margin = to_float(row.get("sunset_margin_min"), default=999.0)
    m_risk = _clip((p.SAFETY_BUFFER_MIN - margin) / p.MARGIN_SPAN)
    speed = to_float(row.get("descent_speed_mpm"))
    slow = _clip((p.DESCENT_SLOW_REF_MPM - speed) / p.DESCENT_SLOW_REF_MPM)
    return {"margin": margin, "m_risk": m_risk, "speed": speed, "slow": slow}


def _anchor_text(text: str) -> str:
    """Input 정박 문장을 화면 문구 규약으로 다듬음

    정박 문장은 Input 쪽 원문을 그대로 물려받는 것이 원칙임(대시보드가 숫자를
    다시 적으면 파일이 바뀔 때 어긋남). 다만 표기 규약만 맞춤 —
    가운뎃점은 쉼표로 바꾸고 앞뒤 공백을 정리함
    """
    return (str(text or "").replace(" · ", ", ").replace("·", ", ")
            .replace("  ", " ").strip())


def _altitude_anchor_note() -> str:
    """고도 축의 정박 문구를 값에서 만듦

    altitude_m 은 실측 GPX 고도에 능선 기복 사인파를 얹어 만든 값임.
    Input 14차에 그 파장을 국내 일반론(800m)에서 그 산의 고도 프로파일
    실측으로 올렸고(anchor_map 이 A5_terrain 을 런타임 정박점으로 이설),
    파일이 없는 환경에서는 여전히 일반론이므로 화면이 값을 보고 말함.
    ⚠️ 파장은 국소 경사에 영향이 없으므로 경사 축에는 붙이지 않음
    """
    status = trainset.relief_wave_status()
    if not status.get("available"):
        return ("고도는 공식 GPX 실측 고도에 능선 기복을 얹어 만든 값이며, "
                "기복 파장은 아직 국내 능선 봉우리 간격 일반론(800m)임. "
                "Input 의 build_relief_wave.py 를 1회 실행하면 그 산의 고도 "
                "프로파일에서 잰 파장으로 바뀜")
    wave = float(status["wave_m"])
    mountain = str(status.get("mountain") or "").strip()
    where = f"{mountain} " if mountain else ""
    return (f"고도는 공식 GPX 실측 고도에 능선 기복을 얹어 만든 값이며, "
            f"기복 파장은 {where}고도 프로파일의 봉우리 및 안부 간격에서 잰 "
            f"{wave:,.0f}m 실측임 (봉우리에서 봉우리까지 한 주기)")


# 하산 속도 배수를 "근거 있는 값"으로 인정하는 정박 등급
#   Input 14차에 배수 원천이 descent_ratio.json 으로 바뀌면서 등급이
#   OFFICIAL_DERIVED 로 옴(산림빅데이터거래소 표준데이터 유도값).
#   종전 코드는 MEASURED 만 보고 있어 실측 정박이 와도 원문 문장을 80자에서
#   자른 채로 보여 줬음 — 등급 목록을 두어 두 등급을 함께 받음
_DESCENT_ANCHORED_GRADES = ("MEASURED", "OFFICIAL_DERIVED")


def _f3_descent_factor_note() -> str:
    """하산 속도 배수의 근거 문장을 값에서 만듦

    종전 문구는 "GIS FLINK 보행속도 기반"이었으나 실제 원천이 바뀜.
    f3_params가 배수와 정박 문장을 함께 들고 오므로 그것을 읽음 —
    상수를 화면에 적어 두면 파일이 없는 환경에서 실측이라고 거짓말하게 됨.
    통계값(구간 수, 분위, 제외 건수)은 정박 문장에 이미 있으므로 대시보드가
    다시 적지 않음. 여기서 다시 적으면 파일이 바뀔 때 화면이 어긋남
    """
    p = rulebook.params("F3")
    factor = float(getattr(p, "DESCENT_SPEED_FACTOR", 1.0))
    status = getattr(p, "descent_speed_anchor_status", None)
    origin = str(status() if callable(status)
                 else getattr(p, "DESCENT_SPEED_ORIGIN", "") or "").strip()
    grade = origin.split(":", 1)[0].strip()
    if grade not in _DESCENT_ANCHORED_GRADES:
        # 배포판 대응: Input 쪽 파일은 없어도 배포 스냅샷에 하산 속도비가 있으면
        #   그 정박 문장을 씀 (스냅샷 학습셋이 그 배수로 만들어졌기 때문)
        snap = trainset.descent_ratio_status()
        snap_origin = str(snap.get("origin") or "")
        if snap.get("available") and snap_origin.split(":", 1)[0].strip() in _DESCENT_ANCHORED_GRADES:
            factor = float(snap["factor"])
            origin = snap_origin
            grade = origin.split(":", 1)[0].strip()
    if grade not in _DESCENT_ANCHORED_GRADES:
        return ("미적용(1.0)이며, 근거 없이 배수를 쓰지 않는다는 결정임. "
                "산림빅데이터거래소 등산로 상행 및 하행 소요시간으로 실측 정박 가능")
    detail = _anchor_text(origin.split(":", 1)[1]) if ":" in origin else ""
    head = f"{factor:.3f}배"
    return f"{head}이며 {detail}" if detail else head


def _f3_input_groups(row: pd.Series) -> list[tuple[str, list[tuple]]]:
    return [
        ("사용자 정보", user_info_items(row)),
        (
            "일몰 정보",
            [
                ("실효 잔여 주광", fmt(row.get("min_to_sunset"), 0, "분"),
                 "min_to_sunset — (시민박명 종료 − 지형 차폐 보정) − 현재 시각. KASI 출몰시각 기준 자료(연결 대기)"),
                ("현재 시각", fmt(row.get("hour_of_day"), 0, "시")),
            ],
        ),
        (
            "하산 정보",
            [
                ("예상 하산 시간", fmt(row.get("expected_descent_min"), 0, "분"),
                 "들머리 잔여거리 ÷ 개인 하산 속도.\n"
                 "잔여거리의 기준점은 safe_db pois 실측 들머리(cate_cd 100000)이며 "
                 f"하산 속도 배수는 {_f3_descent_factor_note()}"),
                ("현재 이동 속도", fmt(row.get("descent_speed_mpm"), 1, " m/min"),
                 "최근 구간 실측 이동 속도 (관측 평활 창 "
                 f"{getattr(rulebook.params('F3'), 'DESCENT_SPEED_WINDOW_MIN', 3):.0f}분).\n"
                 "예상 하산 시간은 이 값이 아니라 개인 하산 속도로 계산하며, "
                 "이 값은 멈춤이나 급감속을 잡는 이동 지연 보조 신호로만 씀"),
                ("들머리 잔여 거리", fmt(row.get("descent_dist_m"), 0, " m"),
                 "현재 지점부터 실측 들머리까지 등산로를 따라 남은 거리.\n"
                 "종전에는 GPX 트랙의 첫 점을 들머리로 가정했으나 트랙 방향이 "
                 "기록자에 따라 달라 기준점이 뒤집힐 수 있었고, 실측 들머리 POI로 교체함"),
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
    # 기여도 그래프의 축(m_risk, slow)과 동일 구성, 동일 순서
    p = rulebook.params("F3")
    c = _f3_components(row)
    return [
        {
            "feature": "m_risk",
            "title": "여유 소진 위험",
            "desc": f"하산 여유 시간(일몰까지 남은 시간 − 예상 하산 시간)을 안전 여유선 {p.SAFETY_BUFFER_MIN:.0f}분 기준으로 0~1 정규화",
            "formula": f"({p.SAFETY_BUFFER_MIN:.0f} − 하산 여유 시간) ÷ {p.MARGIN_SPAN:.0f}",
            "calc": f"({p.SAFETY_BUFFER_MIN:.0f} − {c['margin']:.0f}) ÷ {p.MARGIN_SPAN:.0f}",
            "value": f"{c['m_risk']:.3f}",
        },
        {
            "feature": "slow",
            "title": "이동 지연 보조",
            "desc": f"분당 {p.DESCENT_SLOW_REF_MPM:.0f}m 이하 급감속(주저앉음)을 조기 포착하는 보조 가중",
            "formula": f"({p.DESCENT_SLOW_REF_MPM:.0f} − 속도) ÷ {p.DESCENT_SLOW_REF_MPM:.0f}",
            "calc": f"({p.DESCENT_SLOW_REF_MPM:.0f} − {c['speed']:.1f}) ÷ {p.DESCENT_SLOW_REF_MPM:.0f}",
            "value": f"{c['slow']:.3f}",
        },
    ]


def _f3_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("F3")
    c = _f3_components(row)
    candidates: list[tuple[float, dict[str, str]]] = []
    if c["margin"] <= 0:
        candidates.append((1.0, {
            "reason": f"여유 시간 {c['margin']:.0f}분 — 일몰 전 하산이 불가능해 하드 룰로 지금 하산 이상 발동",
            "hint": "margin ≤ 0이면 점수와 무관하게 level 2 이상 (검증표 하드 룰)",
        }))
    elif c["margin"] < p.SAFETY_BUFFER_MIN:
        candidates.append((c["m_risk"], {
            "reason": f"하산 여유 {c['margin']:.0f}분으로 안전 버퍼({p.SAFETY_BUFFER_MIN:.0f}분)를 밑도는 중",
            "hint": "여유가 줄어들수록 m_risk 항이 커져 점수 상승",
        }))
    if c["slow"] > 0.3:
        candidates.append((c["slow"] * 0.5, {
            "reason": f"이동 속도 {c['speed']:.1f} m/min로 느려 하산 지연 신호 반영",
            "hint": f"{p.DESCENT_SLOW_REF_MPM:.0f} m/min 이하부터 보조 가중 (최대 {p.W_F3['slow']:.2f})",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": f"하산 여유 {c['margin']:.0f}분으로 충분해 일몰 관련 위험이 감지되지 않음",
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
            "summary": "안전 여유선 대비 여유 시간 소진을 정규화한 점수",
            "value": f"{c['m_risk']:.3f}",
            "rows": [
                ("공식", f"clip(({p.SAFETY_BUFFER_MIN:.0f} − margin) ÷ {p.MARGIN_SPAN:.0f})"),
                ("대입", f"({p.SAFETY_BUFFER_MIN:.0f} − {c['margin']:.0f}) ÷ {p.MARGIN_SPAN:.0f} = {c['m_risk']:.3f}"),
            ],
        },
        {
            "title": "Step 2. y_f3",
            "summary": "여유 소진 위험에 이동 지연 보조를 더한 점수",
            "value": f"{y_f3:.4f}",
            "rows": [
                ("공식", f"{p.W_F3['margin']:.2f}×여유 소진 + {p.W_F3['slow']:.2f}×이동 지연"),
                ("대입", f"{p.W_F3['margin']:.2f}×{c['m_risk']:.3f} + {p.W_F3['slow']:.2f}×{c['slow']:.3f} = {y_f3:.4f}"),
            ],
        },
        {
            "title": "Step 3. 등급 컷오프",
            "summary": "여유 시간의 물리적 의미와 정렬된 컷오프 판정",
            "value": str(risk.get("label", "-")),
            "rows": [
                ("컷오프", f"하산 준비 {p.CUT_CAUTION:.2f} / 지금 하산 {p.CUT_WARNING:.2f} / 즉시 하산 {p.CUT_DANGER:.2f}"),
                ("물리적 의미", "여유 11분 이하 / 0분 이하 / −19분 이하 (역산 근거, [제안] 승인 대기)"),
            ],
        },
        {
            "title": "Step 4. 하드 룰",
            "summary": "일몰 전 하산 불가 시 점수와 무관한 단계 승격",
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
            "interpretation": "현재 이동 속도가 이동 지연 보조 항에 그대로 반영된 결과",
            "tone": "neutral",
        },
        {
            "title": "느린 하산자",
            "subtitle": "descent_speed_mpm 12 가정",
            "overrides": {"descent_speed_mpm": 12.0},
            "metric_value": "12.0 m/min",
            "interpretation": "급감속(주저앉음)은 보조 가중으로만 반영되어 단독으로는 하산 준비 미발동",
            "tone": "low",
        },
        {
            "title": "빠른 하산자",
            "subtitle": "descent_speed_mpm 45 가정",
            "overrides": {"descent_speed_mpm": 45.0},
            "metric_value": "45.0 m/min",
            "interpretation": "이동이 원활하면 이동 지연 항이 0이 되어 여유 시간만으로 판정",
            "tone": "high",
        },
    ]


def _f3_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    label = str(risk.get("label", "-"))
    warn_on = isinstance(level, int) and level >= 2
    # DTO v1.5 5.7.1 확정 문구: F3 lv2(하산 준비), lv3(즉시 하산)
    if warn_on:
        f3_title, f3_message = dto5_spec.alert_phrase("F3", 3)
    elif isinstance(level, int) and level >= 1:
        f3_title, f3_message = dto5_spec.alert_phrase("F3", 2)
    else:
        f3_title = dto5_spec.NO_ALERT_TITLE
        f3_message = dto5_spec.no_alert_message("F3")
    # 알림 등급은 alerts[].level 기준으로 표시 (risk.level 제거 — v1.2 일원화)
    if warn_on:
        f3_alert_level = "3"
    elif isinstance(level, int) and level >= 1:
        f3_alert_level = "2"
    else:
        f3_alert_level = "-"
    return [
        (
            "Descent Warning",
            [
                ("required", "true" if warn_on else "false", "일몰 전 하산 불가 판단 여부"),
                (
                    "reason",
                    "일몰임박" if warn_on else "null",
                    "규격 값: null / 일몰임박 / 기상급변\nE2(기상 급변)가 같은 필드를 공용으로 사용",
                ),
                (
                    "alert_level",
                    f3_alert_level,
                    "alerts[].level 기준 등급 (risk.level은 v1.2에서 제거되어 일원화)",
                ),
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
                ("제목", f3_title),
                ("메시지", f3_message),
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
        "일몰 시각 기준 자료은 KASI(천문연) 출몰시각 API이며 연결 전까지 근거 없는 임시값으로 운영합니다."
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
        ("이동 속도", [("descent_speed_mpm", "현재 이동 속도(m/min)")]),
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
        WhatIfMetric("이동속도", "m/min", (0.0, 60.0), 1.0, "descent_speed_mpm", "{:.0f}"),
    ],
    personas=_f3_personas,
    persona_flow=(
        ("기본 모델", "여유 시간만으로 판단", "일몰까지 남은 시간과 예상 하산 시간의 차이(여유)를 기본 결과로 사용"),
        ("개인화 모델", "개인 하산 속도 반영", "예상 하산 시간을 개인 속도로 계산하고 급감속은 보조 가중으로 조기 포착"),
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
        1: ("DTO-1 Input Panel", "오늘 해 지는 시각, 지금 속도로 내려가는 데 걸릴 시간, 걷는 속도"),
        3: ("Model Explanation Panel", "해 지기 전 여유 시간이 얼마나 남았는지, 그래서 지금 내려가라고 권할지 정한 이유를 보여 줌"),
        4: ("What-If Simulating Panel", "남은 시간이나 내려가는 속도를 직접 바꿔 보면서 하산 권고가 어떻게 달라지는지 실험"),
    },
    # [6] 지도: 대상 좌표 미제공이라 거리 반경 원으로 표기
    # descent_dist_m의 기준점이 곧 실측 들머리 POI(cate_cd 100000)임.
    #   등산로를 따라 잰 거리라 직선거리 대조로는 일치하지 않으므로 최근접으로 찍음
    map_target=MapTarget(label="하산 완료 지점", radius_column="descent_dist_m",
                         anchor_kind="trailhead", anchor_match="nearest"),
)


# ══════════════════════════════════════════════════════════
#  F2, 위험 점수 임계치 초과 → 회복 산행
# ══════════════════════════════════════════════════════════


def _f2_components(row: pd.Series) -> dict[str, float]:
    p = rulebook.params("F2")
    spec = rulebook.spec_module()
    hr_over = _clip((to_float(row.get("hr_ratio_maxhr")) - p.HR_OVER_LO) / (p.HR_OVER_HI - p.HR_OVER_LO))
    hr_z = _bio_axis(to_float(row.get("hr_z_personal")), p)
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
                ("스트레스 지수", fmt(row.get("stress_index"), 0), "기기(워치) 산출 지표 0~100. 기준 자료 없음(임시값) — 밴드 경계만 기기 UI 규격 준용"),
                ("SpO2", fmt(row.get("spo2_min_pct"), 1, "%")),
            ],
        ),
        (
            "환경",
            [
                ("체감더위", fmt(row.get("heat_index"), 1)),
                ("고도", fmt(row.get("altitude_m"), 0, " m"),
                 "기준 고도 이상에서 저산소, 기온 저하 부담 반영. "
                 + _altitude_anchor_note()),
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
    # 기여도 그래프의 축(hr_over, hr_z_norm, stress_norm, fatigue)과 동일 구성, 동일 순서
    p = rulebook.params("F2")
    c = _f2_components(row)
    return [
        {
            "feature": "hr_over",
            "title": "심박 과부하 구간",
            "desc": f"심박 부담도 {p.HR_OVER_LO:.2f}~{p.HR_OVER_HI:.2f} 구간을 0~1로 변환",
            "formula": f"(부담도 − {p.HR_OVER_LO:.2f}) ÷ {p.HR_OVER_HI - p.HR_OVER_LO:.2f}",
            "calc": f"({to_float(row.get('hr_ratio_maxhr')):.3f} − {p.HR_OVER_LO:.2f}) ÷ {p.HR_OVER_HI - p.HR_OVER_LO:.2f}",
            "value": f"{c['hr_over']:.3f}",
        },
        {
            "feature": "hr_z_norm",
            "title": "개인 심박 편차 정규화",
            "desc": "개인 기준 대비 심박 상승(표준화 점수)을 0~1로 정규화한 값",
            "formula": _bio_axis_text(p)[0],
            "calc": f"z {to_float(row.get('hr_z_personal')):.2f} 적용, {_bio_axis_text(p)[1]}",
            "value": f"{c['hr_z']:.3f}",
        },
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
    ]


def _f2_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    c = _f2_components(row)
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    advice = risk.get("advice")
    candidates: list[tuple[float, dict[str, str]]] = []
    if advice == "회복 산행 권고":
        candidates.append((0.9, {
            "reason": "복합 위험 점수가 임계를 초과해 회복 산행(강도를 낮춰 지속) 권고",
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
            "reason": f"체력 수준 {c['fit']:.2f}로 같은 복합 부하도 더 크게 보정됨 (×{c['fit_gain']:.2f})",
            "hint": "체력 보정은 y_f2_combined에 배율로 반영",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "각 축의 부하가 낮아 복합 위험이 감지되지 않는 안정적인 상태",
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
            "summary": "심박, 개인 편차, 스트레스, 피로도 4축을 합성한 점수",
            "value": f"{f2_1:.4f}",
            "rows": [
                ("공식", f"{w1['hr']:.2f}×심박 + {w1['z']:.2f}×편차 + {w1['stress']:.2f}×스트레스 + {w1['fatigue']:.2f}×피로도"),
                ("대입", f"{w1['hr']:.2f}×{c['hr_over']:.3f} + {w1['z']:.2f}×{c['hr_z']:.3f} + {w1['stress']:.2f}×{c['stress']:.3f} + {w1['fatigue']:.2f}×{c['fatigue']:.3f}"),
            ],
        },
        {
            "title": "Step 2. y_f2_combined",
            "summary": "환경(더위, 고도)을 더하고 체력으로 보정한 종합 점수",
            "value": f"{f2_2:.4f}",
            "rows": [
                ("공식", f"({w2['bio']:.2f}×bio + {w2['heat']:.2f}×더위 + {w2['alt']:.2f}×고도) × 체력 보정"),
                ("대입", f"({w2['bio']:.2f}×{f2_1:.4f} + {w2['heat']:.2f}×{c['heat']:.3f} + {w2['alt']:.2f}×{c['alt']:.3f}) × {c['fit_gain']:.3f}"),
            ],
        },
        {
            "title": "Step 3. representative",
            "summary": "두 점수 중 더 큰 값을 최종 대표 위험도로 선택",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "max(y_f2_risk, y_f2_combined)"),
                ("대입", f"max({f2_1:.4f}, {f2_2:.4f}) = {rep:.4f}"),
            ],
        },
        {
            "title": "Step 4. 등급 및 회복 산행",
            "summary": "임계 초과 시 회복 산행 안내",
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
            "interpretation": "현재 체력 수준의 보정 배율이 그대로 반영된 결과",
            "tone": "neutral",
        },
        {
            "title": "체력 낮은 사용자",
            "subtitle": "fitness_level 0.20 가정",
            "overrides": {"fitness_level": 0.20},
            "metric_value": "0.20",
            "interpretation": "체력이 낮으면 같은 복합 부하도 배율이 커져 회복 산행 권고가 빨라지는 효과",
            "tone": "low",
        },
        {
            "title": "체력 높은 사용자",
            "subtitle": "fitness_level 0.90 가정",
            "overrides": {"fitness_level": 0.90},
            "metric_value": "0.90",
            "interpretation": "체력이 높으면 종합 점수가 완화 보정되어 같은 조건도 여유 있게 해석",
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
    # DTO v1.5 5.7.1 확정 문구: F2 lv1(주의, 속도 조절), lv2(경고 이상, 회복 필요)
    if advise_on:
        f2_title, f2_message = dto5_spec.alert_phrase(
            "F2", 2 if (isinstance(level, int) and level >= 2) else 1
        )
    else:
        f2_title = dto5_spec.NO_ALERT_TITLE
        f2_message = dto5_spec.no_alert_message("F2")
    return [
        (
            "Risk",
            [
                ("representative", fmt(risk.get("representative"), 4)),
                ("risk_label", label),
                (
                    "alert_level",
                    (str(2 if level >= 2 else 1) if isinstance(level, int) and level >= 1 else "-"),
                    "alerts[].level 기준 등급 (risk.level은 v1.2에서 제거되어 일원화)",
                ),
            ],
            True,
        ),
        (
            "Recovery",
            [
                ("advice", advice, "주의 등급 이상이면 회복 산행(강도를 낮춰 지속) 안내"),
                (
                    "nearest_shelter",
                    "POI 연계 대기",
                    "규격 5.6 확정: F2 = risk + nearest_shelter\n"
                    "poi_id, name, lat, lon, distance_m, est_min 구조로 제공 예정",
                ),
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
                ("제목", f2_title),
                ("메시지", f2_message),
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
        "임계 초과 시 회복 산행(강도를 낮춰 지속)을 안내하며, 스트레스 지수는 기기 산출 지표(기준 자료 없음, 임시값)입니다."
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
        ("기본 모델", "모든 사용자에게 같은 복합 점수 적용", "4축 복합 점수와 환경 보정을 기본 결과로 사용"),
        ("개인화 모델", "체력 수준 보정 반영", "같은 복합 부하도 개인 체력에 따라 회복 산행 권고 시점이 달라지는 구성"),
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
        1: ("DTO-1 Input Panel", "이 사람의 심박과 피로, 기온 같은 주변 환경, 평소 체력"),
        3: ("Model Explanation Panel", "여러 부담이 겹친 정도와, 그래서 쉬어 가거나 가볍게 걸으라고 권할지 정한 이유를 보여 줌"),
    },
    # [6] 지도: 대상 좌표 미제공이라 거리 반경 원으로 표기
    # 규격 5.6 F2 = risk + nearest_shelter. 쉼터 정박점(shelter_poi.json)이 있으면
    #   좌표가 실값이라 원 대신 지점으로 찍음
    map_target=MapTarget(label="추천 쉼터 (nearest_shelter)",
                        point_source="shelter",
                        pending_note="쉼터 기준 자료(shelter_poi.json)이 없어 지점을 표시할 수 없습니다. Input의 build_shelter_poi.py를 1회 실행하면 safe_db pois 쉼터 코드 8종 실측 좌표로 채워집니다."),
)


# ══════════════════════════════════════════════════════════
#  A5, 과거 사고 다수 발생 지역 진입
# ══════════════════════════════════════════════════════════
#
# 값 출처와 상태 (2026-08-19)
#   신호 3종(dist_to_accident_cluster_m, accident_cluster_density, accident_severity)은
#   9차 Phase 4~6(커밋 1f2b0fb)에서 방출이 완료되어 학습셋에 부착됨
#   밀도와 심각도는 소방청 사고 31,526행을 DBSCAN(eps 100m, min_samples 10)으로
#   군집화한 439개 클러스터의 결합 분포에서 표본을 뽑은 MEASURED 값
#   클러스터 좌표는 PLACEHOLDER — 사고 데이터는 전국 좌표계, 합성 세션은 단일 산
#   좌표계라 실좌표 매핑이 별건임 (10차 Phase 3-6)
#
# 화면 문구 원칙
#   컷오프와 반경은 a5_params에서 런타임에 읽으므로 값이 확정되면 자동 추종함
#   축 발동 여부도 현재 행의 값으로 판정하므로 지형 데이터가 바뀌면 문구가 스스로 맞아짐
#   숫자를 문구에 박아 넣지 않는다


def _a5_components(row: pd.Series) -> dict[str, float]:
    p = rulebook.params("A5")
    dist = to_float(row.get("dist_to_accident_cluster_m"), default=float(p.R_CLUSTER_OUTER))
    prox = _clip(1.0 - dist / p.R_CLUSTER_OUTER)
    density = _clip(to_float(row.get("accident_cluster_density")))
    severity = _clip(to_float(row.get("accident_severity")))
    slope_deg = to_float(row.get("slope_deg"))
    slope = _clip((slope_deg - p.SLOPE_LO) / (p.SLOPE_HI - p.SLOPE_LO))
    heat = _clip((to_float(row.get("heat_index")) - p.HEAT_BASE) / p.HEAT_RANGE)
    alt = _clip((to_float(row.get("altitude_m")) - p.ALT_BASE) / p.ALT_SPAN)
    return {"dist": dist, "prox": prox, "density": density, "severity": severity,
            "slope_deg": slope_deg, "slope": slope, "heat": heat, "alt": alt}


def _a5_slope_note(row: pd.Series) -> str:
    """경사 축 발동 상태를 현재 값으로 판정 (지형 데이터 갱신 시 자동 정정)"""
    p = rulebook.params("A5")
    c = _a5_components(row)
    if c["slope"] > 0:
        return f"현재 {c['slope_deg']:.1f}도로 발동 기준 {p.SLOPE_LO:.0f}도를 넘어 기여 중"
    return f"현재 {c['slope_deg']:.1f}도로 발동 기준 {p.SLOPE_LO:.0f}도 미만이라 기여 0"


def _a5_input_groups(row: pd.Series) -> list[tuple[str, list[tuple]]]:
    p = rulebook.params("A5")
    return [
        ("사용자 정보", user_info_items(row)),
        (
            "사고 클러스터",
            [
                ("클러스터 거리", fmt(row.get("dist_to_accident_cluster_m"), 1, " m"),
                 f"군집 소속 사고 지점까지 최근접 거리. {p.R_CLUSTER_OUTER:.0f}m 밖은 0으로 게이팅"),
                ("사고 밀도", fmt(row.get("accident_cluster_density"), 2),
                 "군집 사고 건수를 log 정규화한 0~1 값 (하한 10건, 상한 크기 p99)"),
                ("사고 심각도", fmt(row.get("accident_severity"), 2),
                 "군집 내 사고 유형 가중 평균 0~1 (실족추락 1.00 / 조난 0.70 / 환경성 0.55 / 기타 0.40)"),
            ],
        ),
        (
            "지형",
            [
                ("구간 경사", fmt(row.get("slope_deg"), 1, "도"), _a5_slope_note(row)),
                ("현재 고도", fmt(row.get("altitude_m"), 0, " m"),
                 _altitude_anchor_note()),
            ],
        ),
        (
            "환경",
            [
                ("체감 온도", fmt(row.get("heat_index"), 1, "도"),
                 f"{p.HEAT_BASE:.0f}도부터 {p.HEAT_RANGE:.0f}도 범위로 정규화"),
            ],
        ),
    ]


def _a5_feature_cards(row: pd.Series) -> list[dict[str, str]]:
    p = rulebook.params("A5")
    c = _a5_components(row)
    return [
        {
            "feature": "proximity",
            "title": "사고 클러스터 근접도",
            "desc": f"군집 소속 사고 지점 {p.R_CLUSTER_OUTER:.0f}m 반경 기준 정규화 근접도",
            "formula": f"1 − 거리 ÷ {p.R_CLUSTER_OUTER:.0f}m",
            "calc": f"1 − {c['dist']:.0f} ÷ {p.R_CLUSTER_OUTER:.0f}",
            "value": f"{c['prox']:.3f}",
        },
        {
            "feature": "accident_cluster_density",
            "title": "사고 밀도",
            "desc": "군집 사고 건수 log 정규화. 사고 31,526행에서 유도한 439개 클러스터 실측 분포",
            "formula": "log 정규화 값을 그대로 사용 (0~1 범위 제한)",
            "calc": f"{to_float(row.get('accident_cluster_density')):.2f} 그대로 사용",
            "value": f"{c['density']:.3f}",
        },
        {
            "feature": "slope",
            "title": "구간 경사",
            "desc": f"{p.SLOPE_LO:.0f}도부터 {p.SLOPE_HI:.0f}도 구간으로 정규화. {_a5_slope_note(row)}",
            "formula": f"(경사 − {p.SLOPE_LO:.0f}) ÷ ({p.SLOPE_HI:.0f} − {p.SLOPE_LO:.0f})",
            "calc": f"({c['slope_deg']:.1f} − {p.SLOPE_LO:.0f}) ÷ {p.SLOPE_HI - p.SLOPE_LO:.0f}",
            "value": f"{c['slope']:.3f}",
        },
        {
            "feature": "accident_severity",
            "title": "사고 심각도",
            "desc": "군집 내 사고 유형 가중 평균. 실족추락 1.00 / 조난 0.70 / 환경성 0.55 / 기타 0.40",
            "formula": "유형 가중 평균 값을 그대로 사용 (0~1 범위 제한)",
            "calc": f"{to_float(row.get('accident_severity')):.2f} 그대로 사용",
            "value": f"{c['severity']:.3f}",
        },
    ]


def _a5_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("A5")
    c = _a5_components(row)
    candidates: list[tuple[float, dict[str, str]]] = []
    if c["dist"] <= p.R_CLUSTER_INNER:
        candidates.append((1.0, {
            "reason": f"사고 다발 지점 {c['dist']:.0f}m — 경고 거리 {p.R_CLUSTER_INNER:.0f}m 안이라 점수와 상관없이 경고 이상으로 판정",
            "hint": "경고 거리 안에 들어오면 무조건 경고 이상 (미리 알리기 위한 고정 규칙)",
        }))
    if c["prox"] > 0:
        candidates.append((c["prox"], {
            "reason": f"과거 사고가 몰린 지점까지 {c['dist']:.0f}m로 반경({p.R_CLUSTER_OUTER:.0f}m) 안",
            "hint": "가까울수록 proximity 항이 커져 점수가 상승",
        }))
    if c["density"] > 0.3:
        candidates.append((c["density"], {
            "reason": f"이 구역 사고 밀도 {c['density']:.2f}로 높은 편",
            "hint": "사고 31,526행 군집화로 유도한 실측 밀도",
        }))
    if c["severity"] > 0.4:
        candidates.append((c["severity"], {
            "reason": f"이 구역 사고 유형의 심각도 {c['severity']:.2f}",
            "hint": "실족추락 계열 비중이 높으면 심각도가 올라감",
        }))
    if c["slope"] > 0:
        candidates.append((c["slope"], {
            "reason": f"구간 경사 {c['slope_deg']:.1f}도로 발동 기준({p.SLOPE_LO:.0f}도) 초과",
            "hint": "경사가 급하면 같은 지점에서도 사고 위험이 커짐",
        }))
    if c["heat"] > 0.3:
        candidates.append((c["heat"], {
            "reason": f"체감 온도 {to_float(row.get('heat_index')):.1f}도로 환경 부담 있음",
            "hint": f"{p.HEAT_BASE:.0f}도 기준 환경 항으로 종합 점수에 반영",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "현재 시점은 사고 다발 구역 관련 위험 신호가 감지되지 않은 상태",
            "hint": f"사고 클러스터 반경 {p.R_CLUSTER_OUTER:.0f}m 밖에 있는 상태",
        }))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [item for _score, item in candidates[:5]]


def _a5_steps(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("A5")
    c = _a5_components(row)
    scores = _scores_of(dto5)
    a5_1 = to_float(scores.get("y_a5_1"))
    a5_2 = to_float(scores.get("y_a5_2"))
    rep = _rep_of(dto5)
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    w1, w2 = p.W_A5_1, p.W_A5_2
    return [
        {
            "title": "Step 1. y_a5_1",
            "summary": "근접도, 사고 밀도, 경사, 심각도를 합성한 사고 구역 위험 점수",
            "value": f"{a5_1:.4f}",
            "rows": [
                ("공식", f"{w1['proximity']:.2f}×근접 + {w1['density']:.2f}×밀도 + {w1['slope']:.2f}×경사 + {w1['severity']:.2f}×심각도"),
                ("대입", f"{w1['proximity']:.2f}×{c['prox']:.3f} + {w1['density']:.2f}×{c['density']:.3f} + {w1['slope']:.2f}×{c['slope']:.3f} + {w1['severity']:.2f}×{c['severity']:.3f}"),
            ],
        },
        {
            "title": "Step 2. y_a5_2",
            "summary": "구역 점수에 환경과 고도 부담을 더한 종합 점수",
            "value": f"{a5_2:.4f}",
            "rows": [
                ("공식", f"{w2['a5_1']:.2f}×a5_1 + {w2['env']:.2f}×환경 + {w2['alt']:.2f}×고도"),
                ("대입", f"{w2['a5_1']:.2f}×{a5_1:.4f} + {w2['env']:.2f}×{c['heat']:.3f} + {w2['alt']:.2f}×{c['alt']:.3f}"),
            ],
        },
        {
            "title": "Step 3. representative",
            "summary": "두 점수 중 더 큰 값을 최종 대표 위험도로 선택",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "max(y_a5_1, y_a5_2)"),
                ("대입", f"max({a5_1:.4f}, {a5_2:.4f}) = {rep:.4f}"),
            ],
        },
        {
            "title": "Step 4. 등급 및 하드 룰",
            "summary": "점수로 단계를 정한 뒤, 경고 거리 고정 규칙을 우선 적용",
            "value": str(risk.get("label", "-")),
            "rows": [
                ("컷오프", f"주의 {p.CUT_CAUTION:.2f} / 경고 {p.CUT_WARNING:.2f} / 위험 {p.CUT_DANGER:.2f} (역산 전 잠정값)"),
                ("하드 룰", f"사고 지점 {p.R_CLUSTER_INNER:.0f}m 진입 → 경고 이상\n현재 거리 {c['dist']:.0f}m"),
            ],
        },
    ]


def _a5_contributions(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("A5")
    c = _a5_components(row)
    scores = _scores_of(dto5)
    return [
        {
            "title": f"y_a5_1 기여도 분해 ({to_float(scores.get('y_a5_1')):.4f})",
            "subtitle": "사고 다발 구역 자체의 위험입니다. 근접도, 사고 밀도, 경사, 심각도로 구성됩니다.",
            "items": [
                ("사고 지점 근접도", p.W_A5_1["proximity"], c["prox"], "green"),
                ("사고 밀도", p.W_A5_1["density"], c["density"], ""),
                ("구간 경사", p.W_A5_1["slope"], c["slope"], "amber"),
                ("사고 심각도", p.W_A5_1["severity"], c["severity"], "gray"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": f"a5_params W_A5_1 ({p.A5_PARAM_VERSION})",
        },
        {
            "title": f"y_a5_2 기여도 분해 ({to_float(scores.get('y_a5_2')):.4f})",
            "subtitle": "구역 점수에 환경 부담과 고도를 더한 종합 점수입니다.",
            "items": [
                ("구역 (y_a5_1)", p.W_A5_2["a5_1"], to_float(scores.get("y_a5_1")), "green"),
                ("환경 (체감 온도)", p.W_A5_2["env"], c["heat"], ""),
                ("고도", p.W_A5_2["alt"], c["alt"], "gray"),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": f"a5_params W_A5_2 ({p.W_A5_2['a5_1']:.2f}, {p.W_A5_2['env']:.2f}, {p.W_A5_2['alt']:.2f})",
        },
    ]


def _a5_personas(row: pd.Series) -> list[dict[str, Any]]:
    p = rulebook.params("A5")
    current = to_float(row.get("accident_severity"))
    return [
        {
            "title": "현재 구역",
            "subtitle": "세션 구역의 사고 심각도 그대로 판정",
            "overrides": {},
            "metric_value": f"{current:.2f}",
            "interpretation": "현재 구역의 사고 유형 가중 평균이 심각도 항에 그대로 반영된 결과",
            "tone": "neutral",
        },
        {
            "title": "경상 위주 구역",
            "subtitle": "accident_severity 0.40 가정",
            "overrides": {"accident_severity": 0.40},
            "metric_value": "0.40",
            "interpretation": "기타 유형 위주 구역이면 심각도 기여가 낮아 근접도와 밀도로만 판정",
            "tone": "low",
        },
        {
            "title": "실족추락 다발 구역",
            "subtitle": "accident_severity 1.00 가정",
            "overrides": {"accident_severity": 1.00},
            "metric_value": "1.00",
            "interpretation": f"같은 거리라도 심각도가 최대면 가중 {p.W_A5_1['severity']:.2f}만큼 점수가 올라 등급 전환이 빨라지는 효과",
            "tone": "high",
        },
    ]


def _a5_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    label = str(risk.get("label", "-"))
    # DTO v1.5 5.7 확정 문구: A5 accident_hotspot
    #   발동 기준을 숫자로 박지 않고 문구 테이블에 해당 레벨 문구가 있는지로 판정한다
    #   A5는 "사고 위험 지역 접근 시 사전 경고"가 통과 기준이라 주의(1)부터 알림이 나간다
    level_int = int(level) if isinstance(level, int) else 0
    phrase = dto5_spec.alert_phrase("A5", min(level_int, 3)) if level_int >= 1 else None
    alert_on = phrase is not None
    if alert_on:
        a5_title, a5_message = phrase
    else:
        a5_title = dto5_spec.NO_ALERT_TITLE
        a5_message = dto5_spec.no_alert_message("A5")
    return [
        (
            "Alert",
            [
                ("type", "A5"),
                (
                    "level",
                    str(min(level_int, 3)) if alert_on else "-",
                    "alerts[].level 기준 등급. 문구 테이블에 해당 레벨이 있으면 발동",
                ),
                ("label", label),
            ],
            True,
        ),
        (
            "Accident Cluster",
            [
                ("거리", fmt(row.get("dist_to_accident_cluster_m"), 0, " m")),
                ("사고 밀도", fmt(row.get("accident_cluster_density"), 2)),
                ("사고 심각도", fmt(row.get("accident_severity"), 2)),
                (
                    "poi_id",
                    "클러스터 실좌표 매핑 대기",
                    "규격 필드: 사고 다발 지점 식별자. 좌표계 통일 후 클러스터 중심으로 연결 예정",
                ),
            ],
            True,
        ),
        (
            "Scores",
            [
                ("y_a5_1", fmt(scores.get("y_a5_1"), 4), "사고 구역 위험 점수"),
                ("y_a5_2", fmt(scores.get("y_a5_2"), 4), "환경 및 고도 보정 종합 점수"),
                ("representative", fmt(risk.get("representative"), 4)),
            ],
            True,
        ),
        (
            "Message",
            [
                ("제목", a5_title),
                ("메시지", a5_message),
            ],
            False,
        ),
    ]


def _a5_story(row: pd.Series) -> dict[str, Any]:
    p = rulebook.params("A5")
    c = _a5_components(row)
    result = rulebook.judge("A5", row)
    inside = c["dist"] <= p.R_CLUSTER_OUTER
    headline = (
        f'과거 사고 다발 지점 <span class="story-hl">{c["dist"]:.0f}m</span> 앞'
        if inside else
        f'사고 다발 지점에서 <span class="story-hl">{c["dist"]:.0f}m</span> 밖'
    )
    density_text = "높은" if c["density"] >= 0.5 else ("보통인" if c["density"] >= 0.25 else "낮은")
    items = [
        (f'군집 소속 사고 지점까지 거리 <b>{c["dist"]:.0f}m</b>, 이 구역 사고 밀도 <b>{c["density"]:.2f}</b> ({density_text} 편)', False),
        (f'사고 유형 가중 평균(심각도)은 <b>{c["severity"]:.2f}</b>, 구간 경사는 <b>{c["slope_deg"]:.1f}도</b>', False),
        (f'거리만 보지 않고 <b>얼마나 몰려 있고 얼마나 큰 사고였는지</b>를 함께 판단 ({_a5_slope_note(row)})', True),
    ]
    shares = story_shares([
        ("proximity", p.W_A5_1["proximity"], c["prox"]),
        ("accident_cluster_density", p.W_A5_1["density"], c["density"]),
        ("slope", p.W_A5_1["slope"], c["slope"]),
        ("accident_severity", p.W_A5_1["severity"], c["severity"]),
    ])
    top_name, top_share = max(shares, key=lambda item: item[1])
    conclusion = (
        f'가장 큰 몫은 {top_name}({top_share * 100:.0f}%) → 위험 점수 <b>{result["representative"]:.4f}</b>'
        if inside else
        f'사고 클러스터 반경 밖이라 활성 위험 신호 없음, 위험 점수 <b>{result["representative"]:.4f}</b>'
    )
    return {
        "headline": headline, "items": items, "shares": shares,
        "score_name": "위험 점수",
        "conclusion": conclusion,
        "extra": f'사고 지점 <b>{p.R_CLUSTER_INNER:.0f}m</b> 안으로 들어서면 점수와 무관하게 경고 이상으로 판정 (안전 우선 고정 규칙)',
        "badge": _badge(row), "label": result["label"],
    }


A5_VIEW = ScenarioView(
    scenario_id="A5",
    eyebrow="A5 SCENARIO DASHBOARD",
    title="A5 시나리오: 과거 사고 다수 발생 지역 진입",
    summary_html=(
        "소방청 사고 기록을 군집화한 사고 다발 지점 근접도, 사고 밀도, 심각도, 구간 경사를 분 단위로 분석합니다.<br/>"
        "체감 온도와 고도 부담은 종합 점수 보정으로 반영합니다.<br/>"
        "사고 밀도와 심각도는 사고 31,526행에서 유도한 실측 분포이며, "
        "등급 컷오프와 클러스터 좌표는 확정 전이라 잠정값입니다."
    ),
    grade_name="위험 등급",
    stages=[
        ("y_a5_1", "사고 다발 구역 자체의 위험 점수"),
        ("y_a5_2", "환경과 고도 부담을 더한 종합 점수"),
    ],
    rep_description="두 점수 중 더 큰 값을 대표 위험도로 사용",
    label_tone_index={"정상": 0, "주의": 1, "경고": 2, "위험": 3},
    input_groups=_a5_input_groups,
    timeseries_tabs=[
        ("사고 지점 거리", [("dist_to_accident_cluster_m", "사고 지점 거리(m)")]),
        ("사고 밀도와 심각도", [("accident_cluster_density", "사고 밀도"),
                        ("accident_severity", "사고 심각도")]),
        ("구간 경사", [("slope_deg", "구간 경사(도)")]),
    ],
    feature_description=(
        'A5는 "과거에 사고가 몰린 곳을 실제로 지나고 있는가"를 판단합니다. '
        "그래서 좌표 원본값이 아니라 반경 대비 근접도, 군집 밀도, 유형 가중 심각도로 변환합니다."
    ),
    feature_cards=_a5_feature_cards,
    build_reasons=_a5_reasons,
    steps=_a5_steps,
    contributions=_a5_contributions,
    whatif_metrics=[
        WhatIfMetric("사고지점거리", "m", (0.0, 600.0), 5.0, "dist_to_accident_cluster_m", "{:.0f}"),
        WhatIfMetric("사고밀도", "", (0.0, 1.0), 0.05, "accident_cluster_density", "{:.2f}"),
        WhatIfMetric("사고심각도", "", (0.0, 1.0), 0.05, "accident_severity", "{:.2f}"),
        WhatIfMetric("구간경사", "도", (0.0, 60.0), 1.0, "slope_deg", "{:.0f}"),
    ],
    personas=_a5_personas,
    persona_flow=(
        ("기본 모델", "사고 구역 정보만으로 판단", "근접도, 사고 밀도, 경사, 심각도 기반 구역 점수를 기본 결과로 사용"),
        ("개인화 모델", "구역 심각도 반영", "같은 거리라도 그 구역에서 어떤 유형의 사고가 있었는지에 따라 점수가 달라지는 구성"),
    ),
    persona_metric_label="사고 심각도",
    dto5_quads=_a5_dto5_quads,
    save_signal_columns=[
        "dist_to_accident_cluster_m", "accident_cluster_density", "accident_severity",
        "slope_deg", "heat_index", "altitude_m",
    ],
    summary_columns=[
        "source", "minute_idx", "dist_to_accident_cluster_m", "accident_cluster_density",
        "risk_representative", "risk_label",
    ],
    banner_texts={
        1: ("DTO-1 Input Panel", "과거에 사고가 몰렸던 곳까지의 거리, 그곳의 사고 횟수와 경사, 날씨"),
        3: ("Model Explanation Panel", "사고가 몰렸던 곳까지의 거리와 그곳의 사고 횟수 중 무엇 때문에 경고 단계가 정해졌는지 보여 줌"),
    },
    # [6] 지도: 실측 클러스터 중심(accident_cluster_anchor.json)과 거리 대조로 실제 지점 표기,
    #     실패 시 반경 원 대체
    map_target=MapTarget(label="과거 사고 다발 지점", radius_column="dist_to_accident_cluster_m",
                         anchor_kind="cluster"),
)


# ══════════════════════════════════════════════════════════
#  E2, 기상 급변 + 상태 이상
# ══════════════════════════════════════════════════════════
#
# 값 출처와 상태 (2026-08-24)
#   기상 축은 기상청 특보 발령 기준(강풍 14/21, 순간풍속 20/26, 호우 20/30 mm/h,
#   한파 -12/-15, 폭염 33/35)에서 유도한 OFFICIAL_DERIVED 값이며, 요소별 위험을
#   주의보 0.5, 경보 1.0으로 두고 결합은 최댓값을 씀 (특보는 요소 하나만 넘어도 발령)
#   정상 기상 대역은 소방청 산악사고 31,526건의 동반 관측에서 유도한 MEASURED 값
#   낙뢰는 기상청 낙뢰연보 2023~2025의 시군구별 단위면적당 횟수로 정박
#
# 화면 문구 원칙
#   E2의 고유점은 "동시성"임. 곱 게이트라 한 축만 포화되어도 0이 되므로
#   단일 축 단독 발동이 산술적으로 불가능함을 화면이 드러내야 함.
#   그리고 사고 상관의 실측 근거는 없음 — 이 축은 기상 자체의 위험도를 재는 것이며
#   "산악사고는 평범한 날씨에 일어난다"(WS p99 6.6 m/s)가 유효한 유보 사항임


def _e2_components(row: pd.Series) -> dict[str, float]:
    """E2 두 축의 정규화값. scenario_spec._e2_scores와 동일식

    사용자 이상 축의 임계와 정규화 상한은 E2가 e1_params를 그대로 재사용하므로
    여기서도 두 params를 함께 참조함 (상수 복사 금지)
    """
    p = rulebook.params("E2")
    ep = rulebook.params("E1")
    hr = _bio_axis(to_float(row.get("hr_z_personal")), ep)
    nomot = _clip(to_float(row.get("no_motion_dur_min")) / ep.NO_MOTION_REF_MIN)
    user = _clip(p.W_E2_USER["hr"] * hr + p.W_E2_USER["no_motion"] * nomot)
    wxr = _clip(to_float(row.get("weather_risk_score")))
    wxd = _clip(to_float(row.get("weather_deterioration_dur_min")) / p.WX_DETERIOR_REF_MIN)
    weather = _clip(p.W_E2_WEATHER["risk"] * wxr + p.W_E2_WEATHER["duration"] * wxd)
    joint = _clip(math.sqrt(user * weather))
    weather_on = 1.0 if wxr >= p.WX_RISK_THRESHOLD else 0.0
    user_on = 1.0 if (to_float(row.get("hr_z_personal")) >= ep.HR_Z_THRESHOLD
                      or to_float(row.get("no_motion_dur_min")) >= ep.NO_MOTION_MIN_THRESHOLD) else 0.0
    return {"hr": hr, "nomot": nomot, "user": user,
            "wxr": wxr, "wxd": wxd, "weather": weather, "joint": joint,
            "gate": weather_on + user_on,
            "lightning": 1.0 if to_float(row.get("lightning_flag")) > 0 else 0.0}


def _e2_advisory_text() -> str:
    """기상 요소별 주의보와 경보 기준 한 줄 (params KMA_THRESHOLDS에서 생성)"""
    p = rulebook.params("E2")
    table = getattr(p, "KMA_THRESHOLDS", None)
    if not table:
        return "기상청 특보 발령 기준"
    names = {"wind_ms": "풍속", "wind_inst_ms": "순간풍속", "rain_mm_h": "1시간 강수",
             "temp_low_c": "최저기온", "temp_high_c": "최고기온"}
    units = {"wind_ms": " m/s", "wind_inst_ms": " m/s", "rain_mm_h": " mm",
             "temp_low_c": "℃", "temp_high_c": "℃"}
    parts = []
    for key, (advisory, warning, _direction) in table.items():
        label = names.get(key, key)
        unit = units.get(key, "")
        parts.append(f"{label} {advisory:g}/{warning:g}{unit}")
    return ", ".join(parts)


def _e2_input_groups(row: pd.Series) -> list[tuple[str, list[tuple]]]:
    p = rulebook.params("E2")
    ep = rulebook.params("E1")
    return [
        ("사용자 정보", user_info_items(row)),
        (
            "기상",
            [
                ("기상 위험도", fmt(row.get("weather_risk_score"), 3),
                 "기상청 특보 발령 기준으로 환산한 0~1 위험도. 주의보 0.5, 경보 1.0이며\n"
                 f"요소별 기준: {_e2_advisory_text()}\n"
                 "결합은 최댓값 (특보는 요소 하나만 넘어도 발령)"),
                ("악화 지속", fmt(row.get("weather_deterioration_dur_min"), 0, "분"),
                 f"기상 위험도가 주의보 수준({p.WX_RISK_THRESHOLD:.2f}) 이상으로 유지된 시간"),
                ("낙뢰 감지", "감지" if to_float(row.get("lightning_flag")) > 0 else "없음",
                 "WMO weather_code 95, 96, 99 = 뇌우.\n"
                 "낙뢰는 연속 점수에 넣지 않고 하드룰 전용 (같은 사실의 이중 계산 방지)"),
            ],
        ),
        (
            "사용자 이상",
            [
                ("개인 심박 편차", fmt(row.get("hr_z_personal"), 2),
                 f"개인 기준 대비 심박 상승(표준화 점수). 이상 판정 임계 {ep.HR_Z_THRESHOLD:.2f}"),
                ("무움직임 지속", fmt(row.get("no_motion_dur_min"), 1, "분"),
                 f"이상 판정 임계 {ep.NO_MOTION_MIN_THRESHOLD:.1f}분"),
            ],
        ),
        (
            "시각",
            [
                ("현재 시각", fmt(row.get("hour_of_day"), 0, "시")),
            ],
        ),
    ]


def _e2_feature_cards(row: pd.Series) -> list[dict[str, str]]:
    # 기여도 그래프의 축(hr_z_norm, no_motion_norm, weather_risk, weather_dur)과 동일 구성
    p = rulebook.params("E2")
    ep = rulebook.params("E1")
    c = _e2_components(row)
    formula_text, base_note = _bio_axis_text(ep)
    return [
        {
            "feature": "weather_risk",
            "title": "기상 특보 위험도",
            "desc": "요소별로 주의보 미만 0, 주의보 0.5, 경보 이상 1.0으로 환산한 뒤 최댓값을 취한 값",
            "formula": "max(요소별 위험) — 합이 아님",
            "calc": f"기상 위험도 {c['wxr']:.3f} (상류에서 결합 완료)",
            "value": f"{c['wxr']:.3f}",
        },
        {
            "feature": "weather_dur",
            "title": "악화 지속 정규화",
            "desc": f"주의보 수준 이상이 유지된 시간을 {p.WX_DETERIOR_REF_MIN:.0f}분에서 포화하도록 정규화",
            "formula": f"지속(분) ÷ {p.WX_DETERIOR_REF_MIN:.0f}",
            "calc": f"{to_float(row.get('weather_deterioration_dur_min')):.0f} ÷ {p.WX_DETERIOR_REF_MIN:.0f}",
            "value": f"{c['wxd']:.3f}",
        },
        {
            "feature": "hr_z_norm",
            "title": "개인 심박 편차 정규화",
            "desc": "개인 기준 대비 심박 상승(표준화 점수)을 0~1로 정규화한 값",
            "formula": formula_text,
            "calc": f"z {to_float(row.get('hr_z_personal')):.2f} 적용"
                    + (f", {base_note}" if base_note else ""),
            "value": f"{c['hr']:.3f}",
        },
        {
            "feature": "no_motion_norm",
            "title": "무움직임 정규화",
            "desc": f"무움직임 지속 시간을 {ep.NO_MOTION_REF_MIN:.0f}분에서 포화하도록 정규화",
            "formula": f"무움직임(분) ÷ {ep.NO_MOTION_REF_MIN:.0f}",
            "calc": f"{to_float(row.get('no_motion_dur_min')):.1f} ÷ {ep.NO_MOTION_REF_MIN:.0f}",
            "value": f"{c['nomot']:.3f}",
        },
    ]


def _e2_reasons(row: pd.Series, dto5: dict) -> list[dict[str, str]]:
    p = rulebook.params("E2")
    c = _e2_components(row)
    candidates: list[tuple[float, dict[str, str]]] = []
    if c["lightning"] > 0:
        candidates.append((1.0, {
            "reason": "낙뢰가 감지되어 생체 상태와 무관하게 하산 권고 등급으로 올렸습니다.",
            "hint": "능선 체류 자체가 치명적이라 동시성 게이트를 우회하는 하드룰",
        }))
    if c["gate"] >= p.MIN_AXES_FOR_ECALL:
        candidates.append((0.95, {
            "reason": "기상 급변과 사용자 이상이 동시에 성립해 E-Call 조건이 발동했습니다.",
            "hint": f"두 축이 함께 켜지는 것이 통과 기준 (현재 발동 축 {c['gate']:.0f}개)",
        }))
    if c["wxr"] >= p.WX_RISK_THRESHOLD:
        candidates.append((0.8, {
            "reason": f"기상 위험도 {c['wxr']:.2f}로 기상청 주의보 발령 수준을 넘었습니다.",
            "hint": f"컷 {p.WX_RISK_THRESHOLD:.2f}가 곧 주의보 발령 수준",
        }))
    elif c["wxr"] > 0:
        candidates.append((0.4, {
            "reason": f"기상 위험도 {c['wxr']:.2f}로 주의보 수준에는 미달합니다.",
            "hint": "주의보 미만은 0에 가깝게 두어 평범한 날씨를 위험으로 올리지 않음",
        }))
    if c["wxd"] > 0.1:
        candidates.append((0.5, {
            "reason": f"기상 악화가 {to_float(row.get('weather_deterioration_dur_min')):.0f}분 이어지고 있습니다.",
            "hint": f"지속 항 가중 {p.W_E2_WEATHER['duration']:.2f}로 기상 축에 반영",
        }))
    if c["user"] > 0.15:
        candidates.append((0.6, {
            "reason": f"사용자 이상 축이 {c['user']:.2f}입니다 (심박 편차 {c['hr']:.2f}, 무움직임 {c['nomot']:.2f}).",
            "hint": "충격과 응답 신호는 쓰지 않음 — E1의 하위 조건부가 아니기 때문",
        }))
    if c["user"] <= 0.0 or c["weather"] <= 0.0:
        empty_axis = "사용자 이상" if c["user"] <= 0.0 else "기상"
        candidates.append((0.3, {
            "reason": f"{empty_axis} 축이 0이라 동시성 점수도 0입니다.",
            "hint": "곱 게이트이므로 한 축이 0이면 다른 축이 포화여도 발동하지 않음",
        }))
    if not candidates:
        candidates.append((0.1, {
            "reason": "기상과 생체 모두 정상 대역이라 복합 위험이 감지되지 않는 상태",
            "hint": "E2는 두 축이 동시에 켜지는 순간만 감지",
        }))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [item for _score, item in candidates[:5]]


def _e2_steps(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("E2")
    ep = rulebook.params("E1")
    c = _e2_components(row)
    scores = _scores_of(dto5)
    ee1 = to_float(scores.get("y_ee1"))
    ee2 = to_float(scores.get("y_ee2"))
    rep = _rep_of(dto5)
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    wu, ww = p.W_E2_USER, p.W_E2_WEATHER
    return [
        {
            "title": "Step 1. y_ee1 사용자 이상 축",
            "summary": "개인 심박 편차와 무움직임을 합성한 점수",
            "value": f"{ee1:.4f}",
            "rows": [
                ("공식", f"{wu['hr']:.2f}×심박 편차 + {wu['no_motion']:.2f}×무움직임"),
                ("대입", f"{wu['hr']:.2f}×{c['hr']:.3f} + {wu['no_motion']:.2f}×{c['nomot']:.3f}"),
                ("가중 유도", "E1의 충격 항을 제거하고 재정규화한 값 (임의 배분이 아님)"),
            ],
        },
        {
            "title": "Step 2. y_ee2 기상 축",
            "summary": "특보 기준 위험도와 악화 지속을 합성한 점수",
            "value": f"{ee2:.4f}",
            "rows": [
                ("공식", f"{ww['risk']:.2f}×특보 위험도 + {ww['duration']:.2f}×악화 지속"),
                ("대입", f"{ww['risk']:.2f}×{c['wxr']:.3f} + {ww['duration']:.2f}×{c['wxd']:.3f}"),
                ("기준", f"주의보 0.5, 경보 1.0 ({_e2_advisory_text()})"),
            ],
        },
        {
            "title": "Step 3. y_ee_joint 동시성 결합",
            "summary": "두 축의 기하평균. 한 축이 0이면 결과도 0",
            "value": f"{rep:.4f}",
            "rows": [
                ("공식", "sqrt(사용자 이상 × 기상)"),
                ("대입", f"sqrt({ee1:.4f} × {ee2:.4f}) = {rep:.4f}"),
                ("이유", "가중합은 한 축만 포화되어도 발동하므로 동시성 요건을 못 만족함.\n"
                         "곱이면 단일 축 단독 발동이 산술적으로 불가능함"),
            ],
        },
        {
            "title": "Step 4. 등급과 하드룰",
            "summary": "컷오프 판정 뒤 낙뢰와 2축 동시 하드룰을 적용",
            "value": str(risk.get("label", "-")),
            "rows": [
                ("컷오프", f"{p.ESCALATION_LABEL[1]} {p.CUT_L1:.2f} / "
                          f"{p.ESCALATION_LABEL[2]} {p.CUT_L2:.2f} / "
                          f"{p.ESCALATION_LABEL[3]} {p.CUT_L3:.2f}"),
                ("낙뢰 하드룰", f"감지되면 {p.ESCALATION_LABEL[2]} 이상 (현재 "
                              f"{'감지' if c['lightning'] > 0 else '없음'})"),
                ("2축 동시 하드룰",
                 f"기상 위험도 {p.WX_RISK_THRESHOLD:.2f} 이상 AND "
                 f"(심박 편차 {ep.HR_Z_THRESHOLD:.2f} 이상 또는 무움직임 "
                 f"{ep.NO_MOTION_MIN_THRESHOLD:.1f}분 이상)\n"
                 f"→ {p.ESCALATION_LABEL[3]} (현재 발동 축 {c['gate']:.0f} / "
                 f"{p.MIN_AXES_FOR_ECALL}개 필요)"),
            ],
        },
    ]


def _e2_contributions(row: pd.Series, dto5: dict) -> list[dict[str, Any]]:
    p = rulebook.params("E2")
    c = _e2_components(row)
    scores = _scores_of(dto5)
    return [
        {
            "title": f"y_ee1 사용자 이상 축 분해 ({to_float(scores.get('y_ee1')):.4f})",
            "subtitle": "심박 편차와 무움직임 두 축입니다. E1의 충격 항을 제거하고 재정규화한 가중입니다.",
            "items": [
                ("개인 심박 편차", p.W_E2_USER["hr"], c["hr"], "green"),
                ("무움직임", p.W_E2_USER["no_motion"], c["nomot"], ""),
            ],
            "bottom_label": "가중치 출처",
            "bottom_text": f"e2_params W_E2_USER ({p.E2_PARAM_VERSION}, E1 가중에서 유도)",
        },
        {
            "title": f"y_ee2 기상 축 분해 ({to_float(scores.get('y_ee2')):.4f})",
            "subtitle": f"특보 기준 위험도와 악화 지속입니다. 컷 {p.WX_RISK_THRESHOLD:.2f}가 곧 주의보 발령 수준입니다.",
            "items": [
                ("특보 위험도", p.W_E2_WEATHER["risk"], c["wxr"], "green"),
                ("악화 지속", p.W_E2_WEATHER["duration"], c["wxd"], "amber"),
            ],
            "bottom_label": "기준 출처",
            "bottom_text": f"기상청 특보 발령 기준 ({_e2_advisory_text()})",
        },
    ]


def _e2_personas(row: pd.Series) -> list[dict[str, Any]]:
    ep = rulebook.params("E1")
    current = to_float(row.get("hr_z_personal"))
    threshold = float(ep.HR_Z_THRESHOLD)
    return [
        {
            "title": "현재 사용자",
            "subtitle": "세션의 개인 심박 편차 그대로 판정",
            "overrides": {},
            "metric_value": f"{current:.2f}",
            "interpretation": "개인 기준 대비 현재 심박 상승이 그대로 반영된 결과",
            "tone": "neutral",
        },
        {
            "title": "개인 기준 안쪽",
            "subtitle": "심박 편차를 이상 임계 미만으로 가정",
            "overrides": {"hr_z_personal": round(threshold * 0.4, 2)},
            "metric_value": f"{threshold * 0.4:.2f}",
            "interpretation": "같은 날씨라도 생체 축이 켜지지 않으면 동시성 조건이 성립하지 않는 구성",
            "tone": "low",
        },
        {
            "title": "개인 기준 초과",
            "subtitle": "심박 편차를 이상 임계 이상으로 가정",
            "overrides": {"hr_z_personal": round(threshold * 1.2, 2)},
            "metric_value": f"{threshold * 1.2:.2f}",
            "interpretation": "같은 날씨에서 생체 축이 켜지면 두 축 동시 성립으로 등급이 올라가는 효과",
            "tone": "high",
        },
    ]


def _e2_dto5_quads(row: pd.Series, dto5: dict) -> list[tuple[str, list[tuple], bool]]:
    p = rulebook.params("E2")
    risk = dto5.get("risk") if isinstance(dto5.get("risk"), dict) else {}
    scores = _scores_of(dto5)
    level = risk.get("level", 0)
    level_int = int(level) if isinstance(level, (int, float)) else 0
    label = str(risk.get("label", "-"))
    descent = p.DESCENT_LABEL.get(level_int, "-")
    reason = p.DESCENT_REASON if level_int >= p.DESCENT_REASON_PRIORITY_LEVEL else ""
    # 라벨 스케일 사상: y_ee_level(0~3) → DTO-5 alerts[].level(2~4)
    #   dto5_spec의 E2 문구는 2, 3, 4에만 있고 우리 등급은 0~3이므로
    #   하산 권고(2) → alert 2, E-Call(3) → alert 3으로 두고 그 아래는 알림 없음
    if level_int >= 3:
        e2_title, e2_message = dto5_spec.alert_phrase("E2", 3)
    elif level_int >= 2:
        e2_title, e2_message = dto5_spec.alert_phrase("E2", 2)
    else:
        e2_title = dto5_spec.NO_ALERT_TITLE
        e2_message = dto5_spec.no_alert_message("E2")
    return [
        (
            "Risk",
            [
                ("representative", fmt(risk.get("representative"), 4)),
                ("risk_label", label),
                ("alert_level",
                 str(min(max(level_int, 2), 4)) if level_int >= 2 else "-",
                 "alerts[].level 기준 등급. y_ee_level(0~3)을 DTO-5 알림 등급(2~4)으로 사상"),
            ],
            True,
        ),
        (
            "Descent",
            [
                ("descent_warning", descent,
                 "F3와 공용 필드. 규격 값: null / 일몰임박 / 기상급변"),
                ("reason", reason or "-",
                 f"{p.ESCALATION_LABEL[p.DESCENT_REASON_PRIORITY_LEVEL]} 등급 이상에서 "
                 f"'{p.DESCENT_REASON}'을 사유로 내보냄"),
            ],
            True,
        ),
        (
            "Scores",
            [
                ("y_ee1", fmt(scores.get("y_ee1"), 4), "사용자 이상 축 (심박 편차, 무움직임)"),
                ("y_ee2", fmt(scores.get("y_ee2"), 4), "기상 축 (특보 위험도, 악화 지속)"),
                ("y_ee_joint", fmt(scores.get("y_ee_joint"), 4), "두 축의 기하평균 (대표값)"),
            ],
            True,
        ),
        (
            "Message",
            [
                ("제목", e2_title),
                ("메시지", e2_message),
            ],
            False,
        ),
    ]


E2_VIEW = ScenarioView(
    scenario_id="E2",
    eyebrow="E2 SCENARIO DASHBOARD",
    title="E2 시나리오: 기상 급변 + 상태 이상",
    summary_html=(
        "기상청 특보 발령 기준으로 환산한 기상 위험도와 사용자 생체 이상을 분 단위로 함께 감시합니다.<br/>"
        "두 축을 곱해 결합하므로 한 축만 나빠진 경우는 발동하지 않고, 두 조건이 동시에 성립할 때만 등급이 올라갑니다.<br/>"
        "낙뢰는 생체 상태와 무관하게 하산 권고로 올리며, 기상 축은 기상 자체의 위험도로 사고 상관의 실측 근거는 아닙니다."
    ),
    grade_name="대응 단계",
    stages=[
        ("y_ee1", "심박 편차와 무움직임의 사용자 이상 축"),
        ("y_ee2", "특보 위험도와 악화 지속의 기상 축"),
    ],
    rep_description="두 축의 기하평균을 대표값으로 사용 (한 축이 0이면 0)",
    label_tone_index={"정상": 0, "기상 주의": 1, "하산 권고": 2, "E-Call 발동": 3},
    input_groups=_e2_input_groups,
    timeseries_tabs=[
        ("기상 위험도", [("weather_risk_score", "기상 위험도")]),
        ("악화 지속과 낙뢰", [("weather_deterioration_dur_min", "악화 지속(분)"),
                      ("lightning_flag", "낙뢰 감지")]),
        ("사용자 이상", [("hr_z_personal", "개인 심박 편차"),
                    ("no_motion_dur_min", "무움직임(분)")]),
    ],
    feature_description=(
        'E2는 "날씨와 몸 상태가 동시에 나빠졌는가"를 판단합니다. '
        "그래서 기상 원본값이 아니라 특보 기준 대비 위험도와 지속 시간으로 변환하고, "
        "생체는 개인 기준 대비 편차로 변환합니다."
    ),
    feature_cards=_e2_feature_cards,
    build_reasons=_e2_reasons,
    steps=_e2_steps,
    contributions=_e2_contributions,
    whatif_metrics=[
        WhatIfMetric("기상위험도", "", (0.0, 1.0), 0.05, "weather_risk_score", "{:.2f}"),
        WhatIfMetric("악화지속", "분", (0.0, 120.0), 5.0, "weather_deterioration_dur_min", "{:.0f}"),
        WhatIfMetric("심박편차", "", (0.0, 8.0), 0.1, "hr_z_personal", "{:.1f}"),
        WhatIfMetric("무움직임", "분", (0.0, 20.0), 0.5, "no_motion_dur_min", "{:.1f}"),
    ],
    personas=_e2_personas,
    persona_flow=(
        ("기본 모델", "모든 사용자에게 같은 이상 판정 적용", "특보 위험도와 생체 편차를 그대로 결합한 결과를 기본으로 사용"),
        ("개인화 모델", "개인 심박 기준 반영", "같은 날씨에서도 개인 기준 대비 심박 상승 정도에 따라 동시성 성립 시점이 달라지는 구성"),
    ),
    persona_metric_label="개인 심박 편차",
    dto5_quads=_e2_dto5_quads,
    save_signal_columns=[
        "weather_risk_score", "weather_deterioration_dur_min", "lightning_flag",
        "hr_z_personal", "no_motion_dur_min", "hour_of_day",
    ],
    summary_columns=[
        "source", "minute_idx", "weather_risk_score", "hr_z_personal",
        "risk_representative", "risk_label",
    ],
    banner_texts={
        1: ("DTO-1 Input Panel", "바람, 비, 기온 같은 날씨 변화와 이 사람의 심박, 움직임"),
        3: ("Model Explanation Panel", "날씨가 나빠진 것과 몸 상태 이상이 동시에 일어났는지, 그래서 하산을 권할지 정한 이유를 보여 줌"),
    },
    # [6] 지도: 기상은 지점 좌표가 아니라 세션 전체에 걸리는 값이라 대상 표기 없음
    # 기상 정박점(weather_extremes.json)은 관측소 번호만 담고 좌표가 없어 지점을
    #   찍을 수 없음. 좌표가 들어오면 이 자리에 관측소를 표시할 수 있음
    map_target=MapTarget(label="기상 관측 지점",
                        pending_note="기상 축은 특정 좌표가 아니라 세션 전체에 걸리는 값입니다. "
                                     "기준 자료(weather_extremes.json)에 관측소 번호는 있으나 좌표가 없어 "
                                     "지점을 찍지 못합니다. 관측소 좌표나 실시간 기상 연계가 붙으면 표시합니다."),
)


VIEWS: dict[str, ScenarioView] = {
    "A1": A1_VIEW,
    "F4": F4_VIEW,
    "A2": A2_VIEW,
    "E1": E1_VIEW,
    "F2": F2_VIEW,
    "F3": F3_VIEW,
    "A5": A5_VIEW,
    "E2": E2_VIEW,
}

# ══════════════════════════════════════════════════════════
#  [2] 하단 설명 카드 — 측정값과 판단 기준, 그리고 고정 규칙
#  (값은 rulebook.judge 재현 판정과 params 상수에서 생성)
# ══════════════════════════════════════════════════════════

from scenarios.scenario_kit import story_shares


def _badge(row: pd.Series) -> str:
    minute = to_float(row.get("minute_idx"), default=None)
    return f"규칙 기준, {minute:.0f}분차" if minute is not None else "규칙 기준"


def _a1_story(row: pd.Series) -> dict[str, Any]:
    p = rulebook.params("A1")
    c = _a1_components(row)
    result = rulebook.judge("A1", row)
    hazard = {"cliff": "낭떠러지", "rockfall": "낙석"}.get(str(row.get("hazard_type")), "위험")
    approaching = c["gate"] > 0
    inside = c["dist"] <= p.R_OUTER
    headline = (
        f'{hazard} 지점까지 <span class="story-hl">{c["dist"]:.0f}m</span>'
        + (", 접근 중" if approaching else ", 멀어지는 중")
    )
    items = [
        (f'가장 가까운 {hazard} 위험 지점까지 <b>{c["dist"]:.0f}m</b>, 위험 감시를 시작하는 경계({p.R_OUTER:.0f}m) {"안" if inside else "밖"}', False),
        (f'지정 등산로에서 벗어난 거리 <b>{to_float(row.get("off_trail_dist_m")):.0f}m</b>, 현재 지점 경사 <b>{to_float(row.get("slope_deg")):.1f}도</b>', False),
        ('거리가 같아도 멀어지는 중이면 위험이 낮으므로 <b>접근 방향</b>을 함께 판단', True),
    ]
    shares = story_shares([
        ("proximity", p.W_A1["proximity"], c["prox"]),
        ("off_trail", p.W_A1["off_trail"], c["off"]),
        ("slope_norm", p.W_A1["slope"], c["slope"]),
        ("density × age" if c["age_mode"] == "multiply" else "density",
         p.W_A1["density"], c["dens"] * c["agew_mul"]),
    ])
    top_name, top_share = max(shares, key=lambda item: item[1])
    if not approaching:
        conclusion = f'멀어지는 중이라 접근 위험을 계산하지 않아 위험 점수 <b>{result["representative"]:.4f}</b>'
    elif not inside:
        conclusion = f'관찰 거리 밖이라 지금 위험 신호 없음, 위험 점수 <b>{result["representative"]:.4f}</b>'
    else:
        conclusion = f'가장 큰 몫은 {top_name}({top_share * 100:.0f}%) → 위험 점수 <b>{result["representative"]:.4f}</b>'
    return {
        "headline": headline, "items": items, "shares": shares,
        "score_name": "위험 점수",
        "conclusion": conclusion,
        "extra": f'위험 지점 <b>{p.R_INNER:.0f}m</b> 안으로 들어서면 점수와 무관하게 위험으로 판정 (안전 우선 고정 규칙)',
        "badge": _badge(row), "label": result["label"],
    }


def _f4_story(row: pd.Series) -> dict[str, Any]:
    p = rulebook.params("F4")
    c = _f4_components(row)
    result = rulebook.judge("F4", row)
    headline = (
        f'남은 체력 <span class="story-hl">{c["cap_eff"] * 100:.0f}%</span>,'
        f' 남은 코스가 요구하는 부담 {c["demand"] * 100:.0f}%'
    )
    items = [
        (f'산행 시작 후 <b>{to_float(row.get("cumulative_min")):.0f}분</b> 경과, 쌓인 피로로 남은 체력이 {c["cap_eff"] * 100:.0f}%까지 감소', False),
        (f'남은 코스 <b>{to_float(row.get("remaining_dist_m")) / 1000:.1f}km</b>, 평균 경사 {to_float(row.get("slope_deg")):.1f}도, 코스 난이도 {c["diff"]:.2f} (0~1)', False),
        ('같은 코스도 사람마다 부담이 다르므로 <b>남은 체력 대비 코스 요구</b>로 판단', True),
    ]
    shares = story_shares([
        ("slope_norm", p.W_DEMAND["slope"], c["slope"]),
        ("remaining_norm", p.W_DEMAND["remaining"], c["remain"]),
        ("trail_difficulty", p.W_DEMAND["difficulty"], c["diff"]),
    ])
    conclusion = (
        f'코스 요구 부담 {c["demand"]:.2f}에 체력 보정 배율 {c["gain"]:.2f}을 곱해'
        f' 코스 부담 점수 <b>{result["representative"]:.4f}</b>'
    )
    return {
        "headline": headline, "items": items, "shares": shares,
        "score_name": "코스 부담 점수",
        "conclusion": conclusion,
        "extra": f'혈중산소 {p.SPO2_DANGER:.0f}% 미만이면 점수와 무관하게 하산 코스 권고 (안전 우선 고정 규칙)',
        "badge": _badge(row), "label": result["label"],
    }


def _a2_story(row: pd.Series) -> dict[str, Any]:
    p = rulebook.params("A2")
    c = _a2_components(row)
    result = rulebook.judge("A2", row)
    grade_text = "고위험" if c["grade"] >= 0.66 else ("중위험" if c["grade"] >= 0.33 else "저위험")
    hour = to_float(row.get("hour_of_day"), default=12.0)
    inside = c["dist"] <= p.R_SIGHT_OUTER
    headline = (
        f'야생동물 출몰 구역 <span class="story-hl">{c["dist"]:.0f}m</span> 앞'
        if inside else
        f'야생동물 출몰 구역에서 <span class="story-hl">{c["dist"]:.0f}m</span> 밖'
    )
    items = [
        (f'가장 최근 야생동물 출몰은 <b>{to_float(row.get("sighting_recency_h")):.0f}시간 전</b>, 그 지점까지 거리 <b>{c["dist"]:.0f}m</b>', False),
        (f'이 구역의 동물 위험 등급은 <b>{c["grade"]:.2f}</b> (0~1), {grade_text} 구역', False),
        (f'현재 {hour:.0f}시는 동물의 야간 활동성이 {"높은" if c["night"] > 0 else "낮은"} 시간대, 거리와 최근성과 시간대를 <b>함께</b> 판단', True),
    ]
    shares = story_shares([
        ("proximity", p.W_A2_1["proximity"], c["prox"]),
        ("recency", p.W_A2_1["recency"], c["recency"]),
        ("animal_risk_grade", p.W_A2_1["grade"], c["grade"]),
        ("night_weight", p.W_A2_1["night"], c["night"]),
    ])
    top_name, top_share = max(shares, key=lambda item: item[1])
    conclusion = (
        f'가장 큰 몫은 {top_name}({top_share * 100:.0f}%) → 위험 점수 <b>{result["representative"]:.4f}</b>'
        if inside else
        f'출몰 반경 밖이라 활성 위험 신호 없음, 위험 점수 <b>{result["representative"]:.4f}</b>'
    )
    return {
        "headline": headline, "items": items, "shares": shares,
        "score_name": "위험 점수",
        "conclusion": conclusion,
        "extra": f'출몰 지점 <b>{p.R_SIGHT_INNER:.0f}m</b> 안으로 들어서면 점수와 무관하게 경고 이상으로 판정 (안전 우선 고정 규칙)',
        "badge": _badge(row), "label": result["label"],
    }


def _e1_story(row: pd.Series) -> dict[str, Any]:
    p = rulebook.params("E1")
    c = _e1_components(row)
    result = rulebook.judge("E1", row)
    impact_g = to_float(row.get("impact_peak_g"))
    recency = to_float(row.get("impact_recency_min"), default=999.0)
    nomot = to_float(row.get("no_motion_dur_min"))
    noresp = to_float(row.get("no_response_dur_min"))
    if c["nsig"] > 0:
        headline = f'낙상 충격 {impact_g:.1f}g 후 움직임 없음 <span class="story-hl">{nomot:.0f}분</span>'
        first = (f'기준({p.IMPACT_G_THRESHOLD:.2f}g)을 넘는 충격 <b>{impact_g:.1f}g</b>이 {recency:.0f}분 전 감지됨', False)             if recency <= p.IMPACT_LATCH_MIN else (f'움직임 없는 상태가 기준({p.NO_MOTION_MIN_THRESHOLD:.0f}분)을 넘겨 지속', False)
        items = [
            first,
            (f'움직임 없음 <b>{nomot:.0f}분</b>, 응답 요청에 무응답 <b>{noresp:.0f}분</b> 지속', False),
            ('충격 순간보다 그 뒤의 <b>움직임 없음과 무응답</b>이 위급의 증거이므로 신호를 묶어 판단', True),
        ]
    else:
        headline = '충격, 움직임 없음, 무응답 신호 <span class="story-hl">없음</span>'
        items = [
            (f'기준({p.IMPACT_G_THRESHOLD:.2f}g)을 넘는 충격이 감지되지 않음', False),
            ('움직임과 응답이 정상 범위에서 유지', False),
            ('넘어짐은 충격 하나가 아니라 <b>이상 신호의 조합</b>으로 판단', True),
        ]
    shares = story_shares([
        ("impact_norm", p.W_ER1["impact"], c["impact"]),
        ("no_motion_norm", p.W_ER1["no_motion"], c["nomot"]),
        ("hr_z_norm", p.W_ER1["hr"], c["hr"]),
    ])
    return {
        "headline": headline, "items": items, "shares": shares,
        "score_name": "위험 점수",
        "conclusion": f'이상 신호 <b>{c["nsig"]:.0f}개</b> 동시 감지 → 위험 점수 <b>{result["representative"]:.4f}</b>',
        "extra": f'이상 신호 {p.MIN_ABNORMAL_FOR_EMERGENCY}개 이상에 무응답이 이어지면 보호자 문자, 구조 요청으로 자동 승격 (안전 우선 고정 규칙)',
        "badge": _badge(row), "label": result["label"],
    }


def _f2_story(row: pd.Series) -> dict[str, Any]:
    p = rulebook.params("F2")
    c = _f2_components(row)
    result = rulebook.judge("F2", row)
    f2_1 = to_float(result["scores"].get("y_f2_risk"))
    headline = (
        f'네 가지 부담의 합 <span class="story-hl">{f2_1:.2f}</span>,'
        ' 하나씩 보면 모두 경고 미만'
    )
    items = [
        (f'심박 과부하 {c["hr_over"]:.2f}, 스트레스 {c["stress"]:.2f}, 피로도 {c["fatigue"]:.2f} (각 0~1), 각각은 경고 수준 미만', False),
        (f'체감더위 지수 {to_float(row.get("heat_index")):.1f}과 고도 {to_float(row.get("altitude_m")):.0f}m의 환경 부담, 개인 체력 보정 배율 {c["fit_gain"]:.2f} 반영', False),
        ('하나씩 보면 눈에 띄지 않는 부담이 <b>겹치는 순간</b>을 잡는 것이 F2의 역할', True),
    ]
    shares = story_shares([
        ("hr_over", p.W_F2_1["hr"], c["hr_over"]),
        ("hr_z_norm", p.W_F2_1["z"], c["hr_z"]),
        ("stress_norm", p.W_F2_1["stress"], c["stress"]),
        ("fatigue", p.W_F2_1["fatigue"], c["fatigue"]),
    ])
    return {
        "headline": headline, "items": items, "shares": shares,
        "score_name": "복합 위험 점수",
        "conclusion": f'네 부담을 합산해 복합 위험 점수 <b>{result["representative"]:.4f}</b>',
        "extra": f'주의 등급 이상이면 회복 산행(강도를 낮춰 지속) 안내, 현재 {result.get("advice", "-")}',
        "badge": _badge(row), "label": result["label"],
    }


def _f3_story(row: pd.Series) -> dict[str, Any]:
    p = rulebook.params("F3")
    c = _f3_components(row)
    result = rulebook.judge("F3", row)
    mts = to_float(row.get("min_to_sunset"))
    edm = to_float(row.get("expected_descent_min"))
    headline = (
        f'일몰까지 {mts:.0f}분, 예상 하산 {edm:.0f}분, 남는 여유 '
        f'<span class="story-hl">{c["margin"]:.0f}분</span>'
    )
    items = [
        (f'현재 이동 속도(분당 {c["speed"]:.1f}m) 기준 예상 하산 시간 <b>{edm:.0f}분</b>', False),
        (f'일몰 전에 남겨둬야 하는 안전 여유선은 <b>{p.SAFETY_BUFFER_MIN:.0f}분</b>, 현재 여유 {c["margin"]:.0f}분으로 {"이보다 부족" if c["margin"] < p.SAFETY_BUFFER_MIN else "이상을 유지"}', False),
        ('남은 햇빛 시간과 하산 소요 시간의 경주이므로 두 시간의 <b>차이(하산 여유)</b>로 판단', True),
    ]
    shares = story_shares([
        ("m_risk", p.W_F3["margin"], c["m_risk"]),
        ("slow", p.W_F3["slow"], c["slow"]),
    ])
    return {
        "headline": headline, "items": items, "shares": shares,
        "score_name": "하산 권고 점수",
        "conclusion": f'여유가 줄수록 점수 상승 → 하산 권고 점수 <b>{result["representative"]:.4f}</b>',
        "extra": '여유가 <b>0분</b>이 되면 점수와 무관하게 즉시 하산 안내 (안전 우선 고정 규칙)',
        "badge": _badge(row), "label": result["label"],
    }


def _e2_story(row: pd.Series) -> dict[str, Any]:
    p = rulebook.params("E2")
    c = _e2_components(row)
    result = rulebook.judge("E2", row)
    both = c["gate"] >= p.MIN_AXES_FOR_ECALL
    headline = (
        f'기상 {c["weather"]:.2f} × 몸 상태 {c["user"]:.2f}, 동시성 '
        f'<span class="story-hl">{result["representative"]:.2f}</span>'
    )
    items = [
        (f'기상 축 {c["weather"]:.2f} — 특보 기준 위험도 {c["wxr"]:.2f}'
         f'({"주의보 수준 이상" if c["wxr"] >= p.WX_RISK_THRESHOLD else "주의보 미달"}), '
         f'악화 지속 {to_float(row.get("weather_deterioration_dur_min")):.0f}분', False),
        (f'사용자 이상 축 {c["user"]:.2f} — 심박 편차 {c["hr"]:.2f}, '
         f'무움직임 {c["nomot"]:.2f}, 충격과 응답 신호는 쓰지 않음', False),
        ('한쪽만 나빠도 발동하지 않고 <b>둘이 겹치는 순간</b>만 잡는 것이 E2의 역할', True),
    ]
    shares = story_shares([
        ("weather_risk", p.W_E2_WEATHER["risk"], c["wxr"]),
        ("weather_dur", p.W_E2_WEATHER["duration"], c["wxd"]),
        ("hr_z_norm", p.W_E2_USER["hr"], c["hr"]),
        ("no_motion_norm", p.W_E2_USER["no_motion"], c["nomot"]),
    ])
    conclusion = (
        f'두 축을 곱해 동시성 점수 <b>{result["representative"]:.4f}</b>'
        + ('' if both else ' (한 축이 비어 있어 결합이 억제됨)')
    )
    return {
        "headline": headline, "items": items, "shares": shares,
        "score_name": "동시성 점수",
        "conclusion": conclusion,
        "extra": (f'낙뢰가 감지되면 점수와 무관하게 {p.ESCALATION_LABEL[2]} 이상으로 올림 '
                  f'(현재 {"감지" if c["lightning"] > 0 else "없음"})'),
        "badge": _badge(row), "label": result["label"],
    }


A1_VIEW.story = _a1_story
F4_VIEW.story = _f4_story
A2_VIEW.story = _a2_story
E1_VIEW.story = _e1_story
F2_VIEW.story = _f2_story
F3_VIEW.story = _f3_story
A5_VIEW.story = _a5_story
E2_VIEW.story = _e2_story
