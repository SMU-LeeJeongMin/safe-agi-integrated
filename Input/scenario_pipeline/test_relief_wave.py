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
    # 🔴 라벨 영향의 **양쪽**을 다 적어야 한다 — 능선 항은 무관, 절벽 근방은 움직인다.
    #    한쪽만 적으면 "안 바뀐다" 로 읽힌다(14차에 실제로 그렇게 적었다).
    og = pl["anchor_origin"]
    assert "파장에 무관" in og, "능선 항 불변식이 문장에 없다"
    assert "위험 POI 근방" in og and "움직일 수 있다" in og, (
        "절벽 근방에서 깨진다는 사실이 문장에 없다")


# ══════════════════════════════════════════════════════════
#  `grade` 경로 — 정박점 없는 환경이 지나가지 않던 자리
# ══════════════════════════════════════════════════════════
# 🔴 [14차] 여기서 죽었다. `altitude_field` 안에 `ctx.get(...)` 를 넣었는데
#    그 함수에는 ctx 가 없다(모듈 함수다). 그런데 **정박점 파일이 없는 환경은
#    grade=None 경로만 타서 이 분기를 지나가지 않는다.** 그래서 정박점이 있는
#    환경에서만 NameError 가 났다.
#    → 정박점 없이도 이 분기를 **직접** 밟는 테스트를 둔다.

_LAT = np.linspace(37.60, 37.62, 60)
_LON = np.linspace(126.94, 126.96, 60)
_HZ_LAT, _HZ_LON = np.array([37.610]), np.array([126.950])


def _alt(wave, grade=0.35):
    return A1S.altitude_field(_LAT, _LON, _HZ_LAT, _HZ_LON, 126.930,
                              base_alt_m=400.0, grade=grade, relief_wave_m=wave)


def test_the_grade_branch_runs_without_anchor_files():
    """정박점이 없어도 `grade` 경로가 돌아야 한다 — 여기가 사각지대였다."""
    a = _alt(800.0)
    assert np.all(np.isfinite(a)) and len(a) == len(_LAT)


def test_wavelength_is_a_parameter_not_a_global_lookup():
    """파장을 함수 안에서 전역·ctx 로 찾으면 호출부마다 다른 값이 샌다."""
    import inspect
    src = inspect.getsource(A1S.altitude_field)
    assert "relief_wave_m" in inspect.signature(A1S.altitude_field).parameters
    assert "ctx." not in src, "함수 안에서 ctx 를 찾고 있다 — 거기엔 ctx 가 없다"


def test_a_bigger_wavelength_gives_a_bigger_amplitude():
    """amp = g·WAVE/2π — 파장이 커지면 진폭도 커진다."""
    spans = [float(np.ptp(_alt(w))) for w in (400.0, 800.0, 1600.0)]
    assert spans[0] < spans[1] < spans[2], spans


_FAR_LAT, _FAR_LON = np.array([38.5]), np.array([128.5])     # 절벽 영향 밖
_ALONG = ((_LON - 126.930) * 111_320.0 * np.cos(np.radians(37.61)))


def _peak_slope(hz_lat, hz_lon, wave, n=400):
    lat = np.linspace(37.60, 37.62, n)
    lon = np.linspace(126.94, 126.96, n)
    along = (lon - 126.930) * 111_320.0 * np.cos(np.radians(37.61))
    a = A1S.altitude_field(lat, lon, hz_lat, hz_lon, 126.930,
                           base_alt_m=400.0, grade=0.35, relief_wave_m=wave)
    return float(np.nanmax(np.abs(np.gradient(a, along))))


