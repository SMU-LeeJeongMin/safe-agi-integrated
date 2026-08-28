"""
[MODEL SPEC SIGNATURE]
파일: Model/training/tune_f1.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: 시나리오 공용 OPTUNA 튜닝 (--scenario, objective=val macro-F1, 튜닝은 val만 사용)
입력: 시나리오별 X 피처 102종 = 집계 97 + window_size 원핫 5 (135컬럼 규칙, {시나리오}_feature_columns.json 순서)
출력: 시나리오별 등급 분류 + 회귀 타깃(0~1)
학습데이터: Input/scenario_pipeline/out/all_windows_full.csv (93,842 windows, 세션단위 층화 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 다중분류 등급이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). F1 '위험'은 DNNEngine 규칙 게이트 담당.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import optuna

from Model.training.dataset import load_dataset
from Model.training.train_f1 import SEED, save_artifacts, train_model

_HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="F1")
    ap.add_argument("--n-trials", type=int, default=20)
    ap.add_argument("--timeout", type=int, default=1200)
    a = ap.parse_args()

    data = load_dataset(scenario=a.scenario, seed=SEED)

    def objective(trial):
        params = {
            "hidden_dim": trial.suggest_categorical("hidden_dim", [64, 128, 256]),
            "n_layers": trial.suggest_categorical("n_layers", [2, 3, 4]),
            "lr": trial.suggest_float("lr", 1e-4, 1e-2, log=True),
            "dropout": trial.suggest_float("dropout", 0.0, 0.4),
            "batch_size": trial.suggest_categorical("batch_size", [256, 512]),
        }
        # objective는 validation macro-F1 (불균형 데이터라 accuracy 금지, test 접근 금지)
        _, _, val_f1 = train_model(data, epochs=30, patience=5, verbose=False,
                                   trial=trial, **params)
        return val_f1

    study = optuna.create_study(direction="maximize",
                                sampler=optuna.samplers.TPESampler(seed=SEED),
                                pruner=optuna.pruners.MedianPruner(n_warmup_steps=5))
    study.optimize(objective, n_trials=a.n_trials, timeout=a.timeout,
                   show_progress_bar=False)

    # trial별 파라미터+점수 전부 저장
    study_csv = os.path.join(_HERE, f"optuna_study_{a.scenario.lower()}.csv")
    study.trials_dataframe().to_csv(study_csv, index=False, encoding="utf-8-sig")
    print(f"[study] {len(study.trials)} trials → {study_csv}")
    print(f"[best] val macro-F1 {study.best_value:.4f}, params {study.best_params}")

    # best params로 최종 재학습 → artifacts 저장
    best = dict(study.best_params)
    model, val_loss, val_f1 = train_model(data, epochs=30, patience=5, verbose=True, **best)
    print(f"[final] val loss {val_loss:.4f}, val macro-F1 {val_f1:.4f}")
    best.update({"epochs": 30, "patience": 5})
    save_artifacts(model, data, best)


if __name__ == "__main__":
    main()
