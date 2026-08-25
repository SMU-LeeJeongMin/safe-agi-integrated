# -*- coding: utf-8 -*-
"""
능선 기복 파장 — **국내 일반론에서 고르지 않고 그 산을 재는지** 지킨다.

종전 `RELIEF_WAVE_M = 800.0` 은 "국내 능선 봉우리 간격 500~1,000m 의 중앙값"
이었다. 그런데 재료가 이미 있었다 — 실측 GPX 고도(북한산 755점 100%).
'실측이 아니라 구조 선택' 이라고 적어 둔 것이 사실이 아니었다.
"""
import json, os, tempfile
import numpy as np
import pytest

import build_relief_wave as R
import a1_session_synth as A1S


def _sine(wave_m, n=2000, total_m=8000.0, amp=60.0, base=400.0):
    """파장이 알려진 합성 능선. **재는 도구가 아는 답을 내는지** 본다."""
    arc = np.linspace(0.0, total_m, n)
    alt = base + amp * np.sin(2.0 * np.pi * arc / wave_m)
    return arc, alt


# ══════════════════════════════════════════════════════════
#  아는 답을 내는가
# ══════════════════════════════════════════════════════════
@pytest.mark.parametrize("wave", [400.0, 800.0, 1600.0])
def test_recovers_a_known_wavelength(wave):
    arc, alt = _sine(wave)
    st = R.measure(arc, alt, min_prom=10.0)
    assert st is not None, f"{wave}m 파형에서 극값을 못 찾았다"
    assert abs(st["wave_m"] - wave) / wave < 0.10, (
        f"참값 {wave}m → 측정 {st['wave_m']}m (오차 10% 초과)")


def test_a_flat_profile_yields_no_wavelength():
    """평탄한 능선에서 파장을 만들어 내면 안 된다."""
    arc = np.linspace(0, 8000, 2000)
    assert R.measure(arc, np.full(2000, 400.0), 10.0) is None


# ══════════════════════════════════════════════════════════
#  잡음 극값 — 이걸 세면 파장이 0 으로 수렴한다
# ══════════════════════════════════════════════════════════
def test_step_noise_does_not_shrink_the_wavelength():
    """결함 주입: GPX 고도의 1m 계단을 봉우리로 세면 파장이 무너진다."""
    arc, alt = _sine(800.0)
    rng = np.random.default_rng(0)
    noisy = alt + rng.integers(-1, 2, size=len(alt))      # ±1m 계단 잡음
    good = R.measure(arc, noisy, min_prom=10.0)
    bad = R.measure(arc, noisy, min_prom=0.0)             # 잡음까지 센다
    assert good is not None and abs(good["wave_m"] - 800.0) / 800.0 < 0.15
    assert bad is not None
    assert bad["wave_m"] < good["wave_m"] / 5, (
        f"잡음을 세도 파장이 안 무너진다 — 검사가 장식이다 "
        f"({bad['wave_m']} vs {good['wave_m']})")


def test_too_few_extrema_is_refused_not_guessed():
    """극값이 적으면 값을 만들지 않는다 — 표본 부족을 값으로 덮지 않는다."""
    arc, alt = _sine(6000.0, n=300, total_m=8000.0)
    assert R.measure(arc, alt, 10.0) is None


# ══════════════════════════════════════════════════════════
#  라벨 불변식 — 이게 깨지면 파장을 바꿀 수 없다
# ══════════════════════════════════════════════════════════
@pytest.mark.parametrize("wave", [400.0, 800.0, 1600.0, 3200.0])
def test_local_slope_is_independent_of_the_wavelength(wave):
    """amp = g·WAVE/2π · alt = base + amp·sin(2π·s/WAVE)
       → d(alt)/ds = g·cos(...)  — **WAVE 가 소거된다.**

    이 불변식이 성립해야 파장을 바꿔도 라벨이 안 움직인다.
    깨지면 파장 교체가 라벨 변경이 되고, 그건 다른 결정이다.
    """
    g_eff, s = 0.35, np.linspace(0.0, 4000.0, 4001)
    amp = g_eff * wave / (2.0 * np.pi)
    alt = 400.0 + amp * np.sin(2.0 * np.pi * s / wave)
    slope = np.gradient(alt, s)
    assert abs(np.max(np.abs(slope)) - g_eff) < 0.02, (
        f"파장 {wave}m 에서 국소 경사 최대가 {np.max(np.abs(slope)):.4f} "
        f"(기대 {g_eff})")


# ══════════════════════════════════════════════════════════
#  파일이 없는 환경에서 실측이라고 말하지 않는다
# ══════════════════════════════════════════════════════════
def test_missing_file_falls_back_and_says_so():
    with tempfile.TemporaryDirectory() as d:
        ctx = A1S.load_geo_context(d)
        assert ctx["relief_wave_m"] == A1S.RELIEF_WAVE_V0_PROJECT_DERIVED_M
        og = ctx["anchor_origin"]["relief_wave"]
        assert og.startswith("PROJECT_DERIVED:") and "800m" in og


def test_loader_reads_the_declared_grade():
    with tempfile.TemporaryDirectory() as d:
        arc, alt = _sine(1200.0)
        st = R.measure(arc, alt, 10.0)
        pl = R.build_payload(st, "테스트산", 800.0)
        json.dump(pl, open(os.path.join(d, "relief_wave.json"), "w",
                           encoding="utf-8"), ensure_ascii=False)
        ctx = A1S.load_geo_context(d)
        assert abs(ctx["relief_wave_m"] - st["wave_m"]) < 1e-9
        assert ctx["anchor_origin"]["relief_wave"].startswith("MEASURED:")


def test_a_broken_file_is_refused_not_silently_ignored():
    """0 이나 음수 파장을 조용히 받아들이면 sin(2π·s/0) 으로 죽는다."""
    with tempfile.TemporaryDirectory() as d:
        json.dump({"relief_wave_m": 0.0}, open(
            os.path.join(d, "relief_wave.json"), "w", encoding="utf-8"))
        with pytest.raises(ValueError):
            A1S.load_geo_context(d)


def test_origin_keeps_the_prominence_it_used():
    """최소 기복 값을 바꾸면 결과가 크게 바뀐다 — 문장에 남아야 한다."""
    arc, alt = _sine(900.0)
    pl = R.build_payload(R.measure(arc, alt, 10.0), "테스트산", 800.0)
    assert "최소 기복 진폭" in pl["anchor_origin"]
    assert "라벨에 들어가지 않는다" in pl["anchor_origin"]
