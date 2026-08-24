"""
[MODEL SPEC SIGNATURE]
파일: Model/training/rule_vs_dnn.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: 5종(F2/F3/A5/A1/F4) Rule↔DNN 비교표 통합 리포트 (report_rule_vs_dnn.md)
입력: 시나리오별 X 피처 102종 (135컬럼 규칙) · test set
출력: 규칙 라벨 대비 DNN 일치율 + 방향별(상향/하향) 불일치 분해
학습데이터: dataset.FULL_CSV_PATH (93,842 windows, 세션단위 층화 분할)
손실함수: 해당 없음 (평가 전용)
비고: 라벨 자체가 규칙 오라클 산출물이므로 규칙 재현율은 상한(≈100%) — DNN 일치율은 그 대비.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import numpy as np

from Model.engines.dnn_engine import DNNEngine
from Model.training.dataset import load_dataset
from Model.training.evaluate import align_features, batch_dnn_predict
from Model.training.train_f1 import SEED

SCENARIOS = ["F2", "F3", "A5", "A1", "F4"]
REPORT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "report_rule_vs_dnn.md")


def main():
    rows, detail_blocks = [], []
    for s in SCENARIOS:
        data = load_dataset(scenario=s, seed=SEED, verbose=False)
        classes = data["classes"]
        n_cls = len(classes)
        test = data["test"]
        y_rule = test["y_class"]          # 규칙 오라클이 생성한 라벨 (기준)
        engine = DNNEngine(s)
        X_test = align_features(test["X"], data["feature_cols"], engine.feature_columns)
        dnn_pred, _ = batch_dnn_predict(engine, X_test)

        n = len(y_rule)
        agree = int((dnn_pred == y_rule).sum())
        up = dnn_pred > y_rule            # 상향: DNN이 규칙보다 높은 등급
        down = dnn_pred < y_rule          # 하향: DNN이 규칙보다 낮은 등급 = 위험 과소평가
        top_i = n_cls - 1
        top_missed = int(((y_rule == top_i) & down).sum())
        top_n = int((y_rule == top_i).sum())

        rows.append((s, n, agree / n, int(up.sum()), int(down.sum()),
                     top_missed, top_n))

        # 하향 건의 규칙 라벨 분포
        down_dist = {str(classes[i]): int(((y_rule == i) & down).sum())
                     for i in range(n_cls) if int(((y_rule == i) & down).sum())}
        detail_blocks += [
            f"### {s}",
            "",
            f"- 클래스: {classes} · test {n:,}건",
            f"- DNN 일치 {agree:,}건 ({agree / n * 100:.2f}%) · "
            f"상향 {int(up.sum()):,}건 ({int(up.sum()) / n * 100:.2f}%) · "
            f"**하향 {int(down.sum()):,}건 ({int(down.sum()) / n * 100:.2f}%)**",
            f"- 하향 건의 규칙 라벨 분포: {down_dist}",
            f"- ⚠️ 최상급({classes[top_i]}) 하향 미탐: **{top_missed:,}건 / {top_n:,}건**",
            "",
        ]

    lines = [
        "# Rule ↔ DNN 비교 리포트 (5종: F2/F3/A5/A1/F4)",
        "",
        "> **기준선 주의**: 본 데이터의 라벨은 규칙 오라클(window_features_generic)이 "
        "생성했으므로, 규칙 엔진의 라벨 재현율은 정의상 **상한(≈100%)**이다. "
        "아래 DNN 일치율은 그 상한 대비 수치이며, DNN의 가치는 재현율이 아니라 "
        "일반화·연속 점수·규칙 미정의 구간 보간에 있다.",
        "",
        f"- 데이터: `Model/training/dataset.py FULL_CSV_PATH` (세션 단위 층화 70/15/15, seed={SEED})",
        "- 방향 정의(등급 서수 기준): 상향 = DNN이 규칙보다 높은 등급(과잉 경보), "
        "**하향 = DNN이 규칙보다 낮은 등급(위험 과소평가 — 안전상 치명)**",
        "",
        "## 요약표 (test set)",
        "",
        "| 시나리오 | test 건수 | 규칙 재현율(상한) | DNN 일치율 | 상향(과잉) | **하향(과소)** | 최상급 하향 미탐 |",
        "|---|---|---|---|---|---|---|",
    ]
    for s, n, acc, nup, ndown, tm, tn in rows:
        lines.append(f"| {s} | {n:,} | ≈100% | {acc * 100:.2f}% | {nup:,} "
                     f"| **{ndown:,}** | {tm:,}/{tn:,} |")
    lines += ["", "## 시나리오별 상세", ""] + detail_blocks

    report = "\n".join(lines)
    with open(REPORT_PATH, "w", encoding="utf-8") as fp:
        fp.write(report)
    print(report)
    print(f"[report] → {REPORT_PATH}")


if __name__ == "__main__":
    main()
