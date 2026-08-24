"""
[MODEL SPEC SIGNATURE]
파일: Model/training/evaluate.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: 시나리오 공용 test set 평가 리포트 생성 (report_{시나리오}_dnn_v1.md) — 최상급 recall 강조
입력: 시나리오별 X 피처 102종 = 집계 97 + window_size 원핫 5 (135컬럼 규칙, {시나리오}_feature_columns.json 순서)
출력: 시나리오별 등급 분류 + 회귀 타깃(0~1)
학습데이터: Input/scenario_pipeline/out/all_windows_full.csv (93,842 windows, 세션단위 층화 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 다중분류 등급이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). F1 '위험'은 규칙 게이트 담당.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support

from Model.engines.dnn_engine import DNNEngine, RULE_OVERRIDE_THRESHOLD
from Model.training.dataset import FULL_CSV_PATH, load_dataset
from Model.training.train_f1 import SEED

_HERE = os.path.dirname(os.path.abspath(__file__))


def align_features(X: np.ndarray, feats: list, target_order: list) -> np.ndarray:
    """열 순서를 artifacts의 feature_columns 순서로 재배열.
    (train_ready.csv와 all_windows_full.csv는 피처 집합은 같지만 열 순서가 달라,
    학습 당시 순서(artifacts json)에 맞춰야 배치 추론이 정합)"""
    missing = [c for c in target_order if c not in feats]
    assert not missing, f"데이터에 없는 학습 피처: {missing}"
    perm = [feats.index(c) for c in target_order]
    return X[:, perm]


def batch_dnn_predict(engine: DNNEngine, X_scaled: np.ndarray):
    """스케일 완료된 피처 행렬 → (class_idx, [reg 배열...]) 배치 추론."""
    engine.model.eval()
    preds, regs_acc = [], None
    with torch.no_grad():
        for i in range(0, len(X_scaled), 4096):
            logits, regs = engine.model(torch.tensor(X_scaled[i:i + 4096]))
            preds.append(logits.argmax(1).numpy())
            if regs_acc is None:
                regs_acc = [[] for _ in regs]
            for j, r in enumerate(regs):
                regs_acc[j].append(r.numpy())
    return np.concatenate(preds), [np.concatenate(r) for r in regs_acc]


def md_confusion(cm: np.ndarray, classes) -> str:
    head = "| 실제\\예측 | " + " | ".join(str(c) for c in classes) + " |"
    sep = "|---" * (len(classes) + 1) + "|"
    rows = [f"| **{classes[i]}** | " + " | ".join(f"{v:,}" for v in cm[i]) + " |"
            for i in range(len(classes))]
    return "\n".join([head, sep] + rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="F1")
    a = ap.parse_args()
    s = a.scenario

    data = load_dataset(scenario=s, seed=SEED)
    df, feats, classes = data["df"], data["feature_cols"], data["classes"]
    reg_cols = data["reg_cols"]
    test = data["test"]
    test_df = df.iloc[test["idx"]]
    y_true = test["y_class"]
    n_cls = len(classes)

    engine = DNNEngine(s)
    X_test = align_features(test["X"], feats, engine.feature_columns)
    dnn_pred, dnn_regs = batch_dnn_predict(engine, X_test)

    # ── 분류 지표 (support 0 클래스는 macro에서 제외 표시) ──
    prec, rec, f1c, support = precision_recall_fscore_support(
        y_true, dnn_pred, labels=range(n_cls), zero_division=0)
    present = [i for i in range(n_cls) if support[i] > 0]
    excluded = [classes[i] for i in range(n_cls) if support[i] == 0]
    macro_f1 = f1_score(y_true, dnn_pred, labels=present, average="macro")
    cm = confusion_matrix(y_true, dnn_pred, labels=range(n_cls))

    # ── 회귀 ──
    reg_rows = []
    for j, c in enumerate(reg_cols):
        yt = test["y_reg"][c]
        mae = float(np.abs(dnn_regs[j] - yt).mean())
        corr = float(np.corrcoef(dnn_regs[j], yt)[0, 1])
        reg_rows.append((c, mae, corr))

    # ── 최소 클래스 세션 수 (split별) ──
    from Model.training.dataset import SCENARIO_LABELS
    lcol = SCENARIO_LABELS[s]["class_col"]
    counts_all = np.bincount(data["train"]["y_class"], minlength=n_cls) \
        + np.bincount(data["val"]["y_class"], minlength=n_cls) \
        + np.bincount(test["y_class"], minlength=n_cls)
    min_i = int(np.argmin(np.where(counts_all > 0, counts_all, np.inf)))
    min_cls = classes[min_i]
    sess_rows = []
    for name in ("train", "val", "test"):
        sub = df.iloc[data[name]["idx"]]
        m = sub[lcol] == min_cls
        sess_rows.append((name, int(m.sum()), sub.loc[m, "session_id"].nunique()))

    # ── 최상급(가장 위험) 클래스 recall ──
    top_i = n_cls - 1
    top_present = support[top_i] > 0

    # ── F1 하이브리드: 규칙 게이트 통계 ──
    gate_lines = []
    if s == "F1":
        from Model.engines.rule_engine import RuleEngine
        from Model.training.dataset import RISK_CLASSES
        rule = RuleEngine("F1")
        imputed = test_df[feats].fillna(pd.Series(data["impute_medians"]))
        rule_out = [rule.predict(r) for r in imputed.to_dict("records")]
        rule_e1 = np.array([o["e1"] for o in rule_out])
        rule_pred = np.array([RISK_CLASSES.index(o["risk_level"]) for o in rule_out])
        n_gate = int((rule_e1 >= RULE_OVERRIDE_THRESHOLD).sum())
        # 3클래스 상호 비교 (rule 라벨이 위험이면 DNN 3클래스 밖 → 불일치 처리)
        agree = float((rule_pred == dnn_pred).mean())
        gate_lines = [
            "## 하이브리드 규칙 게이트 (F1 전용)",
            "",
            f"- DNN은 4클래스 구조(정본에 '위험' 0건 → class weight 0, 데이터 수급 시 "
            f"weight 자동 복원). 그때까지 '위험'은 RuleEngine e1 ≥ "
            f"{RULE_OVERRIDE_THRESHOLD} 오버라이드가 담당 (`rule_override` flag).",
            f"- 게이트는 DNN e1 회귀 출력을 사용하지 않음 — 학습 데이터 y_e1 최대 0.72라 "
            f"임계 도달 불가.",
            f"- test set 게이트 발동: **{n_gate:,}건 / {len(y_true):,}건** "
            f"(rule e1 최대 {rule_e1.max():.4f})",
            f"- RuleEngine(임계 라벨) vs DNN 일치율: {agree * 100:.2f}%",
            "",
        ]

    ckpt = torch.load(os.path.join(os.path.dirname(_HERE), "engines", "artifacts",
                                   f"{s.lower()}_dnn_v1.pt"),
                      map_location="cpu", weights_only=False)

    lines = [
        f"# {s} DNN v1 평가 리포트",
        "",
        f"- 데이터: `{os.path.relpath(FULL_CSV_PATH, os.path.dirname(os.path.dirname(_HERE))).replace(os.sep, '/')}` "
        f"({len(df):,} windows, 세션 단위 층화 70/15/15 분할, seed={SEED})",
        f"- 라벨: `{lcol}` ({n_cls}클래스: {classes}) · 회귀: {reg_cols}",
        f"- 피처: {len(feats)}종 (135컬럼 규칙 — A2/E1/E2 관련 47종 제외)",
        f"- test set: {len(y_true):,} windows",
        f"- 학습 파라미터: `{ckpt.get('train_params', {})}`",
        "",
        "## 1. 분류 성능 (test set)",
        "",
        "| 클래스 | precision | recall | F1 | support |",
        "|---|---|---|---|---|",
    ]
    for i in range(n_cls):
        mark = " ⚠️" if i == top_i else ""
        if support[i] == 0:
            lines.append(f"| {classes[i]}{mark} | — | — | — | 0 (**test 0건 — 지표 제외**) |")
        else:
            lines.append(f"| {classes[i]}{mark} | {prec[i]:.4f} | {rec[i]:.4f} "
                         f"| {f1c[i]:.4f} | {support[i]:,} |")
    lines += [
        "",
        f"**macro-F1 = {macro_f1:.4f}**"
        + (f" (test 0건 클래스 제외: {excluded})" if excluded else ""),
        "",
    ]
    if top_present:
        lines += [
            f"### ⚠️ 최상급 '{classes[top_i]}' recall = {rec[top_i]:.4f}",
            f"안전 시스템 특성상 미탐이 치명적이므로 별도 강조. "
            f"{support[top_i]:,}건 중 {cm[top_i, top_i]:,}건 탐지, "
            f"미탐 {support[top_i] - cm[top_i, top_i]:,}건.",
            "",
        ]
    else:
        lines += [f"### ⚠️ 최상급 '{classes[top_i]}'는 test 0건 — recall 산출 불가", ""]
    lines += [
        f"### 최소 클래스 = '{min_cls}' (전체 {int(counts_all[min_i]):,}건)",
        "",
        "| split | 행 수 | 세션 수 |",
        "|---|---|---|",
    ]
    lines += [f"| {n} | {r:,} | {se} |" for n, r, se in sess_rows]
    lines += [
        "",
        "## 2. Confusion Matrix (test set)",
        "",
        md_confusion(cm, classes),
        "",
        "## 3. 회귀 성능 (규칙 공식 출력 대비)",
        "",
        "| 타깃 | MAE | 상관계수(Pearson) |",
        "|---|---|---|",
    ]
    lines += [f"| {c} | {mae:.4f} | {corr:.4f} |" for c, mae, corr in reg_rows]
    lines += [""] + gate_lines

    report = "\n".join(lines)
    report_path = os.path.join(_HERE, f"report_{s.lower()}_dnn_v1.md")
    with open(report_path, "w", encoding="utf-8") as fp:
        fp.write(report)
    print(report)
    print(f"[report] → {report_path}")


if __name__ == "__main__":
    main()
