"""
[MODEL SPEC SIGNATURE]
파일: Model/training/train_f1.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: F1 DNN 학습 실행 스크립트 (early stopping, artifacts 저장)
입력: window feature 38종 = 집계 33 + window_size 원핫 5 (식별자 6·라벨 6 제외, feature_columns.json 순서)
출력: risk_level(4클래스) + e1/e2(0~1)
학습데이터: Input/F1/synth/windows/window_dataset_sample.csv (100,000 windows, 세션단위 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 4등급 다중분류이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 정본 168컬럼 학습셋 수급 시 재학습 예정.
"""
import argparse
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import joblib
import numpy as np
import torch
import torch.nn as nn
from sklearn.metrics import f1_score
from torch.utils.data import DataLoader, TensorDataset

from Model.training.dataset import prepare
from Model.training.mlp import MultiHeadMLP

ARTIFACT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "engines", "artifacts")
SEED = 42
REG_LOSS_WEIGHT = 0.5  # total_loss = ce + 0.5*(e1_loss + e2_loss)


def make_loader(split, batch_size, shuffle):
    ds = TensorDataset(torch.tensor(split["X"]), torch.tensor(split["y_risk"]),
                       torch.tensor(split["y_e1"]), torch.tensor(split["y_e2"]))
    return DataLoader(ds, batch_size=batch_size, shuffle=shuffle)


def run_epoch(model, loader, ce, sl1, optimizer=None):
    """1 epoch. optimizer 없으면 평가 모드. 반환: (mean_loss, macro_f1)."""
    training = optimizer is not None
    model.train(training)
    losses, preds, trues = [], [], []
    with torch.set_grad_enabled(training):
        for X, y_risk, y_e1, y_e2 in loader:
            logits, e1, e2 = model(X)
            loss = ce(logits, y_risk) + REG_LOSS_WEIGHT * (sl1(e1, y_e1) + sl1(e2, y_e2))
            if training:
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
            losses.append(float(loss.detach()) * len(X))
            preds.append(logits.argmax(1).numpy())
            trues.append(y_risk.numpy())
    n = sum(len(p) for p in preds)
    macro = f1_score(np.concatenate(trues), np.concatenate(preds), average="macro")
    return sum(losses) / n, macro


def train_model(data, hidden_dim=128, n_layers=3, lr=1e-3, dropout=0.2,
                batch_size=512, epochs=30, patience=5, verbose=True, trial=None):
    """학습 후 (best_model, best_val_loss, best_val_macro_f1) 반환.
    early stopping은 val loss 기준 (patience 5)."""
    torch.manual_seed(SEED)
    np.random.seed(SEED)

    model = MultiHeadMLP(n_features=data["train"]["X"].shape[1],
                         hidden_dim=hidden_dim, n_layers=n_layers, dropout=dropout)
    ce = nn.CrossEntropyLoss(weight=torch.tensor(data["class_weights"]))
    sl1 = nn.SmoothL1Loss()
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)

    train_loader = make_loader(data["train"], batch_size, shuffle=True)
    val_loader = make_loader(data["val"], batch_size, shuffle=False)

    best = {"loss": float("inf"), "f1": 0.0, "state": None}
    wait = 0
    for epoch in range(1, epochs + 1):
        tr_loss, tr_f1 = run_epoch(model, train_loader, ce, sl1, optimizer)
        va_loss, va_f1 = run_epoch(model, val_loader, ce, sl1)
        if verbose:
            print(f"[epoch {epoch:02d}] train loss {tr_loss:.4f} f1 {tr_f1:.4f} | "
                  f"val loss {va_loss:.4f} f1 {va_f1:.4f}")
        if va_loss < best["loss"]:
            best = {"loss": va_loss, "f1": va_f1,
                    "state": copy.deepcopy(model.state_dict())}
            wait = 0
        else:
            wait += 1
            if wait >= patience:
                if verbose:
                    print(f"[early stop] epoch {epoch} (patience {patience})")
                break
        if trial is not None:  # OPTUNA pruning
            import optuna
            trial.report(va_f1, epoch)
            if trial.should_prune():
                raise optuna.TrialPruned()

    model.load_state_dict(best["state"])
    return model, best["loss"], best["f1"]


def save_artifacts(model, data, params, artifact_dir=ARTIFACT_DIR):
    os.makedirs(artifact_dir, exist_ok=True)
    torch.save({
        "state_dict": model.state_dict(),
        "config": {"n_features": len(data["feature_cols"]),
                   "hidden_dim": params["hidden_dim"], "n_layers": params["n_layers"],
                   "dropout": params["dropout"]},
        "train_params": params,
        "impute_medians": data["impute_medians"],
    }, os.path.join(artifact_dir, "f1_dnn_v1.pt"))
    joblib.dump(data["scaler"], os.path.join(artifact_dir, "scaler.joblib"))
    with open(os.path.join(artifact_dir, "feature_columns.json"), "w", encoding="utf-8") as fp:
        json.dump(data["feature_cols"], fp, ensure_ascii=False, indent=2)
    print(f"[save] artifacts → {artifact_dir} (f1_dnn_v1.pt, scaler.joblib, feature_columns.json)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hidden-dim", type=int, default=128)
    ap.add_argument("--n-layers", type=int, default=3)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--dropout", type=float, default=0.2)
    ap.add_argument("--batch-size", type=int, default=512)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--patience", type=int, default=5)
    args = ap.parse_args()
    params = vars(args)

    data = prepare(seed=SEED)
    model, val_loss, val_f1 = train_model(data, **params)
    print(f"[best] val loss {val_loss:.4f}, val macro-F1 {val_f1:.4f}")
    save_artifacts(model, data, params)


if __name__ == "__main__":
    main()
