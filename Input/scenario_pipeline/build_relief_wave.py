# -*- coding: utf-8 -*-
"""
build_relief_wave.py — 능선 기복 파장을 **재서** 정박한다
===========================================================
`a1_session_synth.RELIEF_WAVE_M = 800.0` 은 `PROJECT_DERIVED` 였다.
주석이 이렇게 적고 있었다.

    국내 능선 봉우리 간격 500~1,000m 의 중앙값.
    실측인 것은 **국소 경사 진폭**이고 파장은 구조 선택이다.

그런데 **재료가 이미 손에 있다.** `trail_network.json` 에 실측 GPX 폴리라인이
있고 고도 채움률이 100% 다(북한산 755점). 국내 일반론에서 고를 일이 아니라
**그 산의 능선을 직접 재면 된다.**

## 어떻게 재는가

고도 프로파일의 **국소 극값(봉우리·안부) 간 호장 거리**를 잰다.
한 주기는 봉우리→봉우리이므로 **인접 극값 간격의 2배**가 파장이다.

    파장 = 2 × median(인접 극값 사이의 호장 거리)

⚠️ **잡음 극값을 세면 파장이 0 으로 수렴한다.** GPX 고도는 1m 단위 계단이
   흔해서, 1~2m 오르내림도 극값으로 잡힌다. 그래서 **최소 기복 진폭
   (prominence)** 을 두고 그보다 작은 오르내림은 극값으로 세지 않는다.
   이 값을 바꾸면 결과가 크게 바뀌므로 산출물에 함께 적는다.

## 라벨 영향 — 능선 항은 무관, **절벽 근방은 조금 움직인다**

    amp   = g_eff × WAVE / (2π)
    alt   = base + amp × sin(2π × along / WAVE)
    d(alt)/d(along) = g_eff × cos(...)        ← **WAVE 가 사라진다**

파장을 바꾸면 고도 진폭은 비례해 바뀌지만 **능선 항의 국소 경사는 불변**이다
(실측 400/800/1600m → 0.5421 / 0.5424 / 0.5425 = g_eff).

🔴 **그러나 절벽 근방에서는 깨진다.** 고도장은 능선 사인파에 절벽 급강하
   `−CLIFF_DROP·exp(−d/DECAY)` 를 **더하고**, 급강하 항은 파장에 무관하다.
   파장이 바뀌면 그 지점에서 두 항의 위상이 달라져 합성 기울기가 달라진다.

       실측(절벽 위) 400/800/1600m → 2.9775 / 2.6792 / 2.9795

   `slope_deg` 는 A1 라벨에 들어가므로 **위험 POI 근방 라벨이 조금 움직인다.**
   처음에 "라벨은 안 바뀐다" 고 적었던 것을 테스트가 정정했다 — 능선 항만
   보고 전체를 말한 것이었다.

`test_relief_wave.py` 가 두 사실을 **모두** 못질한다(불변 + 깨지는 자리).

## 사용

    python build_relief_wave.py --data-dir data_bukhan
"""
from __future__ import annotations
import sys
import argparse, json, math, os

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))

# 이보다 작은 오르내림은 봉우리로 세지 않는다(GPX 고도 계단 잡음 제거).
MIN_PROMINENCE_M = 10.0
# 극값이 이보다 적으면 파장을 말하지 않는다 — 표본 부족을 값으로 덮지 않는다.
MIN_EXTREMA = 6
# 🔴 내가 잰 호장이 파일이 선언한 코스 길이와 이 배수 이상 어긋나면
#    **점 순서가 노선 순서가 아니다.** 그 위에서 잰 극값 간격은 파장이 아니다.
ARC_MISMATCH_MAX_RATIO = 1.25
RELIEF_GRADE = "MEASURED"


def _arc_len_m(lat, lon):
    """폴리라인 누적 호장(m). 위도 보정 평면 근사 — 수 km 규모에서 충분하다."""
    lat = np.asarray(lat, float); lon = np.asarray(lon, float)
    latm = np.radians((lat[:-1] + lat[1:]) / 2.0)
    dy = np.radians(np.diff(lat)) * 6_371_000.0
    dx = np.radians(np.diff(lon)) * 6_371_000.0 * np.cos(latm)
    return np.concatenate([[0.0], np.cumsum(np.hypot(dx, dy))])


