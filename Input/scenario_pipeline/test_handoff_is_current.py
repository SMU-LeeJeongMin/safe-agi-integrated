# -*- coding: utf-8 -*-
"""
인계 문서가 **코드보다 낡지 않았는지** 지킨다.

14차에 발견: `HANDOFF.md` 가 "9종 중 **6종만 학습에 투입 가능** · 격리 A2·E1·E2"
라고 적고 있었다. 코드의 `STRUCTURAL_ONLY` 는 그 전에 이미 비어 있었다.

받는 쪽(Role B)이 읽는 문서가 **쓸 수 있는 라벨을 쓰지 말라고 말하고 있었다.**
이 저장소가 반복해 잡은 '표가 코드보다 낡음' 중 가장 비싼 자리다 —
다른 사람의 작업을 잘못된 전제 위에 올린다.
"""
import json, os, re
import pytest

import scenario_spec as SS

_HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = {n: os.path.join(_HERE, "docs", n)
        for n in ("HANDOFF.md", "INTERFACE_CONTRACT.md")}


def _read(n):
    p = DOCS[n]
    if not os.path.exists(p):
        pytest.skip(f"{n} 없음")
    return open(p, encoding="utf-8").read()


@pytest.mark.parametrize("name", sorted(DOCS))
def test_no_ready_scenario_is_called_isolated(name):
    """READY 인 시나리오를 '학습에 넣지 말 것' 이라고 적으면 안 된다."""
    doc = _read(name)
    if SS.STRUCTURAL_ONLY:
        return                       # 격리가 실제로 있으면 이 검사는 해당 없음
    bad = [p for p in ("학습에 넣지 말 것", "6종만 학습에 투입",
                       "격리 3종의 정답 컬럼도")
           if p in doc]
    assert not bad, (
        f"{name}: 코드의 STRUCTURAL_ONLY 는 비었는데 문서가 격리를 말합니다 {bad}. "
        "받는 쪽이 쓸 수 있는 라벨을 안 쓰게 됩니다.")


@pytest.mark.parametrize("name", sorted(DOCS))
def test_ready_list_in_the_doc_covers_every_ready_scenario(name):
    """READY 표에 빠진 시나리오가 있으면 그 라벨은 조용히 안 쓰인다."""
    doc = _read(name)
    if "READY" not in doc:
        pytest.skip("READY 표 없음")
    missing = [sid for sid in SS.READY if sid not in doc]
    assert not missing, f"{name}: 문서에 없는 READY 시나리오 {missing}"


@pytest.mark.parametrize("name", sorted(DOCS))
def test_column_count_matches_the_manifest_when_one_exists(name):
    """문서가 적은 컬럼 수와 **실제 산출물**이 어긋나면 실패.

    매니페스트가 없는 환경(산출물 미생성)에서는 검사하지 않는다 —
    '모른다' 를 '맞다' 로 바꾸지 않는다.
    """
    doc = _read(name)
    mans = [os.path.join(_HERE, d, "dataset_manifest.json")
            for d in ("out_bukhan", "out_cheonggye", "out")]
    man = next((m for m in mans if os.path.exists(m)), None)
    if not man:
        pytest.skip("매니페스트 없음 — 산출물을 먼저 만드십시오")
    with open(man, encoding="utf-8") as f:
        j = json.load(f)
    tr = (j.get("outputs") or {}).get("train_ready.csv") or {}
    if not tr.get("present"):
        pytest.skip("train_ready.csv 항목 없음")
    cols, x, y = tr["cols"], tr["x_cols"], tr["y_cols"]
    claimed = set(int(m) for m in re.findall(r"(\d{3})컬럼", doc))
    stale = {c for c in claimed if c != cols}
    assert not stale, (
        f"{name}: 문서가 {sorted(stale)}컬럼이라고 적었는데 산출물은 {cols}컬럼"
        f"(X {x} + y {y}) 입니다. 문서를 고치십시오.")


def test_handoff_warns_that_class_weight_must_be_recomputed():
    """A1 라벨 분포가 크게 바뀌었다 — 받는 쪽이 이전 가중을 그대로 쓰면 안 된다."""
    doc = _read("HANDOFF.md")
    assert "class weight" in doc and "재산출" in doc, (
        "HANDOFF 에 class weight 재산출 경고가 없습니다. "
        "13차에 북한산 A1 위험이 10,982 → 2,292 로 바뀌었습니다.")


def test_position_columns_are_documented_as_last_minute():
    """평균 좌표는 실재하지 않는 지점이다. 문서가 그 취급을 적고 있어야 한다."""
    doc = _read("HANDOFF.md")
    assert "user_lat" in doc and "마지막 분" in doc
