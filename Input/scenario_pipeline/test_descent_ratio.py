# -*- coding: utf-8 -*-
"""
하산 속도비 정박 — **없는 값을 만들지 않는지** 지킨다.

`DESCENT_SPEED_FACTOR` 는 지금까지 1.0 이었다. '하산이 더 빠르다' 는 통례를
알면서도 근거 없이 배수를 쓰지 않겠다는 결정이었다. 그 근거가 왔으므로 바꾼다 —
그런데 **원본이 없는 환경에서도 실측이라고 말하면 안 된다.**
"""
import json, os, tempfile
import pytest

import build_descent_ratio as D
import f3_params as F3P


def _row(up, dn):
    return {"PMNTN_UPPL": up, "PMNTN_GODN": dn}


# ══════════════════════════════════════════════════════════
#  0분 하행 — 버리되, 몇 건인지 말한다
# ══════════════════════════════════════════════════════════
def test_zero_descent_minutes_are_dropped_and_counted():
    """0분이 '아주 짧다' 인지 '미기입' 인지 데이터가 말해 주지 않는다.

    조용히 버리면 표본이 몇이었는지 사라진다.
    """
    rs, used, dropped = D.ratios([_row(3, 2), _row(4, 0), _row(2, 1), _row(5, "")])
    assert used == 2 and dropped == 2
    assert rs == sorted(rs)


def test_a_zero_descent_never_becomes_infinity():
    rs, _, _ = D.ratios([_row(9, 0)])
    assert rs == []


def test_text_columns_do_not_produce_a_ratio():
    """`PMNTN_MTRQ` 가 '토사/암반' 이었던 것처럼, 숫자가 아닐 수 있다."""
    rs, used, dropped = D.ratios([_row("토사", "암반")])
    assert rs == [] and used == 0 and dropped == 1


# ══════════════════════════════════════════════════════════
#  중위수를 쓰는 이유
# ══════════════════════════════════════════════════════════
def test_median_not_mean_survives_a_coarse_outlier():
    """분 단위 정수라 1분 vs 87분 같은 극단이 섞인다. 평균이면 끌려간다."""
    rows = [_row(2, 1)] * 20 + [_row(87, 1)]
    st = D.summarize(*D.ratios(rows))
    assert st["median"] == pytest.approx(2.0)
    assert st["mean"] > st["median"], "이 표본에서는 평균이 위로 끌려가야 한다"


def test_summary_carries_the_spread_not_just_one_number():
    st = D.summarize(*D.ratios([_row(u, 1) for u in (1, 2, 2, 3, 4)]))
    assert {"p25", "median", "p75", "n_used", "n_dropped"} <= set(st)


# ══════════════════════════════════════════════════════════
#  파일이 없는 환경에서 실측이라고 말하지 않는다
# ══════════════════════════════════════════════════════════
def test_origin_states_the_measured_grade_and_its_limits():
    t = D.summarize(*D.ratios([_row(3, 2)] * 30))
    pl = D.build_payload(t, t, "북한산")
    assert pl["grade"] == "OFFICIAL_DERIVED"
    og = pl["anchor_origin"]
    assert og.startswith("OFFICIAL_DERIVED:")
    assert "0분" in og, "제외한 구간을 말하지 않는다"
    assert "중위" in og or "median" in og


def test_missing_file_falls_back_to_one_and_says_so():
    """원본이 없는 환경은 1.0 으로 폴백하고 **폴백이라고 말한다.**"""
    f, og = F3P._load_descent_ratio()
    p = os.path.join(os.path.dirname(os.path.abspath(F3P.__file__)),
                     "data", "descent_ratio.json")
    if os.path.exists(p):
        assert og.startswith("OFFICIAL_DERIVED:")
    else:
        assert f == 1.0 and og.startswith("PROJECT_DERIVED:")
        assert "미적용" in og


def test_the_anchor_sentence_is_made_from_the_value():
    """상수를 바꿔 놓고 표를 안 고치면 장부가 라벨과 어긋난다(13차 F3 차폐와 같은 자리)."""
    import scenario_synth as S
    assert S.ANCHORS["F3_descent_speed"] == F3P.descent_speed_anchor_status()


def test_v0_value_is_kept_for_rollback():
    assert F3P.DESCENT_SPEED_FACTOR_V0_UNSOURCED == 1.0


# ══════════════════════════════════════════════════════════
#  F4 난이도는 '확인했고 못 쓴다'
# ══════════════════════════════════════════════════════════
def test_rejected_difficulty_is_registered_with_its_numbers():
    """'찾아봤고 안 됐다' 는 근거다 — 지우면 방어선이 사라진다."""
    import external_sources as X
    nps = X.by_id("nps_trail_gis")
    assert nps["status"] == "기각" and "🔴" in nps["note"]
    fts = X.by_id("forest_trail_std")
    assert "98.7%" in fts["note"] or "533" in fts["note"], (
        "난이도를 기각한 **수치**가 등재부에 없다")


def test_f4_anchor_says_it_was_checked_not_just_unavailable():
    import scenario_synth as S
    t = S.ANCHORS["F4_trail_difficulty"]
    assert "받아서 확인했고 못 쓴다" in t or "확인했고 못 쓴다" in t
    assert "PROJECT_DERIVED" in t
