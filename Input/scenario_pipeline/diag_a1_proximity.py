# -*- coding: utf-8 -*-
"""
diag_a1_proximity.py — A1 점수가 **어디서 오는지** 항별로 분해한다
====================================================================
14차에 노선이 실측 한 줄기(2.32 km)로 바뀌면서 A1 등급 단조감소가 깨졌다.

    정상 59,967 · 주의 12,976 · **경고 18,256** · 위험 2,948
                                    ↑ 주의보다 많다

## 왜 짐작으로 고치면 안 되나

컷오프를 옮기면 풀린다. 그런데 **컷오프는 옮길 수 없다.**

    CUT 0.25/0.50/0.70   [CONFIRMED] 교수님 승인 2026-08-10
                         회의록 타임라인 T0~T4 를 5/5 재현 (test_timeline)
    R_OUTER = 300 m      [CONFIRMED:MEASURED] 사고 31,526행 Ripley 링밀도
                         (300m 에서 배경 2.03배 · 750m 배경 수렴)

둘 다 정박점이다. 분포를 맞추려고 정박점을 움직이면 그건 정박이 아니라 맞춤이다.

## 그래서 잰다

    core = 0.45·prox + 0.25·off_trail + 0.20·slope + 0.10·density

각 항이 실제로 얼마를 내고 있는지, 어느 항이 경고컷(0.50)을 넘기는지 본다.
**분포를 적지 말고 재라** — 이 저장소의 원칙 그대로다.

## 사용

    python diag_a1_proximity.py --out-dir out_bukhan
    python diag_a1_proximity.py --out-dir out_cheonggye   # 대조군
"""
from __future__ import annotations
import argparse, csv, os, sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import a1_params as AP


def _utf8_stdout():
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


_utf8_stdout()

NEEDED = ("dist_to_hazard_m", "off_trail_dist_m", "slope_deg",
          "accident_density", "approaching_flag")


