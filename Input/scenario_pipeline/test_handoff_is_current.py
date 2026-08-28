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
def test_the_doc_declares_its_current_column_count(name):
    r"""현재 컬럼 수의 **정본 자리**가 문서에 하나 있어야 한다.

    ⚠️ 처음에는 문서에서 `\d{3}컬럼` 을 전부 긁어 매니페스트와 대조했다.
       그랬더니 "135컬럼 기준은 폐기됐다" · "157컬럼이 빠진다" 같은 **역사·차분
       서술**을 현재 주장으로 읽고 실패했다. 문서가 틀린 게 아니라 내 판정이
       글의 용도를 무시한 것이다 — 잘린 표시를 사실로 읽은 것과 같은 형태다.
       그래서 기계가 읽을 자리를 하나 정한다. 나머지 본문은 자유롭게 쓴다.
    """
    doc = _read(name)
    m = re.search(r"<!--\s*CURRENT_COLUMNS:\s*(\d+)\s*-->", doc)
    assert m, (
        f"{name}: 현재 컬럼 수 정본이 없습니다. "
        "본문 어딘가에 <!-- CURRENT_COLUMNS: 205 --> 를 두십시오.")
    assert int(m.group(1)) > 0


@pytest.mark.parametrize("name", sorted(DOCS))
def test_declared_column_count_matches_the_manifest(name):
    """정본 자리의 숫자와 **실제 산출물**이 어긋나면 실패.

    매니페스트가 없는 환경에서는 검사하지 않는다 — '모른다' 를 '맞다' 로
    바꾸지 않는다.
    """
    doc = _read(name)
    m = re.search(r"<!--\s*CURRENT_COLUMNS:\s*(\d+)\s*-->", doc)
    if not m:
        pytest.skip("정본 자리 없음 — 앞 테스트가 잡는다")
    mans = [os.path.join(_HERE, d, "dataset_manifest.json")
            for d in ("out_bukhan", "out_cheonggye", "out")]
    man = next((p for p in mans if os.path.exists(p)), None)
    if not man:
        pytest.skip("매니페스트 없음 — 산출물을 먼저 만드십시오")
    with open(man, encoding="utf-8") as f:
        j = json.load(f)
    tr = (j.get("outputs") or {}).get("train_ready.csv") or {}
    if not tr.get("present"):
        pytest.skip("train_ready.csv 항목 없음")
    assert int(m.group(1)) == tr["cols"], (
        f"{name}: 문서 정본 {m.group(1)}컬럼 vs 산출물 {tr['cols']}컬럼 "
        f"(X {tr['x_cols']} + y {tr['y_cols']}) — 문서를 고치십시오.")


def test_the_body_may_still_mention_historical_counts(name="INTERFACE_CONTRACT.md"):
    """역사 서술을 금지하지 않는다 — 폐기된 기준을 적어 두는 것이 근거다."""
    doc = _read(name)
    assert "135컬럼" in doc, (
        "폐기된 기준(135컬럼)을 지우면 '왜 바뀌었나' 가 사라진다")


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


# ── ⑦ 정본 세트가 선언돼 있는가 ──────────────────────────────
# [14차] 문서가 "대상 산 **결정 전** 잠정 상태" 라고 적고 있었다. 코드는 이미
# 북한산으로 확정(`mountain_registry.DEFAULT_MOUNTAIN`)이었고 문서만 멈춰 있었다.
# 그래서 받는 쪽에게 **'어느 세트를 주는가' 가 어디에도 없었다.**

import build_anchor_sets as BAS


@pytest.mark.parametrize("name", sorted(DOCS))
def test_canonical_set_is_declared(name):
    doc = _read(name)
    m = re.search(r"<!--\s*CANONICAL_SET:\s*(\w+)\s*-->", doc)
    assert m, (
        f"{name}: 정본 세트 선언이 없습니다. "
        "<!-- CANONICAL_SET: bukhan --> 를 두십시오. "
        "받는 쪽이 어느 세트를 받아야 하는지 알 수 없습니다.")
    assert m.group(1) == BAS.canonical_set(), (
        f"{name}: 문서는 {m.group(1)!r} 인데 코드는 {BAS.canonical_set()!r} 입니다.")


