"""
[MODEL SPEC SIGNATURE]
파일: Model/training/dataset.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: CSV 로드, 피처/라벨 분리, 세션 단위 분할(GroupShuffleSplit), StandardScaler, median 대치
입력: window feature 33종 (식별자 7·라벨 6 제외, feature_columns.json 순서)
출력: risk_level(4클래스) + e1/e2(0~1)
학습데이터: Input/F1/synth/windows/window_dataset_sample.csv (100,000 windows, 세션단위 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 4등급 다중분류이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 정본 168컬럼 학습셋 수급 시 재학습 예정.
"""
import os

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit
from sklearn.preprocessing import StandardScaler

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CSV_PATH = os.path.join(REPO_ROOT, "Input", "F1", "synth", "windows", "window_dataset_sample.csv")

ID_COLUMNS = ["window_id", "session_id", "persona_name", "age",
              "situation", "window_size", "start_min"]          # 식별자 7
LABEL_COLUMNS = ["y_e1", "y_e2", "y_risk_level", "y_fatigue_state",
                 "y_outcome", "label_disagreement_flag"]         # 라벨 6

RISK_CLASSES = ["정상", "주의", "경고", "위험"]                    # 4클래스 고정 순서
RISK_TO_IDX = {c: i for i, c in enumerate(RISK_CLASSES)}


def load_dataframe(csv_path: str = CSV_PATH) -> pd.DataFrame:
    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    return df


def feature_columns(df: pd.DataFrame) -> list:
    """{센서}__{통계} 형식의 피처 33종 (식별자·라벨 제외)."""
    cols = [c for c in df.columns if c not in ID_COLUMNS + LABEL_COLUMNS]
    assert all("__" in c for c in cols), f"피처 형식 위반 컬럼: {[c for c in cols if '__' not in c]}"
    return cols


def session_split(df: pd.DataFrame, seed: int = 42):
    """session_id 단위 train 70 / val 15 / test 15 분할 (행 단위 랜덤 분할 금지 — 누수 방지)."""
    groups = df["session_id"].values
    gss1 = GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=seed)
    train_idx, rest_idx = next(gss1.split(df, groups=groups))
    rest = df.iloc[rest_idx]
    gss2 = GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=seed)
    val_rel, test_rel = next(gss2.split(rest, groups=rest["session_id"].values))
    val_idx, test_idx = rest_idx[val_rel], rest_idx[test_rel]

    tr_s = set(df.iloc[train_idx]["session_id"])
    va_s = set(df.iloc[val_idx]["session_id"])
    te_s = set(df.iloc[test_idx]["session_id"])
    overlap = (tr_s & va_s) | (tr_s & te_s) | (va_s & te_s)
    print(f"[split] 세션 수 train/val/test = {len(tr_s)}/{len(va_s)}/{len(te_s)}, "
          f"행 수 = {len(train_idx)}/{len(val_idx)}/{len(test_idx)}")
    print(f"[split] session_id 교집합 = {len(overlap)}개 (0이어야 정상)")
    assert not overlap, "세션 누수 발생!"
    return train_idx, val_idx, test_idx


def prepare(csv_path: str = CSV_PATH, seed: int = 42, verbose: bool = True):
    """반환: dict(splits, scaler, feature_cols, impute_medians, class_weights, df)."""
    df = load_dataframe(csv_path)
    feats = feature_columns(df)
    if verbose:
        print(f"[data] {df.shape[0]:,}행 × {df.shape[1]}컬럼, 피처 {len(feats)}종")

    # 결측률 출력
    miss = df[feats].isna().mean()
    miss = miss[miss > 0]
    if verbose:
        if len(miss):
            for c, r in miss.items():
                print(f"[missing] {c}: 결측률 {r * 100:.2f}%")
        else:
            print("[missing] 결측 컬럼 없음")

    train_idx, val_idx, test_idx = session_split(df, seed=seed)

    # median 대치: train에서만 median 산출 후 전 구간 적용 (대치 내역 로그)
    medians = df.iloc[train_idx][feats].median(numeric_only=True)
    impute_medians = {}
    for c in miss.index:
        n_filled = int(df[c].isna().sum())
        impute_medians[c] = float(medians[c])
        if verbose:
            print(f"[impute] {c}: {n_filled}건 → train median {medians[c]:.4f} 대치")
    X = df[feats].fillna(medians).values.astype(np.float32)

    # 라벨
    y_risk = df["y_risk_level"].map(RISK_TO_IDX).values.astype(np.int64)
    assert not np.isnan(y_risk.astype(float)).any(), "y_risk_level에 매핑 안 되는 값 존재"
    y_e1 = df["y_e1"].values.astype(np.float32)
    y_e2 = df["y_e2"].values.astype(np.float32)

    # StandardScaler: train에서만 fit
    scaler = StandardScaler().fit(X[train_idx])
    X = scaler.transform(X).astype(np.float32)

    # class weight (train 분포 역수, 평균 1로 정규화)
    counts = np.bincount(y_risk[train_idx], minlength=len(RISK_CLASSES)).astype(np.float64)
    if verbose:
        dist = ", ".join(f"{c}={n:,}({n / counts.sum() * 100:.2f}%)"
                         for c, n in zip(RISK_CLASSES, counts))
        print(f"[class] train 분포: {dist}")
    weights = counts.sum() / np.maximum(counts, 1) / len(RISK_CLASSES)
    class_weights = (weights / weights.mean()).astype(np.float32)
    if verbose:
        print(f"[class] CE class weight: "
              + ", ".join(f"{c}={w:.3f}" for c, w in zip(RISK_CLASSES, class_weights)))

    def pack(idx):
        return {"X": X[idx], "y_risk": y_risk[idx], "y_e1": y_e1[idx], "y_e2": y_e2[idx],
                "idx": idx}

    return {
        "train": pack(train_idx), "val": pack(val_idx), "test": pack(test_idx),
        "scaler": scaler, "feature_cols": feats, "impute_medians": impute_medians,
        "class_weights": class_weights, "df": df,
    }


if __name__ == "__main__":
    prepare()
