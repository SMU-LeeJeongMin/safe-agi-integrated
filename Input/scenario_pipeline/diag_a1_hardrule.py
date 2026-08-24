# -*- coding: utf-8 -*-
"""
diag_a1_hardrule.py — A1 하드룰에 '지정로 이탈' 조건을 붙이면 어떻게 되는가
==========================================================================
승인을 구하려면 **수치가 있어야 한다.** 같은 학습셋을 두 설정으로 라벨링해
등급 분포를 나란히 낸다. 코드는 바꾸지 않는다(플래그만 켜고 끈다).

사용:
  python diag_a1_hardrule.py --sessions out_bukhan/all_sessions.csv
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import numpy as np

import a1_params as AP
import window_features_generic as WFG
from scenario_spec import REGISTRY

ORDER = ("정상", "주의", "경고", "위험")


def _label(sessions_csv, offtrail):
    AP.HARD_RULE_INNER_REQUIRES_OFFTRAIL = offtrail
    out = os.path.join(tempfile.mkdtemp(), "w.csv")
    WFG.build_windows_to_csv(sessions_csv, out, specs=(REGISTRY["A1"],),
                             warn_default_specs=False)
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    return collections.Counter(r["y_a1_label"] for r in rows), rows


def _mono(c):
    return all(c[ORDER[i]] >= c[ORDER[i + 1]] for i in range(3))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", default=os.path.join("out_bukhan",
                                                       "all_sessions.csv"))
    a = ap.parse_args()
    p = a.sessions if os.path.isabs(a.sessions) else os.path.join(_HERE, a.sessions)
    if not os.path.exists(p):
        raise SystemExit(f"{p} 가 없습니다 — build_anchor_sets.py 를 먼저 실행하세요.")

    src = list(csv.DictReader(open(p, encoding="utf-8")))
    dh = np.array([float(r["dist_to_hazard_m"]) for r in src
                   if r.get("dist_to_hazard_m")], float)
    ot = np.array([float(r["off_trail_dist_m"]) for r in src
                   if r.get("off_trail_dist_m")], float)
    inner = dh <= AP.R_INNER
    print(f"■ 입력 {os.path.relpath(p, _HERE)}  분 {len(src):,}")
    print(f"   dist_to_hazard_m  p5 {np.percentile(dh,5):.0f} · "
          f"p50 {np.percentile(dh,50):.0f} · p95 {np.percentile(dh,95):.0f} m")
    print(f"   R_INNER({AP.R_INNER:.0f}m) 안 {int(inner.sum()):,}분 "
          f"({100*inner.mean():.1f}%)")
    if inner.any():
        oi = ot[inner]
        print(f"     그 중 지정로 이탈 {AP.OFFTRAIL_MIN_M:.0f}m 초과 "
              f"{int((oi > AP.OFFTRAIL_MIN_M).sum()):,}분 "
              f"({100*(oi > AP.OFFTRAIL_MIN_M).mean():.1f}%) · "
              f"이탈 중위 {np.median(oi):.1f}m")
        sits = collections.Counter(
            r["situation"] for r, k in zip(src, inner) if k)
        print(f"     아키타입 상위: {dict(sits.most_common(4))}")

    print("\n■ 등급 분포")
    rows = []
    for off in (False, True):
        c, _ = _label(p, off)
        tag = "현행(거리만)" if not off else "제안(거리+이탈)"
        line = " · ".join(f"{k} {c[k]:,}" for k in ORDER)
        print(f"   {tag:<16} {line}   단조감소 {'성립' if _mono(c) else '❌ 깨짐'}")
        rows.append((tag, c))
    AP.HARD_RULE_INNER_REQUIRES_OFFTRAIL = False   # 원상 복구

    a_, b_ = rows[0][1], rows[1][1]
    print("\n■ 무엇이 어디로 갔나")
    for k in ORDER:
        d = b_[k] - a_[k]
        if d:
            print(f"   {k:<4} {a_[k]:>7,} → {b_[k]:>7,}  ({d:+,})")
    print("\n⚠️ 이 스크립트는 플래그만 켜고 끈다 — 저장소 기본값은 그대로 False 다.")
    print("   승인되면 a1_params.HARD_RULE_INNER_REQUIRES_OFFTRAIL = True 로 바꾼다.")


if __name__ == "__main__":
    main()
