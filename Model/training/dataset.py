"""
[MODEL SPEC SIGNATURE]
파일: Model/training/dataset.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: CSV 로드, 피처/라벨 분리, 세션 단위 층화 분할(StratifiedGroupKFold), StandardScaler, median 대치
입력: 시나리오별 X 피처 102종 = 집계 97 + window_size 원핫 5 (135컬럼 규칙 — A2/E1/E2 관련 47종 제외)
출력: 시나리오별 등급 분류(SCENARIO_LABELS.class_col) + 회귀 타깃(0~1)
학습데이터: Input/scenario_pipeline/out/all_windows_full.csv (93,842 windows, 세션단위 층화 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 다중분류 등급이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 구 46컬럼 샘플셋 경로는 prepare()로 유지.
"""
import os

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import StandardScaler

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CSV_PATH = os.path.join(REPO_ROOT, "Input", "F1", "synth", "windows", "window_dataset_sample.csv")

# window_size는 식별자가 아니라 피처(원-핫)로 사용 — 1/3/5/10/13분 5종이 섞여
# 있어 창 길이 정보 없이는 시간 스케일이 구분되지 않음.
ID_COLUMNS = ["window_id", "session_id", "persona_name", "age",
              "situation", "start_min"]                          # 식별자 6
LABEL_COLUMNS = ["y_e1", "y_e2", "y_risk_level", "y_fatigue_state",
                 "y_outcome", "label_disagreement_flag"]         # 라벨 6

WINDOW_SIZES = [1, 3, 5, 10, 13]                                 # 창 길이 5종(분)

RISK_CLASSES = ["정상", "주의", "경고", "위험"]                    # 4클래스 고정 순서
RISK_TO_IDX = {c: i for i, c in enumerate(RISK_CLASSES)}

# ── 정본 통합 학습셋 (Input/scenario_pipeline 파이프라인 산출물) ──
# [14차] 성현님 인계 정본 out_bukhan/train_ready.csv (94,147행 × 205컬럼 = X 154 + y 51).
#   md5는 동봉 dataset_manifest.json이 정본 — 배치 시 --verify로 대조 완료(exit 0).
#   135컬럼 규칙은 폐기됐다 (docs/INTERFACE_CONTRACT.md §2): A2/E1/E2가 READY로
#   올라가 9종 전량 라벨이 정본이며, 종전 기준으로 받으면 157컬럼이 조용히 빠진다.
# 구본(8/24 out/train_ready.csv)은 out/train_ready_pre14.bak으로 보존.
FULL_CSV_PATH = os.path.join(REPO_ROOT, "Input", "scenario_pipeline",
                             "out_bukhan", "train_ready.csv")

_STATS = ["mean", "max", "min", "std", "slope"]
# 135컬럼 규칙: 격리 시나리오(A2/E1/E2) 관련 X 47종 제외
#   A2: dist_to_sighting_m(×5) + sighting_recency_h/animal_risk_grade(__last) = 7
#   E1: motion_anomaly, impact_peak_g, impact_recency_min,
#       no_motion_dur_min, no_response_dur_min (×5) = 25
#   E2: weather_risk_score, weather_deterioration_dur_min, lightning_flag (×5) = 15
_EXCLUDED_SIGNALS = [
    "dist_to_sighting_m",                                        # A2
    "motion_anomaly", "impact_peak_g", "impact_recency_min",     # E1
    "no_motion_dur_min", "no_response_dur_min",                  # E1
    "weather_risk_score", "weather_deterioration_dur_min",       # E2
    "lightning_flag",                                            # E2
]
_EXCLUDED_LAST = ["sighting_recency_h__last", "animal_risk_grade__last"]  # A2 컨텍스트
EXCLUDED_X_COLUMNS = tuple(f"{sig}__{st}" for sig in _EXCLUDED_SIGNALS
                           for st in _STATS) + tuple(_EXCLUDED_LAST)
assert len(EXCLUDED_X_COLUMNS) == 47, len(EXCLUDED_X_COLUMNS)

