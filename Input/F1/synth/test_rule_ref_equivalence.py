# -*- coding: utf-8 -*-
"""
test_rule_ref_equivalence.py — rule_ref ↔ Model/f1_model 등가성 상시 검사 (10차 Phase 0-5)
==========================================================================================
배경
  rule_ref.py 는 Model/f1_model.py 의 compute_e1_e2 를 상대import 없이 재현한 검산
  사본이다. 파일 스스로 "원본이 바뀌면 여기도 동기화 필요(단일 출처는 f1_model)"라고
  경고하고 있으나, 실제로 동기화됐는지 확인하는 장치가 없었다.

왜 직접 import 로 교체하지 않는가 (10차 Phase 0 판단)
  계획서 0-5 는 "rule_ref → f1_model 직접 import 교체"를 잔여 항목으로 뒀다. 그러나
  교체하면 scenario_pipeline 이 Model/ 에 의존하게 되어, 지금 확보한 '신 파이프라인은
  클론 1회로 재현' 성질이 깨진다(구 F1 체인이 Model.maml 때문에 막힌 것과 같은 구조).
  사본을 유지하는 대가는 드리프트 위험 하나이므로, 그 위험만 테스트로 고정한다.

  → 사본 유지 + 등가성 상시 검사. 교체는 하지 않는다.

배치
  Input/F1/synth/test_rule_ref_equivalence.py   (rule_ref.py 와 같은 디렉터리)

실행
  # 저장소가 통합돼 Model/f1_model.py 가 있는 환경
  cd Input/F1/synth && python test_rule_ref_equivalence.py

  # input 브랜치 단독 환경 — f1_model 이 없으면 SKIP 으로 빠진다(FAIL 아님)
  #   git worktree 등으로 main 을 꺼내 둔 경우 경로를 넘길 수 있다
  python test_rule_ref_equivalence.py --f1-model /path/to/main/Model/f1_model.py

검사 항목
  1. 상수 9종 값 일치 (W · K_PERSONAL_STD · STEP_BASELINE · SPEED_BASELINE ·
     SPO2_REF · SPO2_FLOOR_RANGE · ACCU_REF_MIN · HEAT_BASE · HEAT_RANGE)
  2. 난수 입력 50,000건 compute_e1_e2 반환값 완전 일치
  3. spo2 / heat_index 가 None 인 결측 경로 일치
  4. 경계값(0 · 포화 · 음수 · 초과) 격자 일치
  5. risk_level 등급 경계 일치 (rule_ref 가 risk_level 도 노출하는 경우)
"""
from __future__ import annotations
import argparse
import importlib.util
import os
import re
import sys
import tempfile

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

_FAIL, _SKIP = [], []
_PASS = 0

CONSTS = ["W", "K_PERSONAL_STD", "STEP_BASELINE", "SPEED_BASELINE", "SPO2_REF",
          "SPO2_FLOOR_RANGE", "ACCU_REF_MIN", "HEAT_BASE", "HEAT_RANGE"]

FEATURE_KEYS = ["hr_ratio_maxhr", "spo2_min_pct", "hr_z_personal", "steps_1min",
                "speed_mean_mpm", "cumulative_min", "heat_index", "accident_prior"]


def _check(name, ok, detail="", skip=False):
    global _PASS
    if skip:
        _SKIP.append(name)
        print(f"  [SKIP] {name} {('— ' + detail) if detail else ''}")
    elif ok:
        _PASS += 1
        print(f"  [PASS] {name} {('— ' + detail) if detail else ''}")
    else:
        _FAIL.append(name)
        print(f"  [FAIL] {name} {('— ' + detail) if detail else ''}")


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_f1_model(path):
    """
    f1_model.py 는 패키지 상대import(`from .dto5 import ...`)를 쓰므로 단독 로드가
    안 된다. compute_e1_e2 · 상수만 필요하므로 상대import 를 주석 처리한 임시 사본을
    만들어 읽는다. 원본 파일은 건드리지 않는다.
    """
    src = open(path, encoding="utf-8").read()
    src = re.sub(r"^(\s*)from\s+\.", r"\1# [equivalence-test stub] from .",
                 src, flags=re.MULTILINE)
    src = re.sub(r"^(\s*)import\s+\.", r"\1# [equivalence-test stub] import .",
                 src, flags=re.MULTILINE)
    fd, tmp = tempfile.mkstemp(suffix="_f1_model_stub.py")
    os.close(fd)
    try:
        with open(tmp, "w", encoding="utf-8") as fp:
            fp.write(src)
        return _load(tmp, "_f1_model_stub")
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _find_f1_model(explicit=None):
    if explicit:
        return explicit if os.path.exists(explicit) else None
    # Input/F1/synth → 상위 4단계가 저장소 루트
    root = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))
    root = os.environ.get("SAFE_AGI_REPO", root)
    for cand in (os.path.join(root, "Model", "f1_model.py"),
                 os.path.join(root, "..", "Model", "f1_model.py")):
        if os.path.exists(cand):
            return os.path.abspath(cand)
    return None


