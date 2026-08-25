# -*- coding: utf-8 -*-
"""
연령 위험표 정박 — **점유율이 아니라 사고율인가**를 지킨다.

이 파일의 중심은 `test_dropping_the_denominator_changes_the_labels` 다.
분모(노출)를 빼면 무엇이 달라지는지를 숫자로 보여 준다. 그 차이가 없다면
분모를 넣는 코드는 장식이고, 이 테스트는 그것도 함께 잡는다.
"""
import json, os, tempfile
import numpy as np
import pytest

import build_age_risk_table as B
import a1_session_synth as A
from geo_engine import age_risk_weight
import external_sources as X


# ══════════════════════════════════════════════════════════
#  결함 주입 — 분모를 빼면 라벨이 달라진다
# ══════════════════════════════════════════════════════════
def _norm(tbl):
    mx = max(tbl.values())
    return {k: v / mx for k, v in tbl.items()}


def test_dropping_the_denominator_changes_the_labels():
    """노출로 나누는 것과 안 나누는 것이 **다른 가중을 만든다.**

    안 나누면 '사람이 많고 산에 많이 가는 연령대' 가 자동으로 위험해진다.
    """
    with_d = _norm(B.build_table(use_denominator=True))
    without = _norm(B.build_table(use_denominator=False))

    # 20대는 인구도 적고 등산 참여율도 가장 낮다(59%).
    # 점유율만 보면 안전해 보이지만 **가는 사람 대비로는 위험하다.**
    assert with_d["20-29"] > without["20-29"] * 2.0, (
        f"분모를 넣으면 20대가 크게 올라가야 한다: "
        f"{without['20-29']:.3f} → {with_d['20-29']:.3f}")

    # 60대는 반대다. 참여율 91% 로 노출이 크므로 점유율 2위에서 순위가 내려간다.
    raw_w = B.build_table(True)
    raw_o = B.build_table(False)
    rank = lambda t, b: sorted(B.BANDS, key=lambda x: -t[x]).index(b)
    assert rank(raw_w, "60-69") > rank(raw_o, "60-69"), (
        "분모를 넣으면 60대의 순위가 내려가야 한다 "
        f"({rank(raw_o,'60-69')}위 → {rank(raw_w,'60-69')}위)")

    # 그리고 그 차이는 **반올림 수준이 아니다.**
    gap = max(abs(with_d[b] - without[b]) for b in B.BANDS)
    assert gap > 0.15, f"두 경로의 최대 차이가 {gap:.3f} 뿐이면 분모는 장식이다"


def test_denominator_does_not_merely_rescale():
    """정규화하면 사라지는 차이가 아니라 **순위가 바뀌는** 차이여야 한다."""
    with_d = B.build_table(use_denominator=True)
    without = B.build_table(use_denominator=False)
    rank_w = sorted(B.BANDS, key=lambda b: -with_d[b])
    rank_o = sorted(B.BANDS, key=lambda b: -without[b])
    assert rank_w != rank_o, (
        f"순위가 같다면 분모는 배율일 뿐이다: {rank_o}")
    # 20대의 순위가 실제로 올라간다.
    assert rank_w.index("20-29") < rank_o.index("20-29")


# ══════════════════════════════════════════════════════════
#  입력 정합성
# ══════════════════════════════════════════════════════════
def test_three_inputs_cover_the_same_bands():
    assert set(B.ACCIDENT_COUNT) == set(B.PARTICIPATION) == set(B.POP_SHARE_PCT), (
        "세 입력의 대역 집합이 어긋나면 결합이 조용히 틀린다")


def test_shares_sum_to_one():
    for d in (B.ACCIDENT_COUNT,
              {b: B.POP_SHARE_PCT[b] * B.PARTICIPATION[b] for b in B.BANDS}):
        assert abs(sum(B._shares(d).values()) - 1.0) < 1e-9


def test_participation_is_a_rate_not_a_percent():
    for b, v in B.PARTICIPATION.items():
        assert 0.0 < v <= 1.0, f"{b} 참여율 {v} — 0~1 비율이어야 한다"


def test_bands_match_what_geo_engine_asks_for():
    """geo_engine 은 나이에서 `f'{a//10*10}-{a//10*10+9}'` 키를 만든다.

    표의 키가 그 규칙과 다르면 **전 연령이 평균으로 떨어지면서 조용히** 동작한다.
    """
    for age in (25, 34, 47, 55, 63, 71):
        band = f"{age // 10 * 10}-{age // 10 * 10 + 9}"
        assert band in B.ACCIDENT_COUNT, f"{age}세 → {band} 가 표에 없다"


def test_empty_distribution_is_refused():
    with pytest.raises(ValueError):
        B._shares({"20-29": 0})


# ══════════════════════════════════════════════════════════
#  파일이 자기 등급을 들고 다닌다
# ══════════════════════════════════════════════════════════
def test_payload_declares_its_own_grade():
    pl = B.build_payload(use_denominator=True)
    assert pl["grade"] == "EXTERNAL_ANCHORED"
    assert pl["anchor_origin"].startswith("EXTERNAL_ANCHORED:")
    # 우리가 관측한 값이 아니므로 MEASURED 라고 말하면 안 된다.
    assert "MEASURED" not in pl["anchor_origin"]