def test_ridge_term_slope_is_independent_of_the_wavelength():
    """**절벽에서 먼 곳**에서는 국소 경사가 파장에 무관하다.

    실측: 파장 400/800/1600m 에서 0.5421 / 0.5424 / 0.5425
    (= g_eff = grade x RELIEF_SLOPE_GAIN). 이것이 능선 항의 불변식이다.
    """
    peaks = [_peak_slope(_FAR_LAT, _FAR_LON, w) for w in (400.0, 800.0, 1600.0)]
    g_eff = 0.35 * A1S.RELIEF_SLOPE_GAIN
    for pk in peaks:
        assert abs(pk - g_eff) < 0.01, f"{peaks} vs g_eff {g_eff}"


def test_near_a_cliff_the_slope_does_move_with_the_wavelength():
    """🔴 **절벽 근방에서는 불변식이 깨진다.** 이 사실을 테스트가 들고 있어야 한다.

    고도장은 능선 사인파에 절벽 급강하(−CLIFF_DROP·exp(−d/DECAY))를 **더한다.**
    급강하 항은 파장에 무관하므로, 파장이 바뀌면 그 지점에서 두 항의 위상이
    달라지고 합성 기울기가 달라진다.

        실측(절벽 위) 400/800/1600m → 2.9775 / 2.6792 / 2.9795

    slope_deg 는 A1 라벨에 들어간다. 따라서 **파장을 바꾸면 위험 POI 근방
    라벨이 조금 움직일 수 있다.** 14차에 "라벨은 안 바뀐다" 고 적었던 것을
    이 테스트가 정정했다 — 능선 항만 보고 전체를 말한 것이었다.
    """
    peaks = [_peak_slope(_HZ_LAT, _HZ_LON, w) for w in (400.0, 800.0, 1600.0)]
    assert max(peaks) - min(peaks) > 0.05, (
        f"절벽 근방에서도 파장 무관이면 위 설명이 틀린 것이다: {peaks}")
    # 그래도 상한은 지켜져야 한다 — 절벽이 무한 경사를 만들면 안 된다.
    assert max(peaks) < 10.0, peaks


def test_zero_wavelength_is_refused_not_divided_by():
    with pytest.raises(ValueError):
        _alt(0.0)


def test_none_falls_back_to_the_v0_constant():
    a = _alt(None)
    b = _alt(A1S.RELIEF_WAVE_V0_PROJECT_DERIVED_M)
    assert np.allclose(a, b)


# ══════════════════════════════════════════════════════════
#  🔴 점 순서가 노선 순서인가 — 실물에서 3.3배 어긋났다
# ══════════════════════════════════════════════════════════
def test_arc_mismatch_ratio_is_declared():
    """선언 길이와 실측 호장을 대조하는 기준이 코드에 있어야 한다."""
    assert 1.0 < R.ARC_MISMATCH_MAX_RATIO < 2.0


def test_a_zigzag_polyline_is_refused(tmp_path, monkeypatch, capsys):
    """결함 주입: 점 순서를 섞으면 **값을 만들지 않고 멈춰야 한다.**

    북한산 실물에서 선언 10.00 km vs 실측 호장 33.3 km (3.3배) 로 걸렸다.
    이 검사가 없었다면 지그재그 간격을 능선 파장이라고 각인할 뻔했다.
    """
    import subprocess, sys, shutil
    import build_anchor_sets as BAS      # 자식 인코딩 정본
    d = tmp_path / "data_zig"
    d.mkdir()
    n = 400
    lat = list(np.linspace(37.60, 37.62, n))
    lon = list(np.linspace(126.94, 126.96, n))
    alt = list(400.0 + 60.0 * np.sin(np.linspace(0, 20 * np.pi, n)))
    order = list(range(0, n, 2)) + list(range(1, n, 2))     # 앞뒤로 튀는 순서
    payload = {"lat": [lat[i] for i in order], "lon": [lon[i] for i in order],
               "altitude_m": [alt[i] for i in order],
               "mountain": "지그재그산", "length_m": 1763.0}
    json.dump(payload, open(d / "trail_network.json", "w", encoding="utf-8"))
    here = os.path.dirname(os.path.abspath(__file__))
    dst = os.path.join(here, "data_zig_tmp")
    shutil.copytree(str(d), dst, dirs_exist_ok=True)
    try:
        r = subprocess.run([sys.executable, "build_relief_wave.py",
                            "--data-dir", "data_zig_tmp"], cwd=here,
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           env=BAS._child_env())
        assert r.returncode != 0, "지그재그 폴리라인에서 값을 만들어 냈다"
        assert "노선 순서가 아닙니다" in (r.stdout + r.stderr)
    finally:
        shutil.rmtree(dst, ignore_errors=True)