def load(path):
    cols = {c: [] for c in NEEDED}
    with open(path, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        miss = [c for c in NEEDED if c not in (rd.fieldnames or [])]
        if miss:
            raise SystemExit(f"컬럼이 없습니다: {miss}\n  있는 컬럼: {rd.fieldnames}")
        for row in rd:
            for c in NEEDED:
                v = row.get(c, "")
                cols[c].append(float(v) if v not in ("", None) else np.nan)
    return {c: np.asarray(v, float) for c, v in cols.items()}


def terms(d):
    """scenario_spec._a1_scores 와 **같은 식**. 여기서 다시 정의하지 않는다."""
    clip = lambda x: np.clip(np.nan_to_num(x, nan=0.0), 0.0, 1.0)
    prox = clip(1.0 - d["dist_to_hazard_m"] / AP.R_OUTER)
    off = clip(np.maximum(d["off_trail_dist_m"] - AP.OFF_TRAIL_BUFFER, 0.0) / AP.D_MAX)
    slope = clip((d["slope_deg"] - AP.SLOPE_LO) / (AP.SLOPE_HI - AP.SLOPE_LO))
    dens = clip(d["accident_density"])
    w = AP.W_A1
    core = (w["proximity"] * prox + w["off_trail"] * off
            + w["slope"] * slope + w["density"] * dens)
    return {"prox": prox, "off_trail": off, "slope": slope, "density": dens,
            "core": core,
            "기여_prox": w["proximity"] * prox, "기여_off": w["off_trail"] * off,
            "기여_slope": w["slope"] * slope, "기여_density": w["density"] * dens}


def q(a):
    a = a[np.isfinite(a)]
    if not len(a):
        return "(없음)"
    p = np.percentile(a, [25, 50, 75, 95])
    return (f"p25 {p[0]:6.3f} · p50 {p[1]:6.3f} · p75 {p[2]:6.3f} · "
            f"p95 {p[3]:6.3f} · max {a.max():6.3f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="out_bukhan")
    a = ap.parse_args()
    p = os.path.join(_HERE, a.out_dir, "all_sessions.csv")
    if not os.path.exists(p):
        raise SystemExit(f"세션 CSV 가 없습니다: {p}")

    d = load(p)
    t = terms(d)
    n = len(d["dist_to_hazard_m"])
    print(f"■ {a.out_dir} · 분단위 행 {n:,}")
    print(f"  컷오프 {AP.CUT_CAUTION}/{AP.CUT_WARNING}/{AP.CUT_DANGER} · "
          f"R_OUTER {AP.R_OUTER:.0f}m · 가중 {AP.W_A1}\n")

    dd = d["dist_to_hazard_m"]
    inside = float(np.mean(dd <= AP.R_OUTER) * 100)
    print("── 위험 POI 최근접거리 " + "─" * 40)
    print(f"  {q(dd)}")
    print(f"  🔴 R_OUTER({AP.R_OUTER:.0f}m) **안**에 있는 분: {inside:.1f}%")
    print(f"     R_INNER({AP.R_INNER:.0f}m) 안: {float(np.mean(dd <= AP.R_INNER)*100):.2f}%\n")

    print("── 항별 원값 (0~1) " + "─" * 44)
    for k in ("prox", "off_trail", "slope", "density"):
        print(f"  {k:<10} {q(t[k])}")

    print("\n── 항별 **기여** (가중 적용) " + "─" * 34)
    for k, lab in (("기여_prox", "proximity"), ("기여_off", "off_trail"),
                   ("기여_slope", "slope"), ("기여_density", "density")):
        share = float(np.nanmean(t[k]) / max(np.nanmean(t["core"]), 1e-9) * 100)
        print(f"  {lab:<10} 평균 {np.nanmean(t[k]):.4f}  (core 의 {share:5.1f}%)  {q(t[k])}")
    print(f"  {'core':<10} {q(t['core'])}")

    print("\n── 컷오프를 **무엇이** 넘기나 " + "─" * 32)
    core = t["core"]
    for cut, name in ((AP.CUT_CAUTION, "주의"), (AP.CUT_WARNING, "경고"),
                      (AP.CUT_DANGER, "위험")):
        over = core >= cut
        if not over.any():
            print(f"  {name}({cut}) 초과 0건")
            continue
        pct = float(over.mean() * 100)
        # 그 구간에서 prox 만으로 이미 넘는가
        prox_only = t["기여_prox"][over] >= cut
        print(f"  {name}({cut}) 초과 {pct:5.1f}%  —  그중 **proximity 항만으로** "
              f"이미 넘는 분 {float(prox_only.mean()*100):5.1f}%")

    print("\n── 이탈 없이(정상 통행) 경고에 닿는가 " + "─" * 24)
    on_trail = t["off_trail"] <= 0.0
    if on_trail.any():
        c = core[on_trail]
        print(f"  이탈 0 인 분 {int(on_trail.sum()):,} ({float(on_trail.mean()*100):.1f}%)")
        print(f"    core {q(c)}")
        for cut, name in ((AP.CUT_CAUTION, "주의"), (AP.CUT_WARNING, "경고")):
            print(f"    → {name}({cut}) 이상 {float((c >= cut).mean()*100):5.1f}%")
        if float((c >= AP.CUT_WARNING).mean()) > 0.10:
            print("  🔴 **이탈하지 않은 통행의 10% 넘게 경고가 납니다.**")
            print("     A1 은 '지정로 이탈 후 위험 지점 접근' 인데 이탈 없이 경고에 닿습니다 —")
            print("     13차에 하드룰에서 잡은 것과 **같은 형태**가 연속 점수에 남아 있습니다.")
    print("\n⚠️ 컷오프·R_OUTER 는 정박점입니다. 분포를 맞추려고 옮기지 마십시오.")


if __name__ == "__main__":
    main()
