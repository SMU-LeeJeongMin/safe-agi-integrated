# -*- coding: utf-8 -*-
"""
test_persona_fallback.py — persona_sampler 정규근사 폴백 고정 테스트 (10차 Phase 0-3)
=====================================================================================
목적
  dist_samples_knhanes.csv 가 없는 환경(.gitignore 제외 → 새 클론·CI)에서
  _load_samples() 가 {} 를 반환하고 _bootstrap() 이 요약표 정규근사로 열화 진입하는
  경로를 고정한다. 회귀 시 '조용히 빈 분포로 진행'되는 것을 여기서 잡는다.

배치
  Input/F1/synth/sessions/test_persona_fallback.py

실행
  cd Input/F1/synth/sessions
  python test_persona_fallback.py

검사 항목
  1. _load_samples() 가 표본 CSV 부재 시 예외 없이 {} 반환
  2. _load_samples.__doc__ 이 살아 있음 (docstring 자격 회귀 방지)
  3. 폴백 경로에서 sample_personas() 가 예외 없이 n명 생성
  4. 분포가 붕괴하지 않음 — rest_hr 고유값이 표본 수의 절반 이상
  5. 국건영 요약표 mean 대비 중위값이 허용 오차 안 (rest_hr / bmi / spo2_base)
  6. 명시 안전선(rest_hr 40~130, fitness 0.7~1.3, spo2 93~99) 준수
  7. 표본 CSV 가 있는 환경에서는 부트스트랩 경로로 진입 (열화가 상시화되지 않음)
"""
from __future__ import annotations
import csv
import os
import sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import persona_sampler as ps

_FAIL = []
_PASS = 0
_SKIP = []


def _check(name, ok, note="", skip=False):
    """skip=True 는 환경 사정(원본 미보유)으로 검사가 성립하지 않는 경우 — FAIL 아님."""
    global _PASS
    if skip:
        _SKIP.append(name)
        print(f"  [SKIP] {name} {note}")
    elif ok:
        _PASS += 1
        print(f"  [PASS] {name} {note}")
    else:
        _FAIL.append(name)
        print(f"  [FAIL] {name} {note}")


def _load_summary_idx():
    idx = {}
    with open(ps.KNHANES_SUMMARY, encoding="utf-8-sig") as fp:
        for r in csv.DictReader(fp):
            idx[(r["variable"], r["condition_value"])] = r
    return idx


def test_fallback(n=300, seed=7):
    """표본 CSV 부재를 강제한 상태에서 폴백 경로 검사."""
    print("\n[1] 표본 CSV 부재 → 정규근사 폴백")
    orig = ps.KNHANES_SAMPLES
    ps.KNHANES_SAMPLES = os.path.join(_HERE, "__no_such_samples__.csv")
    try:
        try:
            s = ps._load_samples()
            _check("_load_samples() 예외 없이 반환", True, f"— {type(s).__name__} len={len(s)}")
            _check("반환값이 빈 dict", s == {}, f"— {s if len(s) < 3 else '...'}")
        except Exception as e:
            _check("_load_samples() 예외 없이 반환", False,
                   f"— {type(e).__name__}: {str(e)[:80]}")
            return

        _check("_load_samples.__doc__ 생존 (docstring 자격)",
               ps._load_samples.__doc__ is not None,
               "— if 문이 docstring 앞으로 오면 None 이 됨")

        try:
            P = ps.sample_personas(n=n, seed=seed)
        except Exception as e:
            _check("sample_personas() 폴백 경로 실행", False,
                   f"— {type(e).__name__}: {str(e)[:80]}")
            return
        _check("sample_personas() 폴백 경로 실행", len(P) == n, f"— {len(P)}명")

        # ── 분포 붕괴 검사 ──
        rest = np.array([p.rest_hr for p in P], float)
        uniq = len(set(np.round(rest, 4)))
        _check("분포 붕괴 없음 (rest_hr 고유값 ≥ n/2)", uniq >= n // 2,
               f"— 고유 {uniq}/{n} (빈 분포면 1로 수렴)")

        # ── 요약표 mean 대비 중위값 정합 ──
        idx = _load_summary_idx()
        checks = [
            ("HE_mPLS", "rest_hr", 4.0),
            ("HE_BMI", "bmi", 1.5),
        ]
        for var, attr, tol in checks:
            vals, means = [], []
            for p in P:
                cell = f"{p.age_band}|{p.gender}"
                s = idx.get((var, cell))
                if s and s["mean"]:
                    vals.append(getattr(p, attr))
                    means.append(float(s["mean"]))
            if not vals:
                _check(f"{attr} 요약표 정합", False, "— 대조 셀 없음")
                continue
            gap = abs(float(np.median(vals)) - float(np.median(means)))
            _check(f"{attr} 중위값이 요약표 mean 근방 (±{tol})", gap <= tol,
                   f"— 생성 {np.median(vals):.2f} vs 요약표 {np.median(means):.2f} (차 {gap:.2f})")

        spo2 = np.array([p.spo2_base for p in P], float)
        gap = abs(float(np.median(spo2)) - ps.NONEEG_SPO2_MEAN)
        _check("spo2_base 중위값이 Non-EEG 정박 근방 (±1.0)", gap <= 1.0,
               f"— 생성 {np.median(spo2):.2f} vs 정박 {ps.NONEEG_SPO2_MEAN} (차 {gap:.2f})")

        # ── 명시 안전선 준수 ──
        fit = np.array([p.fitness for p in P], float)
        _check("rest_hr 안전선 40~130", bool(rest.min() >= 40 and rest.max() <= 130),
               f"— {rest.min():.1f}~{rest.max():.1f}")
        _check(f"fitness 규격 {ps.FIT_LO}~{ps.FIT_HI}",
               bool(fit.min() >= ps.FIT_LO - 1e-9 and fit.max() <= ps.FIT_HI + 1e-9),
               f"— {fit.min():.2f}~{fit.max():.2f}")
        _check("spo2_base 정상범위 93~99",
               bool(spo2.min() >= 93 and spo2.max() <= 99),
               f"— {spo2.min():.1f}~{spo2.max():.1f}")
        _check("질환 조정자가 y 로 새지 않음 (cond_* 필드 분리 유지)",
               all(hasattr(p, "cond_hypertension") for p in P)
               and not any(hasattr(p, "y_risk_level") for p in P))
    finally:
        ps.KNHANES_SAMPLES = orig


