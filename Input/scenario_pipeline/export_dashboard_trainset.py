# -*- coding: utf-8 -*-
"""
export_dashboard_trainset.py — 대시보드 관찰용 통합 학습셋 산출
================================================================
scenario_synth(통합 세션) + window_features_generic(정답 라벨)을 실행해
대시보드 trainset 리더가 읽는 표준 산출물 2개를 out/ 아래에 생성하는 스크립트.

  out/all_sessions.csv      통합 세션 신호 (시나리오별 분리는 대시보드가 수행)
  out/all_windows_w1.csv    분 단위(window_size=1) 규칙 오라클 정답 라벨

대시보드는 분 단위 라벨만 사용하므로 window_size=1만 내보내 파일 크기 절감.
전체 윈도우 학습셋(1/3/5/10/13)이 필요하면 window_features_generic을 직접 실행.

사용:
  python export_dashboard_trainset.py --sessions 60 --minutes 45
"""
from __future__ import annotations
import argparse
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import csv

import window_features_generic as WFG
from scenario_spec import REGISTRY
from scenario_synth import build_sessions


def _attachable_specs(sessions_csv: str):
    """세션 CSV가 방출한 신호만으로 부착 가능한 스펙 선별.

    스펙은 등록됐으나 세션 synth가 아직 신호를 방출하지 않는 시나리오
    (예: A5 — 사고 클러스터 신호 방출 대기)는 건너뛰고 사유를 출력한다.
    """
    with open(sessions_csv, encoding="utf-8") as fp:
        header = set(csv.DictReader(fp).fieldnames or [])
    usable, skipped = [], []
    for spec in REGISTRY.values():
        dyn, ctx = spec.signals()
        missing = [name for name in list(dyn) + list(ctx) if name not in header]
        if missing:
            skipped.append((spec.id, missing))
        else:
            usable.append(spec)
    for scenario_id, missing in skipped:
        print(f"제외: {scenario_id} — 세션 미방출 신호 {missing}")
    return tuple(usable)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", type=int, default=60)
    ap.add_argument("--minutes", type=int, default=45)
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--seed", type=int, default=20260804)
    ap.add_argument("--skip-sessions", action="store_true",
                    help="기존 out/all_sessions.csv 재사용 여부")
    a = ap.parse_args()

    sessions_csv = os.path.join(_HERE, "out", "all_sessions.csv")
    labels_csv = os.path.join(_HERE, "out", "all_windows_w1.csv")

    if not a.skip_sessions:
        path, meta = build_sessions(a.sessions, a.minutes, sessions_csv,
                                    os.path.join(_HERE, a.data_dir), a.seed)
        print(f"세션 산출 완료: {path} (아키타입 {meta['archetype_counts']})")

    # 분 단위 라벨만 필요하므로 window_size=1 한정 (엔진 무수정, 크기 절감 목적)
    original_sizes = WFG.WINDOW_SIZES
    WFG.WINDOW_SIZES = [1]
    try:
        wid, dists = WFG.build_windows_to_csv(
            sessions_csv, labels_csv, specs=_attachable_specs(sessions_csv))
    finally:
        WFG.WINDOW_SIZES = original_sizes

    print(f"라벨 산출 완료: {labels_csv} (행 {wid}개)")
    for grade_col, counter in dists.items():
        print(f"  {grade_col}: {dict(counter)}")


if __name__ == "__main__":
    main()
