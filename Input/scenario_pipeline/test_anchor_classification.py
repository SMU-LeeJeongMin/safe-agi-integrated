# -*- coding: utf-8 -*-
"""
test_anchor_classification.py — **정적 표가 낡는 것을 구조로 막는다**
====================================================================
12차 실측. `ANCHORS` 정적 표의 F4 세 항목이 낡아 있었다.

    F4_slope            "PLACEHOLDER:DEM 대체 고도장"        ← 공식 GPX 고도가 이미 MEASURED
    F4_fitness_level    "PENDING (국민체력100 확인 대기)"      ← users.fitness_level 널률 0% 확인됨
    F4_trail_difficulty "PENDING (유도 대기)"                 ← GPX 링크 경사로 이미 유도된다

그래서 **F4 가 9종 중 마지막 `PENDING` 시나리오로 남아 있었다.** 데이터가
없어서가 아니라 표가 낡아서였다.

`STATIC_SUPERSEDED_BY_RUNTIME` 이 이 문제를 막는 장치인데, 그 맵도 **손으로
적힌 목록**이라 같이 뒤처졌다. 세 항목이 등록돼 있지 않았다.

## 그래서 무엇을 검사하나

목록을 하나 더 손으로 관리하는 것으로는 못 막는다. 대신 **분류를 강제**한다.

    ANCHORS 의 모든 키는
      · STATIC_SUPERSEDED_BY_RUNTIME  (런타임이 정본)  또는
      · STATIC_ONLY                   (런타임 짝이 없음 + 그 이유)
    중 **정확히 한 곳**에 있어야 한다.

새 정박점을 추가하면 이 테스트가 실패하고, 추가한 사람은 "이건 런타임이
있느냐"에 답해야 한다. 답하지 않고 지나갈 수 없게 하는 것이 목적이다.

⚠️ 여기서 등급을 적어 두지 않는다. **돌려서 잰다** — 기대 등급을 박아 두면
   정박점이 승격될 때 이 테스트가 거짓말을 시작한다.
"""
from __future__ import annotations

import os
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import anchor_map as AM
import scenario_synth as SS


def _known_runtime_anchors():
    """런타임에 실제로 존재할 수 있는 정박점 이름 — 선언에서 유도한다."""
    out = set()
    for anchors in AM.SIGNAL_ANCHORS.values():
        out.update(anchors)
    return out


# ── 1. 분류 강제 ────────────────────────────────────────────

def test_every_static_anchor_is_classified():
    """정적 표의 모든 항목이 두 목록 중 하나에 있다."""
    classified = set(AM.STATIC_SUPERSEDED_BY_RUNTIME) | set(AM.STATIC_ONLY)
    missing = sorted(set(SS.ANCHORS) - classified)
    assert not missing, (
        f"정적 정박점 {missing} 이 분류되지 않았습니다.\n"
        "런타임 짝이 있으면 STATIC_SUPERSEDED_BY_RUNTIME 에, 없으면 "
        "STATIC_ONLY 에 **이유와 함께** 등록하십시오.\n"
        "분류하지 않고 두면 정박점이 승격돼도 정적 표가 계속 근거없음이라고 "
        "말합니다 — F4 가 그렇게 마지막 PENDING 으로 남아 있었습니다.")


def test_classification_lists_do_not_overlap():
    both = sorted(set(AM.STATIC_SUPERSEDED_BY_RUNTIME) & set(AM.STATIC_ONLY))
    assert not both, f"{both} 이 두 목록에 동시에 있습니다 — 어느 쪽이 정본인지 모릅니다."


def test_no_classification_for_nonexistent_anchor():
    """지운 정박점이 목록에 남아 있으면 그것도 낡음이다."""
    ghosts = sorted((set(AM.STATIC_SUPERSEDED_BY_RUNTIME) | set(AM.STATIC_ONLY))
                    - set(SS.ANCHORS))
    assert not ghosts, f"{ghosts} 은 ANCHORS 에 없습니다 — 분류 목록이 낡았습니다."


# ── 2. 넘긴 대상이 실재하는가 ───────────────────────────────

@pytest.mark.parametrize("key,target", sorted(AM.STATIC_SUPERSEDED_BY_RUNTIME.items()))
def test_supersede_target_is_a_real_anchor(key, target):
    known = _known_runtime_anchors()
    assert target in known, (
        f"{key} → '{target}' 인데 그런 런타임 정박점이 없습니다. "
        f"SIGNAL_ANCHORS 에 선언된 것: {sorted(known)}")


@pytest.mark.parametrize("key", sorted(AM.STATIC_ONLY))
def test_static_only_has_a_reason(key):
    reason = (AM.STATIC_ONLY[key] or "").strip()
    assert len(reason) >= 10, (
        f"{key} 의 STATIC_ONLY 사유가 비었거나 너무 짧습니다 — "
        "'왜 런타임 짝이 없는가'를 적어야 나중에 판단을 되짚을 수 있습니다.")


