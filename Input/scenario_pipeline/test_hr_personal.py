# -*- coding: utf-8 -*-
"""
test_hr_personal.py — 심박축 개인화가 **정박점을 깨지 않는지** 지킨다
======================================================================
개인화의 조건은 하나다 — **기존 정박점을 재현해야 한다.**
117bpm 은 safe_db 산행 9세션 실측(`MEASURED`)이고, 개인화가 그 값을 못 내면
새 값을 만든 것이지 개인화한 것이 아니다.

여기서 지키는 것
  ① 기준인(60대)에서 두 방식이 117bpm 을 재현한다 — 상호 검산
  ② 개인 축은 정의상 하단 0 · 상단 1 (전 셀)
  ③ 공통 축의 대가가 실제로 존재한다 — 회귀 방지
  ④ 상단이 개인 최대심박이다 — 165 > 163 불일치를 되살리지 못한다
  ⑤ 기본값은 꺼져 있다 — 승인 전에 라벨이 바뀌지 않는다

⚠️ **기대 분포를 적어 두지 않는다.** 셀별 bio 값은 KNHANES 표가 갱신되면 바뀐다.
   적어 두면 그때 이 테스트가 거짓말을 시작한다. **성질**만 검사한다.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_FEAT = os.path.abspath(os.path.join(_HERE, "..", "F1", "features"))
for _p in (_HERE, _FEAT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hr_axis as HA
import diag_hr_personal as DHP
import baseline_reference as B


# ── ① 상호 검산 — 기준인에서 117 을 재현한다 ────────────────

def test_reference_person_reproduces_the_measured_floor():
    """🔴 이것이 개인화의 성립 조건이다. 못 내면 새 값을 만든 것이다."""
    ref = B.get_baseline("60s", "M")
    rest, maxhr = ref["resting_hr"], ref["max_hr"]
    for method in ("hrr", "hrmax"):
        got = float(HA.personal_floor_bpm(rest, maxhr, method))
        assert abs(got - HA.HIKE_HR_FLOOR) <= HA.XCHECK_TOL_BPM, (
            f"{method} 가 기준인에서 {got:.1f}bpm — 실측 정박점 "
            f"{HA.HIKE_HR_FLOOR:.0f}bpm 을 재현하지 못합니다")


def test_the_two_methods_agree_across_every_cell():
    """두 독립 환산이 전 셀에서 상한 안에 있다 — A1·E1 의 상호 검산과 같은 형태."""
    worst, worst_cell = 0.0, None
    for band, g, rest, std, maxhr in DHP.cells():
        a = float(HA.personal_floor_bpm(rest, maxhr, "hrr"))
        b = float(HA.personal_floor_bpm(rest, maxhr, "hrmax"))
        if abs(a - b) > worst:
            worst, worst_cell = abs(a - b), f"{band}|{g}"
    assert worst <= HA.XCHECK_TOL_BPM_ALL_CELLS, (
        f"{worst_cell} 에서 두 방식이 {worst:.1f}bpm 어긋납니다 "
        f"(상한 {HA.XCHECK_TOL_BPM_ALL_CELLS}). 한쪽의 전제가 깨졌습니다.")


def test_hrr_floor_is_a_conversion_not_a_new_number():
    """`HRR_HIKE_FLOOR` 는 기존 정박점 셋의 환산이어야 한다 — 새 상수가 아니다."""
    want = (HA.HIKE_HR_FLOOR - HA.REST_REF) / (HA.MAXHR_REF - HA.REST_REF)
    assert HA.HRR_HIKE_FLOOR == pytest.approx(want)
    assert HA.RATIO_HIKE_FLOOR_XCHECK == pytest.approx(
        HA.HIKE_HR_FLOOR / HA.MAXHR_REF)
    # 종전 ratio 축 정박점과 같은 값이어야 한다(사본이 갈리지 않게).
    assert HA.RATIO_HIKE_FLOOR_XCHECK == pytest.approx(HA.RATIO_HIKE_FLOOR)


# ── ② 개인 축의 정의 ───────────────────────────────────────

def test_personal_axis_is_zero_at_the_personal_floor_everywhere():
    for band, g, rest, std, maxhr in DHP.cells():
        floor = float(HA.personal_floor_bpm(rest, maxhr))
        z = (floor - rest) / std
        got = float(HA.bio_axis_personal(z, rest, std, maxhr))
        assert got == pytest.approx(0.0, abs=1e-9), f"{band}|{g} 하단 {got}"


def test_personal_axis_saturates_at_the_personal_max():
    for band, g, rest, std, maxhr in DHP.cells():
        z = (maxhr - rest) / std
        got = float(HA.bio_axis_personal(z, rest, std, maxhr))
        assert got == pytest.approx(1.0, abs=1e-9), f"{band}|{g} 상단 {got}"


def test_personal_axis_is_monotone():
    rest, std, maxhr = 58.4, 13.5, 163.0
    z = np.linspace(0, 10, 40)
    out = np.asarray(HA.bio_axis_personal(z, rest, std, maxhr))
    assert np.all(np.diff(out) >= -1e-12)


def test_nan_passes_through_as_nan():
    """미측정 보존 — 공통 축과 같은 규약이다. 0 으로 채우면 위험이 사라진다."""
    out = HA.bio_axis_personal(np.array([np.nan, 5.0]), 58.4, 13.5, 163.0)
    assert np.isnan(out[0]) and not np.isnan(out[1])
    assert np.isnan(HA.bio_axis_from_hrr(np.nan))


def test_hrr_path_matches_the_personal_path():
    """상대강도로 올려도 같은 결과 — 축을 순수 함수로 둘 수 있다는 근거."""
    rest, std, maxhr = 57.2, 11.8, 184.0
    for bpm in (100, 117, 128, 150, 170, 184):
        hrr = float(HA.hrr_of(bpm, rest, maxhr))
        z = (bpm - rest) / std
        assert float(HA.bio_axis_from_hrr(hrr)) == pytest.approx(
            float(HA.bio_axis_personal(z, rest, std, maxhr)), abs=1e-9)


def test_bad_method_is_rejected():
    with pytest.raises(ValueError):
        HA.personal_floor_bpm(58.4, 163.0, method="karvonen")


# ── ③ 공통 축의 대가가 실재한다 (회귀 방지) ─────────────────

def test_the_common_axis_really_does_misprice_some_cells():
    """🔴 이 테스트가 통과하는 동안 개인화는 필요하다.

    실패하면 **좋은 소식**이다 — 공통 축이 더 이상 어긋나지 않는다는 뜻이므로
    개인화 안건을 닫고 이 테스트를 지우면 된다. 조용히 사라지지 않게 잡아 둔다."""
    rows = DHP.survey()
    bad_lo = [r for r in rows if r["bio_at_floor_common"] > DHP.FLOOR_TOL]
    bad_hi = [r for r in rows if r["bio_at_max_common"] < DHP.CEIL_TOL]
    assert bad_lo, ("공통 축이 정상 산행에 기여를 주는 셀이 하나도 없습니다 — "
                    "개인화 근거가 사라졌다면 안건을 닫으십시오")
    assert bad_hi, ("공통 축이 최대심박에서 포화하지 않는 셀이 없습니다 — "
                    "위와 같습니다")


def test_at_least_one_cell_cannot_express_risk_at_all():
    """최대심박에 닿아도 기여가 낮은 셀이 있다 — 그 사람은 심박축으로
    위험을 표현할 수 없다. 발표에서 말하는 그 사례다."""
    rows = DHP.survey()
    worst = min(r["bio_at_max_common"] for r in rows)
    assert worst < 0.5, f"최악 셀의 상단 기여가 {worst:.3f} — 서술을 갱신하십시오"


# ── ④ 상단 불일치를 되살리지 못한다 ─────────────────────────

def test_personal_ceiling_is_the_personal_max_not_165():
    """🔴 165bpm 은 기준인의 최대심박(163)보다 높다 — 도달 불가한 상단이다.

    개인 경로는 상단을 개인 최대심박으로 쓴다. 165 를 다시 끌어오면 실패한다."""
    assert HA.HIKE_HR_CEILING > HA.MAXHR_REF, (
        "이 테스트의 전제가 바뀌었습니다 — 종전 불일치가 해소됐다면 "
        "hr_axis 의 서술과 이 테스트를 함께 정리하십시오")
    rest, std, maxhr = 58.4, 13.5, 163.0
    z_at_165 = (165.0 - rest) / std
    # 개인 축은 개인 최대심박(163)에서 이미 1 이므로 165 도 1 이다(초과분 clip).
    assert float(HA.bio_axis_personal(z_at_165, rest, std, maxhr)) == pytest.approx(1.0)
    # 그리고 개인 최대심박에서 정확히 1 이다 — 165 를 상단으로 쓰지 않는다는 증거.
    z_at_max = (maxhr - rest) / std
    assert float(HA.bio_axis_personal(z_at_max, rest, std, maxhr)) == pytest.approx(1.0)


def test_common_axis_is_untouched():
    """개인화를 추가하면서 공통 축의 값이 움직이면 라벨이 조용히 바뀐다."""
    assert HA.Z_BASE == pytest.approx((HA.HIKE_HR_FLOOR - HA.REST_REF) / HA.STD_REF)
    assert HA.Z_MAX == pytest.approx((HA.HIKE_HR_CEILING - HA.REST_REF) / HA.STD_REF)
    assert float(HA.bio_axis(HA.Z_BASE)) == pytest.approx(0.0)
    assert float(HA.bio_axis(HA.Z_MAX)) == pytest.approx(1.0)


# ── ⑤ 기본값 off ───────────────────────────────────────────

def test_personalization_is_off_by_default():
    """승인 전에 라벨이 바뀌지 않는다 — A1 하드룰·F4 잔여거리와 같은 절차."""
    assert HA.PERSONALIZE is False, (
        "개인화가 기본으로 켜져 있습니다. 라벨이 바뀌므로 수치를 붙여 "
        "안건으로 올린 뒤 켜십시오.")


# ── 혈압 — 근거가 없다는 판정 자체를 지킨다 ──────────────────

def test_blood_pressure_correlation_is_measured_not_assumed():
    """'혈압으로 보정하지 않는다' 는 판정이 **측정에 근거**해야 한다.

    측정이 안 되는 환경이면 판정을 주장하지 않는다."""
    bp = DHP.blood_pressure_check()
    if not bp.get("available"):
        pytest.skip(f"KNHANES 요약표 없음 — {bp.get('note')}")
    assert bp["n_cells_adult"] >= 10
    for v in ("HE_sbp", "HE_dbp", "HE_HP", "HE_BMI"):
        assert v in bp["corr_adult"]
    # 고혈압 유병률과 안정심박이 강한 상관을 보이면 판정을 재검토해야 한다.
    r = abs(bp["corr_adult"]["HE_HP"])
    assert r < 0.30, (
        f"고혈압 유병률 ~ 안정심박 셀 상관이 {r:.3f} 입니다. "
        "'혈압으로 보정할 근거가 없다' 는 판정을 재검토하십시오.")


if __name__ == "__main__":
    sys.exit(pytest.main([os.path.abspath(__file__), "-q"]))