def test_bootstrap_path(n=100, seed=7):
    """표본 CSV 가 있으면 부트스트랩 경로로 가는지 (열화 상시화 방지)."""
    print("\n[2] 표본 CSV 존재 → 부트스트랩 경로")
    if not os.path.exists(ps.KNHANES_SAMPLES):
        _check("부트스트랩 경로 진입", True,
               f"— 표본 CSV 없음(정상: .gitignore 제외). 원본 보유 환경에서만 검사: "
               f"{os.path.basename(ps.KNHANES_SAMPLES)}", skip=True)
        return
    s = ps._load_samples()
    _check("_load_samples() 가 비어 있지 않음", len(s) > 0, f"— {len(s)} 키")
    P = ps.sample_personas(n=n, seed=seed)
    _check("부트스트랩 경로 실행", len(P) == n, f"— {len(P)}명")
    # 부트스트랩은 원표본에서 뽑으므로 셀 min/max 이탈이 없어야 한다
    idx = _load_summary_idx()
    out = 0
    for p in P:
        cell = f"{p.age_band}|{p.gender}"
        r = idx.get(("HE_mPLS", cell))
        if r and r["min"] and r["max"]:
            if not (float(r["min"]) - 1e-9 <= p.rest_hr <= float(r["max"]) + 1e-9):
                out += 1
    _check("부트스트랩 rest_hr 은 셀 실측범위 안", out == 0, f"— 이탈 {out}/{n}")


if __name__ == "__main__":
    print("=" * 66)
    print(" persona_sampler 폴백 고정 테스트 (10차 Phase 0-3)")
    print("=" * 66)
    print(f" 요약표: {ps.KNHANES_SUMMARY}")
    print(f" 표본  : {ps.KNHANES_SAMPLES} "
          f"({'존재' if os.path.exists(ps.KNHANES_SAMPLES) else '부재 — 폴백 상태'})")
    test_fallback()
    test_bootstrap_path()
    print("\n" + "=" * 66)
    print(f" 결과: {_PASS}/{_PASS + len(_FAIL)} PASS"
          + (f" · SKIP {len(_SKIP)}" if _SKIP else ""))
    for f in _FAIL:
        print(f"   FAIL → {f}")
    for f in _SKIP:
        print(f"   SKIP → {f} (원본 표본 CSV 보유 환경에서 재실행)")
    print("=" * 66)
    sys.exit(1 if _FAIL else 0)
