"""
[MODEL SPEC SIGNATURE]
파일: Model/training/check_engines.py
작성: 주효준 (B파트/Model) · 2026-08-23 · branch: feat/model-engine-v1
역할: 완료 기준 검증 — RuleEngine↔f1_model 동일 출력(10건), 매핑 검증, DNNEngine 실동작
입력: window feature 38종 = 집계 33 + window_size 원핫 5 (식별자 6·라벨 6 제외, feature_columns.json 순서)
출력: risk_level(4클래스) + e1/e2(0~1)
학습데이터: Input/F1/synth/windows/window_dataset_sample.csv (100,000 windows, 세션단위 분할)
손실함수: CrossEntropy(class weight) + SmoothL1 — 라벨이 4등급 다중분류이므로 CE 적용
비고: 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 정본 168컬럼 학습셋 수급 시 재학습 예정.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import numpy as np

from Model.dto5 import risk_level
from Model.engines.rule_engine import RuleEngine, window_row_to_rule_features
from Model.f1_model import compute_e1_e2
from Model.training.dataset import load_dataframe, feature_columns


def check_rule_engine(df, n=10, seed=42):
    """완료 기준 1: RuleEngine이 기존 f1_model과 동일 출력인지 샘플 n건 비교."""
    engine = RuleEngine("F1")
    rng = np.random.RandomState(seed)
    idx = rng.choice(len(df), n, replace=False)
    ok = 0
    print(f"=== [1] RuleEngine vs f1_model 비교 ({n}건) ===")
    for i in idx:
        row = df.iloc[i].to_dict()
        # 기존 f1_model 직접 호출
        rule_feats = window_row_to_rule_features(row)
        e1_ref, e2_ref = compute_e1_e2(rule_feats)
        _, label_ref = risk_level(max(e1_ref, e2_ref))
        # RuleEngine 경유
        out = engine.predict(row)
        match = (out["e1"] == e1_ref and out["e2"] == e2_ref
                 and out["risk_level"] == label_ref)
        ok += match
        # 데이터 라벨(y_e1/y_e2)과의 정합도 함께 표시 (매핑 검증)
        de1, de2 = abs(out["e1"] - row["y_e1"]), abs(out["e2"] - row["y_e2"])
        print(f"  row {i:>6}: engine(e1={out['e1']:.4f}, e2={out['e2']:.4f}, {out['risk_level']}) "
              f"vs f1_model(e1={e1_ref:.4f}, e2={e2_ref:.4f}, {label_ref}) "
              f"{'일치' if match else '불일치!'} | y라벨과 차이 e1={de1:.4f} e2={de2:.4f}")
    print(f"  → {ok}/{n} 일치")
    assert ok == n, "RuleEngine 출력이 f1_model과 다름!"


def check_mapping(df):
    """window→rule 매핑이 y_e1/y_e2 라벨을 재현하는지 전수 확인 (window_size>1 포함)."""
    print("=== [보조] 매핑 검증: RuleEngine e1/e2 vs y_e1/y_e2 (전수) ===")
    engine = RuleEngine("F1")
    feats = feature_columns(df)
    sample = df.dropna(subset=feats)  # 결측행 제외(라벨 생성 시 원값 기준)
    e1s = np.array([engine.predict(r)["e1"] for r in sample[feats].to_dict("records")])
    e2s = np.array([engine.predict(r)["e2"] for r in sample[feats].to_dict("records")])
    d1 = np.abs(e1s - sample["y_e1"].values)
    d2 = np.abs(e2s - sample["y_e2"].values)
    print(f"  |e1-y_e1| max={d1.max():.4f} mean={d1.mean():.6f} / "
          f"|e2-y_e2| max={d2.max():.4f} mean={d2.mean():.6f} (n={len(sample):,})")


def check_dnn_engine(df, seed=7):
    """완료 기준 5: DNNEngine.predict() 실동작 — CSV 임의 1행 → dict 반환 확인."""
    from Model.engines import get_engine
    print("=== [5] DNNEngine.predict() 실동작 ===")
    engine = get_engine("F1", "dnn")
    rng = np.random.RandomState(seed)
    i = int(rng.choice(len(df)))
    row = df.iloc[i].to_dict()
    out = engine.predict(row)
    print(f"  row {i}: {out}")
    print(f"  (참고: y_risk_level={row['y_risk_level']}, y_e1={row['y_e1']}, y_e2={row['y_e2']})")
    required = {"risk_level": str, "e1": float, "e2": float, "confidence": float, "engine": str}
    for k, t in required.items():
        assert isinstance(out[k], t), f"{k} 타입 불일치: {type(out[k])}"
    assert 0.0 <= out["e1"] <= 1.0 and 0.0 <= out["e2"] <= 1.0
    print("  → 반환 dict 키·타입·범위 정상")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", choices=["rule", "mapping", "dnn", "all"], default="rule")
    args = ap.parse_args()
    df = load_dataframe()
    if args.step in ("rule", "all"):
        check_rule_engine(df)
    if args.step in ("mapping", "all"):
        check_mapping(df)
    if args.step in ("dnn", "all"):
        check_dnn_engine(df)