def test_an_ordered_polyline_passes(tmp_path):
    """반대로, 순서가 맞으면 통과해야 한다 — 검사가 전부를 막으면 안 된다."""
    import subprocess, sys, shutil
    import build_anchor_sets as BAS
    n = 800
    lat = list(np.linspace(37.60, 37.62, n))
    lon = list(np.linspace(126.94, 126.96, n))
    alt = list(400.0 + 60.0 * np.sin(np.linspace(0, 20 * np.pi, n)))
    # 선언 길이는 **실제 폴리라인 호장**이어야 한다. 경도 성분만 쓰면
    # 위도 변화분(2.2km)이 빠져 검사가 오탐한다 — 처음에 그렇게 틀렸다.
    payload = {"lat": lat, "lon": lon, "altitude_m": alt,
               "mountain": "정상산",
               "length_m": float(R._arc_len_m(lat, lon)[-1])}
    here = os.path.dirname(os.path.abspath(__file__))
    dst = os.path.join(here, "data_ok_tmp")
    os.makedirs(dst, exist_ok=True)
    json.dump(payload, open(os.path.join(dst, "trail_network.json"), "w",
                            encoding="utf-8"))
    try:
        r = subprocess.run([sys.executable, "build_relief_wave.py",
                            "--data-dir", "data_ok_tmp"], cwd=here,
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           env=BAS._child_env())
        assert r.returncode == 0, (r.stdout + r.stderr)[-800:]
    finally:
        shutil.rmtree(dst, ignore_errors=True)


# ══════════════════════════════════════════════════════════
#  링크 정렬 — 파일 순서가 걷는 순서가 아니었다
# ══════════════════════════════════════════════════════════
import build_trail_network as BTN


def _chain(links):
    return [(l["start_node_id"], l["end_node_id"]) for l in links]


def _is_contiguous(ch):
    return all(ch[i][1] == ch[i + 1][0] for i in range(len(ch) - 1))


def test_shuffled_links_are_reordered_into_a_path():
    """결함 주입: 파일 순서를 섞어도 경로가 복원돼야 한다."""
    import random
    links = [{"start_node_id": i, "end_node_id": i + 1, "length_m": 100.0}
             for i in range(12)]
    random.Random(0).shuffle(links)
    out, why, dropped = BTN.order_links(links)
    assert dropped == 0 and len(out) == 12, why
    assert _is_contiguous(_chain(out)), _chain(out)


def test_reversed_links_are_flipped_not_just_reordered():
    """순서만 맞추고 방향을 두면 폴리라인 조립부가 '끊긴 자리' 로 읽어 점프한다."""
    import random
    links = [{"start_node_id": i, "end_node_id": i + 1, "length_m": 100.0}
             for i in range(12)]
    rng = random.Random(1)
    for l in rng.sample(links, 6):
        l["start_node_id"], l["end_node_id"] = l["end_node_id"], l["start_node_id"]
    rng.shuffle(links)
    out, why, _ = BTN.order_links(links)
    assert _is_contiguous(_chain(out)), _chain(out)
    assert "방향 뒤집음" in why