def prominent_extrema(arc, alt, min_prom=MIN_PROMINENCE_M):
    """진폭 `min_prom` 이상인 오르내림의 전환점 인덱스.

    단조 구간을 따라가다가 **방향이 바뀌고 그 폭이 min_prom 을 넘을 때만**
    전환으로 센다. 작은 흔들림은 무시한다.
    """
    alt = np.asarray(alt, float)
    if len(alt) < 3:
        return []
    idx = [0]
    direction = 0          # +1 상승 · -1 하강 · 0 미정
    pivot = 0              # 마지막 전환 후보
    for i in range(1, len(alt)):
        if direction >= 0 and alt[i] > alt[pivot]:
            if direction == 0:
                direction = 1
            pivot = i
        elif direction <= 0 and alt[i] < alt[pivot]:
            if direction == 0:
                direction = -1
            pivot = i
        # 방향이 꺾였고 그 폭이 충분하면 전환으로 인정
        if direction == 1 and alt[pivot] - alt[i] >= min_prom:
            idx.append(pivot); direction = -1; pivot = i
        elif direction == -1 and alt[i] - alt[pivot] >= min_prom:
            idx.append(pivot); direction = 1; pivot = i
    return idx


def measure(arc, alt, min_prom=MIN_PROMINENCE_M):
    idx = prominent_extrema(arc, alt, min_prom)
    if len(idx) < MIN_EXTREMA:
        return None
    gaps = np.diff(np.asarray(arc, float)[idx])
    gaps = gaps[gaps > 0]
    if len(gaps) < MIN_EXTREMA - 1:
        return None
    half = float(np.median(gaps))
    return {
        "wave_m": round(half * 2.0, 1),          # 봉우리→봉우리 한 주기
        "half_period_m": round(half, 1),
        "n_extrema": len(idx),
        "gap_p25": round(float(np.percentile(gaps, 25)), 1),
        "gap_p75": round(float(np.percentile(gaps, 75)), 1),
        "gap_min": round(float(gaps.min()), 1),
        "gap_max": round(float(gaps.max()), 1),
        "min_prominence_m": float(min_prom),
        "arc_total_m": round(float(np.asarray(arc, float)[-1]), 1),
        "n_points": int(len(alt)),
        "alt_min": round(float(np.min(alt)), 1),
        "alt_max": round(float(np.max(alt)), 1),
    }


def build_payload(st, mountain, v0):
    origin = (f"{RELIEF_GRADE}:능선 기복 파장 {st['wave_m']:.0f}m — "
              f"실측 GPX 고도 프로파일의 인접 극값 간격 중위 {st['half_period_m']:.0f}m x 2 "
              f"({mountain} · 폴리라인 {st['n_points']}점 · 호장 {st['arc_total_m']:.0f}m · "
              f"극값 {st['n_extrema']}개 · 사분위 {st['gap_p25']:.0f}~{st['gap_p75']:.0f}m). "
              f"⚠️ 최소 기복 진폭 {st['min_prominence_m']:.0f}m 미만은 봉우리로 세지 않는다 — "
              "GPX 고도의 1m 계단 잡음을 세면 파장이 0 으로 수렴한다. "
              f"종전 {v0:.0f}m 는 국내 일반론(봉우리 간격 500~1,000m)의 중앙값이었다. "
              "⚠️ 능선 항의 국소 경사는 파장에 무관하다(g_eff 로 소거). "
              "🔴 다만 절벽 급강하 항과 위상 간섭이 있어 **위험 POI 근방 경사는 "
              "조금 달라진다** — A1 라벨이 소폭 움직일 수 있다")
    return {"relief_wave_m": st["wave_m"], "grade": RELIEF_GRADE,
            "anchor_origin": origin, "mountain": mountain,
            "v0_project_derived_m": v0, "stats": st}


# ══════════════════════════════════════════════════════════
#  Windows 파이프 자기방어 — 감싸 실행이 아니어도 죽지 않는다
# ══════════════════════════════════════════════════════════
# 🔴 [14차, 세 번째] 11차에 `build_anchor_sets._child_env()` 로 자식의
#    PYTHONIOENCODING 을 고정했다. 그런데 그건 **부르는 쪽**의 방어라,
#    이 스크립트를 직접 파이프로 돌리면(테스트·리다이렉트) 그대로 죽는다.
#
#      UnicodeEncodeError: 'cp949' codec can't encode character '\u26a0'
#
#    출력이 죽는 것과 계산이 틀린 것은 다르지만, **사람이 결과를 못 본다**는
#    점에서는 같다. 부르는 쪽에 기대지 않고 여기서도 막는다.
def _utf8_stdout():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


