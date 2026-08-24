"""
[MODEL SPEC SIGNATURE]
파일: Model/training/make_train_ready.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: 학습셋 정식 생성 재현 스크립트 (READY 스펙 → out/train_ready.csv) + all_windows_full 동등성 비교
입력: Input/scenario_pipeline/out/all_sessions.csv (484 세션)
출력: Input/scenario_pipeline/out/train_ready.csv (정박점 6종 라벨 + 해당 신호만)
학습데이터: Input/scenario_pipeline/out/all_windows_full.csv 과의 동등성 검증 대상
손실함수: 해당 없음 (데이터 생성·검증 전용)
비고: 파이프라인 코드 무수정 — scenario_spec.READY / window_features_generic 를 호출만 한다.
"""
import argparse
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PIPELINE_DIR = os.path.join(REPO_ROOT, "Input", "scenario_pipeline")
FULL_CSV = os.path.join(PIPELINE_DIR, "out", "all_windows_full.csv")
READY_CSV = os.path.join(PIPELINE_DIR, "out", "train_ready.csv")


def build():
    """성현님 안내 호출의 재현: READY 스펙 전체로 윈도우 학습셋 생성."""
    os.chdir(PIPELINE_DIR)  # 파이프라인 내부 상대경로(data/ 등) 정합
    sys.path.insert(0, PIPELINE_DIR)
    from scenario_spec import READY
    import window_features_generic as e
    n, d = e.build_windows_to_csv("out/all_sessions.csv", "out/train_ready.csv",
                                  specs=tuple(READY.values()))
    print(f"[build] train_ready.csv 행 {n:,}개, READY 스펙 {len(READY)}종: {list(READY)}")
    return n, d


def compare():
    """train_ready.csv vs all_windows_full.csv 동등성 비교 (행 수·컬럼·피처 집합)."""
    sys.path.insert(0, REPO_ROOT)
    import pandas as pd
    from Model.training.dataset import (EXCLUDED_X_COLUMNS, ID_COLUMNS,
                                        feature_columns, load_dataframe)

    full = pd.read_csv(FULL_CSV, encoding="utf-8-sig", low_memory=False)
    ready = pd.read_csv(READY_CSV, encoding="utf-8-sig", low_memory=False)
    print(f"[compare] all_windows_full: {full.shape[0]:,} x {full.shape[1]}")
    print(f"[compare] train_ready:      {ready.shape[0]:,} x {ready.shape[1]}")
    print(f"[compare] 행 수 일치: {full.shape[0] == ready.shape[0]}")
    print(f"[compare] train_ready 컬럼 135인지: {ready.shape[1] == 135} ({ready.shape[1]})")

    # dataset.py 방식: all_windows_full 피처(집계, 원핫 제외)에서 47종 제외
    full_feats = set(feature_columns(full)) - set(EXCLUDED_X_COLUMNS)
    ready_feats = set(feature_columns(ready))
    print(f"[compare] 피처 집합: full−47 = {len(full_feats)}종, ready = {len(ready_feats)}종")
    only_full = sorted(full_feats - ready_feats)
    only_ready = sorted(ready_feats - full_feats)
    if not only_full and not only_ready:
        print("[compare] 피처 집합 동일 ✓")
    else:
        print(f"[compare] full에만 있음({len(only_full)}): {only_full}")
        print(f"[compare] ready에만 있음({len(only_ready)}): {only_ready}")

    # 라벨 컬럼 차이도 참고 출력
    full_y = {c for c in full.columns if c.startswith("y_")}
    ready_y = {c for c in ready.columns if c.startswith("y_")}
    print(f"[compare] y 라벨: full {len(full_y)} / ready {len(ready_y)}, "
          f"full에만: {sorted(full_y - ready_y)}")

    # 공통 컬럼 값 동등성 (표본): 동일 행 순서 가정 검증
    if full.shape[0] == ready.shape[0]:
        common = [c for c in ready.columns if c in full.columns]
        sample_idx = list(range(0, full.shape[0], max(1, full.shape[0] // 500)))
        eq = full.iloc[sample_idx][common].reset_index(drop=True) \
            .equals(ready.iloc[sample_idx][common].reset_index(drop=True))
        print(f"[compare] 공통 컬럼 값 표본 동등(500행 간격): {eq}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-build", action="store_true", help="비교만 수행")
    a = ap.parse_args()
    if not a.skip_build:
        build()
    compare()