def test_a_branch_is_dropped_and_said_out_loud():
    """갈래는 단일 경로가 아니다 — 버리되 **몇 개 버렸는지 말한다.**"""
    links = [{"start_node_id": i, "end_node_id": i + 1, "length_m": 100.0}
             for i in range(8)]
    links.append({"start_node_id": 3, "end_node_id": 99, "length_m": 50.0})
    out, why, dropped = BTN.order_links(links)
    assert dropped >= 1 and "버림" in why, why
    assert _is_contiguous(_chain(out))


def test_the_longest_component_wins():
    """끊긴 조각이 섞여 있으면 **가장 긴 것**을 쓴다(짧은 쪽을 이어 붙이지 않는다)."""
    long_ = [{"start_node_id": i, "end_node_id": i + 1, "length_m": 100.0}
             for i in range(10)]
    short = [{"start_node_id": 500 + i, "end_node_id": 501 + i, "length_m": 100.0}
             for i in range(3)]
    out, why, dropped = BTN.order_links(short + long_)
    assert len(out) == 10 and dropped == 3, why
    assert all(l["start_node_id"] < 100 for l in out)


def test_ordering_does_not_invent_length():
    """정렬은 길이를 늘리지 않는다 — 링크를 복제하면 코스가 길어진다."""
    import random
    links = [{"start_node_id": i, "end_node_id": i + 1, "length_m": 100.0}
             for i in range(12)]
    random.Random(2).shuffle(links)
    out, _, _ = BTN.order_links(links)
    assert sum(l["length_m"] for l in out) == 1200.0
    assert len({(min(l["start_node_id"], l["end_node_id"]),
                 max(l["start_node_id"], l["end_node_id"])) for l in out}) == 12


def test_ordering_is_deterministic():
    """같은 입력이면 **바이트까지** 같은 순서가 나와야 한다.

    ⚠️ 집합 순회 순서에 기대면 폴리라인 방향이 실행마다 달라지고,
       11차부터 지켜 온 '바이트 동일 재현' 이 깨진다.
    """
    import random
    links = [{"start_node_id": i, "end_node_id": i + 1, "length_m": 100.0}
             for i in range(30)]
    random.Random(3).shuffle(links)
    a = _chain(BTN.order_links([dict(l) for l in links])[0])
    b = _chain(BTN.order_links([dict(l) for l in links])[0])
    assert a == b


def test_ordering_start_does_not_depend_on_input_order():
    """입력 순서를 섞어도 **같은 폴리라인**이 나와야 한다(방향 포함)."""
    import random
    base = [{"start_node_id": i, "end_node_id": i + 1, "length_m": 100.0}
            for i in range(30)]
    outs = []
    for seed in (0, 1, 2, 3):
        ls = [dict(l) for l in base]
        random.Random(seed).shuffle(ls)
        outs.append(_chain(BTN.order_links(ls)[0]))
    assert len(set(map(tuple, outs))) == 1, (
        f"입력 순서에 따라 폴리라인이 달라진다: {[o[0] for o in outs]}")


# ══════════════════════════════════════════════════════════
#  🔴 "코스" 는 한 줄기 길이 아니라 망(網)이었다
# ══════════════════════════════════════════════════════════
def _gpx(courses):
    """{course_type: [(a,b,len), ...]} → build_trail_gpx 형식."""
    links, nodes, nid = [], {}, {}
    for ct, edges in courses.items():
        for a, b, ln in edges:
            for x in (a, b):
                if x not in nid:
                    nid[x] = len(nid)
                    nodes[x] = {"node_id": x, "lat": 37.6 + nid[x] * 1e-4,
                                "lon": 126.95 + nid[x] * 1e-4,
                                "altitude_m": 200.0 + nid[x]}
            links.append({"start_node_id": a, "end_node_id": b,
                          "length_m": float(ln), "course_type": ct})
    return {"trail_links": links, "trail_nodes": list(nodes.values())}


