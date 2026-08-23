"""
[MODEL SPEC SIGNATURE]
파일: Model/engines/dnn_engine.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: 학습된 PyTorch MLP 로드 + 추론 엔진 (시나리오 공용) · F1은 규칙 게이트 하이브리드
입력: 시나리오별 X 피처 102종 = 집계 97 + window_size 원핫 5 (135컬럼 규칙, {시나리오}_feature_columns.json 순서)
출력: 시나리오별 등급 분류 + 회귀 타깃(0~1)
학습데이터: Input/scenario_pipeline/out/all_windows_full.csv (93,842 windows, 세션단위 층화 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 다중분류 등급이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). F1 '위험'은 규칙 게이트(rule e1≥0.85) 담당.
"""
import json
import os

from .base import BaseRiskEngine

ARTIFACT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "artifacts")

# F1 하이브리드 게이트: 학습셋에 '위험' 0건(y_e1 최대 0.72)이라 DNN이 위험을 못 배움.
# RuleEngine이 원시 피처로 계산한 e1이 dto5 위험 임계(0.85)에 도달하면 '위험' 오버라이드.
# DNN의 e1 회귀 출력은 게이트에 사용 금지 — 학습 분포 밖(>0.72)을 낼 수 없음.
RULE_OVERRIDE_THRESHOLD = 0.85


def _artifact_path(artifact_dir, scenario, name, legacy=None):
    """{시나리오}_{name} 우선, 없으면 legacy 파일명 폴백."""
    p = os.path.join(artifact_dir, f"{scenario.lower()}_{name}")
    if not os.path.exists(p) and legacy:
        p = os.path.join(artifact_dir, legacy)
    return p


class DNNEngine(BaseRiskEngine):
    """artifacts({s}_dnn_v1.pt + {s}_scaler.joblib + {s}_feature_columns.json) 로드 후 추론."""

    def __init__(self, scenario: str = "F1", artifact_dir: str = ARTIFACT_DIR):
        import joblib
        import torch
        from Model.training.mlp import MultiHeadMLP

        self.scenario = scenario
        self.version = "dnn-v1"
        self._torch = torch

        with open(_artifact_path(artifact_dir, scenario, "feature_columns.json",
                                 legacy="feature_columns.json"), encoding="utf-8") as fp:
            self.feature_columns = json.load(fp)
        self.scaler = joblib.load(_artifact_path(artifact_dir, scenario, "scaler.joblib",
                                                 legacy="scaler.joblib"))

        ckpt = torch.load(os.path.join(artifact_dir, f"{scenario.lower()}_dnn_v1.pt"),
                          map_location="cpu", weights_only=False)
        cfg = ckpt["config"]
        self.classes = [c.item() if hasattr(c, "item") else c
                        for c in cfg.get("classes", ["정상", "주의", "경고", "위험"])]
        self.model = MultiHeadMLP(
            n_features=cfg["n_features"], hidden_dim=cfg["hidden_dim"],
            n_layers=cfg["n_layers"], dropout=cfg["dropout"],
            n_classes=cfg.get("n_classes", len(self.classes)),
            n_reg=cfg.get("n_reg", 2),
        )
        self.model.load_state_dict(ckpt["state_dict"])
        self.model.eval()
        # 결측 대치용 train median (dataset.py가 저장) — 추론 시 결측 방어
        self.impute_medians = ckpt.get("impute_medians", {})

    def _rule_e1(self, features: dict):
        """F1 게이트용: 규칙 공식 e1을 원시 window 피처에서 직접 계산.
        필요한 피처가 없으면 None (게이트 미적용)."""
        try:
            from .rule_engine import window_row_to_rule_features
            from Model.f1_model import compute_e1_e2
            e1, _ = compute_e1_e2(window_row_to_rule_features(features))
            return e1
        except (KeyError, TypeError):
            return None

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
            logits, regs = self.model(torch.tensor(x, dtype=torch.float32))
            probs = torch.softmax(logits, dim=1)[0]
            cls = int(probs.argmax())
        e1 = round(float(regs[0][0]), 4)
        e2 = round(float(regs[1][0]), 4) if len(regs) > 1 else e1

        risk_level = self.classes[cls]
        confidence = round(float(probs[cls]), 4)
        override = False
        if self.scenario == "F1":
            rule_e1 = self._rule_e1(features)
            if rule_e1 is not None and rule_e1 >= RULE_OVERRIDE_THRESHOLD:
                risk_level = "위험"
                override = True

        return {
            "risk_level": risk_level,
            "e1": e1,
            "e2": e2,
            "confidence": confidence,
            "engine": f"{self.scenario}:{self.version}",
            "rule_override": override,
        }
