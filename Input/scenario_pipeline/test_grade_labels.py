# -*- coding: utf-8 -*-
"""
test_grade_labels.py — 라벨 문자열이 **갈라지지 못하게** 한다
==============================================================
12차 전수 조사에서 나온 상태.

    {정상, 주의, 경고, 위험}                 **5벌** (A1·A2·A5·F2 + scenario_spec 인라인)
    {정상, 하산 준비, 지금 하산, 즉시 하산}    **2벌** (F3 · E2) — DTO-5 단일 필드인데 사본
    F1                                      params 라벨 딕트 **없음**. 라벨·컷오프가 인라인
    검사                                    test_scenario_specs 가 기대 라벨을 **세 번째로** 베낌
                                            → 정의와 검사가 함께 틀려도 통과한다

F1 점수 공식이 저장소에 5벌 있었던 것과 같은 형태다. 그때는 일치를 지키는 테스트를
세웠고(`test_f1_axis_consistency`, 7건), 라벨에는 그것이 없었다.

여기서 두 가지를 지킨다.
  ① 라벨은 `grade_labels` 한 곳에서만 정의된다 — params 에 리터럴이 되살아나면 실패
  ② 정박점 등급 9단계 전량에 한글 표시명이 있다 — 새 등급이 표시명 없이 추가되면 실패

⚠️ **컷오프는 여기서 보지 않는다.** 라벨은 공용이지만 '어느 점수에서 어느 라벨로
   넘어가는가' 는 시나리오별 규격이고 params 소관이다.
"""
from __future__ import annotations

import os
import re
import sys

import numpy as np
import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import grade_labels as GL
import anchor_map as AM
import a1_params as A1P
import a2_params as A2P
import a5_params as A5P
import e1_params as E1P
import e2_params as E2P
import f2_params as F2P
import f3_params as F3P
import f4_params as F4P
import scenario_spec as SS


# ── ① 라벨 정본 ────────────────────────────────────────────

RISK4_USERS = [
    ("A1", A1P.LEVEL_LABEL, 4),      # level 4 는 3 과 같은 라벨(하드룰) — 의도
    ("A2", A2P.LEVEL_LABEL, None),
    ("A5", A5P.LEVEL_LABEL, None),
    ("F2", F2P.LEVEL_LABEL, None),
]


@pytest.mark.parametrize("name,table,extra_key", RISK4_USERS)
def test_risk4_users_agree_with_the_canonical_tuple(name, table, extra_key):
    """4단 위험 등급을 쓰는 시나리오가 전부 같은 문자열을 쓴다."""
    for lv, want in enumerate(GL.RISK4):
        assert table[lv] == want, (
            f"{name} level {lv} = {table[lv]!r} 인데 정본은 {want!r} 입니다. "
            "grade_labels.RISK4 를 참조하십시오.")
    if extra_key is None:
        assert len(table) == len(GL.RISK4), f"{name} 라벨 수가 정본과 다릅니다"
    else:
        assert table[extra_key] == GL.RISK4[-1], (
            f"A1 level {extra_key} 는 하드룰 자리이고 최상위 라벨과 같아야 합니다")


def test_f3_and_e2_descent_labels_are_the_same_table():
    """🔴 종전에 **사본**이던 쌍. DTO-5 descent_warning 이 단일 필드다.

    F3 를 고치면 E2 가 조용히 어긋나던 자리다 — 이제 같은 튜플을 참조한다."""
    assert F3P.LEVEL_LABEL == E2P.DESCENT_LABEL, (
        f"F3 {F3P.LEVEL_LABEL} != E2 {E2P.DESCENT_LABEL}\n"
        "DTO-5 descent_warning 이 단일 필드이므로 두 표가 갈리면 "
        "화면과 모델이 다른 단계를 말합니다.")
    assert tuple(F3P.LEVEL_LABEL[i] for i in range(4)) == GL.DESCENT4


def test_f1_inline_grades_use_the_canonical_labels():
    """F1 은 params 딕트가 없다 — 함수를 **돌려서** 라벨을 확인한다."""
    eps = 1e-9
    rep = np.array([0.0,
                    SS.F1_CUT_CAUTION, SS.F1_CUT_WARNING, SS.F1_CUT_DANGER])
    got = list(SS._grade_risk(rep))
    assert got == list(GL.RISK4), f"F1 위험 라벨 {got} != 정본 {list(GL.RISK4)}"

    rep2 = np.array([0.0, SS.F1_FATIGUE_CUT_REST, SS.F1_FATIGUE_CUT_STOP])
    got2 = list(SS._grade_fatigue(rep2))
    assert got2 == list(GL.F1_FATIGUE), f"F1 피로 라벨 {got2} != 정본"


