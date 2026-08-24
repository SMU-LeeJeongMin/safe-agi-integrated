# -*- coding: utf-8 -*-
"""
test_f1_axis_consistency.py — F1 축 기준점이 **다섯 곳에서 같은가**
==================================================================
e1 공식은 저장소에 다섯 벌 있다.

  Model/f1_model.py                        정본(B 영역 · 모델이 실제로 쓰는 것)
  Input/scenario_pipeline/rule_ref.py      검산 사본
  Input/scenario_pipeline/scenario_spec.py 벡터 사본(학습셋 라벨을 만든다)
  Dashboard/components/model_explanation_panel.py  화면 설명
  Dashboard/utils/xAI.py                   기여도 설명

⚠️ 화면 설명이 모델과 다른 공식을 그리면, 사용자는 **모델이 하지 않은 계산**을
   근거로 보게 된다. 학습셋 사본이 어긋나면 모델이 다른 라벨을 배운다.
   f1_model 은 Input 패키지를 import 하지 않으므로 값을 복사할 수밖에 없다 —
   그러면 **테스트가 지킨다**.
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
for p in (_HERE, _ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest

import hr_axis as HA
import rule_ref as RR

_AXIS = ("RATIO_HIKE_FLOOR", "RATIO_CEILING", "Z_BASE", "Z_MAX")


def _f1_model_consts():
    """f1_model.py 를 소스에서 읽어 상수를 뽑는다.

    import 는 상대 import(.dto5) 때문에 패키지 문맥이 필요하고, 대시보드가
    없는 환경에서는 실패한다. 값 비교가 목적이므로 소스를 판다."""
    import re
    src = open(os.path.join(_ROOT, "Model", "f1_model.py"), encoding="utf-8").read()
    out = {}
    for name in _AXIS:
        m = re.search(rf"^{name}\s*=\s*([0-9.]+)", src, re.M)
        if m:
            out[name] = float(m.group(1))
    return out, src


def test_f1_model_axis_matches_hr_axis():
    got, _ = _f1_model_consts()
    missing = [k for k in _AXIS if k not in got]
    assert not missing, f"Model/f1_model.py 에 축 상수가 없습니다: {missing}"
    for k in _AXIS:
        want = round(float(getattr(HA, k)), 3)
        assert abs(got[k] - want) < 5e-4, (
            f"{k}: f1_model={got[k]} ≠ hr_axis={want}\n"
            "  → 모델과 학습셋이 다른 축을 씁니다.")


def test_f1_model_no_longer_divides_by_k_personal_std():
    """결함 주입 방지 — 종전 축(z/8)이 되살아나면 잡는다."""
    _, src = _f1_model_consts()
    body = src[src.index("def compute_e1_e2"):src.index("def judge_fatigue")]
    assert "hr_z_personal\"] / K_PERSONAL_STD" not in body, (
        "f1_model 이 다시 z/K_PERSONAL_STD 로 돌아갔습니다 — 기준점이 사라졌습니다.")
    assert "Z_BASE" in body and "RATIO_HIKE_FLOOR" in body


@pytest.mark.parametrize("path,label", [
    ("Input/scenario_pipeline/scenario_spec.py", "학습셋 라벨"),
    ("Input/scenario_pipeline/rule_ref.py", "검산 사본"),
    ("Dashboard/components/model_explanation_panel.py", "화면 설명"),
])
def test_every_copy_uses_the_baseline(path, label):
    src = open(os.path.join(_ROOT, path), encoding="utf-8").read()
    assert "Z_BASE" in src and ("RATIO_HIKE_FLOOR" in src), (
        f"{label}({path})이 기준점을 쓰지 않습니다 — 모델과 다른 공식을 그립니다.")
    assert "hr_z_personal\"] / K_PERSONAL_STD" not in src
    assert "hr_z_personal\")) / K_PERSONAL_STD" not in src


def test_normal_hiking_stays_below_the_caution_cut():
    """**분포를 적지 말고 재라** — 정상 산행 심박이 주의컷 아래인가.

    이것이 이번 결정의 이유였다. 종전 축에서 120~130bpm 이 e1 0.47~0.52 를 내
    주의컷 0.50 을 넘었고 on_trail 오경보가 71.9% 였다."""
    base = {"steps_1min": 90, "speed_mean_mpm": 52, "cumulative_min": 30,
            "heat_index": None, "accident_prior": 0.0}
    maxhr = 163.0
    for bpm in (117, 120, 125, 130):
        z = (bpm - 59.6) / 14.4
        e1, _ = RR.compute_e1_e2(dict(base, hr_ratio_maxhr=bpm / maxhr,
                                      spo2_min_pct=97.0, hr_z_personal=z))
        assert e1 < 0.50, (
            f"{bpm}bpm(정상 산행 대역)에서 e1={e1} — 주의컷 0.50 을 넘습니다.")


def test_overload_still_reaches_the_danger_cut():
    """반대쪽 — 가드가 너무 세면 위험을 못 낸다. 극한이 0.85 에 닿는가."""
    e1, _ = RR.compute_e1_e2({"hr_ratio_maxhr": 0.96, "spo2_min_pct": 86.0,
                              "hr_z_personal": 7.0, "steps_1min": 40,
                              "speed_mean_mpm": 12, "cumulative_min": 150,
                              "heat_index": None, "accident_prior": 0.0})
    assert e1 >= 0.85, f"극한 상황 e1={e1} — 위험컷 0.85 에 닿지 않습니다."