def test_constants(rr, fm):
    print("\n[1] 상수 일치")
    for c in CONSTS:
        a, b = getattr(rr, c, "<없음>"), getattr(fm, c, "<없음>")
        _check(f"{c}", a == b, f"{a} vs {b}")


def test_random(rr, fm, n=50000, seed=0):
    print(f"\n[2] 난수 입력 {n:,}건 compute_e1_e2")
    rng = np.random.default_rng(seed)
    bad, first = 0, None
    for _ in range(n):
        f = dict(hr_ratio_maxhr=rng.uniform(0, 1.2),
                 spo2_min_pct=rng.uniform(85, 100),
                 hr_z_personal=rng.uniform(-2, 10),
                 steps_1min=rng.uniform(0, 160),
                 speed_mean_mpm=rng.uniform(0, 90),
                 cumulative_min=rng.uniform(0, 200),
                 heat_index=rng.uniform(15, 45),
                 accident_prior=rng.uniform(0, 1))
        x, y = rr.compute_e1_e2(f), fm.compute_e1_e2(f)
        if x != y:
            bad += 1
            if first is None:
                first = (f, x, y)
    detail = f"불일치 {bad}/{n}"
    if first:
        detail += f" · 최초 예: rule_ref={first[1]} f1_model={first[2]} 입력={first[0]}"
    _check("반환값 완전 일치", bad == 0, detail)


def test_missing_paths(rr, fm):
    print("\n[3] 결측 경로 (spo2 / heat_index = None)")
    base = dict(hr_ratio_maxhr=0.7, spo2_min_pct=94.0, hr_z_personal=3.0,
                steps_1min=50.0, speed_mean_mpm=30.0, cumulative_min=100.0,
                heat_index=32.0, accident_prior=0.3)
    cases = {
        "spo2=None": {**base, "spo2_min_pct": None},
        "heat=None": {**base, "heat_index": None},
        "둘 다 None": {**base, "spo2_min_pct": None, "heat_index": None},
        "키 자체 부재": {k: v for k, v in base.items()
                     if k not in ("spo2_min_pct", "heat_index")},
    }
    for name, f in cases.items():
        try:
            x, y = rr.compute_e1_e2(f), fm.compute_e1_e2(f)
            _check(name, x == y, f"{x} vs {y}")
        except Exception as e:
            _check(name, False, f"{type(e).__name__}: {str(e)[:60]}")