# 시나리오 → 라벨 컬럼 매핑 (정박점 6종 — A2/E1/E2는 격리로 학습 제외)
# classes=None이면 데이터의 정수 등급을 정렬해 그대로 사용
SCENARIO_LABELS = {
    # F1: 4클래스 완전 학습. [14차] 정본에 '위험' 972건이 실려 class weight가
    #     자동 복원됐다. DNNEngine 규칙 게이트(rule e1 ≥ 0.85)는 이중 안전장치로 유지.
    "F1": {"class_col": "y_risk_level", "classes": RISK_CLASSES,
           "reg_cols": ("y_e1", "y_e2")},
    # A1: y_a1_label(문자열) 사용 — y_a1_level은 {0,1,2,4}로 3이 비어 있어
    #     순서형 사용 금지 (HANDOFF §3: R_INNER 하드룰이 level을 4로 세팅).
    #     [14차] 라벨 분포 재정박(경고 18,256 > 주의 12,976) — weight는 재산출.
    "A1": {"class_col": "y_a1_label", "classes": RISK_CLASSES, "reg_cols": ("y_a1",)},
    "F2": {"class_col": "y_f2_level", "classes": None,
           "reg_cols": ("y_f2_risk", "y_f2_combined")},
    "F3": {"class_col": "y_f3_level", "classes": None, "reg_cols": ("y_f3",)},
    "F4": {"class_col": "y_f4_action_code", "classes": None,
           "reg_cols": ("y_f4_course", "y_f4_combined")},
    "A5": {"class_col": "y_a5_level", "classes": None,
           "reg_cols": ("y_a5_1", "y_a5_2")},
}


def load_dataframe(csv_path: str = CSV_PATH) -> pd.DataFrame:
    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    return df


def add_window_size_onehot(df: pd.DataFrame) -> pd.DataFrame:
    """window_size(1/3/5/10/13분) 원-핫 피처 5종 추가."""
    found = set(df["window_size"].unique())
    assert found <= set(WINDOW_SIZES), f"정의 밖 window_size 존재: {found - set(WINDOW_SIZES)}"
    new = {f"window_size__{ws}": (df["window_size"] == ws).astype("float32")
           for ws in WINDOW_SIZES if f"window_size__{ws}" not in df.columns}
    if new:  # concat 일괄 추가 (컬럼별 insert 반복 시 fragmentation 경고)
        df = pd.concat([df, pd.DataFrame(new, index=df.index)], axis=1)
    return df


# [14차] 위치 좌표는 지도 표시용(창의 마지막 분 값)이라 모델 입력 금지 (HANDOFF §3)
LOCATION_COLUMNS = ["user_lat", "user_lon"]


def feature_columns(df: pd.DataFrame) -> list:
    """{센서}__{통계} 집계 + window_size 원-핫 (식별자·위치·라벨(y_*)·원 window_size 제외)."""
    cols = [c for c in df.columns
            if c not in ID_COLUMNS + LABEL_COLUMNS + LOCATION_COLUMNS
            and c != "window_size"
            and not c.startswith("y_") and c != "label_disagreement_flag"]
    assert all("__" in c for c in cols), f"피처 형식 위반 컬럼: {[c for c in cols if '__' not in c]}"
    return cols


def _print_class_table(df: pd.DataFrame, splits: dict,
                       label_col: str = "y_risk_level", classes=None):
    """split별 클래스 분포 표 출력 (행 수·비율·최상급 클래스 세션 수)."""
    if classes is None:
        classes = RISK_CLASSES if label_col == "y_risk_level" \
            else sorted(df[label_col].unique())
    top = classes[-1]  # 최상급(가장 위험) 클래스
    print(f"[split] 클래스 분포 ({label_col}):")
    header = f"  {'split':<6} | " + " | ".join(f"{c!s:>14}" for c in classes) \
             + f" | {'합계':>7} | 최상급({top!s}) 세션"
    print(header)
    print("  " + "-" * (len(header) - 2))
    for name, idx in splits.items():
        sub = df.iloc[idx]
        total = len(sub)
        cells = []
        for c in classes:
            n = int((sub[label_col] == c).sum())
            cells.append(f"{n:>6,}({n / total * 100:5.2f}%)")
        top_sessions = sub.loc[sub[label_col] == top, "session_id"].nunique()
        print(f"  {name:<6} | " + " | ".join(cells) + f" | {total:>7,} | {top_sessions}")


