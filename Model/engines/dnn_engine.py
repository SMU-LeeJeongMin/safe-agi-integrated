"""
[MODEL SPEC SIGNATURE]
파일: Model/engines/dnn_engine.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: 학습된 PyTorch MLP(f1_dnn_v1.pt) 로드 + 추론 엔진
입력: window feature 38종 = 집계 33 + window_size 원핫 5 (식별자 6·라벨 6 제외, feature_columns.json 순서)
출력: risk_level(4클래스) + e1/e2(0~1)
학습데이터: Input/F1/synth/windows/window_dataset_sample.csv (100,000 windows, 세션단위 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 4등급 다중분류이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 정본 168컬럼 학습셋 수급 시 재학습 예정.
"""
import json
import os

from .base import BaseRiskEngine

ARTIFACT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "artifacts")

# y_risk_level 4클래스 고정 순서 (training/dataset.py의 RISK_CLASSES와 동일해야 함)
RISK_CLASSES = ["정상", "주의", "경고", "위험"]


class DNNEngine(BaseRiskEngine):
    """artifacts(f1_dnn_v1.pt + scaler.joblib + feature_columns.json) 로드 후 추론."""

    def __init__(self, scenario: str = "F1", artifact_dir: str = ARTIFACT_DIR):
        import joblib
        import torch
        from Model.training.mlp import MultiHeadMLP

        self.scenario = scenario
        self.version = "dnn-v1"
        self._torch = torch

        with open(os.path.join(artifact_dir, "feature_columns.json"), encoding="utf-8") as fp:
            self.feature_columns = json.load(fp)
        self.scaler = joblib.load(os.path.join(artifact_dir, "scaler.joblib"))

        ckpt = torch.load(os.path.join(artifact_dir, f"{scenario.lower()}_dnn_v1.pt"),
                          map_location="cpu", weights_only=False)
        cfg = ckpt["config"]
        self.model = MultiHeadMLP(
            n_features=cfg["n_features"], hidden_dim=cfg["hidden_dim"],
            n_layers=cfg["n_layers"], dropout=cfg["dropout"],
        )
        self.model.load_state_dict(ckpt["state_dict"])
        self.model.eval()
        # 결측 대치용 train median (dataset.py가 저장) — 추론 시 결측 방어
        self.impute_medians = ckpt.get("impute_medians", {})

    def predict(self, features: dict) -> dict:
        torch = self._torch
        row = []
        for col in self.feature_columns:  # json 순서로 입력 구성 (컬럼 순서 불일치 방지)
            if col.startswith("window_size__") and col not in features:
                # 원본 행에는 window_size 정수만 있으므로 원-핫을 여기서 파생
                ws = features.get("window_size")
                v = 1.0 if ws is not None and float(ws) == float(col.split("__", 1)[1]) else 0.0
            else:
                v = features.get(col)
                if v is None or v != v:  # None 또는 NaN
                    v = self.impute_medians.get(col, 0.0)
            row.append(float(v))
        x = self.scaler.transform([row])
        with torch.no_grad():
            logits, e1, e2 = self.model(torch.tensor(x, dtype=torch.float32))
            probs = torch.softmax(logits, dim=1)[0]
            cls = int(probs.argmax())
        return {
            "risk_level": RISK_CLASSES[cls],
            "e1": round(float(e1[0]), 4),
            "e2": round(float(e2[0]), 4),
            "confidence": round(float(probs[cls]), 4),
            "engine": f"{self.scenario}:{self.version}",
        }
