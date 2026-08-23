"""
[MODEL SPEC SIGNATURE]
파일: Model/training/evaluate.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: test set 평가 리포트 생성 (report_f1_dnn_v1.md) — 위험 recall 강조
입력: window feature 38종 = 집계 33 + window_size 원핫 5 (식별자 6·라벨 6 제외, feature_columns.json 순서)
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

# 이전 결과 (commit 349ea41: GroupShuffleSplit·피처 33종·OPTUNA best 64×2)
# — test set 구성이 달라 직접 비교는 참고용
PREV = {
    "name": "v1 (GroupShuffleSplit, 33피처)",
    "macro_f1": 0.9842, "danger_recall": 0.9500, "danger_support": 20,
    "mae_e1": 0.0209, "mae_e2": 0.0202, "corr_e1": 0.9794, "corr_e2": 0.9861,
    "agree": 0.9332,
}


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

    # 불일치 방향 분해 (클래스 순서 정상<주의<경고<위험 서수 기준)
    higher = dnn_pred > rule_pred   # (a) DNN이 규칙보다 위험을 높게
    lower = dnn_pred < rule_pred    # (b) DNN이 규칙보다 위험을 낮게
    lower_true_dist = {c: int((y_true[lower] == i).sum())
                       for i, c in enumerate(RISK_CLASSES)}
    lower_dnn_correct = int((dnn_pred[lower] == y_true[lower]).sum())
    higher_dnn_correct = int((dnn_pred[higher] == y_true[higher]).sum())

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
    n_dis = int(higher.sum() + lower.sum())
    lines += [
        "",
        "### 불일치 방향 분해 (정상<주의<경고<위험 서수 기준)",
        "",
        f"- 불일치 총 {n_dis:,}건 / {len(y_true):,}건",
        f"- (a) DNN이 규칙보다 위험을 **높게** 본 건수: {int(higher.sum()):,}건 "
        f"(이 중 DNN이 실제 라벨과 일치 {higher_dnn_correct:,}건)",
        f"- (b) DNN이 규칙보다 위험을 **낮게** 본 건수: {int(lower.sum()):,}건 "
        f"(이 중 DNN이 실제 라벨과 일치 {lower_dnn_correct:,}건)",
        "",
        "(b) DNN이 낮게 본 건들의 실제 라벨 분포:",
        "",
        "| 실제 라벨 | 건수 |",
        "|---|---|",
    ]
    lines += [f"| {c} | {n:,} |" for c, n in lower_true_dist.items()]
    lines += [
        "",
        "> RuleEngine 라벨은 f1_model.py 확정 공식 e1/e2 → representative=max → "
        "dto5.risk_level 임계(0.50/0.65/0.85) 기준. "
        "y_risk_level 원 라벨과 규칙 임계 라벨이 다른 행(label_disagreement_flag)이 "
        "있어 일치율 100%가 목표는 아님.",
        "",
        "## 5. 이전 결과와 비교",
        "",
        f"> 이전({PREV['name']})과는 분할 방식·test set 구성이 달라 직접 비교는 참고용.",
        "",
        "| 지표 | 이전 (v1) | 현재 (v2: StratifiedGroupKFold, window_size 원핫 포함) |",
        "|---|---|---|",
        f"| test macro-F1 | {PREV['macro_f1']:.4f} | {macro_f1:.4f} |",
        f"| 위험 recall | {PREV['danger_recall']:.4f} (support {PREV['danger_support']}) "
        f"| {danger_recall:.4f} (support {support[danger_idx]:,}) |",
        f"| e1 MAE / 상관 | {PREV['mae_e1']:.4f} / {PREV['corr_e1']:.4f} "
        f"| {mae_e1:.4f} / {corr_e1:.4f} |",
        f"| e2 MAE / 상관 | {PREV['mae_e2']:.4f} / {PREV['corr_e2']:.4f} "
        f"| {mae_e2:.4f} / {corr_e2:.4f} |",
        f"| Rule↔DNN 일치율 | {PREV['agree'] * 100:.2f}% | {agree_all * 100:.2f}% |",
        "",
        "## 부록. 한계 및 후속 과제",
        "",
        "- y_e1/y_e2 라벨은 분 단위 규칙 평가의 창 집계로 추정되어, 창 집계 피처만으로는 "
        "규칙 공식의 완전 재현이 불가능. RuleEngine의 window 매핑은 창 내 최악값(worst-case) "
        "조합 채택 (전수 검증: |e1−y_e1| 평균 0.0082, |e2−y_e2| 평균 0.0102).",
        "- 본 모델은 규칙 기반 라벨의 학습 기반 근사(distillation 계열). "
        "정본 168컬럼 학습셋 수급 시 재학습 예정.",
        "",
    ]
    report = "\n".join(lines)
    with open(REPORT_PATH, "w", encoding="utf-8") as fp:
        fp.write(report)
    print(report)
    print(f"[report] → {REPORT_PATH}")


if __name__ == "__main__":
    main()