def session_split(df: pd.DataFrame, seed: int = 42,
                  label_col: str = "y_risk_level", classes=None):
    """StratifiedGroupKFold 기반 세션 단위 train 70 / val 15 / test 15 분할.
    세션 단위 분리 유지(누수 방지) + 상위 등급 세션이 각 split에 비례 배분되도록
    행 단위 label_col로 층화. (행 단위 랜덤 분할 금지)"""
    y = df[label_col].values
    groups = df["session_id"].values

    # 1단계: 10-fold 층화 그룹 분할 → 7개 fold(≈70%) train, 3개 fold(≈30%) rest
    sgkf = StratifiedGroupKFold(n_splits=10, shuffle=True, random_state=seed)
    fold_test_idx = [te for _, te in sgkf.split(df, y, groups)]
    train_idx = np.concatenate(fold_test_idx[:7])
    rest_idx = np.concatenate(fold_test_idx[7:])

    # 2단계: rest를 2-fold 층화 그룹 분할 → val 15 / test 15
    rest = df.iloc[rest_idx]
    sgkf2 = StratifiedGroupKFold(n_splits=2, shuffle=True, random_state=seed)
    val_rel, test_rel = next(sgkf2.split(rest, rest[label_col].values,
                                         rest["session_id"].values))
    val_idx, test_idx = rest_idx[val_rel], rest_idx[test_rel]

    tr_s = set(df.iloc[train_idx]["session_id"])
    va_s = set(df.iloc[val_idx]["session_id"])
    te_s = set(df.iloc[test_idx]["session_id"])
    overlap = (tr_s & va_s) | (tr_s & te_s) | (va_s & te_s)
    print(f"[split] 세션 수 train/val/test = {len(tr_s)}/{len(va_s)}/{len(te_s)}, "
          f"행 수 = {len(train_idx)}/{len(val_idx)}/{len(test_idx)}")
    print(f"[split] session_id 교집합 = {len(overlap)}개 (0이어야 정상)")
    assert not overlap, "세션 누수 발생!"
    _print_class_table(df, {"train": train_idx, "val": val_idx, "test": test_idx},
                       label_col=label_col, classes=classes)
    return train_idx, val_idx, test_idx


def prepare(csv_path: str = CSV_PATH, seed: int = 42, verbose: bool = True):
    """반환: dict(splits, scaler, feature_cols, impute_medians, class_weights, df)."""
    df = load_dataframe(csv_path)
    df = add_window_size_onehot(df)
    feats = feature_columns(df)
    if verbose:
        print(f"[data] {df.shape[0]:,}행, 피처 {len(feats)}종 "
              f"(집계 {len(feats) - len(WINDOW_SIZES)} + window_size 원핫 {len(WINDOW_SIZES)})")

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


