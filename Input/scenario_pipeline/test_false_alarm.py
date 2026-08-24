# -*- coding: utf-8 -*-
"""
test_false_alarm.py — 오경보율을 **점이 아니라 율로** 지킨다
=============================================================
종전 검증은 `test_normal_hiking_stays_below_the_caution_cut` 하나였고,
그것은 117·120·125·130bpm **네 점**에서 `e1 < 0.50` 을 볼 뿐이다.
'율' 은 아무도 지키지 않았고, "0.08%" 는 재현 절차 없는 숫자였다.

여기서 지킨다.
  ① 정의가 계산으로 존재한다 — 순수 함수 검사(데이터 없어도 돈다)
  ② 산출물이 있으면 **돌려서 잰다** — 기준 초과 시 실패

⚠️ **기대 수치를 적어 두지 않는다.** 정박점이 바뀌면 분포가 바뀌므로 적어 둔 값은
   거짓말이 된다. 기준은 `ALLOWED_EVENTS_PER_SESSION` 하나이고 나머지는 유도된다.

🔴 실측에서 드러난 것 (이 파일이 존재하는 두 번째 이유)
   윈도우율은 **윈도우 크기에 따라 한 자릿수 배로 달라진다** — 큰 윈도우는 max
   집계라 1분만 경보여도 윈도우 전체가 경보가 된다. 따라서 "오경보율 N%" 는
   **어느 윈도우인지 말하지 않으면 불완전한 문장**이다.

   🔴 그리고 **정박점 환경에 따라 또 달라진다.** 12차 실측 —
       폴백 정박점  1분 0.081%  세션율  3.6%
       실 정박점    1분 2.061%  세션율 **29.1%**    ← 25배
   그래서 이 파일은 **기대 수치를 적지 않는다.** 기준은
   ALLOWED_EVENTS_PER_SESSION 하나이고 나머지는 그 환경에서 유도된다.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd
import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import false_alarm as FA
import grade_labels as GL


# ── ① 정의 — 순수 함수 (데이터 없이 항상 돈다) ──────────────

def _frame(rows):
    """rows: (session_id, window_size, situation, level) 목록."""
    return pd.DataFrame(rows, columns=["session_id", "window_size",
                                       "situation", "y_risk_level"]).assign(
        window_id=lambda d: np.arange(len(d)))


def test_window_rate_counts_only_benign_archetypes():
    """위험 요소가 있는 아키타입은 분모에 들어가지 않는다 —
    들어가면 '위험을 잡은 것' 이 오경보로 세어진다."""
    df = _frame([(1, 1, "on_trail", 0), (1, 1, "on_trail", 1),
                 (2, 1, "f1_critical", 3), (2, 1, "f1_critical", 3)])
    r = FA.window_rate(df)
    assert r["n_windows"] == 2 and r["n_alarm"] == 1
    assert r["rate"] == pytest.approx(0.5)


def test_alarm_starts_at_caution_not_warning():
    """'주의' 부터 사용자에게 알림이 간다 — 경고부터 세면 과소보고가 된다."""
    df = _frame([(1, 1, "on_trail", 0), (1, 1, "on_trail", 1)])
    assert FA.window_rate(df)["n_alarm"] == 1
    assert FA.ALARM_FROM_LEVEL == 1
    assert GL.RISK4[FA.ALARM_FROM_LEVEL] == "주의"


def test_session_rate_is_any_not_count():
    """세션율은 '보나' 를 묻는다 — 한 세션에서 열 번 울려도 1이다."""
    df = _frame([(1, 1, "on_trail", 1), (1, 1, "on_trail", 1),
                 (2, 1, "on_trail", 0), (2, 1, "on_trail", 0)])
    r = FA.session_rate(df)
    assert r["n_sessions"] == 2 and r["n_alarm"] == 1
    assert r["rate"] == pytest.approx(0.5)


def test_event_rate_collapses_a_run_into_one_event():
    """연속 3분 경보는 **1건**이다. 3건으로 세면 지속 경보가 과대평가된다."""
    df = _frame([(1, 1, "on_trail", 0), (1, 1, "on_trail", 2),
                 (1, 1, "on_trail", 2), (1, 1, "on_trail", 2),
                 (1, 1, "on_trail", 0)])
    r = FA.event_rate(df, order_col="window_id")
    assert r["n_events"] == 1
    assert r["mean_event_len"] == pytest.approx(3.0)
    assert r["per_session"] == pytest.approx(1.0)


def test_event_rate_counts_two_separate_runs():
    df = _frame([(1, 1, "on_trail", 1), (1, 1, "on_trail", 0),
                 (1, 1, "on_trail", 1)])
    assert FA.event_rate(df, order_col="window_id")["n_events"] == 2


def test_events_do_not_span_two_sessions():
    """🔴 세션 경계를 이어 붙이면 다른 사람의 경보가 한 건이 된다."""
    df = _frame([(1, 1, "on_trail", 1), (2, 1, "on_trail", 1)])
    r = FA.event_rate(df, order_col="window_id")
    assert r["n_events"] == 2, "세션이 바뀌는 자리에서 사건이 끊겨야 합니다"
    assert r["per_session"] == pytest.approx(1.0)


def test_label_strings_are_accepted_via_the_canonical_vocabulary():
    """등급 컬럼이 라벨 문자열이어도 같은 결과가 나온다."""
    df = _frame([(1, 1, "on_trail", 0), (1, 1, "on_trail", 0)])
    df["y_risk_level"] = [GL.RISK4[0], GL.RISK4[2]]
    assert FA.window_rate(df)["n_alarm"] == 1


def test_unknown_label_is_rejected_not_silently_zero():
    """어휘 밖 라벨을 0 으로 취급하면 오경보가 조용히 사라진다."""
    df = _frame([(1, 1, "on_trail", 0)])
    df["y_risk_level"] = ["매우위험"]
    with pytest.raises(ValueError):
        FA.window_rate(df)


def test_missing_archetype_column_is_an_error():
    """분모를 정의할 수 없으면 **실패해야 한다.** 전체를 분모로 삼으면
    위험 시나리오까지 정상으로 세어 오경보율이 터무니없이 낮게 나온다."""
    df = _frame([(1, 1, "on_trail", 0)]).drop(columns=["situation"])
    with pytest.raises(KeyError):
        FA.window_rate(df)


def test_criterion_derivation_is_transparent():
    """기준 = 허용 사건 × 평균 사건 길이 ÷ 세션 평균 윈도우."""
    assert FA.derive_window_criterion(2.0, 100.0, allowed=1.0) == pytest.approx(0.02)
    assert FA.derive_window_criterion(1.0, 45.0, allowed=1.0) == pytest.approx(1 / 45)
    assert np.isnan(FA.derive_window_criterion(1.0, 0.0))


def test_the_unsourced_legacy_target_is_not_the_criterion():
    """🔴 종전 문서의 '목표 5%' 는 출처가 없다. 기준으로 쓰지 않는다는 것을
    상수 이름과 이 테스트로 못 박는다."""
    assert FA.LEGACY_TARGET_WINDOW_RATE_UNSOURCED == 0.05
    assert "UNSOURCED" in "LEGACY_TARGET_WINDOW_RATE_UNSOURCED"
    assert FA.CRITERION_ORIGIN.startswith("PROJECT_DERIVED:")
    assert "5%" not in FA.CRITERION_ORIGIN


def test_benign_archetype_set_is_not_empty_and_is_documented():
    assert FA.BENIGN_ARCHETYPES == ("on_trail",)


# ── ② 산출물 — 돌려서 잰다 ─────────────────────────────────

_TRAIN = os.path.join(_HERE, "out", "train_ready.csv")


@pytest.fixture(scope="module")
def real():
    if not os.path.exists(_TRAIN):
        pytest.skip("out/train_ready.csv 없음 — export 를 먼저 실행")
    return FA.load_with_archetype(_TRAIN,
                                  os.path.join(_HERE, "out", "all_sessions.csv"))


def test_real_false_alarm_is_within_the_derived_criterion(real):
    """**이것이 이 파일의 핵심이다.** 기준을 넘으면 실패한다."""
    rep = FA.report(real, order_col="window_id")
    one = rep["by_size"].get("1")
    assert one, "분 단위(window_size=1) 윈도우가 없습니다 — 사건율을 정의할 수 없습니다"
    assert one["event"]["per_session"] <= FA.ALLOWED_EVENTS_PER_SESSION, (
        f"오경보 사건 {one['event']['per_session']:.3f}건/세션 > 기준 "
        f"{FA.ALLOWED_EVENTS_PER_SESSION}건. {FA.CRITERION_ORIGIN}")
    assert one["window"]["rate"] <= one["criterion_window_rate"], (
        f"윈도우율 {one['window']['rate']*100:.3f}% > 유도 기준 "
        f"{one['criterion_window_rate']*100:.3f}%")


def test_false_alarm_is_reported_per_window_size(real):
    """🔴 크기를 섞지 않는다. 크기에 따라 한 자릿수 배로 벌어진다."""
    rep = FA.report(real, order_col="window_id")
    sizes = list(rep["by_size"])
    assert len(sizes) >= 2, "윈도우 크기가 한 종류뿐입니다 — 보고 형태를 확인하십시오"
    rates = [rep["by_size"][s]["window"]["rate"] for s in sizes]
    assert max(rates) >= min(rates), "율이 음수일 수 없습니다"
    # 크기가 커지면 율이 줄어들면 안 된다 — max 집계이므로 단조증가여야 한다.
    order = sorted(sizes, key=lambda s: int(s))
    seq = [rep["by_size"][s]["window"]["rate"] for s in order]
    assert all(b >= a - 1e-12 for a, b in zip(seq, seq[1:])), (
        f"윈도우가 커지는데 오경보율이 줄었습니다: {dict(zip(order, seq))}\n"
        "윈도우 대표값이 max 라면 큰 윈도우의 율은 작은 쪽보다 작을 수 없습니다.")


def test_session_rate_does_not_depend_on_window_size(real):
    """세션율은 '그 세션에 한 번이라도' 이므로 크기와 무관해야 한다.

    달라지면 큰 윈도우가 없던 경보를 만들어 냈다는 뜻이다."""
    rep = FA.report(real, order_col="window_id")
    vals = {s: e["session"]["rate"] for s, e in rep["by_size"].items()}
    assert len(set(round(v, 6) for v in vals.values())) == 1, (
        f"세션율이 윈도우 크기에 따라 다릅니다: {vals}")


if __name__ == "__main__":
    sys.exit(pytest.main([os.path.abspath(__file__), "-q"]))