def test_boundaries(rr, fm):
    print("\n[4] 경계값 격자 (0 · 포화 · 음수 · 초과)")
    grid = {
        "hr_ratio_maxhr": [-0.5, 0.0, 1.0, 1.5],
        "spo2_min_pct": [80.0, 90.0, 98.0, 100.0],
        "hr_z_personal": [-3.0, 0.0, 8.0, 20.0],
        "steps_1min": [0.0, 90.0, 300.0],
        "speed_mean_mpm": [0.0, 52.0, 200.0],
        "cumulative_min": [0.0, 120.0, 600.0],
        "heat_index": [10.0, 28.0, 38.0, 60.0],
        "accident_prior": [0.0, 1.0],
    }
    base = {k: v[len(v) // 2] for k, v in grid.items()}
    bad = tot = 0
    for key, vals in grid.items():
        for v in vals:
            f = {**base, key: v}
            tot += 1
            if rr.compute_e1_e2(f) != fm.compute_e1_e2(f):
                bad += 1
    _check("경계 격자 일치", bad == 0, f"불일치 {bad}/{tot}")


def test_risk_level(rr, fm_path):
    print("\n[5] risk_level 등급 경계")
    if not hasattr(rr, "risk_level"):
        _check("risk_level 일치", True, "rule_ref 에 risk_level 미노출", skip=True)
        return
    # f1_model 은 risk_level 을 dto5 에서 가져온다(`from .dto5 import ... risk_level`).
    # 등가성 검사는 정의가 있는 dto5 를 상대로 해야 의미가 있다.
    dto5_path = os.path.join(os.path.dirname(fm_path), "dto5.py")
    if not os.path.exists(dto5_path):
        dto5_path = os.path.join(
            os.path.dirname(os.path.abspath(fm_path)), "dto5.py")
    if not os.path.exists(dto5_path):
        _check("risk_level 일치", True,
               f"dto5.py 미발견 ({dto5_path}) — 등급 경계 대조 불가", skip=True)
        return
    try:
        d5 = _load(dto5_path, "_dto5_under_test")
    except Exception as e:
        _check("risk_level 일치", False, f"dto5 로드 실패: {type(e).__name__}: {e}")
        return
    if not hasattr(d5, "risk_level"):
        _check("risk_level 일치", True, "dto5 에 risk_level 없음", skip=True)
        return
    xs = [round(x, 4) for x in np.arange(-0.05, 1.0505, 0.0005)]
    bad, first = 0, None
    for x in xs:
        a, b = rr.risk_level(x), d5.risk_level(x)
        if a != b:
            bad += 1
            if first is None:
                first = (x, a, b)
    detail = f"불일치 {bad}/{len(xs)} (−0.05~1.05, 0.0005 간격, 정본=Model/dto5.py)"
    if first:
        detail += f" · 최초 예: rep={first[0]} rule_ref={first[1]} dto5={first[2]}"
    _check("risk_level 등급 경계 일치", bad == 0, detail)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--f1-model", default=None,
                    help="Model/f1_model.py 경로 (미지정 시 자동 탐색)")
    ap.add_argument("--n", type=int, default=50000, help="난수 검사 건수")
    args = ap.parse_args()

    print("=" * 70)
    print(" rule_ref ↔ Model/f1_model 등가성 검사 (10차 Phase 0-5)")
    print("=" * 70)

    rr_path = os.path.join(_HERE, "rule_ref.py")
    if not os.path.exists(rr_path):
        print(f" [중단] rule_ref.py 없음: {rr_path}")
        return 2
    rr = _load(rr_path, "_rule_ref_under_test")
    print(f" 사본  : {rr_path}")

    fm_path = _find_f1_model(args.f1_model)
    if not fm_path:
        print(" 정본  : 없음 — Model/f1_model.py 미발견")
        print()
        print(" [SKIP] input 브랜치 단독 환경으로 판단합니다. 통합 환경에서 재실행하거나")
        print("        --f1-model 로 경로를 지정하세요. FAIL 로 집계하지 않습니다.")
        print("=" * 70)
        return 0
    print(f" 정본  : {fm_path}")
    try:
        fm = _load_f1_model(fm_path)
    except Exception as e:
        print(f" [중단] f1_model 로드 실패: {type(e).__name__}: {e}")
        return 2

    test_constants(rr, fm)
    test_random(rr, fm, n=args.n)
    test_missing_paths(rr, fm)
    test_boundaries(rr, fm)
    test_risk_level(rr, fm_path)

    print("\n" + "=" * 70)
    print(f" 결과: {_PASS}/{_PASS + len(_FAIL)} PASS"
          + (f" · SKIP {len(_SKIP)}" if _SKIP else ""))
    for n in _FAIL:
        print(f"   FAIL → {n}")
    if _FAIL:
        print("\n ⚠️ 드리프트 발생 — rule_ref.py 를 f1_model 기준으로 동기화할 것.")
        print("    단일 출처는 Model/f1_model.py 이며 rule_ref 는 검산 사본입니다.")
    print("=" * 70)
    return 1 if _FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
