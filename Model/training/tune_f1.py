"""
[MODEL SPEC SIGNATURE]
파일: Model/training/tune_f1.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: OPTUNA 하이퍼파라미터 튜닝 (objective=val macro-F1, 튜닝은 val만 사용)
입력: window feature 38종 = 집계 33 + window_size 원핫 5 (식별자 6·라벨 6 제외, feature_columns.json 순서)
출력: risk_level(4클래스) + e1/e2(0~1)
학습데이터: Input/F1/synth/windows/window_dataset_sample.csv (100,000 windows, 세션단위 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 4등급 다중분류이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 정본 168컬럼 학습셋 수급 시 재학습 예정.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import optuna

from Model.training.dataset import prepare
from Model.training.train_f1 import SEED, save_artifacts, train_model

STUDY_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "optuna_study_f1.csv")
N_TRIALS = 30
TIMEOUT_SEC = 1800


def main():
    data = prepare(seed=SEED)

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
    study.optimize(objective, n_trials=N_TRIALS, timeout=TIMEOUT_SEC, show_progress_bar=False)

    # trial별 파라미터+점수 전부 저장
    study.trials_dataframe().to_csv(STUDY_CSV, index=False, encoding="utf-8-sig")
    print(f"[study] {len(study.trials)} trials → {STUDY_CSV}")
    print(f"[best] val macro-F1 {study.best_value:.4f}, params {study.best_params}")

    # best params로 최종 재학습 → artifacts 저장
    best = dict(study.best_params)
    model, val_loss, val_f1 = train_model(data, epochs=30, patience=5, verbose=True, **best)
    print(f"[final] val loss {val_loss:.4f}, val macro-F1 {val_f1:.4f}")
    best.update({"epochs": 30, "patience": 5})
    save_artifacts(model, data, best)


if __name__ == "__main__":
    main()
