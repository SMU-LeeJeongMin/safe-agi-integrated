# -*- coding: utf-8 -*-
"""
test_weather_peak_anchor.py — E2 정점이 **관측을 벗어나지 않는가**
==================================================================
종전 정점은 발명값이었다(`peak = 0.92 if weather_critical else 0.78`).
우리가 가진 데이터에 극한기상이 없어서(소방청 사고 동반 관측 WS p99 6.6 m/s)
정박할 근거가 없었기 때문이다. ASOS 관측 극한으로 유도한다.

⚠️ 파일이 없는 환경에서 **조용히 종전 값으로 떨어지되 등급을 낮춰 말하는지**가
   핵심이다. 값이 같다고 주장까지 같아지면 안 된다.
"""
from __future__ import annotations

import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import pytest

import anchor_map as AM
import e2_params as E2P


def test_without_observations_it_says_placeholder(tmp_path):
    c, d, origin = E2P.weather_peak_from_extremes(str(tmp_path / "none.json"))
    assert (c, d) == (E2P.WX_PEAK_CRITICAL_V0, E2P.WX_PEAK_DETERIORATING_V0)
    assert AM.grade_of(origin) == "PLACEHOLDER", (
        "관측이 없는데 정점을 실측이라고 말합니다.")


def _fake(tmp_path, wind_max, rain_max):
    p = tmp_path / "weather_extremes.json"
    els = {}
    for name, edge, th in (("wind_ms", wind_max, E2P.KMA_THRESHOLDS["wind_ms"]),
                           ("rain_mm_h", rain_max, E2P.KMA_THRESHOLDS["rain_mm_h"])):
        adv, warn, direction = th
        els[name] = {"n": 3650, "p50": 0.0, "p90": 0.0, "p99": 0.0,
                     "min": 0.0, "max": edge,
                     "risk_at_observed_edge": E2P.kma_element_risk(
                         edge, adv, warn, direction)}
    json.dump({"anchor_origin": "MEASURED:기상청 ASOS 일자료 지점 108 10년",
               "elements": els}, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return str(p)


def test_peak_follows_the_observed_edge(tmp_path):
    """**분포를 적지 말고 재라** — 관측 극값이 낮으면 정점도 낮아져야 한다."""
    strong = _fake(tmp_path / "a", 30.0, 60.0) if False else None
    d1 = tmp_path / "a"; d1.mkdir()
    d2 = tmp_path / "b"; d2.mkdir()
    hi = E2P.weather_peak_from_extremes(_fake(d1, 30.0, 60.0))   # 경보 훌쩍 초과
    lo = E2P.weather_peak_from_extremes(_fake(d2, 10.0, 5.0))    # 주의보 미달
    assert hi[0] == pytest.approx(1.0), hi
    assert lo[0] < 0.5, (
        f"관측 극값이 주의보에도 못 미치는데 정점이 {lo[0]} 입니다 — "
        "관측을 따라가지 않습니다.")
    assert AM.grade_of(hi[2]) == "MEASURED"


def test_deteriorating_peak_is_below_critical(tmp_path):
    d = tmp_path / "c"; d.mkdir()
    c, det, _ = E2P.weather_peak_from_extremes(_fake(d, 25.0, 40.0))
    assert det < c, "악화 아키타입 정점이 급변보다 높습니다 — 등급 단조가 깨집니다."


def test_result_is_cached_not_reread_per_session(tmp_path):
    """484세션마다 파일을 다시 읽지 않는가."""
    d = tmp_path / "d"; d.mkdir()
    p = _fake(d, 25.0, 40.0)
    a = E2P.weather_peak_from_extremes(p)
    os.remove(p)                      # 파일을 지워도 같은 값이 나와야 캐시다
    assert E2P.weather_peak_from_extremes(p) == a


def test_wind_advisory_is_an_or_condition(tmp_path):
    """⚠️ 강풍 특보는 풍속 **또는 순간풍속**이다 — 절반만 옮기면 안 된다.

    11차 실측(ASOS 서울 3년): 최대 풍속 9.3 m/s(특보 0일)인데
    최대 순간풍속은 21.5 m/s 로 주의보 기준(20)을 넘는다.
    순간풍속을 빼면 '서울에는 강풍이 없다' 는 잘못된 결론이 나온다."""
    assert "wind_inst_ms" in E2P.KMA_THRESHOLDS
    assert E2P.KMA_THRESHOLDS["wind_inst_ms"][:2] == (20.0, 26.0)
    only_ws = E2P.weather_risk_score(wind_ms=9.3)
    with_inst = E2P.weather_risk_score(wind_ms=9.3, wind_inst_ms=21.5)
    assert only_ws == 0.0
    assert with_inst > 0.5, (
        f"순간풍속 21.5 m/s(주의보 초과)인데 위험도 {with_inst} 입니다.")
    assert E2P.weather_risk_score(wind_inst_ms=26.0) == pytest.approx(1.0)


def test_ratio_denominator_is_all_observed_days(tmp_path):
    """**분모는 관측일 전체다.** 강수는 비 온 날만 값이 있다.

    11차 버그: 유효값 수(307)로 나눠 '주의보 26일 = 8.5%' 라는 과대 비율이 나왔다.
    우리가 알고 싶은 것은 '산행일 중 며칠이 특보인가' 다(26/1096 = 2.4%)."""
    import build_weather_extremes as BW
    rows = ([{"hr1MaxRn": "40.0"} for _ in range(26)]      # 주의보 초과 26일
            + [{"hr1MaxRn": "1.0"} for _ in range(281)]    # 비 온 날 나머지
            + [{"hr1MaxRn": ""} for _ in range(789)])      # 비 안 온 날
    summ = BW.summarize(rows, n_days=len(rows))
    r = summ["rain_mm_h"]
    assert r["n_valid"] == 307 and r["ratio_denominator"] == 1096
    assert r["advisory_days"] == 26
    assert r["advisory_ratio"] == pytest.approx(26 / 1096, abs=1e-5), (
        f"비율 {r['advisory_ratio']} — 분모가 관측일 전체가 아닙니다.")


def test_stale_caveat_does_not_outlive_the_data(tmp_path, monkeypatch):
    """⚠️ 낡은 단서가 새 정박점을 가리면 안 된다.

    종전에는 "정점 대역 실례 부재" 가 E2_ANCHOR_STATUS 상수에 박혀 있었다.
    ASOS 를 적재해 정점이 실측이 된 뒤에도 그 문장이 남아 등급이 PLACEHOLDER
    로 고정됐다 — '장부가 코드보다 낡는' 형태다. 계산해서 말하게 했다."""
    d = tmp_path / "e"
    d.mkdir()
    p = _fake(d, 30.0, 60.0)
    monkeypatch.setattr(E2P, "weather_peak_from_extremes",
                        lambda path=None: E2P._weather_peak_uncached(p))
    st = E2P.e2_anchor_status()
    assert AM.grade_of(st) != "PLACEHOLDER", (
        f"관측을 적재했는데 등급이 {AM.grade_of(st)} 입니다 — 낡은 단서가 남았습니다.")
    assert "MEASURED:MEASURED" not in st, "정박 접두사가 겹쳤습니다."