def load_dataset(scenario: str = "F1", csv_path: str = FULL_CSV_PATH,
                 seed: int = 42, verbose: bool = True):
    """정본 통합 학습셋(all_windows_full.csv)을 시나리오별 라벨로 로드 (정박점 6종).

    - X: 집계 피처에서 135컬럼 규칙(EXCLUDED_X_COLUMNS 47종 제외) 적용 + window_size 원핫
    - y: SCENARIO_LABELS[scenario]의 class_col(분류) / reg_cols(회귀)
    - 분할: 세션 단위 StratifiedGroupKFold 70/15/15 (class_col 기준 층화)
    반환: prepare()와 동일 구조, 단 라벨 키는 y_class / y_reg(dict).
    """
    if scenario not in SCENARIO_LABELS:
        raise KeyError(f"지원 시나리오: {list(SCENARIO_LABELS)} "
                       f"(A2/E1/E2는 격리 — 학습 제외)")
    cfg = SCENARIO_LABELS[scenario]
    label_col = cfg["class_col"]

    df = pd.read_csv(csv_path, encoding="utf-8-sig", low_memory=False)
    df = add_window_size_onehot(df)
    # [14차] 135컬럼 규칙(EXCLUDED_X_COLUMNS 47종 제외) 폐기 — 9종 전량 READY라
    # X 149종(dynamic 26×5 + context 14 __last + window_size 원핫 5) 전부 투입
    # (docs/HANDOFF.md §3 · INTERFACE_CONTRACT.md §2)
    feats = feature_columns(df)
    classes = list(cfg["classes"]) if cfg["classes"] else \
        [v.item() if hasattr(v, "item") else v for v in sorted(df[label_col].unique())]
    unmapped = set(df[label_col].unique()) - set(classes)
    assert not unmapped, f"{label_col}에 classes 밖 값 존재: {unmapped}"
    if verbose:
        print(f"[data:{scenario}] {df.shape[0]:,}행, 피처 {len(feats)}종 "
              f"(집계 {len(feats) - len(WINDOW_SIZES)} + window_size 원핫 {len(WINDOW_SIZES)}), "
              f"라벨 {label_col} ({len(classes)}클래스) + 회귀 {list(cfg['reg_cols'])}")

    # 결측률 출력
    miss = df[feats].isna().mean()
    miss = miss[miss > 0]
    if verbose:
        for c, r in miss.items():
            print(f"[missing] {c}: 결측률 {r * 100:.2f}%")
        if not len(miss):
            print("[missing] 결측 컬럼 없음")

    train_idx, val_idx, test_idx = session_split(df, seed=seed,
                                                 label_col=label_col, classes=classes)

    # median 대치 (train 기준) + 스케일 (train fit)
    medians = df.iloc[train_idx][feats].median(numeric_only=True)
    impute_medians = {c: float(medians[c]) for c in miss.index}
    for c, m in impute_medians.items():
        if verbose:
            print(f"[impute] {c}: {int(df[c].isna().sum())}건 → train median {m:.4f} 대치")
    X = df[feats].fillna(medians).values.astype(np.float32)
    scaler = StandardScaler().fit(X[train_idx])
    X = scaler.transform(X).astype(np.float32)

    to_idx = {v: i for i, v in enumerate(classes)}
    y_class = df[label_col].map(to_idx).values.astype(np.int64)
    y_reg = {c: df[c].values.astype(np.float32) for c in cfg["reg_cols"]}

    # class weight: train 존재 클래스만 역빈도 산정, 0건 클래스는 weight 0
    # (0건 클래스에 max(count,1) 역수를 주면 정규화가 무너져 실존 클래스가 전부 ~0이 됨)
    counts = np.bincount(y_class[train_idx], minlength=len(classes)).astype(np.float64)
    present = counts > 0
    weights = np.zeros(len(classes))
    weights[present] = counts[present].sum() / counts[present] / present.sum()
    weights[present] /= weights[present].mean()
    class_weights = weights.astype(np.float32)
    if verbose:
        if (~present).any():
            absent = [str(classes[i]) for i in np.where(~present)[0]]
            print(f"[class] train 0건 클래스 (weight 0 처리): {absent}")
        print(f"[class] CE class weight: "
              + ", ".join(f"{c}={w:.3f}" for c, w in zip(classes, class_weights)))

    def pack(idx):
        return {"X": X[idx], "y_class": y_class[idx],
                "y_reg": {c: arr[idx] for c, arr in y_reg.items()}, "idx": idx}

    return {
        "train": pack(train_idx), "val": pack(val_idx), "test": pack(test_idx),
        "scaler": scaler, "feature_cols": feats, "impute_medians": impute_medians,
        "class_weights": class_weights, "classes": classes,
        "reg_cols": list(cfg["reg_cols"]), "scenario": scenario, "df": df,
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default=None,
                    help="정박점 6종 중 하나(F1/A1/F2/F3/F4/A5) 또는 'all'. "
                         "미지정 시 기존 46컬럼 샘플셋 prepare() 실행")
    a = ap.parse_args()
    if a.scenario is None:
        prepare()
    else:
        targets = list(SCENARIO_LABELS) if a.scenario == "all" else [a.scenario]
        for s in targets:
            print(f"\n{'=' * 70}\n### {s}\n{'=' * 70}")
            load_dataset(scenario=s)
