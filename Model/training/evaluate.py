"""
[MODEL SPEC SIGNATURE]
파일: Model/training/evaluate.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: test set 평가 리포트 생성 (report_f1_dnn_v1.md) — 위험 recall 강조
입력: window feature 33종 (식별자 7·라벨 6 제외, feature_columns.json 순서)
출력: risk_level(4클래스) + e1/e2(0~1)
학습데이터: Input/F1/synth/windows/window_dataset_sample.csv (100,000 windows, 세션단위 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 4등급 다중분류이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 정본 168컬럼 학습셋 수급 시 재학습 예정.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support

from Model.engines.dnn_engine import DNNEngine
from Model.engines.rule_engine import RuleEngine
from Model.training.dataset import RISK_CLASSES, prepare
from Model.training.train_f1 import SEED

REPORT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "report_f1_dnn_v1.md")


def batch_dnn_predict(engine: DNNEngine, X_scaled: np.ndarray):
    """스케일 완료된 피처 행렬 → (risk_idx, e1, e2) 배치 추론."""
    engine.model.eval()
    preds, e1s, e2s = [], [], []
    with torch.no_grad():
        for i in range(0, len(X_scaled), 4096):
            logits, e1, e2 = engine.model(torch.tensor(X_scaled[i:i + 4096]))
            preds.append(logits.argmax(1).numpy())
            e1s.append(e1.numpy())
            e2s.append(e2.numpy())
    return np.concatenate(preds), np.concatenate(e1s), np.concatenate(e2s)


def md_confusion(cm: np.ndarray) -> str:
    head = "| 실제\\예측 | " + " | ".join(RISK_CLASSES) + " |"
    sep = "|---" * (len(RISK_CLASSES) + 1) + "|"
    rows = [f"| **{RISK_CLASSES[i]}** | " + " | ".join(f"{v:,}" for v in cm[i]) + " |"
            for i in range(len(RISK_CLASSES))]
    return "\n".join([head, sep] + rows)


def main():
    data = prepare(seed=SEED)
    df, feats = data["df"], data["feature_cols"]
    test = data["test"]
    test_df = df.iloc[test["idx"]]

    dnn = DNNEngine("F1")
    rule = RuleEngine("F1")

    # ── DNN 예측 (test) ──
    dnn_pred, dnn_e1, dnn_e2 = batch_dnn_predict(dnn, test["X"])
    y_true = test["y_risk"]

    # ── 분류 지표 ──
    prec, rec, f1c, support = precision_recall_fscore_support(
        y_true, dnn_pred, labels=range(len(RISK_CLASSES)), zero_division=0)
    macro_f1 = f1_score(y_true, dnn_pred, average="macro")
    cm = confusion_matrix(y_true, dnn_pred, labels=range(len(RISK_CLASSES)))

    # ── e1/e2: MAE + 규칙 공식 출력(y_e1/y_e2)과의 상관계수 ──
    mae_e1 = float(np.abs(dnn_e1 - test["y_e1"]).mean())
    mae_e2 = float(np.abs(dnn_e2 - test["y_e2"]).mean())
    corr_e1 = float(np.corrcoef(dnn_e1, test["y_e1"])[0, 1])
    corr_e2 = float(np.corrcoef(dnn_e2, test["y_e2"])[0, 1])

    # ── RuleEngine 예측 (median 대치된 원 피처로) ──
    imputed = test_df[feats].fillna(pd.Series(data["impute_medians"]))
    rule_pred = np.array([RISK_CLASSES.index(rule.predict(row)["risk_level"])
                          for row in imputed.to_dict("records")])

    agree_all = float((rule_pred == dnn_pred).mean())
    agree_cls = {c: float((rule_pred[y_true == i] == dnn_pred[y_true == i]).mean())
                 if (y_true == i).sum() else float("nan")
                 for i, c in enumerate(RISK_CLASSES)}

    danger_idx = RISK_CLASSES.index("위험")
    danger_recall = rec[danger_idx]

    # ── 리포트 작성 ──
    ckpt_params = torch.load(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "engines", "artifacts", "f1_dnn_v1.pt"),
        map_location="cpu", weights_only=False).get("train_params", {})

    lines = [
        "# F1 DNN v1 평가 리포트",
        "",
        f"- 데이터: `Input/F1/synth/windows/window_dataset_sample.csv` "
        f"({len(df):,} windows, 세션 단위 70/15/15 분할, seed={SEED})",
        f"- test set: {len(y_true):,} windows",
        f"- 학습 파라미터: `{ckpt_params}`",
        "",
        "## 1. 분류 성능 (y_risk_level, test set)",
        "",
        "| 클래스 | precision | recall | F1 | support |",
        "|---|---|---|---|---|",
    ]
    for i, c in enumerate(RISK_CLASSES):
        mark = " ⚠️" if i == danger_idx else ""
        lines.append(f"| {c}{mark} | {prec[i]:.4f} | {rec[i]:.4f} | {f1c[i]:.4f} | {support[i]:,} |")
    lines += [
        "",
        f"**macro-F1 = {macro_f1:.4f}**",
        "",
        f"### ⚠️ '위험' 클래스 recall = {danger_recall:.4f}",
        f"안전 시스템 특성상 미탐(false negative)이 치명적이므로 별도 강조. "
        f"위험 {support[danger_idx]:,}건 중 {cm[danger_idx, danger_idx]:,}건 탐지, "
        f"미탐 {support[danger_idx] - cm[danger_idx, danger_idx]:,}건.",
        "",
        "## 2. Confusion Matrix (test set)",
        "",
        md_confusion(cm),
        "",
        "## 3. e1/e2 회귀 (규칙 공식 출력 대비)",
        "",
        "| 지표 | e1 | e2 |",
        "|---|---|---|",
        f"| MAE | {mae_e1:.4f} | {mae_e2:.4f} |",
        f"| 상관계수(Pearson) | {corr_e1:.4f} | {corr_e2:.4f} |",
        "",
        "## 4. RuleEngine vs DNNEngine 예측 일치율",
        "",
        f"- 전체 일치율: **{agree_all * 100:.2f}%**",
        "",
        "| 실제 클래스 | 일치율 |",
        "|---|---|",
    ]
    lines += [f"| {c} | {v * 100:.2f}% |" for c, v in agree_cls.items()]
    lines += [
        "",
        "> RuleEngine 라벨은 f1_model.py 확정 공식 e1/e2 → representative=max → "
        "dto5.risk_level 임계(0.50/0.65/0.85) 기준. "
        "y_risk_level 원 라벨과 규칙 임계 라벨이 다른 행(label_disagreement_flag)이 "
        "있어 일치율 100%가 목표는 아님.",
        "",
    ]
    report = "\n".join(lines)
    with open(REPORT_PATH, "w", encoding="utf-8") as fp:
        fp.write(report)
    print(report)
    print(f"[report] → {REPORT_PATH}")


if __name__ == "__main__":
    main()
