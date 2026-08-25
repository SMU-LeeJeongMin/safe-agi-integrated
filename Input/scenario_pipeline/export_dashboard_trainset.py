# -*- coding: utf-8 -*-
"""
export_dashboard_trainset.py — 대시보드 관찰용 통합 학습셋 산출
================================================================
scenario_synth(통합 세션) + window_features_generic(정답 라벨)을 실행해
대시보드 trainset 리더가 읽는 표준 산출물 2개를 out/ 아래에 생성하는 스크립트.

  out/all_sessions.csv      통합 세션 신호 (시나리오별 분리는 대시보드가 수행)
  out/all_windows_w1.csv    분 단위(window_size=1) 규칙 오라클 정답 라벨

대시보드는 분 단위 라벨만 사용하므로 기본값은 window_size=1 만 내보내
파일 크기를 줄인다. **모델 학습셋은 전체 창(1/3/5/10/13)이 필요하다** —
종전에는 그 경로가 주석으로만 있어서(“window_features_generic 을 직접 실행”)
모델 담당이 스크립트를 우회해 손으로 호출해야 했다. 우회 경로는 산출물
이름·정박점 각인이 남지 않아 재현이 안 된다. 이제 플래그로 지원한다.

  --windows dashboard  (기본) w1 만 → out/all_windows_w1.csv
  --windows all                1/3/5/10/13 → out/train_ready.csv

어느 쪽이든 끝에 out/dataset_manifest.json 을 남긴다. **산출물은 자기가 어느
정박점 위에서 나왔는지 말할 수 있어야 한다** — 11차에 두 환경의 행 수가
94,147 대 94,007 로 갈렸는데, 각인이 없어 원인을 찾는 데 시간을 썼다
(원인은 .gitignore 대상인 data/*.json 이 환경마다 다른 것이었다).

사용:
  python export_dashboard_trainset.py --sessions 60 --minutes 45
  python export_dashboard_trainset.py --sessions 484 --windows all
"""
from __future__ import annotations
import argparse
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import csv

import dataset_manifest as DM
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
    ap.add_argument("--out-dir", default="out",
                    help="산출 폴더(기본 out/). 정박점 세트를 나눠 낼 때 쓴다.")
    ap.add_argument("--seed", type=int, default=20260804)
    ap.add_argument("--date", default=None,
                    help="세션 기준 날짜 YYYY-MM-DD (기본 f3_params.SESSION_DATE)")
    ap.add_argument("--skip-sessions", action="store_true",
                    help="기존 out/all_sessions.csv 재사용 여부")
    ap.add_argument("--windows", choices=("dashboard", "all"), default="dashboard",
                    help="dashboard=w1 만(대시보드용) · all=1/3/5/10/13 전체(모델 학습셋)")
    a = ap.parse_args()

    _out = os.path.join(_HERE, a.out_dir)
    os.makedirs(_out, exist_ok=True)
    sessions_csv = os.path.join(_out, "all_sessions.csv")
    labels_csv = os.path.join(_out,
                              "train_ready.csv" if a.windows == "all"
                              else "all_windows_w1.csv")

    if not a.skip_sessions:
        from datetime import date as _d
        path, meta = build_sessions(a.sessions, a.minutes, sessions_csv,
                                    os.path.join(_HERE, a.data_dir), a.seed,
                                    session_date=_d.fromisoformat(a.date) if a.date else None)
        print(f"세션 산출 완료: {path} (기준일 {meta['session_date']} · "
              f"아키타입 {meta['archetype_counts']})")

    # 대시보드는 분 단위만 쓴다 → w1 한정(엔진 무수정, 크기 절감).
    # 학습셋은 전체 창이 필요하다 → 엔진 기본값 그대로.
    original_sizes = WFG.WINDOW_SIZES
    if a.windows == "dashboard":
        WFG.WINDOW_SIZES = [1]
    try:
        wid, dists = WFG.build_windows_to_csv(
            sessions_csv, labels_csv, specs=_attachable_specs(sessions_csv))
    finally:
        WFG.WINDOW_SIZES = original_sizes

    print(f"라벨 산출 완료: {labels_csv} (행 {wid}개, 창 {sorted(WFG.WINDOW_SIZES) if a.windows == 'all' else [1]})")
    for grade_col, counter in dists.items():
        print(f"  {grade_col}: {dict(counter)}")
    # 🔴 [14차] 요건이라고 적어만 두고 **아무도 재지 않던** 자리.
    import dist_check as DC
    DC.report(dists)

    # ── 정박점 각인 ────────────────────────────────────────────
    out_dir = _out
    man = DM.build_manifest(data_dir=os.path.join(_HERE, a.data_dir), out_dir=out_dir,
                            outputs=("all_sessions.csv", os.path.basename(labels_csv)))
    DM.write_manifest(data_dir=os.path.join(_HERE, a.data_dir), out_dir=out_dir,
                      outputs=("all_sessions.csv", os.path.basename(labels_csv)))
    print()
    DM.print_manifest(man)
    st = man.get("stale") or {}
    if st.get("stale"):
        print("\n⚠️ 이 산출물은 **낡은 정박점** 위에서 만들어졌습니다 — "
              "매니페스트의 build 절과 anchors 절이 서로 다른 시점입니다.")
        print(f"   {st.get('why')}")
    elif st.get("comparable") is False:
        print(f"\n⚠️ {st.get('why')}")
    fb = (man.get("build") or {}).get("anchor_fallback")
    if fb:
        print(f"\n⚠️ 폴백 정박점이 있는 환경입니다: {fb}")
        print("   이 산출물의 행 수·등급 분포를 다른 환경의 값과 직접 비교하지 마십시오.")
        print("   비교는 out/dataset_manifest.json 을 주고받아 "
              "`python dataset_manifest.py --verify 상대매니페스트.json` 으로 하십시오.")


if __name__ == "__main__":
    main()
