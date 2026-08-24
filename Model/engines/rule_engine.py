"""
[MODEL SPEC SIGNATURE]
파일: Model/engines/rule_engine.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: 기존 규칙 로직(f1_model.py) 래핑 — import만 하고 수정하지 않음
입력: window feature 38종 = 집계 33 + window_size 원핫 5 (식별자 6·라벨 6 제외, feature_columns.json 순서)
출력: risk_level(4클래스) + e1/e2(0~1)
학습데이터: Input/F1/synth/windows/window_dataset_sample.csv (100,000 windows, 세션단위 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 4등급 다중분류이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 정본 168컬럼 학습셋 수급 시 재학습 예정.
"""
from Model.f1_model import compute_e1_e2, _clip
from Model.dto5 import risk_level

from .base import BaseRiskEngine

# window 집계 피처({센서}__{통계}) → f1_model 입력 키 매핑.
# y_e1/y_e2는 분 단위 규칙 평가의 창 집계라 aggregate에서 완전 재현 불가.
# 후보 매핑 실측 결과 창 내 최악값(worst-case) 조합이 라벨과 최근접
# (e1 MAE 0.0136, e2 MAE 0.0144 — mean 조합 대비 절반 이하)이고
# 안전 시스템 특성상 보수적 판정이므로 worst-case 매핑 채택.
WINDOW_TO_RULE_KEYS = {
    "hr_ratio_maxhr": "hr_ratio_maxhr__max",      # 위험↑ 방향 = max
    "spo2_min_pct": "spo2_min_pct__min",          # 위험↑ 방향 = min
    "hr_z_personal": "hr_z_personal__max",
    "steps_1min": "steps_1min__min",              # 이동저하 → min이 최악
    "speed_mean_mpm": "speed_mean_mpm__min",
    "cumulative_min": "cumulative_min__last",
    "heat_index": "heat_index__last",
    "accident_prior": "accident_prior__last",
}


def window_row_to_rule_features(row: dict) -> dict:
    """window 집계 피처 dict → f1_model.compute_e1_e2 입력 dict."""
    return {rule_key: row[win_key] for rule_key, win_key in WINDOW_TO_RULE_KEYS.items()}


class RuleEngine(BaseRiskEngine):
    """f1_model.py의 확정 공식을 그대로 호출해 공통 dict 형태로 변환만 수행."""

    def __init__(self, scenario: str = "F1"):
        self.scenario = scenario
        self.version = "rule-v3"

    def predict(self, features: dict) -> dict:
        # window 집계 키(hr_ratio_maxhr__mean 등)면 rule 입력 키로 매핑,
        # 이미 f1_model 형식(hr_ratio_maxhr 등)이면 그대로 사용.
        if "hr_ratio_maxhr" not in features:
            features = window_row_to_rule_features(features)
        e1, e2 = compute_e1_e2(features)
        representative = max(e1, e2)
        _, label = risk_level(representative)
        # confidence: f1_model.infer_f1과 동일한 임시식 (협의 후 확정 대상)
        conf = round(_clip(0.5 + abs(representative - 0.65) * 1.5), 4)
        return {
            "risk_level": label,
            "e1": e1,
            "e2": e2,
            "confidence": conf,
            "engine": f"{self.scenario}:{self.version}",
        }
