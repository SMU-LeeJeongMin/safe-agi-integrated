# -*- coding: utf-8 -*-
"""
diag_hr_personal.py — 축의 기준점을 전원 공통으로 두는 **대가**를 잰다
========================================================================
연구원 피드백에 수치로 답하기 위한 진단 도구다.

    "F1 117상수를 가지고 위험 여부를 판단하는 것은 아닌것 같음.
     각 사람에 대한 Variation 을 결정하는 방안을 적용
     (개인적으로 혈압이 높고 낮음 -> 할 수 있다면)"

## 무엇을 재나

두 가지를 KNHANES 16셀(연령대x성별) 전량에서 잰다.

    bio(하단)  그 사람의 **정상 산행 시작 강도**에서 현재 축이 매기는 위험 기여
               0 이어야 맞다. 0 보다 크면 정상 산행이 상시 기여를 받는다
    bio(max)   그 사람의 **최대심박**에서 현재 축이 매기는 위험 기여
               1 에 닿아야 축의 상단이 살아 있다

## 혈압도 함께 본다 — 만들 근거가 있는지

KNHANES 요약표에서 셀 수준 상관을 낸다. **생태학적 상관임을 출력에 적는다** —
개인 추론에 쓰면 생태학적 오류다.

## 사용

    python diag_hr_personal.py                 # 표 + 판정
    python diag_hr_personal.py --json out.json # 기계 판독용
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_FEAT = os.path.abspath(os.path.join(_HERE, "..", "F1", "features"))
for _p in (_HERE, _FEAT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hr_axis as HA
import baseline_reference as B

BANDS = ("20s", "30s", "40s", "50s", "60s", "70s", "80s")
GENDERS = ("M", "F")

# 판정 기준 — 축이 제 일을 하는지
FLOOR_TOL = 0.01     # 정상 산행 하단의 기여가 이보다 크면 상시 오경보 기여
CEIL_TOL = 0.99      # 최대심박의 기여가 이보다 작으면 상단 대역이 죽는다

KNHANES_CSV = os.path.abspath(os.path.join(
    _HERE, "..", "F1", "data_raw", "dist_summary_knhanes.csv"))


def cells():
    """16셀의 (band, gender, rest, std, maxhr)."""
    for band in BANDS:
        for g in GENDERS:
            b = B.get_baseline(band, g)
            yield band, g, float(b["resting_hr"]), float(b["resting_std"]), \
                float(b["max_hr"])


def survey():
    rows = []
    for band, g, rest, std, maxhr in cells():
        floor_hrr = float(HA.personal_floor_bpm(rest, maxhr, "hrr"))
        floor_max = float(HA.personal_floor_bpm(rest, maxhr, "hrmax"))
        z_floor = (floor_hrr - rest) / std
        z_max = (maxhr - rest) / std
        rows.append({
            "band": band, "gender": g, "rest": rest, "std": std, "maxhr": maxhr,
            "floor_hrr_bpm": floor_hrr, "floor_hrmax_bpm": floor_max,
            "xcheck_diff_bpm": floor_hrr - floor_max,
            # 현재(공통) 축이 그 지점에 매기는 값
            "bio_at_floor_common": float(HA.bio_axis(z_floor)),
            "bio_at_max_common": float(HA.bio_axis(z_max)),
            # 개인 축이 매기는 값 — 정의상 0 과 1 이어야 한다
            "bio_at_floor_personal": float(
                HA.bio_axis_personal(z_floor, rest, std, maxhr)),
            "bio_at_max_personal": float(
                HA.bio_axis_personal(z_max, rest, std, maxhr)),
        })
    return rows


def blood_pressure_check():
    """혈압으로 심박 기준선을 보정할 근거가 있나 — 셀 수준 상관.

    ⚠️ **생태학적 상관이다.** 개인에게 적용하면 생태학적 오류다.
    """
    if not os.path.exists(KNHANES_CSV):
        return {"available": False,
                "note": f"{os.path.basename(KNHANES_CSV)} 없음"}
    import pandas as pd
    d = pd.read_csv(KNHANES_CSV)
    p = d.pivot_table(index="condition_value", columns="variable", values="mean")
    need = ["HE_mPLS", "HE_sbp", "HE_dbp", "HE_HP", "HE_BMI"]
    miss = [c for c in need if c not in p.columns]
    if miss:
        return {"available": False, "note": f"변수 없음 {miss}"}
    p = p[need].dropna()
    # 10대는 안정심박이 성인과 근본적으로 다르다(94~105bpm) — 섞으면 교란된다.
    adult = p.drop(index=[i for i in p.index if str(i).startswith("10s")])
    out = {"available": True, "n_cells_all": int(len(p)),
           "n_cells_adult": int(len(adult)), "corr_adult": {}, "corr_all": {}}
    for v in ("HE_sbp", "HE_dbp", "HE_HP", "HE_BMI"):
        out["corr_all"][v] = float(np.corrcoef(p["HE_mPLS"], p[v])[0, 1])
        out["corr_adult"][v] = float(np.corrcoef(adult["HE_mPLS"], adult[v])[0, 1])
    return out


def print_report(rows, bp):
    print("■ 심박축 개인화 진단")
    print(f"  정박점  {HA.PERSONAL_ANCHOR}")
    print(f"  현재 공통 축  Z_BASE {HA.Z_BASE:.3f}  Z_MAX {HA.Z_MAX:.3f} "
          f"(기준인 {HA.HIKE_HR_FLOOR:.0f}~{HA.HIKE_HR_CEILING:.0f}bpm)")
    print(f"  개인화 플래그 PERSONALIZE = {HA.PERSONALIZE}")
    print()
    print("■ 두 환산 방식의 상호 검산 (기준인에서 117bpm 을 재현하는가)")
    print(f"  {'셀':<9}{'하단(%HRR)':>12}{'하단(%HRmax)':>14}{'차이':>8}")
    for r in rows:
        print(f"  {r['band']+'|'+r['gender']:<9}{r['floor_hrr_bpm']:>11.1f}"
              f"{r['floor_hrmax_bpm']:>14.1f}{r['xcheck_diff_bpm']:>+8.1f}")
    mx = max(abs(r["xcheck_diff_bpm"]) for r in rows)
    print(f"  → 최대 불일치 {mx:.1f} bpm")
    print()
    print("■ 공통 축의 대가")
    print(f"  {'셀':<9}{'하단bpm':>9}{'bio(하단)':>11}{'maxbpm':>9}{'bio(max)':>11}"
          f"{'  판정'}")
    bad_lo, bad_hi = [], []
    for r in rows:
        tag = []
        if r["bio_at_floor_common"] > FLOOR_TOL:
            tag.append("정상산행 기여")
            bad_lo.append(r)
        if r["bio_at_max_common"] < CEIL_TOL:
            tag.append("상단 죽음")
            bad_hi.append(r)
        print(f"  {r['band']+'|'+r['gender']:<9}{r['floor_hrr_bpm']:>9.1f}"
              f"{r['bio_at_floor_common']:>11.3f}{r['maxhr']:>9.0f}"
              f"{r['bio_at_max_common']:>11.3f}  {' · '.join(tag)}")
    n = len(rows)
    print()
    print(f"  🔴 정상 산행 시작 강도에서 이미 위험 기여를 받는 셀  {len(bad_lo)}/{n}")
    if bad_lo:
        w = max(bad_lo, key=lambda r: r["bio_at_floor_common"])
        print(f"     최악  {w['band']}|{w['gender']}  "
              f"{w['bio_at_floor_common']:.3f}  ({w['floor_hrr_bpm']:.0f}bpm)")
    print(f"  🔴 최대심박에 닿아도 축이 포화하지 않는 셀            {len(bad_hi)}/{n}")
    if bad_hi:
        w = min(bad_hi, key=lambda r: r["bio_at_max_common"])
        print(f"     최악  {w['band']}|{w['gender']}  "
              f"{w['bio_at_max_common']:.3f}  (최대심박 {w['maxhr']:.0f}bpm)")
        print(f"     → 이 셀은 **심박축으로 위험을 표현할 수 없다**")
    print()
    print("  개인 축에서는 정의상 0.000 / 1.000 이 된다 — 확인:")
    f_ok = all(abs(r["bio_at_floor_personal"]) < 1e-9 for r in rows)
    c_ok = all(abs(r["bio_at_max_personal"] - 1.0) < 1e-9 for r in rows)
    print(f"     하단 전 셀 0  {f_ok}      상단 전 셀 1  {c_ok}")
    print()
    print("■ 혈압으로 기준선을 보정할 근거가 있나 (셀 수준 · 생태학적 상관)")
    if not bp.get("available"):
        print(f"  측정 불가 — {bp.get('note')}")
        return
    print(f"  10대 제외 성인 {bp['n_cells_adult']}셀")
    for v, r in bp["corr_adult"].items():
        mark = "  ← 사실상 무관" if abs(r) < 0.20 else ""
        print(f"     안정심박 ~ {v:<8} r = {r:+.3f}{mark}")
    print(f"  (10대 포함 {bp['n_cells_all']}셀: "
          + " · ".join(f"{v} {r:+.3f}" for v, r in bp["corr_all"].items()) + ")")
    print("  ⚠️ 생태학적 상관이다 — 개인에게 적용하면 생태학적 오류다.")
    print("     요약표에는 혈압 **층별** 안정심박이 없고(원자료 필요),")
    print("     실 DB 에는 혈압 컬럼 자체가 없다 → 실서비스 수신 경로가 없다.")
    print("  → 혈압 축은 만들지 않는다. 개인화의 레버는 안정심박·최대심박이다.")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="결과를 JSON 으로 저장")
    a = ap.parse_args(argv)
    rows = survey()
    bp = blood_pressure_check()
    print_report(rows, bp)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fp:
            json.dump({"cells": rows, "blood_pressure": bp,
                       "anchor": HA.PERSONAL_ANCHOR,
                       "personalize": HA.PERSONALIZE}, fp,
                      ensure_ascii=False, indent=2)
        print(f"\nwrote {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
