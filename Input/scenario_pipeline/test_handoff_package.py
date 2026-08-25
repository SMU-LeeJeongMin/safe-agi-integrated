# -*- coding: utf-8 -*-
"""인계 꾸러미가 **잘못된 것을 보내지 않는가.**

이 스크립트가 막아야 하는 사고는 셋이다.
  ① 대조군(청계산)을 정본이라고 보낸다
  ② 기준선과 다른 파일을 보내고, 받는 쪽이 재현 실패를 코드 결함으로 오해한다
  ③ 문서를 빼먹고 CSV 만 보낸다

각각을 **꺼서** 확인한다. 꺼도 통과하는 검사는 장식이다.
"""
import json
import os
import shutil

import pytest

import build_anchor_sets as BAS
import make_handoff_package as MP


def _fake_set(tmp_path, rows_a=b"a,b\n1,2\n", rows_t=b"x,y_a\n1,2\n"):
    """정본 세트 흉내 — 산출물 2종 + 지문이 맞는 기준선."""
    out = tmp_path / BAS.SETS[BAS.canonical_set()]["out"]
    out.mkdir()
    (out / "all_sessions.csv").write_bytes(rows_a)
    (out / "train_ready.csv").write_bytes(rows_t)
    (out / "dataset_manifest.json").write_text("{}", encoding="utf-8")
    docs = tmp_path / "docs"
    docs.mkdir()
    for d in MP.DOCS:
        (docs / d).write_text(f"# {d}", encoding="utf-8")
    import dataset_manifest as DM
    base = {"outputs": {
        "all_sessions.csv": {"present": True, "rows": 1, "cols": 2,
                             "md5": DM._md5_file(str(out / "all_sessions.csv"))},
        "train_ready.csv": {"present": True, "rows": 1, "cols": 2,
                            "md5": DM._md5_file(str(out / "train_ready.csv"))}}}
    (docs / BAS.BASELINE).write_text(json.dumps(base), encoding="utf-8")
    return out, docs, base


@pytest.fixture
def staged(tmp_path, monkeypatch):
    out, docs, base = _fake_set(tmp_path)
    monkeypatch.setattr(MP, "_HERE", str(tmp_path))
    return tmp_path, out, docs, base


def _build(tmp_path, **kw):
    return MP.build(dest=str(tmp_path / "pkg"), zip_it=False,
                    printer=lambda *a, **k: None, **kw)


# ── ① 정본을 유도하는가 ─────────────────────────────────────
def test_the_package_takes_the_canonical_set_not_a_hardcoded_name():
    assert BAS.SETS[BAS.canonical_set()]["out"] not in open(
        MP.__file__, encoding="utf-8").read(), (
        "정본 세트 폴더명이 스크립트에 박혀 있습니다. 대상 산을 바꾸면 "
        "대조군을 정본이라고 보내게 됩니다.")


def test_the_control_set_is_never_copied(staged):
    tmp_path, out, docs, base = staged
    other = [k for k in BAS.SETS if k != BAS.canonical_set()][0]
    ctrl = tmp_path / BAS.SETS[other]["out"]
    ctrl.mkdir()
    (ctrl / "train_ready.csv").write_text("대조군\n", encoding="utf-8")
    dest = _build(tmp_path)
    got = (open(os.path.join(dest, "train_ready.csv"), "rb").read())
    assert "대조군" not in got.decode("utf-8", "replace"), "대조군을 보냈습니다"


# ── ② 지문이 어긋나면 만들지 않는가 (결함 주입) ──────────────
def test_it_refuses_when_the_artifact_does_not_match_the_baseline(staged):
    tmp_path, out, docs, base = staged
    (out / "train_ready.csv").write_bytes(b"x,y_a\n9,9\n")     # 기준선과 다른 파일
    with pytest.raises(SystemExit) as e:
        _build(tmp_path)
    assert "지문 불일치" in str(e.value)


def test_the_refusal_can_be_overridden_only_explicitly(staged):
    """--force 가 있어야 넘어간다 — 조용히 넘어가지 않는다."""
    tmp_path, out, docs, base = staged
    (out / "train_ready.csv").write_bytes(b"x,y_a\n9,9\n")
    dest = _build(tmp_path, force=True)
    assert os.path.exists(os.path.join(dest, "train_ready.csv"))


def test_a_matching_artifact_builds(staged):
    tmp_path, out, docs, base = staged
    dest = _build(tmp_path)
    for n in ("train_ready.csv", "all_sessions.csv", "읽는순서.md"):
        assert os.path.exists(os.path.join(dest, n)), n


def test_it_refuses_when_the_baseline_is_missing(staged):
    tmp_path, out, docs, base = staged
    os.remove(str(docs / BAS.BASELINE))
    with pytest.raises(SystemExit) as e:
        _build(tmp_path)
    assert "기준선" in str(e.value)


# ── ③ 문서를 빼먹지 않는가 ───────────────────────────────────
def test_every_handoff_doc_is_included(staged):
    tmp_path, out, docs, base = staged
    dest = _build(tmp_path)
    missing = [d for d in MP.DOCS
               if not os.path.exists(os.path.join(dest, "docs", d))]
    assert not missing, missing


def test_it_refuses_when_a_handoff_doc_is_missing(staged):
    tmp_path, out, docs, base = staged
    os.remove(str(docs / "HANDOFF.md"))
    with pytest.raises(SystemExit) as e:
        _build(tmp_path)
    assert "HANDOFF.md" in str(e.value)


def test_the_docs_it_ships_are_the_ones_the_repo_has():
    """목록을 손으로 적었으니 실물과 대조한다 — 이름이 바뀌면 조용히 빠진다."""
    here = os.path.dirname(os.path.abspath(BAS.__file__))
    missing = [d for d in MP.DOCS
               if not os.path.exists(os.path.join(here, "docs", d))]
    assert not missing, f"목록에 있으나 저장소에 없는 문서 {missing}"


# ── 읽는 순서가 HANDOFF 부터인가 ─────────────────────────────
def test_the_read_order_starts_with_handoff(staged):
    tmp_path, out, docs, base = staged
    dest = _build(tmp_path)
    txt = open(os.path.join(dest, "읽는순서.md"), encoding="utf-8").read()
    assert txt.index("HANDOFF.md") < txt.index("DECISIONS.md")
    assert "dataset_manifest.py --verify" in txt, (
        "받은 파일이 맞는지 확인하는 방법이 없습니다")


def test_the_read_order_carries_the_fingerprints(staged):
    tmp_path, out, docs, base = staged
    dest = _build(tmp_path)
    txt = open(os.path.join(dest, "읽는순서.md"), encoding="utf-8").read()
    want = base["outputs"]["train_ready.csv"]["md5"]
    assert want in txt, "꾸러미에 지문이 적혀 있지 않습니다 — 대조할 근거가 없습니다"