_utf8_stdout()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data_bukhan")
    ap.add_argument("--min-prominence", type=float, default=MIN_PROMINENCE_M)
    a = ap.parse_args()

    d = os.path.join(_HERE, a.data_dir)
    p = os.path.join(d, "trail_network.json")
    if not os.path.exists(p):
        raise SystemExit(
            f"trail_network.json 이 없습니다: {p}\n"
            "  실측 지정로가 있는 세트에서만 잴 수 있습니다 "
            "(build_trail_network.py 선행).")
    tn = json.load(open(p, encoding="utf-8"))
    lat, lon = tn.get("lat"), tn.get("lon")
    alt = tn.get("alt") or tn.get("altitude_m") or tn.get("elev")
    if not (lat and lon and alt):
        raise SystemExit(
            f"고도가 없습니다 — 잴 수 없습니다. 키: {sorted(tn)[:12]}\n"
            "  ⚠️ 고도 없는 폴리라인에서 파장을 만들어 내지 않습니다.")
    if len(alt) != len(lat):
        raise SystemExit(f"고도 길이 불일치: alt {len(alt)} vs lat {len(lat)}")

    # ⚠️ 고도 결측점은 **버린다.** 보간하면 없는 기복을 만들어 낸다.
    #    몇 점을 버렸는지 적는다 — 조용히 버리면 표본이 몇이었는지 사라진다.
    keep = [i for i, v in enumerate(alt) if v is not None]
    dropped = len(alt) - len(keep)
    if len(keep) < MIN_EXTREMA * 2:
        raise SystemExit(
            f"고도가 있는 점이 {len(keep)}개뿐입니다 — 파장을 말할 표본이 없습니다.")
    lat = [lat[i] for i in keep]
    lon = [lon[i] for i in keep]
    alt = [alt[i] for i in keep]

    arc = _arc_len_m(lat, lon)

    # ══════════════════════════════════════════════════════
    #  🔴 점 순서가 노선 순서인가 — 재서 확인한다
    # ══════════════════════════════════════════════════════
    # 파일은 코스 길이를 `length_m` 로 선언한다(GPX 링크 길이의 합).
    # 내가 점을 순서대로 이어 잰 호장이 그것과 크게 다르면, 폴리라인이
    # 노선을 따라가지 않고 **왔다 갔다 한다**는 뜻이다.
    # 그 위에서 잰 '인접 극값 간격' 은 능선 파장이 아니라 지그재그 간격이다.
    #
    # 실제로 북한산에서 걸렸다: 선언 10.00 km vs 실측 호장 33.3 km (3.3배).
    # 이 검사가 없었다면 **틀린 값을 MEASURED 로 각인**할 뻔했다.
    declared = tn.get("length_m")
    measured_arc = float(arc[-1])
    if declared:
        ratio = measured_arc / float(declared)
        if ratio > ARC_MISMATCH_MAX_RATIO or ratio < 1.0 / ARC_MISMATCH_MAX_RATIO:
            raise SystemExit(
                f"🔴 폴리라인 점 순서가 노선 순서가 아닙니다.\n"
                f"   파일 선언 코스 길이  {float(declared):,.0f} m (length_m)\n"
                f"   점을 이어 잰 호장    {measured_arc:,.0f} m  "
                f"({ratio:.2f}배)\n"
                f"   → 이 위에서 잰 극값 간격은 능선 파장이 아니라 지그재그 간격입니다.\n"
                f"   **값을 만들지 않습니다.** build_trail_network 의 링크 정렬을 "
                f"먼저 고쳐야 합니다\n"
                f"   (링크를 '파일 순서대로' 잇고 있는데, 파일 순서가 걷는 순서가 "
                f"아닙니다).")
    st = measure(arc, alt, a.min_prominence)
    if st is None:
        raise SystemExit(
            f"극값이 {MIN_EXTREMA}개 미만입니다 — 파장을 말할 표본이 없습니다.\n"
            f"  --min-prominence 를 낮추거나(현재 {a.min_prominence}m) "
            "더 긴 노선을 쓰십시오. 표본 부족을 값으로 덮지 않습니다.")

    import a1_session_synth as A1S
    st["n_alt_missing"] = dropped
    payload = build_payload(st, tn.get("mountain") or a.data_dir,
                            float(A1S.RELIEF_WAVE_V0_PROJECT_DERIVED_M))
    out = os.path.join(d, "relief_wave.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=True)

    print(f"wrote data → {out}")
    print(f"  능선 기복 파장 **{st['wave_m']:.0f} m**  ({RELIEF_GRADE})   "
          f"종전 {payload['v0_project_derived_m']:.0f} m (국내 일반론)")
    print(f"  극값 {st['n_extrema']}개 · 간격 중위 {st['half_period_m']:.0f}m "
          f"(p25 {st['gap_p25']:.0f} ~ p75 {st['gap_p75']:.0f} · "
          f"min {st['gap_min']:.0f} · max {st['gap_max']:.0f})")
    print(f"  폴리라인 {st['n_points']}점 · 호장 {st['arc_total_m']:.0f}m · "
          f"고도 {st['alt_min']:.0f}~{st['alt_max']:.0f}m · "
          f"최소 기복 {st['min_prominence_m']:.0f}m"
          + (f" · 고도 결측 {dropped}점 제외" if dropped else ""))
    print("  ⚠️ 라벨은 바뀌지 않습니다 — 국소 경사가 파장에 무관합니다"
          "(고도값과 지문은 바뀝니다).")


if __name__ == "__main__":
    main()
