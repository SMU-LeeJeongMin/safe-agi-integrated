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


# ══════════════════════════════════════════════════════════
#  [12차] 구세대 사본 — 일치를 요구하지 않고 **격리를 요구한다**
# ══════════════════════════════════════════════════════════
# `Input/F1/synth/windows/` 에 F1 단독 시절 사본이 있다(rule_ref · scenario_spec
# · window_features_generic). 11차 기준점 도입 전 판이라 위 일치 검사를 통과할 수
# 없고, **통과하도록 고치는 것도 맞지 않다** — 얼려 둔 이력이다.
#
# 대신 두 가지를 요구한다.
#   ① 구세대임이 **표시돼 있다** (README) — 모르고 import 하는 것을 막는다
#   ② 정본 파이프라인이 그것을 **import 하지 않는다** — 격리가 실제로 유지되는가
#
# 지우지 않는 이유: 지우면 그 파일을 로컬에 갖고 있던 사람의 드리프트 위험이
# 사라지지 않고 **보이지 않게만** 된다.

_LEGACY_DIR = os.path.join(_ROOT, "Input", "F1", "synth", "windows")
_LEGACY_COPIES = ("rule_ref.py", "scenario_spec.py", "window_features_generic.py")


def test_legacy_folder_is_marked_as_legacy():
    """구세대 표시가 없으면 누가 그 scenario_spec 을 import 해서 F1 만 얻는다."""
    p = os.path.join(_LEGACY_DIR, "README.md")
    if not os.path.exists(os.path.join(_LEGACY_DIR, "scenario_spec.py")):
        pytest.skip("구세대 사본이 이 환경에 없습니다")
    assert os.path.exists(p), (
        "Input/F1/synth/windows/ 에 구세대 사본이 있는데 README 가 없습니다. "
        "정본이 어디인지 표시하십시오.")
    doc = open(p, encoding="utf-8").read()
    assert "구세대" in doc and "scenario_pipeline" in doc, (
        "README 가 구세대임과 정본 위치를 말하지 않습니다.")


@pytest.mark.parametrize("name", _LEGACY_COPIES)
def test_legacy_copy_is_listed_in_its_readme(name):
    """새 사본이 그 폴더에 생기면 README 에 안 적혀 있어 여기서 걸린다."""
    if not os.path.exists(os.path.join(_LEGACY_DIR, name)):
        pytest.skip(f"{name} 이 이 환경에 없습니다")
    p = os.path.join(_LEGACY_DIR, "README.md")
    if not os.path.exists(p):
        pytest.skip("README 없음 — 위 테스트가 잡는다")
    assert name in open(p, encoding="utf-8").read(), (
        f"{name} 이 구세대 사본인데 README 표에 없습니다.")


def test_the_live_pipeline_does_not_import_the_legacy_folder():
    """🔴 격리가 실제로 유지되는가. 정본이 구세대를 끌어다 쓰면 조용히 갈라진다."""
    live = os.path.join(_ROOT, "Input", "scenario_pipeline")
    bad = []
    for f in sorted(os.listdir(live)):
        # ⚠️ 테스트 자신은 제외한다 — 이 파일은 구세대 경로를 **검사하려고** 적는다.
        if not f.endswith(".py") or f.startswith("test_"):
            continue
        src = open(os.path.join(live, f), encoding="utf-8").read()
        for needle in ("synth.windows", "synth/windows", "synth\\windows"):
            if needle in src and "README" not in src[:200]:
                bad.append(f"{f}: {needle}")
    assert not bad, (
        f"정본 파이프라인이 구세대 폴더를 참조합니다: {bad}\n"
        "구세대는 얼려 둔 이력이므로 정본이 끌어다 쓰면 안 됩니다.")
