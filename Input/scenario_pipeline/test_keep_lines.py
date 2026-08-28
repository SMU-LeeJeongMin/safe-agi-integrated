# -*- coding: utf-8 -*-
"""
요약이 **무엇을 남기는가**를 상수 하나가 정하는지 지킨다.

종전 결함: `KEEP_LINES` 는 정의만 돼 있고 `_run` 이 자기 안에
`("방향:", "⚠️")` 를 따로 박아 썼다. 상수를 고쳐도 동작이 안 바뀌는 상태였고,
그래서 근거 등급 블록이 요약에서 조용히 빠졌다.
"""
import build_anchor_sets as B
import anchor_map as AM


def _real_ledger_output():
    """**실제 생산자**(dataset_manifest.print_manifest)의 출력을 그대로 받는다.

    ⚠️ 손으로 적은 예시로 필터를 검사하면, 예시와 실물의 형식이 어긋날 때
       테스트는 통과하고 화면은 빈다. 실제로 그렇게 됐다 — 실물은
       `   - A1  MEASURED  실측` 인데 예시는 `-` 가 없었고, 그래서 근거가
       다 있는 세트의 블록만 통째로 사라졌다.
    """
    import io as _io, contextlib
    import dataset_manifest as DM
    man = {"anchors": {"synth": {}, "synth_md5": "x", "db": {}, "db_groups": {},
                       "raw": {}, "raw_content_md5": "y"},
           "outputs": {},
           "build": {"label_evidence": {
               "A1": {"grade": "MEASURED", "ungrounded": []},
               "E2": {"grade": "PROJECT_DERIVED", "ungrounded": []},
               "F3": {"grade": "PLACEHOLDER", "ungrounded": ["descent_ref(런타임)"]},
           }}}
    buf = _io.StringIO()
    with contextlib.redirect_stdout(buf):
        DM.print_manifest(man)
    return buf.getvalue().splitlines()


def test_evidence_ledger_block_survives_the_filter():
    """실제 출력의 헤더와 **모든 행**이 통과해야 한다."""
    lines = _real_ledger_output()
    ledger = [l for l in lines if any(g in l for g in
                                      ("MEASURED", "PROJECT_DERIVED", "PLACEHOLDER"))
              or "근거 등급" in l]
    assert len(ledger) >= 4, f"생산자 출력이 바뀌었다: {lines}"
    dropped = [l for l in ledger if not B._keep(l)]
    assert not dropped, f"근거 등급 블록의 이 줄들이 요약에서 사라진다: {dropped}"


def test_a_fully_grounded_set_is_not_silent():
    """근거없음이 0 일 때 **아무 말도 안 하면** '잘렸다' 와 구별되지 않는다.

    북한산 세트가 정확히 그랬다 — 헤더만 찍히고 아래가 비었다.
    """
    import io as _io, contextlib
    import dataset_manifest as DM
    man = {"anchors": {"synth": {}, "synth_md5": "x", "db": {}, "db_groups": {},
                       "raw": {}, "raw_content_md5": "y"}, "outputs": {},
           "build": {"label_evidence": {
               "A1": {"grade": "MEASURED", "ungrounded": []},
               "E2": {"grade": "MEASURED", "ungrounded": []}}}}
    buf = _io.StringIO()
    with contextlib.redirect_stdout(buf):
        DM.print_manifest(man)
    out = buf.getvalue()
    assert "근거없음 0" in out, "근거없음이 없다는 사실을 말하지 않는다"
    assert any(B._keep(l) for l in out.splitlines() if "근거없음 0" in l), (
        "그 줄이 요약 필터를 통과하지 못한다")


def test_ungrounded_warning_survives():
    assert B._keep("  ⚠️ 학습은 되지만 **근거가 없는 정박점을 포함**: ['A1']")
    assert B._keep("     이 시나리오의 라벨을 '실측 근거' 라고 말하지 마십시오.")


def test_label_distribution_survives():
    for k in ("y_risk_level", "y_a1_label", "y_f3_action"):
        assert B._keep(f"   {k}: " + "{'정상': 1}")
    assert B._keep("   - train_ready.csv  94,147행")


def test_noise_is_dropped():
    """전부 통과시키면 필터가 아니다."""
    for line in ("세션 12 / 484", "  loading...", "", "   ",
                 "df shape (100, 57)"):
        assert not B._keep(line), f"이 줄은 남기지 않아야 한다: {line!r}"


def test_grade_rows_follow_the_ladder_not_a_hardcoded_list():
    """등급이 늘면 필터가 따라와야 한다 — 목록을 두 벌 두지 않는다."""
    for g in AM.GRADE_ORDER:
        assert B._keep(f"    XX  {g}  아무 문장"), g


def test_run_uses_the_constant(monkeypatch):
    """결함 주입: KEEP_LINES 를 비우면 `_run` 의 출력이 실제로 줄어야 한다.

    줄지 않으면 `_run` 이 상수를 안 보고 있다는 뜻이다(종전 상태).
    """
    line = "     방향: kept (MEASURED)"
    assert B._keep(line)
    monkeypatch.setattr(B, "KEEP_LINES", ())
    assert not B._keep(line), (
        "KEEP_LINES 를 비웠는데도 통과한다 — 필터가 상수를 보고 있지 않다")