# ── 3. 회귀 — 낡은 문장이 시나리오를 근거없음으로 끌어내리지 못한다 ──

def _grounded_runtime():
    """정박점이 전부 붙은 환경을 흉내낸다. **등급 문자열은 실제 형식 그대로.**"""
    return {a: "MEASURED:테스트 정박" for a in _known_runtime_anchors()}


def test_f4_is_grounded_when_its_runtime_anchors_are():
    """F4 회귀 — 이것이 12차에 실제로 깨져 있던 항목이다.

    공식 GPX·users.fitness_level 이 붙은 환경에서 F4 가 근거없음이면
    정적 표가 또 낡은 것이다."""
    ev = SS.label_evidence(["F4"], runtime=_grounded_runtime())["F4"]
    assert ev["grade"] not in AM.UNGROUNDED, (
        f"F4 등급 {ev['grade']} · 근거없음 항목 {ev['ungrounded']}\n"
        "정박점이 전부 붙었는데 근거없음입니다 — 정적 표가 낡았거나 "
        "분류가 빠졌습니다.")


def test_no_scenario_is_ungrounded_only_by_stale_static_text():
    """전 시나리오 — 정박점이 다 붙은 환경에서 근거없음으로 남는 것은
    **정적으로만 존재하는 진짜 미정박**이어야 한다.

    런타임 짝이 있는데도 근거없음으로 남으면 분류 누락이다."""
    rt = _grounded_runtime()
    bad = {}
    for sid, ev in SS.label_evidence(runtime=rt).items():
        for item in ev["ungrounded"]:
            if not item.endswith("(정적)"):
                continue
            key = item[:-len("(정적)")]
            if key in AM.STATIC_SUPERSEDED_BY_RUNTIME:
                bad.setdefault(sid, []).append(key)
    assert not bad, (
        f"{bad} — 런타임으로 넘긴 항목이 여전히 정적으로 세어지고 있습니다. "
        "label_evidence 의 supersede 처리가 동작하지 않습니다.")


if __name__ == "__main__":
    sys.exit(pytest.main([os.path.abspath(__file__), "-q"]))


# ══════════════════════════════════════════════════════════
#  F3 지형 차폐 — 정박점 문장이 값에서 만들어지는가
# ══════════════════════════════════════════════════════════
def test_terrain_shade_status_is_computed_not_written():
    """문장을 손으로 적으면 값과 어긋난다. 12차에 실제로 어긋났다 —
    상수를 0 으로 내렸는데 표는 '−20분, 근거 없음' 이라고 적고 있었고,
    그래서 **라벨에 들어가지 않는 값이 F3 전체 등급을 끌어내렸다.**"""
    import f3_params as F3P
    import scenario_synth as SY
    assert SY.ANCHORS["F3_terrain_shade"] == \
        F3P.terrain_shade_anchor_status(), (
        "정박점 표가 f3_params 와 다릅니다 — 사본을 만들지 마십시오.")


def test_terrain_shade_grade_follows_whether_it_is_applied():
    """0분·함수 꺼짐이면 근거없음이 아니다. 적용되면 근거없음이다."""
    import f3_params as F3P
    v0, use0 = F3P.TERRAIN_SHADE_ADJ_MIN, F3P.USE_TERRAIN_SHADE_FN
    try:
        F3P.TERRAIN_SHADE_ADJ_MIN, F3P.USE_TERRAIN_SHADE_FN = 0.0, False
        s = F3P.terrain_shade_anchor_status()
        assert s.startswith("PROJECT_DERIVED:"), s
        assert "미적용" in s and "DEM" in s, (
            "적용하지 않는다는 사실과 DEM 미구현 사실이 문장에 남아야 합니다.")

        F3P.TERRAIN_SHADE_ADJ_MIN = 20.0
        s = F3P.terrain_shade_anchor_status()
        assert s.startswith("PLACEHOLDER:"), s
        assert "20" in s, "적용 중인 값이 문장에 나와야 합니다."

        F3P.TERRAIN_SHADE_ADJ_MIN, F3P.USE_TERRAIN_SHADE_FN = 0.0, True
        assert F3P.terrain_shade_anchor_status().startswith("PLACEHOLDER:"), (
            "함수 경로를 켜면 DEM 미구현이므로 근거없음이어야 합니다.")
    finally:
        F3P.TERRAIN_SHADE_ADJ_MIN, F3P.USE_TERRAIN_SHADE_FN = v0, use0


def test_terrain_shade_default_is_zero():
    """되돌리려면 이 테스트를 지우지 말고 함께 바꾸십시오."""
    import f3_params as F3P
    assert float(F3P.TERRAIN_SHADE_ADJ_MIN) == 0.0, (
        f"TERRAIN_SHADE_ADJ_MIN={F3P.TERRAIN_SHADE_ADJ_MIN} — 근거 없는 상수가 "
        "다시 켜졌습니다. 12차 결정: F3 '즉시 하산' 의 42%를 이 상수가 만들고 "
        "있었다.")
    assert F3P.USE_TERRAIN_SHADE_FN is False