def test_f1_cutoffs_are_the_meeting_confirmed_values():
    """라벨을 옮기면서 컷오프가 따라 움직이지 않았는지 못 박는다.

    0.50/0.65/0.85 는 회의 확정값이고 소관은 Model/f1_model.py(B 영역)다."""
    assert (SS.F1_CUT_CAUTION, SS.F1_CUT_WARNING, SS.F1_CUT_DANGER) == (0.50, 0.65, 0.85)
    assert (SS.F1_FATIGUE_CUT_REST, SS.F1_FATIGUE_CUT_STOP) == (0.65, 0.85)


ALL_LABEL_TABLES = [
    ("A1.LEVEL_LABEL", A1P.LEVEL_LABEL),
    ("A2.LEVEL_LABEL", A2P.LEVEL_LABEL),
    ("A5.LEVEL_LABEL", A5P.LEVEL_LABEL),
    ("F2.LEVEL_LABEL", F2P.LEVEL_LABEL),
    ("F2.ADVICE_LABEL", F2P.ADVICE_LABEL),
    ("F3.LEVEL_LABEL", F3P.LEVEL_LABEL),
    ("F4.ACTION_LABEL", F4P.ACTION_LABEL),
    ("E1.ESCALATION_LABEL", E1P.ESCALATION_LABEL),
    ("E2.ESCALATION_LABEL", E2P.ESCALATION_LABEL),
    ("E2.DESCENT_LABEL", E2P.DESCENT_LABEL),
]


@pytest.mark.parametrize("name,table", ALL_LABEL_TABLES)
def test_no_label_outside_the_registry(name, table):
    """어휘 밖 라벨이 생기면 잡는다 — 오타 한 글자가 등급을 새로 만든다."""
    orphan = sorted(set(table.values()) - GL.ALL_OUTPUT_LABELS)
    assert not orphan, (
        f"{name} 에 정본 어휘에 없는 라벨 {orphan} 이 있습니다. "
        "grade_labels 에 등재하거나 오타를 고치십시오.")


# ── 리터럴이 되살아나는 것을 막는다 ─────────────────────────

_PARAMS_FILES = ("a1_params.py", "a2_params.py", "a5_params.py",
                 "e1_params.py", "e2_params.py",
                 "f2_params.py", "f3_params.py", "f4_params.py")
# 주석·docstring 에는 있어도 된다(설명은 필요하다). **딕트 리터럴 선언**만 막는다.
_INLINE_DECL = re.compile(
    r'^\s*[A-Z_]*LABEL[A-Z_]*\s*=\s*\{\s*0\s*:\s*["\']', re.M)


@pytest.mark.parametrize("fname", _PARAMS_FILES)
def test_params_do_not_redeclare_label_literals(fname):
    """params 에서 `LEVEL_LABEL = {0: "정상", ...}` 형태가 되살아나면 실패.

    사본이 다시 생기는 것이 이 프로젝트가 반복해 겪은 사고다."""
    src = open(os.path.join(_HERE, fname), encoding="utf-8").read()
    hits = _INLINE_DECL.findall(src)
    assert not hits, (
        f"{fname} 이 라벨 딕트를 직접 선언합니다. "
        "grade_labels 의 튜플을 GL.as_level_map(...) 으로 참조하십시오.")


# ── ② 정박점 등급 한글 표시명 ──────────────────────────────

def test_every_anchor_grade_has_a_korean_name():
    """🔴 새 등급이 표시명 없이 추가되면 실패한다.

    연구원 피드백 'EXPLICIT 한국말로' 에 대응하는 계층인데, 목록을 손으로
    관리하면 등급이 추가될 때 표시명만 빠진다 — 정적 정박점 표에서 실제로
    겪은 일이다(test_anchor_classification 참조)."""
    missing = sorted(set(AM.GRADE_ORDER) - set(GL.ANCHOR_GRADE_KO))
    assert not missing, f"한글 표시명이 없는 등급: {missing}"
    ghost = sorted(set(GL.ANCHOR_GRADE_KO) - set(AM.GRADE_ORDER))
    assert not ghost, f"GRADE_ORDER 에 없는 등급의 표시명이 남아 있습니다: {ghost}"


def test_every_grade_has_a_one_line_meaning():
    missing = sorted(set(GL.ANCHOR_GRADE_KO) - set(GL.ANCHOR_GRADE_DESC))
    assert not missing, f"뜻풀이가 없는 등급: {missing}"
    for g, d in GL.ANCHOR_GRADE_DESC.items():
        assert len(d.strip()) >= 6, f"{g} 뜻풀이가 너무 짧습니다: {d!r}"


