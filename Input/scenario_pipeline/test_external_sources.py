# -*- coding: utf-8 -*-
"""
test_external_sources.py — **등재되지 않은 외부 데이터가 없게** 한다
=====================================================================
연구원 피드백: *"따로 수집한 데이터 및 정보는 레퍼런스(링크) 한 페이지에 정리
⇒ 근거 제시!"*

레퍼런스 페이지의 값은 **빠진 것이 없다는 보장**에서 나온다. 목록이 손으로
관리되면 자료를 하나 더 받았을 때 문서에 안 들어가고, 그러면 "전량" 이라는
말을 못 한다.

여기서 지키는 것
  ① 저장소 안의 외부 데이터 파일 **전량**이 등재부에 있다
  ② 등재부의 필드가 규약을 지킨다 (상태·등급 리터럴 · URL · 사유)
  ③ 파일이 말하는 라이선스와 등재부가 어긋나지 않는다
  ④ 기각 항목에 **사유**가 있다 — "찾아봤고 안 됐다" 가 근거이므로 사유가 본문이다
  ⑤ 생성물이 최신이다 (문서를 손으로 고쳤는지)
"""
from __future__ import annotations

import os
import re
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, "..", ".."))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import external_sources as ES
import gen_references as GR
import grade_labels as GL


# ── ① 저장소의 외부 데이터 전량이 등재돼 있다 ────────────────

# 외부에서 받은 것이 놓이는 자리. 여기 있는 파일은 등재 대상이다.
_DATA_DIRS = ("Input/F1/data_raw", "Input/A1/data_raw")
# 자료가 아닌 것 — 자리 표시·부산물.
_NOT_DATA = re.compile(r"(PUT_.*_HERE\.txt|\.gitkeep|README|\.md$)", re.I)
# shapefile 은 한 자료가 여러 확장자로 온다. 대표 확장자만 등재를 요구한다.
_SIDECAR = (".cpg", ".prj", ".shx", ".sbn", ".sbx", ".qpj")


def _repo_data_files():
    out = []
    for d in _DATA_DIRS:
        base = os.path.join(_ROOT, d)
        if not os.path.isdir(base):
            continue
        for root, _dirs, files in os.walk(base):
            for f in files:
                if _NOT_DATA.search(f) or f.lower().endswith(_SIDECAR):
                    continue
                rel = os.path.relpath(os.path.join(root, f), _ROOT).replace(os.sep, "/")
                out.append(rel)
    return sorted(out)


def _registered_artifacts():
    out = set()
    for s in ES.SOURCES:
        out.update(s["artifacts"])
    return out


def test_every_external_data_file_is_registered():
    """🔴 이 테스트가 '레퍼런스 전량' 이라는 주장을 지킨다."""
    found = _repo_data_files()
    assert found, f"{_DATA_DIRS} 에서 데이터 파일을 찾지 못했습니다 — 경로 확인"
    missing = sorted(set(found) - _registered_artifacts())
    assert not missing, (
        "등재되지 않은 외부 데이터가 있습니다:\n  " + "\n  ".join(missing) +
        "\n→ external_sources.SOURCES 에 추가하십시오. 빠지면 레퍼런스 페이지가 "
        "'전량' 이라고 말할 수 없습니다.")


def test_registered_artifacts_are_not_phantom():
    """등재부가 없는 파일을 가리키면 '적재됨' 이 거짓이 된다."""
    ghosts = []
    for s in ES.SOURCES:
        if s["status"] != "적재됨":
            continue
        for rel in s["artifacts"]:
            if not os.path.exists(os.path.join(_ROOT, rel)):
                ghosts.append(f"{s['id']} → {rel}")
    assert not ghosts, f"'적재됨' 인데 파일이 없습니다: {ghosts}"


# ── ② 필드 규약 ────────────────────────────────────────────

@pytest.mark.parametrize("src", ES.SOURCES, ids=[s["id"] for s in ES.SOURCES])
def test_status_is_a_known_literal(src):
    assert src["status"] in ES.STATUS, (
        f"{src['id']}: 미등록 상태 {src['status']!r} (허용 {ES.STATUS})")


@pytest.mark.parametrize("src", ES.SOURCES, ids=[s["id"] for s in ES.SOURCES])
def test_grade_is_a_known_literal(src):
    """등급을 새로 지어내면 한글 표시명도 없고 대장과도 어긋난다."""
    assert src["grade"] in GL.ANCHOR_GRADE_KO, (
        f"{src['id']}: 미등록 등급 {src['grade']!r}")


@pytest.mark.parametrize("src", ES.SOURCES, ids=[s["id"] for s in ES.SOURCES])
def test_every_source_names_the_axes_it_anchors(src):
    """어느 축을 정박하는지 없으면 '근거 제시' 가 안 된다."""
    assert src["axes"], f"{src['id']}: 정박하는 축이 비었습니다"
    assert all(a.strip() for a in src["axes"])


@pytest.mark.parametrize("src", ES.SOURCES, ids=[s["id"] for s in ES.SOURCES])
def test_note_is_substantive(src):
    """한계·편향을 적는 자리다. 비면 레퍼런스가 링크 목록으로 전락한다."""
    assert len((src["note"] or "").strip()) >= 20, (
        f"{src['id']}: note 가 너무 짧습니다 — 한계와 편향을 적으십시오")


@pytest.mark.parametrize("src", ES.SOURCES, ids=[s["id"] for s in ES.SOURCES])
def test_url_or_explicit_absence(src):
    """URL 이 없으면 알고리즘·문헌이어야 한다 — 빈 값을 그냥 두지 않는다."""
    if src["url"] is None:
        assert src["id"] in ("noaa_solar", "fall_datasets"), (
            f"{src['id']}: URL 이 없습니다. 공개 주소가 정말 없는 자료입니까?")
    else:
        assert src["url"].startswith("http"), f"{src['id']}: URL 형식 {src['url']!r}"