def test_the_bias_direction_is_written_down():
    """이 정박점은 고령층 위험을 낮게 잡는다. **문장에 남아 있어야 한다.**"""
    pl = B.build_payload(use_denominator=True)
    assert "고령" in pl["anchor_origin"] and "낮게" in pl["anchor_origin"]


def _write(tmpdir, payload):
    os.makedirs(tmpdir, exist_ok=True)
    p = os.path.join(tmpdir, "age_risk_table.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    return p


def test_loader_reads_the_declared_grade_not_the_file_name():
    """종전 결함: 파일이 있으면 무조건 `MEASURED:age_risk_table.json`.

    파일의 **존재**는 등급이 아니다.
    """
    with tempfile.TemporaryDirectory() as d:
        _write(d, B.build_payload(use_denominator=True))
        ctx = A.load_geo_context(d)
        og = ctx["anchor_origin"]["age_risk"]
        assert og.startswith("EXTERNAL_ANCHORED:"), og
        assert "MEASURED" not in og


def test_legacy_flat_file_is_downgraded_not_promoted():
    """등급을 선언하지 않는 낡은 형식은 PLACEHOLDER 로 내려간다."""
    with tempfile.TemporaryDirectory() as d:
        _write(d, {"20-29": 0.06, "50-59": 0.24})
        ctx = A.load_geo_context(d)
        og = ctx["anchor_origin"]["age_risk"]
        assert og.startswith("PLACEHOLDER:"), og
        assert ctx["age_risk_table"]["50-59"] == 0.24   # 값은 그대로 쓴다


def test_missing_file_stays_placeholder():
    with tempfile.TemporaryDirectory() as d:
        ctx = A.load_geo_context(d)
        assert ctx["anchor_origin"]["age_risk"].startswith("PLACEHOLDER:")
        assert ctx["age_risk_table"] == dict(A.AGE_RISK_FALLBACK)


# ══════════════════════════════════════════════════════════
#  소비 지점
# ══════════════════════════════════════════════════════════
def test_normalisation_happens_once():
    """표는 정규화하지 않은 비(比)이고, 정규화는 geo_engine 이 한 번만 한다."""
    tbl = B.build_table(use_denominator=True)
    assert max(tbl.values()) != pytest.approx(1.0), (
        "표가 이미 정규화돼 있으면 두 군데서 나누게 된다")
    w = age_risk_weight([55], tbl)          # 50-59 가 최대
    assert w[0] == pytest.approx(1.0)


def test_age_outside_the_table_does_not_crash():
    """80대는 공표 대역이 없다 — 죽지 않고 평균으로 간다."""
    tbl = B.build_table(use_denominator=True)
    w = age_risk_weight([85, 15], tbl)
    assert np.all(np.isfinite(w)) and np.all((w >= 0) & (w <= 1))


# ══════════════════════════════════════════════════════════
#  등재부
# ══════════════════════════════════════════════════════════
@pytest.mark.parametrize("sid", ["seoul_fire_age", "forest_hiking_rate",
                                 "mois_population"])
def test_every_ingredient_is_registered(sid):
    s = X.by_id(sid)
    assert s["status"] == "적재됨", f"{sid} 가 적재됨이 아니다: {s['status']}"
    assert "age_risk_weight" in s["axes"] or "age_risk_weight 분모" in s["axes"]


# ══════════════════════════════════════════════════════════
#  축은 꺼져 있다 — 그리고 그 사실이 코드와 일치해야 한다
# ══════════════════════════════════════════════════════════
def test_axis_stays_off_and_the_reason_is_current():
    """12차가 축을 끈 이유 ①②는 해소됐고 ③은 안 됐다.

    표를 만들었다고 축이 켜지지 않는다. 켜면 라벨이 바뀌고, 그 결정은
    연령 이중 계상(생체축 중복) 정리가 먼저다 — 데이터로 풀리는 문제가 아니다.
    """
    import a1_params as AP
    assert AP.AGE_WEIGHT_MODE == "off", (
        "축을 켰다면 라벨이 바뀐다 — 이중 계상(③)을 먼저 정리하고 "
        "이 테스트를 함께 고칠 것")


def test_the_stale_reason_is_corrected_in_place():
    """②'분자를 못 만든다'는 이제 거짓이다. 주석이 그대로면 표가 코드보다 낡는다."""
    import inspect, a1_params as AP
    src = inspect.getsource(AP)
    assert "[14차 정정]" in src, (
        "12차의 ②(전 연령 율표를 만들 수 없다)가 해소됐는데 주석이 그대로다")


def test_the_column_still_ships_even_though_the_axis_is_off():
    """축이 꺼져도 `age_risk_weight` 는 학습셋으로 나간다 — 그래서 정박이 필요하다."""
    import anchor_map as AM
    assert "age_risk_weight" in AM.SIGNAL_ANCHORS
    assert AM.SIGNAL_ANCHORS["age_risk_weight"] == ("age_risk",)
