"""
[MODEL SPEC SIGNATURE]
파일: Model/engines/base.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: 시나리오별 위험도 엔진 공통 인터페이스(BaseRiskEngine 추상 클래스) 정의
입력: window feature 38종 = 집계 33 + window_size 원핫 5 (식별자 6·라벨 6 제외, feature_columns.json 순서)
출력: risk_level(4클래스) + e1/e2(0~1)
학습데이터: Input/F1/synth/windows/window_dataset_sample.csv (100,000 windows, 세션단위 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 4등급 다중분류이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 정본 168컬럼 학습셋 수급 시 재학습 예정.
"""
from abc import ABC, abstractmethod


class BaseRiskEngine(ABC):
    scenario: str          # "F1" 등
    version: str           # "rule-v3" / "dnn-v1"

    @abstractmethod
    def predict(self, features: dict) -> dict:
        """반환: {"risk_level": str, "e1": float, "e2": float,
                  "confidence": float, "engine": str}"""