def test_ids_are_unique():
    ids = [s["id"] for s in ES.SOURCES]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    assert not dup, f"중복 id: {dup}"


# ── ③ 라이선스 — 파일이 정본이다 ────────────────────────────

@pytest.mark.parametrize("src", ES.SOURCES, ids=[s["id"] for s in ES.SOURCES])
def test_license_agrees_with_the_file(src):
    """파일에 `license` 컬럼이 있으면 그 값이 정본이다. 둘이 어긋나면 실패."""
    rows = GR.artifact_rows(src)
    for r in rows:
        lf = r.get("license_in_file")
        if lf and src["license"] and lf != src["license"]:
            pytest.fail(f"{src['id']}: 파일 {lf!r} vs 등재부 {src['license']!r}")


@pytest.mark.parametrize("src", ES.SOURCES, ids=[s["id"] for s in ES.SOURCES])
def test_loaded_source_states_a_license(src):
    """적재된 자료는 이용 조건이 있어야 한다 — 국가 R&D 산출물이다."""
    if src["status"] != "적재됨":
        return
    rows = GR.artifact_rows(src)
    lic, _ = GR.resolved_license(src, rows)
    assert lic and lic != "—", (
        f"{src['id']}: 적재됐는데 이용 조건이 없습니다. 파일의 license 컬럼 또는 "
        "등재부에 적으십시오.")


# ── ④ 기각 항목은 사유가 본문이다 ───────────────────────────

def test_rejected_sources_exist_and_say_why():
    """🔴 '찾아봤고 안 됐다' 가 근거의 일부다. 기각을 지우면 그 근거가 사라진다."""
    rejected = ES.by_status("기각")
    assert rejected, ("기각 항목이 하나도 없습니다. 조달 실패를 지우면 "
                      "'확인했고 이 이유로 불가' 라는 방어선이 사라집니다.")
    for s in rejected:
        assert "🔴" in s["note"] or "🟡" in s["note"], (
            f"{s['id']}: 기각 사유에 표식이 없습니다")
        assert len(s["note"]) >= 30, f"{s['id']}: 기각 사유가 너무 짧습니다"


# ── ⑤ 생성물이 최신인가 ────────────────────────────────────

def test_integrity_has_no_problems():
    probs = GR.integrity()
    assert not probs, "등재부와 실물이 어긋납니다:\n  " + "\n  ".join(probs)


def test_generated_doc_matches_the_registry():
    """🔴 문서를 손으로 고쳤거나 등재부를 고치고 재생성을 안 했으면 실패.

    생성물이 낡는 것은 이 사이클에서 반복해 잡은 사고다."""
    if not os.path.exists(GR.OUT):
        pytest.skip("docs/REFERENCES.md 없음 — gen_references.py 를 먼저 실행")
    on_disk = open(GR.OUT, encoding="utf-8").read()
    assert on_disk == GR.render(), (
        "docs/REFERENCES.md 가 등재부와 다릅니다. "
        "`python gen_references.py` 로 다시 만드십시오 "
        "(문서를 손으로 고치지 않습니다).")


def test_doc_lists_every_source():
    if not os.path.exists(GR.OUT):
        pytest.skip("docs/REFERENCES.md 없음")
    doc = open(GR.OUT, encoding="utf-8").read()
    missing = [s["name"] for s in ES.SOURCES if s["name"] not in doc]
    assert not missing, f"문서에 빠진 자료: {missing}"


if __name__ == "__main__":
    sys.exit(pytest.main([os.path.abspath(__file__), "-q"]))


# ── ⑥ 등재부는 **환경을 주장하지 않는다** ────────────────────
# [14차] kma_asos 와 gpx_100 의 note 가 로컬 파일 상태를 상수로 적고 있었다
# ("적재 전이라 현재 정점은 PLACEHOLDER" · "이 환경에서는 폴백").
# 등재부는 커밋되는데 그 문장은 환경마다 다른 사실이다 — 다른 사람의 체크아웃에서
# 즉시 거짓이 된다. F4·E2 정점·F3 지형차폐에 이은 같은 형태의 네 번째다.

_ENV_CLAIMS = ("이 환경에서는", "적재 전이라", "지금은 없다", "현재 폴백")


@pytest.mark.parametrize("src", ES.SOURCES, ids=[s["id"] for s in ES.SOURCES])
def test_note_does_not_assert_local_file_state(src):
    bad = [c for c in _ENV_CLAIMS if c in src["note"]]
    assert not bad, (
        f"{src['id']}: note 가 이 환경의 파일 상태를 주장합니다 {bad}. "
        "등재부는 커밋되므로 그 문장은 다른 환경에서 거짓이 됩니다 — "
        "environment_status() 로 재서 말하십시오.")


def test_environment_status_actually_measures(tmp_path):
    """결함 주입: 빈 루트로 재면 아무것도 '있다' 고 하면 안 된다.

    상수를 읽는 함수였다면 빈 루트에서도 같은 답이 나온다.
    """
    empty = ES.environment_status(root=str(tmp_path))
    assert not any(v["committed"] or v["runtime"] for v in empty.values()), (
        "빈 디렉터리에서도 '있다' 고 답한다 — 파일을 보고 있지 않다")


def test_environment_status_covers_every_source():
    st = ES.environment_status()
    assert set(st) == {s["id"] for s in ES.SOURCES}


def test_runtime_outputs_are_registered_ids():
    unknown = set(ES.RUNTIME_OUTPUTS) - {s["id"] for s in ES.SOURCES}
    assert not unknown, f"등재되지 않은 id 에 런타임 산출물이 달려 있습니다: {unknown}"