@pytest.mark.parametrize("name", sorted(DOCS))
def test_no_doc_still_says_the_target_is_undecided(name):
    doc = _read(name)
    bad = [p for p in ("대상 산 결정 전", "결정되면 한 벌이 정본") if p in doc]
    assert not bad, f"{name}: 대상 산은 이미 확정인데 문서가 미정이라고 말합니다 {bad}"


def test_canonical_set_follows_the_registry_not_a_hardcoded_name():
    """정본을 코드에 또 적으면 대상 산을 바꿔도 안 따라온다."""
    import mountain_registry as MR
    assert BAS.SETS[BAS.canonical_set()]["mountain"] == MR.DEFAULT_MOUNTAIN


def test_the_other_set_is_kept_as_a_regression_control():
    """대조군을 버리지 않는다 — '건드리면 안 되는 쪽' 을 보는 자리다."""
    roles = {k: BAS.set_role(k) for k in BAS.SETS}
    assert list(roles.values()).count("정본") == 1
    assert any(v.startswith("대조") for v in roles.values())


def test_handoff_names_the_set_to_deliver():
    doc = _read("HANDOFF.md")
    assert "out_bukhan" in doc and "받지 않는다" in doc


# ── ⑧ 재현 기준선이 낡지 않았는가 ────────────────────────────
# [14차] `docs/manifest_컨테이너_11차.json` 이 기준선 자리에 있었는데 203컬럼
# 이었다. 지금은 205컬럼이라 `--verify` 가 성립하지 않는다.

def test_baseline_manifest_is_not_stale():
    """커밋된 재현 기준선의 컬럼 수가 문서 정본과 같아야 한다.

    기준선이 아직 없으면 검사하지 않는다 — 산출하면 자동으로 뜬다.
    """
    p = os.path.join(_HERE, "docs", BAS.BASELINE)
    if not os.path.exists(p):
        pytest.skip(f"{BAS.BASELINE} 없음 — build_anchor_sets 를 돌리면 생깁니다")
    with open(p, encoding="utf-8") as f:
        j = json.load(f)
    tr = (j.get("outputs") or {}).get("train_ready.csv") or {}
    if not tr.get("present"):
        pytest.skip("train_ready.csv 항목 없음")
    doc = _read("HANDOFF.md")
    m = re.search(r"<!--\s*CURRENT_COLUMNS:\s*(\d+)\s*-->", doc)
    assert m and int(m.group(1)) == tr["cols"], (
        f"재현 기준선이 {tr['cols']}컬럼인데 문서 정본은 "
        f"{m.group(1) if m else '없음'}컬럼입니다 — 기준선이 낡았습니다.")


def test_the_old_11cha_manifest_is_not_used_as_the_baseline():
    """11차 매니페스트는 **역사**다. 기준선 자리에 두면 --verify 가 거짓이 된다."""
    old = os.path.join(_HERE, "docs", "manifest_컨테이너_11차.json")
    if not os.path.exists(old):
        pytest.skip("11차 매니페스트 없음")
    assert BAS.BASELINE != "manifest_컨테이너_11차.json"
    for name in DOCS:
        doc = _read(name)
        assert "--verify docs/manifest_컨테이너_11차.json" not in doc, (
            f"{name}: 11차 매니페스트를 기준선으로 쓰라고 적혀 있습니다")


# ── ⑨ 인계 문서의 분포표가 산출물보다 낡지 않았는가 ──────────
# [14차 재발] class weight 표가 **13차 숫자를 '현행' 이라고** 적은 채
# 14차 산출물과 함께 나갈 뻔했다. 받는 쪽은 이 표로 가중을 잡는다 —
# 낡은 표는 다른 사람의 학습을 잘못된 전제 위에 올린다.
#
# 앞선 컬럼 수 사고와 같은 처방을 쓴다: **기계가 읽는 자리 하나**를 두고
# 산출물과 대조한다. 본문 표는 사람이 읽으라고 그대로 둔다.

A1_ORDER = ("정상", "주의", "경고", "위험")


def _a1_slot(doc):
    m = re.search(r"<!--\s*A1_LABEL_DIST:\s*([\d,\s]+?)\s*-->", doc)
    return [int(x) for x in m.group(1).split(",")] if m else None


