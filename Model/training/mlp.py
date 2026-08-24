"""
[MODEL SPEC SIGNATURE]
파일: Model/training/mlp.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: PyTorch 다중헤드 MLP 정의 (분류 1헤드 + 회귀 N헤드, 시나리오 공용)
입력: window feature 38종 = 집계 33 + window_size 원핫 5 (식별자 6·라벨 6 제외, feature_columns.json 순서)
출력: risk_level(4클래스) + e1/e2(0~1)
학습데이터: Input/F1/synth/windows/window_dataset_sample.csv (100,000 windows, 세션단위 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 4등급 다중분류이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 정본 168컬럼 학습셋 수급 시 재학습 예정.
"""
import torch
import torch.nn as nn


class MultiHeadMLP(nn.Module):
    """공유 trunk(ReLU+Dropout) → head_class: n_classes logits,
    heads_reg: 회귀 n_reg개(Sigmoid로 0~1 보장 — 전 시나리오 회귀 타깃이 0~1)."""

    def __init__(self, n_features: int, hidden_dim: int = 128,
                 n_layers: int = 3, dropout: float = 0.2,
                 n_classes: int = 4, n_reg: int = 2):
        super().__init__()
        layers, dim = [], n_features
        for _ in range(n_layers):
            layers += [nn.Linear(dim, hidden_dim), nn.ReLU(), nn.Dropout(dropout)]
            dim = hidden_dim
        self.trunk = nn.Sequential(*layers)
        self.head_class = nn.Linear(dim, n_classes)
        self.heads_reg = nn.ModuleList(
            nn.Sequential(nn.Linear(dim, 1), nn.Sigmoid()) for _ in range(n_reg))

    def forward(self, x: torch.Tensor):
        h = self.trunk(x)
        regs = [head(h).squeeze(-1) for head in self.heads_reg]
        return self.head_class(h), regs
