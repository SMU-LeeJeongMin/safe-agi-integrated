# -*- coding: utf-8 -*-
"""
[MODEL SPEC SIGNATURE]
파일: Model/training/retrain_bukhan14.py
작성: 주효준 (B파트/Model) · 2026-08-25 · branch: feat/dnn-serving-0826
역할: 14차 인계 정본(out_bukhan/train_ready.csv)으로 정박점 6종 순차 재학습
입력: X 149종 = dynamic 26×5 집계 130 + context 14(__last) + window_size 원핫 5 (205컬럼 규약)
출력: 시나리오별 등급 분류 + 회귀 타깃(0~1) — 아티팩트는 기존 파일명 그대로 저장
학습데이터: Input/scenario_pipeline/out_bukhan/train_ready.csv (94,147 windows, 세션단위 층화 분할)
손실함수: CrossEntropy(class weight 재산출) + SmoothL1
비고: Optuna 재탐색 금지 — 기존 탐색 기록(optuna_study_{sid}.csv)의 best를 로드·고정.
      F1은 4클래스 완전 학습(위험 972건). A1은 y_a1_label 사용(레벨 {0,1,2,4} 순서형 금지).
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import f1_score

from Model.training.dataset import SCENARIO_LABELS, load_dataset
from Model.training.train_f1 import SEED, save_artifacts, train_model

_HERE = os.path.dirname(os.path.abspath(__file__))
SCENARIOS = ("F1", "F2", "F3", "F4", "A1", "A5")

# 학습 루프 고정값 (train_f1.py 기본값과 동일 — 탐색 대상이 아니었음)
EPOCHS = 30
PATIENCE = 5


def best_params(scenario: str) -> dict:
    """기존 Optuna 탐색 기록에서 best trial 하이퍼파라미터 로드 (재탐색 금지)."""
    path = os.path.join(_HERE, f"optuna_study_{scenario.lower()}.csv")
    study = pd.read_csv(path)
    row = study.loc[study["value"].idxmax()]
    return {
        "hidden_dim": int(row["params_hidden_dim"]),
        "n_layers": int(row["params_n_layers"]),
        "lr": float(row["params_lr"]),
        "dropout": float(row["params_dropout"]),
        "batch_size": int(row["params_batch_size"]),
    }


def test_macro_f1(model, data) -> tuple[float, np.ndarray]:
    """test set macro-F1 (support 0 클래스 제외)와 예측 배열."""
    model.eval()
    X = torch.tensor(data["test"]["X"])
    preds = []
    with torch.no_grad():
        for i in range(0, len(X), 4096):
            logits, _ = model(X[i:i + 4096])
            preds.append(logits.argmax(1).numpy())
    pred = np.concatenate(preds)
    y_true = data["test"]["y_class"]
    present = sorted(set(y_true.tolist()))
    return f1_score(y_true, pred, labels=present, average="macro"), pred


def f1_gate_stats(data, dnn_pred: np.ndarray) -> str:
    """F1 전용: DNN 직접 '위험' 예측 건수 + 규칙 게이트(rule e1≥0.85) 발동 건수."""
    from Model.engines.dnn_engine import RULE_OVERRIDE_THRESHOLD
    from Model.engines.rule_engine import RuleEngine
    from Model.training.dataset import RISK_CLASSES

    danger_idx = RISK_CLASSES.index("위험")
    y_true = data["test"]["y_class"]
    n_danger_true = int((y_true == danger_idx).sum())
    n_danger_pred = int((dnn_pred == danger_idx).sum())
    n_danger_hit = int(((dnn_pred == danger_idx) & (y_true == danger_idx)).sum())

    rule = RuleEngine("F1")
    test_df = data["df"].iloc[data["test"]["idx"]]
    feats = data["feature_cols"]
    imputed = test_df[feats].fillna(pd.Series(data["impute_medians"]))
    rule_e1 = np.array([rule.predict(r)["e1"] for r in imputed.to_dict("records")])
    n_gate = int((rule_e1 >= RULE_OVERRIDE_THRESHOLD).sum())
    return (f"[F1] test 위험 실제 {n_danger_true}건 / DNN 직접 예측 {n_danger_pred}건 "
            f"(적중 {n_danger_hit}건) / 규칙 게이트(e1≥{RULE_OVERRIDE_THRESHOLD}) "
            f"발동 {n_gate}건 — 이중 안전장치 유지")


def main():
    results = []
    for sid in SCENARIOS:
        print(f"\n{'=' * 70}\n### {sid} — 14차 정본 재학습\n{'=' * 70}")
        params = best_params(sid)
        print(f"[hp:{sid}] optuna_study_{sid.lower()}.csv best 고정: {params}")
        data = load_dataset(scenario=sid, seed=SEED)
        t0 = time.perf_counter()
        model, val_loss, val_f1 = train_model(
            data, epochs=EPOCHS, patience=PATIENCE, verbose=True, **params)
        elapsed = time.perf_counter() - t0
        macro, pred = test_macro_f1(model, data)
        # 시나리오 완료 즉시 test 지표 출력 (전체 종료까지 침묵 금지)
        print(f"[TEST:{sid}] macro-F1 = {macro:.4f} "
              f"(val loss {val_loss:.4f} / val f1 {val_f1:.4f}, {elapsed:.0f}s)")
        if sid == "F1":
            print(f"[TEST:{sid}] {f1_gate_stats(data, pred)}")
        save_artifacts(model, data, {**params, "epochs": EPOCHS, "patience": PATIENCE})
        results.append((sid, macro, len(data["feature_cols"]),
                        [round(float(w), 3) for w in data["class_weights"]]))

    print(f"\n{'=' * 70}\n### 재학습 요약 (14차 정본 bukhan)\n{'=' * 70}")
    for sid, macro, n_feats, weights in results:
        print(f"{sid}: test macro-F1 {macro:.4f} | 피처 {n_feats}종 | class weight {weights}")


if __name__ == "__main__":
    main()