def test_handoff_declares_the_a1_distribution_in_a_machine_readable_slot():
    doc = _read("HANDOFF.md")
    got = _a1_slot(doc)
    assert got and len(got) == len(A1_ORDER), (
        "HANDOFF 에 <!-- A1_LABEL_DIST: 정상,주의,경고,위험 --> 자리가 없습니다. "
        "본문 표만 있으면 낡아도 아무도 모릅니다.")


def _baseline_or_output_dists():
    """기준선 → 산출물 순으로 찾는다. 둘 다 없으면 검사하지 않는다."""
    cands = [os.path.join(_HERE, "docs", BAS.BASELINE)]
    cands += [os.path.join(_HERE, d, "dataset_manifest.json")
              for d in ("out_bukhan", "out_cheonggye", "out")]
    for p in cands:
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            j = json.load(f)
        tr = (j.get("outputs") or {}).get("train_ready.csv") or {}
        d = (tr.get("label_dists") or {}).get("y_a1_label")
        if d:
            return p, d
    return None, None


def test_declared_a1_distribution_matches_the_artifact():
    """표의 숫자와 실제 산출물이 어긋나면 실패.

    `label_dists` 가 없는 매니페스트(14차 이전 산출)면 검사하지 않는다 —
    '모른다' 를 '맞다' 로 바꾸지 않는다. 다시 산출하면 자동으로 살아난다.
    """
    src, dist = _baseline_or_output_dists()
    if not dist:
        pytest.skip("y_a1_label 분포를 가진 매니페스트 없음 — 다시 산출하면 생깁니다")
    got = _a1_slot(_read("HANDOFF.md"))
    if not got:
        pytest.skip("정본 자리 없음 — 앞 테스트가 잡는다")
    want = [int(dist.get(k, 0)) for k in A1_ORDER]
    assert got == want, (
        f"HANDOFF 의 A1 분포 {got} vs {os.path.basename(src)} 의 {want} — "
        "문서가 낡았습니다. 받는 쪽이 이 숫자로 class weight 를 잡습니다.")


# ── ⑩ '전부 통과' 라고 적어 두지 않는가 ──────────────────────
# [14차] HANDOFF 가 "나머지 7종은 단조감소가 요건이고 **전부 통과 상태다**"
# 라고 적고 있었다. 같은 실행에서 dist_check 는 두 건이 깨졌다고 말하고 있었다.
# 문장이 검사보다 낡으면, 받는 쪽은 깨진 분포를 정상이라고 믿는다.

def test_handoff_does_not_claim_every_label_passes_monotonicity():
    doc = _read("HANDOFF.md")
    assert "단조감소가 요건이고 전부 통과 상태다" not in doc, (
        "HANDOFF 가 단조감소 전량 통과를 주장합니다. "
        "y_a1_label · y_f2_label 은 경고 > 주의 입니다.")


def test_handoff_names_the_labels_that_break_monotonicity():
    """깨진 것을 이름으로 적는다 — '일부' 라고 쓰면 어느 것인지 못 찾는다."""
    doc = _read("HANDOFF.md")
    missing = [c for c in ("y_a1_label", "y_f2_label") if c not in doc]
    assert not missing, f"HANDOFF 에 단조감소가 깨진 라벨이 없습니다 {missing}"
    assert "dist_check" in doc, (
        "무엇이 그것을 감시하는지 적혀 있지 않습니다 — 다음 사람이 다시 놓칩니다.")


def test_the_monotonicity_claim_agrees_with_dist_check():
    """문서의 주장과 **검사 코드**를 맞댄다.

    산출물이 있으면 실제 분포로 단조감소를 재고, 깨진 것이 문서에 이름으로
    적혀 있는지 본다. 산출물이 없으면 검사하지 않는다.
    """
    import dist_check as DC
    src, dist = _baseline_or_output_dists()
    if not dist:
        pytest.skip("분포를 가진 매니페스트 없음")
    ok, breaks = DC.monotone(dist)
    doc = _read("HANDOFF.md")
    if ok:
        assert "y_a1_label" not in doc or "🔴" in doc
    else:
        assert "y_a1_label" in doc and "🔴" in doc, (
            f"y_a1_label 단조감소가 깨졌는데({breaks}) 문서가 말하지 않습니다")