def test_korean_names_are_distinct():
    """두 등급이 같은 한글 이름을 받으면 화면에서 구별되지 않는다."""
    ko = list(GL.ANCHOR_GRADE_KO.values())
    dup = sorted({k for k in ko if ko.count(k) > 1})
    assert not dup, f"중복 표시명: {dup}"


def test_unknown_grade_is_shown_not_hidden():
    """미등록 등급을 '기타' 로 뭉개면 새 등급이 조용히 섞인다."""
    out = GL.anchor_grade_ko("SOMETHING_NEW")
    assert "SOMETHING_NEW" in out and "미등록" in out


def test_poi_evidence_covers_what_the_builders_emit():
    """빌더의 **실제 규칙표에서** evidence 값을 뽑아 대조한다.

    🔴 종전에 이 테스트를 정규식 `(EXPLICIT|PROXY)` 로 썼다가 `WEAK_PROXY` 를
       놓쳤다. 청계산 43점의 실제 분포가 EXPLICIT 5 · PROXY 23 · WEAK_PROXY 15
       인데 표시명 표에는 두 개만 있었다. **목록을 손으로 적으면 또 빠지므로
       표에서 읽는다** — 이 프로젝트가 반복해 잡아 온 형태다."""
    import build_hazard_poi as BHP
    import build_anchor_poi_db as BPD

    emitted = {r[2] for r in BHP.RULES}                    # (이름, 유형, 증거, 설명)
    emitted |= {v[1] for v in BPD.HAZARD_CODES.values()}   # (유형, 증거, 설명)
    assert emitted, "빌더 규칙표에서 evidence 값을 못 읽었습니다 — 표 구조가 바뀌었습니다"

    missing = sorted(emitted - set(GL.POI_EVIDENCE_KO))
    assert not missing, (
        f"한글 표시명이 없는 증거 등급: {missing}\n"
        f"빌더가 내는 값 전량: {sorted(emitted)}")
    ghost = sorted(set(GL.POI_EVIDENCE_KO) - emitted)
    assert not ghost, f"빌더가 내지 않는 증거 등급의 표시명이 남아 있습니다: {ghost}"


def test_poi_evidence_has_a_meaning_for_each():
    missing = sorted(set(GL.POI_EVIDENCE_KO) - set(GL.POI_EVIDENCE_DESC))
    assert not missing, f"뜻풀이가 없는 증거 등급: {missing}"


# ── 리터럴 검사 — 실제 산출물에 어휘 밖 라벨이 없는가 ────────

_TRAIN = os.path.join(_HERE, "out", "train_ready.csv")
_LABEL_COLS = ["y_risk_level", "y_fatigue_state", "y_a1_label", "y_a2_label",
               "y_a5_label", "y_f2_label", "y_f2_advice", "y_f3_action",
               "y_f4_action", "y_e1_action", "y_ee_action", "y_ee_descent"]


@pytest.mark.skipif(not os.path.exists(_TRAIN),
                    reason="out/train_ready.csv 없음 — export 를 먼저 실행")
def test_emitted_labels_are_all_in_the_registry():
    """**돌려서 잰다.** 정의가 맞아도 방출 경로에서 다른 문자열이 섞일 수 있다."""
    import pandas as pd
    df = pd.read_csv(_TRAIN, low_memory=False)
    bad = {}
    for c in _LABEL_COLS:
        if c not in df.columns:
            continue
        vals = {v for v in df[c].dropna().unique() if isinstance(v, str) and v != ""}
        orphan = sorted(vals - GL.ALL_OUTPUT_LABELS)
        if orphan:
            bad[c] = orphan
    assert not bad, f"학습셋에 정본 어휘 밖 라벨이 있습니다: {bad}"


@pytest.mark.skipif(not os.path.exists(_TRAIN), reason="out/train_ready.csv 없음")
def test_trigger_column_is_not_treated_as_a_grade():
    """`y_e1_trigger` 는 **발동 사유**다 — 등급 어휘에 넣으면 순서가 매겨진다."""
    import pandas as pd
    df = pd.read_csv(_TRAIN, low_memory=False)
    if "y_e1_trigger" not in df.columns:
        pytest.skip("y_e1_trigger 미방출")
    vals = {v for v in df["y_e1_trigger"].dropna().unique()
            if isinstance(v, str) and v != ""}
    assert vals <= set(GL.E1_TRIGGER), f"미등록 발동 사유: {sorted(vals - set(GL.E1_TRIGGER))}"
    assert not (vals & GL.ALL_OUTPUT_LABELS), (
        "발동 사유가 등급 어휘와 겹칩니다 — 순서가 매겨질 수 있습니다")


if __name__ == "__main__":
    sys.exit(pytest.main([os.path.abspath(__file__), "-q"]))
