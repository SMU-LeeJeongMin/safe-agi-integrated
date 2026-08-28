"""
[MODEL SPEC SIGNATURE]
파일: Model/training/train_f1.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: 시나리오 공용 DNN 학습 실행 스크립트 (--scenario, early stopping, artifacts 저장)
입력: 시나리오별 X 피처 102종 = 집계 97 + window_size 원핫 5 (135컬럼 규칙, {시나리오}_feature_columns.json 순서)
출력: 시나리오별 등급 분류 + 회귀 타깃(0~1)
학습데이터: Input/scenario_pipeline/out/all_windows_full.csv (93,842 windows, 세션단위 층화 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 다중분류 등급이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). F1 '위험'은 DNNEngine 규칙 게이트 담당.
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

from Model.training.dataset import load_dataset
from Model.training.mlp import MultiHeadMLP

ARTIFACT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "engines", "artifacts")
SEED = 42
REG_LOSS_WEIGHT = 0.5  # total_loss = ce + 0.5*sum(reg loss)


def make_loader(split, reg_cols, batch_size, shuffle):
    y_reg = np.stack([split["y_reg"][c] for c in reg_cols], axis=1)
    ds = TensorDataset(torch.tensor(split["X"]), torch.tensor(split["y_class"]),
                       torch.tensor(y_reg))
    return DataLoader(ds, batch_size=batch_size, shuffle=shuffle)


def run_epoch(model, loader, ce, sl1, optimizer=None):
    """1 epoch. optimizer 없으면 평가 모드. 반환: (mean_loss, macro_f1)."""
    training = optimizer is not None
    model.train(training)
    losses, preds, trues = [], [], []
    with torch.set_grad_enabled(training):
        for X, y_class, y_reg in loader:
            logits, regs = model(X)
            loss = ce(logits, y_class) + REG_LOSS_WEIGHT * sum(
                sl1(r, y_reg[:, i]) for i, r in enumerate(regs))
            if training:
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
            losses.append(float(loss.detach()) * len(X))
            preds.append(logits.argmax(1).numpy())
            trues.append(y_class.numpy())
    n = sum(len(p) for p in preds)
    macro = f1_score(np.concatenate(trues), np.concatenate(preds), average="macro")
    return sum(losses) / n, macro


def train_model(data, hidden_dim=128, n_layers=3, lr=1e-3, dropout=0.2,
                batch_size=512, epochs=30, patience=5, verbose=True, trial=None):
    """학습 후 (best_model, best_val_loss, best_val_macro_f1) 반환.
    early stopping은 val loss 기준."""
    torch.manual_seed(SEED)
    np.random.seed(SEED)

    reg_cols = data["reg_cols"]
    model = MultiHeadMLP(n_features=data["train"]["X"].shape[1],
                         hidden_dim=hidden_dim, n_layers=n_layers, dropout=dropout,
                         n_classes=len(data["classes"]), n_reg=len(reg_cols))
    ce = nn.CrossEntropyLoss(weight=torch.tensor(data["class_weights"]))
    sl1 = nn.SmoothL1Loss()
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)

    train_loader = make_loader(data["train"], reg_cols, batch_size, shuffle=True)
    val_loader = make_loader(data["val"], reg_cols, batch_size, shuffle=False)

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
    s = data["scenario"].lower()
    os.makedirs(artifact_dir, exist_ok=True)
    torch.save({
        "state_dict": model.state_dict(),
        "config": {"n_features": len(data["feature_cols"]),
                   "hidden_dim": params["hidden_dim"], "n_layers": params["n_layers"],
                   "dropout": params["dropout"],
                   "n_classes": len(data["classes"]), "n_reg": len(data["reg_cols"]),
                   "classes": data["classes"], "reg_cols": data["reg_cols"]},
        "train_params": params,
        "impute_medians": data["impute_medians"],
    }, os.path.join(artifact_dir, f"{s}_dnn_v1.pt"))
    joblib.dump(data["scaler"], os.path.join(artifact_dir, f"{s}_scaler.joblib"))
    with open(os.path.join(artifact_dir, f"{s}_feature_columns.json"),
              "w", encoding="utf-8") as fp:
        json.dump(data["feature_cols"], fp, ensure_ascii=False, indent=2)
    print(f"[save] artifacts → {artifact_dir} "
          f"({s}_dnn_v1.pt, {s}_scaler.joblib, {s}_feature_columns.json)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="F1")
    ap.add_argument("--hidden-dim", type=int, default=128)
    ap.add_argument("--n-layers", type=int, default=3)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--dropout", type=float, default=0.2)
    ap.add_argument("--batch-size", type=int, default=512)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--patience", type=int, default=5)
    args = ap.parse_args()
    params = {k: v for k, v in vars(args).items() if k != "scenario"}

    data = load_dataset(scenario=args.scenario, seed=SEED)
    model, val_loss, val_f1 = train_model(data, **params)
    print(f"[best] val loss {val_loss:.4f}, val macro-F1 {val_f1:.4f}")
    save_artifacts(model, data, params)


if __name__ == "__main__":
    main()
