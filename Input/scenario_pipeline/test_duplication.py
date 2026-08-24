# -*- coding: utf-8 -*-
"""
test_duplication.py — **새 복제가 조용히 생기지 못하게** 한다
==============================================================
연구원 피드백: *"내가 만든 작업이 댕글링 되지 않도록"*

복제는 이 저장소에서 네 번 사고를 냈다(F1 공식 5벌 · 라벨 7벌 · 정적 정박점 표
· 135↔203컬럼). 세 번은 테스트로 막았는데, **다음 복제를 사람이 찾아야** 했다.

여기서 지키는 것은 "복제가 없다" 가 아니다 — 소관 분리 때문에 사본은 필요하다.
지키는 것은 **모든 값 불일치가 셋 중 하나에 속한다**는 것이다.

    ① 지키는 테스트가 있다      (GUARDED)
    ② 확인된 이름 충돌로 등재됐다 (KNOWN_NAME_COLLISIONS · 계약서 기재)
    ③ 우연한 이름 재사용으로 등재됐다 (BENIGN_NAME_REUSE)

셋 다 아니면 **아무도 모르는 불일치**이므로 실패한다.
"""
from __future__ import annotations

import os
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import diag_duplication as DD


@pytest.fixture(scope="module")
def dup():
    return DD.classify(DD.scan())


def test_no_unregistered_value_mismatch(dup):
    """🔴 핵심. 새 불일치가 생기면 여기서 걸린다."""
    bad = DD.unregistered_mismatches(dup)
    assert not bad, (
        "등재되지 않은 값 불일치가 있습니다:\n"
        + "\n".join(f"  {d['name']}: "
                    + " / ".join(f"{s['file']}={s['value']}" for s in d["sites"])
                    for d in bad)
        + "\n→ 뜻이 다르면 이름을 바꾸거나 KNOWN_NAME_COLLISIONS / "
          "BENIGN_NAME_REUSE 에 사유와 함께 등재하십시오.")


def test_registered_collisions_still_exist(dup):
    """등재부가 낡는 것도 막는다 — 해소된 충돌이 남아 있으면 알려 준다."""
    names = {d["name"] for d in dup if d["kind"] == "값 불일치"}
    stale = sorted((set(DD.KNOWN_NAME_COLLISIONS) | set(DD.BENIGN_NAME_REUSE))
                   - names)
    assert not stale, (
        f"{stale} 은 더 이상 불일치가 아닙니다 — 해소됐다면 등재부에서 지우십시오.")


@pytest.mark.parametrize("name", sorted(DD.KNOWN_NAME_COLLISIONS))
def test_collision_entries_say_why_and_propose_a_fix(name):
    """'확인된 충돌' 은 사유와 **권고**가 있어야 한다. 없으면 방치와 같다."""
    why = DD.KNOWN_NAME_COLLISIONS[name]
    assert len(why) >= 40, f"{name}: 사유가 너무 짧습니다"
    assert "권고" in why, f"{name}: 어떻게 고칠지가 없습니다"


@pytest.mark.parametrize("name", sorted(DD.BENIGN_NAME_REUSE))
def test_benign_entries_say_why(name):
    assert len(DD.BENIGN_NAME_REUSE[name]) >= 15


def test_the_f1_formula_copies_are_still_detected(dup):
    """🔴 F1 공식 사본이 검출에서 사라지면 검출기가 고장난 것이다.

    사본이 없어졌다면 좋은 일이지만, 그때는 test_f1_axis_consistency 도
    함께 정리해야 하므로 조용히 지나가면 안 된다."""
    names = {d["name"] for d in dup}
    for n in ("HEAT_BASE", "HEAT_RANGE", "SPO2_REF"):
        assert n in names, (
            f"{n} 사본이 검출되지 않습니다 — 통합됐다면 GUARDED 와 "
            "test_f1_axis_consistency 를 함께 정리하십시오.")


def test_scenario_scoped_constants_are_not_reported_as_mismatch(dup):
    """시나리오별 컷오프를 불일치로 세면 진짜가 묻힌다 — 실제로 그랬다."""
    cuts = [d for d in dup if d["name"] in ("CUT_CAUTION", "CUT_WARNING", "CUT_DANGER")]
    assert cuts, "컷오프 상수가 검출되지 않았습니다 — 스캔 범위를 확인하십시오"
    for d in cuts:
        assert d["kind"] == "시나리오별", (
            f"{d['name']} 이 '{d['kind']}' 로 분류됐습니다. "
            "*_params.py 안의 축별 컷오프는 달라야 정상입니다.")


def test_literals_only_no_derived_values(dup):
    """유도값은 한 곳에서 나오므로 복제가 아니다 — 리터럴만 본다."""
    # Z_BASE 는 hr_axis 에서 계산되지만 f1_model 등에는 리터럴로 박혀 있다.
    # 계산식 쪽은 잡히지 않아야 한다(잡히면 노이즈가 된다).
    zb = [d for d in dup if d["name"] == "Z_BASE"]
    for d in zb:
        for s in d["sites"]:
            assert not s["file"].endswith("hr_axis.py"), (
                "hr_axis 의 계산식이 리터럴로 잡혔습니다 — _literal 확인")


if __name__ == "__main__":
    sys.exit(pytest.main([os.path.abspath(__file__), "-q"]))


# ── 계약서와 등재부를 묶는다 ────────────────────────────────

_CONTRACT = os.path.join(_HERE, "docs", "INTERFACE_CONTRACT.md")


@pytest.mark.skipif(not os.path.exists(_CONTRACT), reason="계약서 없음")
@pytest.mark.parametrize("name", sorted(DD.KNOWN_NAME_COLLISIONS))
def test_contract_documents_every_known_collision(name):
    """🔴 '계약서에 기재됨' 이라고 말하려면 실제로 기재돼 있어야 한다.

    등재부와 문서가 갈라지는 것이 이 프로젝트가 반복해 잡은 사고다."""
    doc = open(_CONTRACT, encoding="utf-8").read()
    assert name in doc, (
        f"{name} 이 확인된 이름 충돌로 등재됐는데 "
        "docs/INTERFACE_CONTRACT.md 에 없습니다.")


@pytest.mark.skipif(not os.path.exists(_CONTRACT), reason="계약서 없음")
def test_contract_lists_the_off_by_default_flags():
    """켜면 라벨이 바뀌는 플래그가 계약서에 있어야 한다 — 받는 쪽이 알아야 한다."""
    doc = open(_CONTRACT, encoding="utf-8").read()
    for flag in ("REMAIN_FROM_TRAIL_ARC", "PERSONALIZE"):
        assert flag in doc, f"{flag} 플래그가 계약서에 없습니다"
