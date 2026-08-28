"""
[MODEL SPEC SIGNATURE]
파일: Model/engines/__init__.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: 시나리오→엔진 매핑(ENGINE_REGISTRY) — 모델을 부품처럼 교체 가능하게
입력: window feature 38종 = 집계 33 + window_size 원핫 5 (식별자 6·라벨 6 제외, feature_columns.json 순서)
출력: risk_level(4클래스) + e1/e2(0~1)
학습데이터: Input/F1/synth/windows/window_dataset_sample.csv (100,000 windows, 세션단위 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 4등급 다중분류이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 정본 168컬럼 학습셋 수급 시 재학습 예정.
"""
from .base import BaseRiskEngine
from .rule_engine import RuleEngine
from .dnn_engine import DNNEngine

# 시나리오 → {버전 키 → 엔진 클래스}. F1은 rule/dnn 교체 가능(dnn은 규칙 게이트 하이브리드),
# 정박점 6종(F1/A1/F2/F3/F4/A5)은 DNN 학습 대상.
# A2/E1/E2는 격리(정박 미완) — 당분간 RuleEngine으로 등록 (전용 엔진 수급 시 교체).
ENGINE_REGISTRY = {
    "F1": {"rule": RuleEngine, "dnn": DNNEngine},
    "A1": {"dnn": DNNEngine},
    "F2": {"dnn": DNNEngine},
    "F3": {"dnn": DNNEngine},
    "F4": {"dnn": DNNEngine},
    "A5": {"dnn": DNNEngine},
    "A2": {"rule": RuleEngine},
    "E1": {"rule": RuleEngine},
    "E2": {"rule": RuleEngine},
}


def get_engine(scenario: str, kind: str = "rule") -> BaseRiskEngine:
    """시나리오·종류로 엔진 인스턴스 생성. 예: get_engine("F1", "dnn")"""
    try:
        cls = ENGINE_REGISTRY[scenario][kind]
    except KeyError:
        raise KeyError(f"등록되지 않은 엔진: scenario={scenario}, kind={kind} "
                       f"(가능: { {s: list(v) for s, v in ENGINE_REGISTRY.items()} })")
    return cls(scenario=scenario)