def test_course_is_picked_by_walkable_path_not_by_total_length():
    """결함 주입: **합**이 큰 망 vs **한 줄기**가 긴 길.

    북한산 실측이 정확히 이 모양이었다 — 코스 '4' 는 링크 712개·합 10,001 m
    인데 걸을 수 있는 최장 경로는 1,125 m 뿐이었다.
    종전처럼 합으로 고르면 걸을 수 없는 망을 고른다.
    """
    star = [(f"c{i}", "hub", 300.0) for i in range(20)]        # 합 6,000 · 경로 600
    line = [(f"p{i}", f"p{i+1}", 200.0) for i in range(15)]    # 합 3,000 · 경로 3,000
    course, links, lens = BTN.pick_longest_course(_gpx({"망": star, "길": line}))
    assert lens["sums"]["망"] > lens["sums"]["길"], "픽스처가 의도와 다르다"
    assert course == "길", (
        f"합이 큰 망을 골랐다: sums={lens['sums']} paths={lens['paths']}")
    assert abs(lens["paths"]["길"] - 3000.0) < 1e-6
    assert lens["paths"]["망"] <= 600.0 + 1e-6


def test_both_numbers_are_reported():
    """합만 보면 같은 착각을 다시 한다 — 두 값을 함께 들고 있어야 한다."""
    line = [(f"p{i}", f"p{i+1}", 200.0) for i in range(5)]
    _, _, lens = BTN.pick_longest_course(_gpx({"a": line}))
    assert {"sums", "paths", "merged_m"} <= set(lens)


def test_courses_are_joined_only_at_shared_nodes():
    """🔴 교차점을 공유하면 이어 걷는다 — **없는 길은 만들지 않는다.**

    이 파일의 종전 경고("여러 코스를 이으면 코스 사이에 없는 길이 생긴다")는
    끝과 끝을 그냥 붙일 때의 얘기다. 같은 노드를 공유하는 링크만 잇는다.
    """
    # ① 공유 노드가 있다 → 이어져서 더 길어져야 한다
    a = [(f"a{i}", f"a{i+1}", 300.0) for i in range(5)]      # a0..a5
    b = [("a5", "b1", 300.0)] + [(f"b{i}", f"b{i+1}", 300.0) for i in range(1, 5)]
    course, links, lens = BTN.pick_longest_course(_gpx({"A": a, "B": b}))
    assert course == "merged", lens
    assert lens["merged_m"] > lens["per_course_best_m"] * 1.5

    # ② 공유 노드가 없다 → 이어지면 안 된다(없는 길이 생긴다)
    c = [(f"c{i}", f"c{i+1}", 300.0) for i in range(5)]
    d = [(f"d{i}", f"d{i+1}", 300.0) for i in range(5)]
    course2, _, lens2 = BTN.pick_longest_course(_gpx({"C": c, "D": d}))
    assert course2 != "merged", (
        f"공유 노드가 없는데 이었다 — 없는 길이 생긴다: {lens2}")
    assert abs(lens2["merged_m"] - lens2["per_course_best_m"]) < 1e-6


def test_merging_does_not_double_count():
    """이어 걸어도 길이는 링크 합을 넘을 수 없다."""
    a = [(f"a{i}", f"a{i+1}", 300.0) for i in range(5)]
    b = [("a5", "b1", 300.0)] + [(f"b{i}", f"b{i+1}", 300.0) for i in range(1, 5)]
    _, _, lens = BTN.pick_longest_course(_gpx({"A": a, "B": b}))
    assert lens["merged_m"] <= sum(lens["sums"].values()) + 1e-6


def test_course_selection_is_deterministic():
    """길이가 같은 코스가 둘이면 실행마다 다른 것을 고르면 안 된다."""
    line = [(f"x{i}", f"x{i+1}", 100.0) for i in range(5)]
    line2 = [(f"y{i}", f"y{i+1}", 100.0) for i in range(5)]
    picks = {BTN.pick_longest_course(_gpx({"a": line, "b": line2}))[0]
             for _ in range(5)}
    assert len(picks) == 1, picks
