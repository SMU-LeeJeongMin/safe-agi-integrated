# -*- coding: utf-8 -*-
"""
build_trail_grid.py — 등산로 격자 정박점 (실측 GPS 궤적 기반)
==============================================================
A1 `off_trail_dist_m` 의 마지막 PLACEHOLDER 를 실측으로 바꾼다.

## 왜 격자인가 — 폴리라인이 아니라

`off_trail_dist_m` 이 필요한 것은 "지정로에서 얼마나 벗어났나" 다.
그 답은 **가장 가까운 등산로 지점까지의 거리**이고, 등산로를 선으로
복원(골격화·그래프화)하지 않아도 **지나간 자리의 집합**만 있으면 나온다.

선 복원은 `remaining_dist_m`(F4) · `expected_descent_min`(F3) 에 필요하고,
그건 이 파일의 범위가 아니다. 여기서는 A1 하나를 확실히 푼다.

## 무엇을 재료로 쓰는가

    session_gps_tracks   env='real'  89,520,895점 · 46,132세션
                         2025-05-26 ~ 2026-08-21

⚠️ P1 문서는 이 테이블을 `env='dev'` 로 적었다. 그건 db_probe 1차의
   `LIMIT 20000` 무순서 표본이 만든 오판이고, db_probe5 [2] 가 정정했다.

`activity_samples`(2.2M점 · 686세션)가 아니다. 40배 크고, 무엇보다
**HR 이 없는 세션까지 포함**해서 등산로 커버가 넓다.

## 임계 — 점 수가 아니라 '서로 다른 세션 수'

db_probe6: 광교산 상위 10% 격자가 점의 68.1% 를 갖는다. 정상·들머리·인기
구간에 점이 몰린다. 점 수로 임계를 잡으면 **한 사람이 20분 쉰 자리**가
등산로가 되고, 여러 사람이 빠르게 지나간 능선은 탈락한다.

세션 수로 잡고 **3 으로 고정**한다 — 둘은 우연히 같은 샛길일 수 있고 셋은
길이다. 산마다 다른 임계를 쓰면 `off_trail_dist_m` 의 뜻이 산마다 달라진다.
임계 후보별 잔존 분포는 매 실행에 출력하니 근거는 눈으로 확인할 수 있다.

## 한계 — 정직하게

  · 고도가 없다. `session_gps_tracks` 컬럼은 track_id·session_id·ts·lat·lon·env
    뿐이다. `altitude_m` · `slope_deg` 는 이걸로 못 얻는다 (GPX 또는 DEM 필요).
  · '많이 지나간 곳' 이지 '지정로' 가 아니다. 여러 사람이 같은 샛길로 다니면
    그 샛길이 등산로가 된다. 공식 등산로 데이터와 대조하면 그 차이를 잰다.
  · GPS 오차(±10~20m)가 선을 2~4칸 폭으로 번지게 한다. 그래서 격자가
    등산로 실폭보다 넓다 — `off_trail_dist_m` 이 **안전측(작게)** 으로 나온다.
  · 표본이 얇은 산은 격자가 등산로를 다 못 덮는다. 그러면 반대로
    `off_trail_dist_m` 이 **과대**해진다(길 위인데 이탈로 읽힌다).
    실측 1회차 관악산이 그렇다 — 칸당 최대 세션수 13, 점 잔존 33.9%.
    `coverage_confidence: "LOW"` 로 표시하고, 하류가 그 사실을 볼 수 있게 한다.
    100대명산인 산은 공식 GPX 로 대조해 임계를 확정하는 것이 다음 단계다.

## 사용

    python build_trail_grid.py --mountain 청계산
    python build_trail_grid.py --mountain 청계산 --min-sessions 3
    python build_trail_grid.py --all-target        # 세션이 두터운 산 전부

산출: data/trail_grid_<산>.json · data/trail_grid_all.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import defaultdict

_HERE = os.path.dirname(os.path.abspath(__file__))
_DBA = os.path.abspath(os.path.join(_HERE, "..", "F1", "data_adapters"))
for _p in (_HERE, _DBA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sqlalchemy import text  # noqa: E402

DATA_DIR = os.path.join(_HERE, "data")

# db_probe6 에서 궤적이 '선' 으로 확인된 산 (반경 3km · env=real)
#   관악산 97세션 · 광교산 381 · 북한산 89 · 청계산 157
#
# ⚠️ 이 목록은 **밀도를 잰 산**이지 **세션이 있는 산**이 아니다. 1회차에
#    이걸 그대로 대상으로 써서 실 산행 9세션 중 6세션이 격자 없는 산
#    (지리산·한라산x2·화왕산·수리산·내연산)에 걸려 NaN 이 됐다.
#    실제 파이프라인에 쓸 격자는 `--from-sessions` 로 만든다.
DEFAULT_TARGETS = ["청계산", "북한산", "관악산", "광교산"]

SWEEP = [1, 2, 3, 5, 10, 20, 50]        # 임계 후보 — 분포를 보여 준다


def _make_engine():
    try:
        from db_adapter import make_engine
        return make_engine()
    except Exception:
        from dotenv import load_dotenv
        from sqlalchemy import create_engine
        # .env 는 이 폴더부터 저장소 루트까지 거슬러 찾는다
        d = _HERE
        for _ in range(6):
            p = os.path.join(d, ".env")
            if os.path.exists(p):
                load_dotenv(p)
                break
            nd = os.path.dirname(d)
            if nd == d:
                break
            d = nd
        h, p = os.environ.get("SAFE_DB_HOST"), os.environ.get("SAFE_DB_PORT", "5432")
        n = os.environ.get("SAFE_DB_NAME", "safe_db")
        u, w = os.environ.get("SAFE_DB_USER"), os.environ.get("SAFE_DB_PASSWORD")
        if not all([h, u, w]):
            raise RuntimeError("DB 접속정보 없음 — .env 를 확인하세요.")
        return create_engine(
            f"postgresql+psycopg2://{u}:{w}@{h}:{p}/{n}",
            connect_args={"options": "-c default_transaction_read_only=on"})


def mountain_center(conn, name):
    r = conn.execute(text("""
        SELECT avg(p.lat) lat, avg(p.lon) lon, count(*) n
          FROM pois p JOIN mountains m ON m.mountain_id = p.mountain_id
         WHERE m.mountain_name = :nm"""), {"nm": name}).first()
    if not r or r[0] is None:
        return None
    return float(r[0]), float(r[1]), int(r[2])


def fetch_cells(conn, lat, lon, radius_km, cell_m, exclude_session=None):
    """반경 상자 안의 궤적점을 격자로 접어 {셀: 세션집합} 을 만든다.

    격자 접기를 **DB 에서** 한다. 25만 점을 파이썬으로 끌어오는 것보다
    셀 단위 집계가 훨씬 가볍고, 개인 단위 행이 클라이언트로 나오지 않는다.

    `exclude_session` — **자기참조를 막는다.**
    격자를 만든 궤적에 채점 대상 세션이 들어 있으면, 그 세션까지의 거리를
    재는 것이 아니라 **자기 자신까지의 거리**를 재게 된다. 화왕산·수리산처럼
    세션이 1개인 산에서 임계 1 의 거리 7.5m 는 커버리지가 아니라 격자
    해상도였다(진단 1회차에서 이것을 임계 문제로 오독할 뻔했다).

    실서비스에서 새 등산객의 궤적은 격자에 없다. 그러니 성능을 볼 때는
    반드시 제외하고 재야 낙관 편향이 없다.
    """
    dlat = radius_km / 111.0
    dlon = dlat / max(math.cos(math.radians(lat)), 1e-6)
    step_lat = cell_m / 111_000.0
    step_lon = step_lat / max(math.cos(math.radians(lat)), 1e-6)
    q = """
        SELECT round(lat / :sla) gy, round(lon / :slo) gx,
               count(DISTINCT session_id) n_sess, count(*) n_pts
          FROM session_gps_tracks
         WHERE env = 'real'
           AND lat BETWEEN :la0 AND :la1
           AND lon BETWEEN :lo0 AND :lo1
           {ex}
         GROUP BY 1, 2"""
    params = {
        "sla": step_lat, "slo": step_lon,
        "la0": lat - dlat, "la1": lat + dlat,
        "lo0": lon - dlon, "lo1": lon + dlon}
    if exclude_session:
        params["ex_sid"] = exclude_session
        q = q.format(ex="AND session_id <> :ex_sid")
    else:
        q = q.format(ex="")
    rs = conn.execute(text(q), params)
    cells = []
    for gy, gx, n_sess, n_pts in rs:
        cells.append((float(gy) * step_lat, float(gx) * step_lon,
                      int(n_sess), int(n_pts)))
    return cells, step_lat, step_lon


def sweep_report(cells):
    """임계 후보별로 몇 칸·몇 점이 남는지. 임계를 눈으로 고르게 한다."""
    tot_c = len(cells)
    tot_p = sum(c[3] for c in cells)
    rows = []
    for k in SWEEP:
        kept = [c for c in cells if c[2] >= k]
        rows.append({
            "min_sessions": k, "cells": len(kept),
            "cells_pct": round(100 * len(kept) / tot_c, 1) if tot_c else 0.0,
            "pts_pct": round(100 * sum(c[3] for c in kept) / tot_p, 1) if tot_p else 0.0,
        })
    return rows


# ── 임계 ──────────────────────────────────────────────────────
# **3 으로 고정한다.** 규칙: 둘은 우연히 같은 샛길일 수 있고, 셋은 길이다.
#
# 처음에는 '남는 격자가 50% 아래로 처음 떨어지는 임계' 를 자동으로 골랐다.
# 폐기한다 — 50% 에 물리적 의미가 없고, 실측에서 관악산만 2 를 받았다.
# 산마다 다른 임계를 쓰면 `off_trail_dist_m` 의 뜻이 산마다 달라진다.
#
# 상대 임계(세션 수 비례)도 검토하고 버렸다. 실측 1회차:
#
#     광교산 381세션 · 칸당 최대  196 → 임계 3 에서 칸 45.7% · 점 93.5%
#     청계산 157세션 · 칸당 최대   43 →              31.9% ·      71.3%
#     북한산  89세션 · 칸당 최대   31 →              34.0% ·      74.6%
#     관악산  97세션 · 칸당 최대   13 →              16.7% ·      33.9%
#
# 관악산은 **자료가 얇다**. 칸당 최대가 13 이라 임계 5 면 점의 16%, 10 이면
# 1.5% 만 남는다. 어떤 임계도 못 살린다 — 임계 문제가 아니라 표본 문제다.
# 임계를 산마다 바꾸는 것은 그 사실을 감추는 것이다. 고정하고, 얇으면
# 얇다고 기록한다.
DEFAULT_MIN_SESSIONS = 3

# 점 잔존율이 이 아래면 격자가 등산로를 다 못 덮은 것으로 본다.
# 덜 덮이면 `off_trail_dist_m` 이 **과대**하게 나온다 — 실제로는 길 위인데
# 이탈로 읽힌다. 과경보 쪽이라 위험 방향은 아니지만, 숨기면 안 된다.
LOW_COVERAGE_PTS_PCT = 50.0


def coverage_confidence(rows, k):
    """채택 임계에서의 점 잔존율로 신뢰도를 매긴다."""
    r = next((x for x in rows if x["min_sessions"] == k), None)
    if r is None:
        return "UNKNOWN", None
    pct = r["pts_pct"]
    return ("LOW" if pct < LOW_COVERAGE_PTS_PCT else "OK"), pct


def build(conn, name, radius_km, cell_m, min_sessions):
    cen = mountain_center(conn, name)
    if cen is None:
        print(f"  [건너뜀] {name} — pois 에 없음")
        return None
    lat, lon, n_poi = cen
    cells, sla, slo = fetch_cells(conn, lat, lon, radius_km, cell_m)
    if not cells:
        print(f"  [건너뜀] {name} — 반경 {radius_km}km 안에 궤적 없음")
        return None

    rows = sweep_report(cells)
    print(f"\n  {name}  (POI {n_poi}점 · 중심 {lat:.5f},{lon:.5f})")
    print(f"    격자 {len(cells)}칸 · 점 {sum(c[3] for c in cells):,}")
    print(f"    {'임계':>4s} {'남는칸':>8s} {'칸%':>6s} {'점%':>6s}")
    for r in rows:
        print(f"    {r['min_sessions']:>4d} {r['cells']:>8d} "
              f"{r['cells_pct']:>5.1f}% {r['pts_pct']:>5.1f}%")

    k = DEFAULT_MIN_SESSIONS if min_sessions == "auto" else int(min_sessions)
    kept = [c for c in cells if c[2] >= k]
    how = "기본(서로 다른 3세션)" if min_sessions == "auto" else "지정"
    conf, pts_pct = coverage_confidence(rows, k)
    print(f"    → 임계 {k} [{how}] · 채택 {len(kept)}칸 · 점 잔존 {pts_pct}% · 신뢰도 {conf}")
    if conf == "LOW":
        print(f"    ⚠️ 점 잔존율이 {LOW_COVERAGE_PTS_PCT:.0f}% 미만이다. 격자가 등산로를 "
              f"다 못 덮었을 수 있고, 그러면 off_trail_dist_m 이 과대해진다.")
        print(f"       칸당 최대 세션수 {max(c[2] for c in cells)} — 표본이 얇다는 뜻이다.")

    n_sess_max = max(c[2] for c in cells)
    # 총연장 거친 추정 — 채택 칸을 50m 격자로 접는다. GPS 오차(±15m)가 선을
    # 30~50m 폭으로 번지게 하므로 50m 칸 하나가 대략 등산로 50m 다.
    c50 = {(round(c[0] / (5 * sla)), round(c[1] / (5 * slo))) for c in kept}
    trail_km = round(len(c50) * 50 / 1000, 1)
    print(f"       총연장 추정 {trail_km}km (50m 격자 {len(c50)}칸 · 거친 값)")
    return {
        "mountain": name,
        "center": [round(lat, 6), round(lon, 6)],
        "radius_km": radius_km,
        "cell_m": cell_m,
        "min_sessions": k,
        "min_sessions_rule": how,
        "coverage_confidence": conf,
        "pts_retained_pct": pts_pct,
        "trail_km_est": trail_km,
        "n_cells": len(kept),
        "n_cells_before": len(cells),
        "max_sessions_in_a_cell": n_sess_max,
        "sweep": rows,
        "source": ("MEASURED:session_gps_tracks env=real "
                   "(89,520,895점 · 46,132세션 · 2025-05-26~2026-08-21)"),
        "limits": [
            "고도 없음 — session_gps_tracks 에 고도 컬럼이 없다. "
            "altitude_m·slope_deg 는 GPX 또는 DEM 이 필요하다.",
            "'많이 지나간 곳'이지 '지정로'가 아니다. 여럿이 다닌 샛길이 포함된다.",
            f"GPS 오차가 선을 번지게 해 격자가 실폭보다 넓다 → "
            f"off_trail_dist_m 이 안전측(작게) 나온다.",
        ],
        # [lat, lon, 세션수] — 세션수는 하류에서 가중에 쓸 수 있게 남긴다
        "cells": [[round(c[0], 6), round(c[1], 6), c[2]] for c in kept],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="실측 GPS 궤적 → 등산로 격자")
    ap.add_argument("--mountain", action="append",
                    help="대상 산 (여러 번 지정 가능)")
    ap.add_argument("--all-target", action="store_true",
                    help=f"밀도 확인 완료 대상: {', '.join(DEFAULT_TARGETS)}")
    ap.add_argument("--from-sessions", action="store_true",
                    help="run_db_sessions 가 고르는 **실 산행 세션의 산**을 대상으로 "
                         "한다. 파이프라인에 실제로 쓸 격자는 이쪽이다.")
    ap.add_argument("--session-limit", type=int, default=20)
    ap.add_argument("--min-hr", type=int, default=250)
    # [11차 진단] 3.0 → 6.0. 세션 중심이 POI 평균에서 2.3~5.0km 떨어져 있는데
    #   3km 상자로 자르니 관악산 048fd82c 가 통째로 밖으로 나갔다
    #   (off_trail p50 1,136m → 반경 6km 에서 4.0m). 산은 3km 보다 크다.
    ap.add_argument("--radius-km", type=float, default=6.0)
    ap.add_argument("--cell-m", type=float, default=10.0)
    ap.add_argument("--min-sessions", default="auto",
                    help="'auto'(기본 {}) 또는 정수.".format(DEFAULT_MIN_SESSIONS))
    ap.add_argument("--out", default=DATA_DIR)
    a = ap.parse_args(argv)

    os.makedirs(a.out, exist_ok=True)
    eng = _make_engine()

    if a.from_sessions:
        # 세션이 어느 산에 있는지는 러너가 이미 판정한다. 같은 판정을 쓴다 —
        # 두 곳에서 따로 정하면 격자와 세션의 산 이름이 어긋난다.
        from run_db_sessions import pick_sessions
        kept, dropped = pick_sessions(eng, limit=a.session_limit,
                                      min_hr=a.min_hr, near_poi_m=500.0)
        cnt = {}
        for _sid, _n, mtn, _d in kept:
            cnt[mtn] = cnt.get(mtn, 0) + 1
        targets = sorted(cnt, key=lambda m: -cnt[m])
        print(f"실 산행 세션 {len(kept)}건 → 대상 {len(targets)}개 산")
        for m in targets:
            print(f"    {m} {cnt[m]}세션")
        print()
    else:
        targets = a.mountain or (DEFAULT_TARGETS if a.all_target else ["청계산"])

    built = []
    with eng.connect() as conn:
        print(f"대상 {len(targets)}개 산 · 반경 {a.radius_km}km · "
              f"격자 {a.cell_m:.0f}m · 임계 {a.min_sessions}")
        for nm in targets:
            obj = build(conn, nm, a.radius_km, a.cell_m, a.min_sessions)
            if obj is None:
                continue
            built.append(obj)
            p = os.path.join(a.out, f"trail_grid_{nm}.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(obj, f, ensure_ascii=False, indent=1)
            print(f"    wrote {p}  ({os.path.getsize(p)/1024:.0f} KB)")

    if built:
        allp = os.path.join(a.out, "trail_grid_all.json")
        with open(allp, "w", encoding="utf-8") as f:
            json.dump({"mountains": [b["mountain"] for b in built],
                       "grids": built}, f, ensure_ascii=False, indent=1)
        print(f"\nwrote {allp}  ({os.path.getsize(allp)/1024:.0f} KB)")
        print("\n요약")
        for b in built:
            mark = "  ⚠️ 표본 얇음" if b["coverage_confidence"] == "LOW" else ""
            print(f"  {b['mountain']:6s} 임계 {b['min_sessions']:>2d} · "
                  f"{b['n_cells']:>6d}칸 / {b['n_cells_before']:>6d}칸 · "
                  f"총연장 ~{b['trail_km_est']:>5.1f}km · 점잔존 {b['pts_retained_pct']:>5.1f}% · "
                  f"칸당최대 {b['max_sessions_in_a_cell']:>3d}{mark}")
        print("\n⚠️ 이 파일은 기하만 준다. altitude_m·slope_deg 는 여전히 없다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
