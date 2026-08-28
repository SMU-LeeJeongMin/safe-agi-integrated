# -*- coding: utf-8 -*-
"""
run_db_sessions.py — 실 DB 세션 → 세션 CSV (P2 러너)
======================================================
`DbSessionSource` 를 실 safe_db 에 대고 돌려 **첫 실측 세션 CSV** 를 만든다.
합성 러너(`scenario_synth.py`)와 같은 규격의 출력을 내되, 정박점이 없는 신호는
방출하지 않는다.

    python run_db_sessions.py                 # env=real · 심박 상위 세션 자동 선택
    python run_db_sessions.py --limit 10
    python run_db_sessions.py --session <id>   # 특정 세션만
    python run_db_sessions.py --min-hr 250     # 심박 표본 하한

출력
    out/db_sessions.csv          분단위 세션 행 (방출 컬럼만)
    out/db_sessions_meta.json    세션별 결과 · 정박점 게이트 · 건너뛴 사유

## 이 러너가 만든 CSV 로 무엇을 할 수 있나

`meta.status.ready_for_training` 이 알려준다. 현재 데이터 기준으로는 **F1** 이
나온다 — F1 요구 신호 9종(dynamic 6 + context 3)이 전부 방출되기 때문이다.
나머지 8종은 공간·시간 신호가 모자라 `signals_not_emitted` 로 떨어진다.
**그게 정상이다.** 억지로 채우지 않는다.

윈도우 학습셋으로 넘기려면:

    from window_features_generic import build_windows_to_csv
    from scenario_spec import F1
    build_windows_to_csv("out/db_sessions.csv", "out/db_windows.csv", specs=[F1])

⚠️ 실측 세션은 길이가 제각각이다(34분~12시간). 합성은 전 세션 45분 고정이었다.
   윈도우 수가 세션마다 크게 달라지므로 학습 시 세션 단위 가중을 고려할 것.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_F1 = os.path.abspath(os.path.join(_HERE, "..", "F1"))
_DBA = os.path.join(_F1, "data_adapters")
for _p in (_HERE, _F1, _DBA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sqlalchemy import text  # noqa: E402
import session_source as SS  # noqa: E402

OUT = os.path.join(_HERE, "out")


def pick_sessions(engine, limit, min_hr, env="real", near_poi_m=500.0):
    """심박 표본이 충분하고 **실제로 산에 있는** 실세션을 고른다.

    🔴 `near_poi_m` 필터가 없으면 산행이 아닌 세션이 섞인다.
       실측 확인 (2026-08-23 · 상위 16세션):

         산 POI ≤500m    9세션 · 심박 33,560건 (52%)
         3km 초과        6세션 · 심박 30,253건 (**47%**)
           41fb1bee 5.8km · e7b4bef1 10.2km · 34329280 16.7km …

       하필 심박 상위 세션들이었다. 이걸 넣고 만든 F1 라벨 분포는
       **절반이 산행이 아닌 데이터**로 만들어진 것이라 해석할 수 없다.

       판별은 세션 GPS 중심점에서 **가장 가까운 POI(전체 16,000점)** 까지의
       거리로 한다. `mountains` 테이블에는 좌표가 없어 POI 로 대리한다.

    ⚠️ 중심점 거리는 근사다. 능선을 길게 종주한 세션은 중심점이 산 밖으로
       나갈 수 있다. 500m 는 [PROJECT_DERIVED] — 실측 분포가 ≤500m 와 >3km 로
       뚜렷이 갈려 그 사이 아무 데나 잡아도 결과가 같았다.
    """
    sql = """
        WITH sess AS (
          SELECT h.session_id, count(*) AS n_hr
          FROM heart_rate_intervals h
          WHERE h.env = :env AND h.value_bpm > 0
            AND EXISTS (SELECT 1 FROM hiking_sessions s
                         WHERE s.session_id = h.session_id)
            AND EXISTS (SELECT 1 FROM activity_samples a
                         WHERE a.session_id = h.session_id AND a.gps_lat IS NOT NULL)
          GROUP BY h.session_id
          HAVING count(*) >= :min_hr
          ORDER BY n_hr DESC LIMIT :scan
        ), cen AS (
          SELECT s.session_id, s.n_hr,
                 avg(a.gps_lat) AS lat, avg(a.gps_lon) AS lon
          FROM sess s JOIN activity_samples a
            ON a.session_id = s.session_id AND a.gps_lat IS NOT NULL
          GROUP BY 1, 2
        )
        SELECT c.session_id, c.n_hr, m.mountain_name AS nearest_mtn,
               (6371000*2*asin(sqrt(
                  power(sin(radians(p.lat - c.lat)/2), 2) +
                  cos(radians(c.lat))*cos(radians(p.lat))*
                  power(sin(radians(p.lon - c.lon)/2), 2)))) AS poi_dist_m
        FROM cen c
        CROSS JOIN LATERAL (
          SELECT pp.mountain_id, pp.lat, pp.lon FROM pois pp
          ORDER BY power(pp.lat - c.lat, 2) + power(pp.lon - c.lon, 2)
          LIMIT 1) p
        LEFT JOIN mountains m ON m.mountain_id = p.mountain_id
        ORDER BY c.n_hr DESC
    """
    with engine.connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(
            text(sql), {"env": env, "min_hr": min_hr, "scan": max(limit * 4, 40)})]
    kept, dropped = [], []
    for r in rows:
        d = float(r["poi_dist_m"])
        rec = (r["session_id"], int(r["n_hr"]), r["nearest_mtn"], round(d, 0))
        (kept if d <= near_poi_m else dropped).append(rec)
    return kept[:limit], dropped


def main(argv=None):
    ap = argparse.ArgumentParser(description="실 DB 세션 → 세션 CSV")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--min-hr", type=int, default=250,
                    help="심박 표본 하한 (기본 250 — 1분 격자에 의미가 있으려면)")
    ap.add_argument("--session", default=None, help="특정 session_id 만")
    ap.add_argument("--env", default="real")
    ap.add_argument("--near-poi-m", type=float, default=500.0,
                    help="세션 중심점에서 가장 가까운 POI 까지 이 거리 이내만 "
                         "산행으로 본다 (기본 500m · 0 이면 필터 해제)")
    ap.add_argument("--out", default=os.path.join(OUT, "db_sessions.csv"))
    a = ap.parse_args(argv)

    from db_adapter import make_engine
    eng = make_engine()

    dropped = []
    if a.session:
        picked = [(a.session, -1, None, None)]
    else:
        picked, dropped = pick_sessions(eng, a.limit, a.min_hr, a.env, a.near_poi_m)
        if not picked:
            print(f"조건에 맞는 세션이 없습니다 "
                  f"(env={a.env} · 심박 ≥ {a.min_hr} · POI ≤ {a.near_poi_m:.0f}m).")
            return 1
    print(f"대상 세션 {len(picked)}건  (산 POI {a.near_poi_m:.0f}m 이내)")
    for sid, n, mtn, d in picked[:10]:
        print(f"  {sid}  심박 {n if n >= 0 else '?':>6}  {str(mtn or '?'):<6} {d or 0:>6.0f}m")
    if len(picked) > 10:
        print(f"  … 외 {len(picked) - 10}건")
    if dropped:
        # 🔴 조용히 버리지 않는다 — 무엇을 왜 뺐는지 보인다.
        print(f"\n제외 {len(dropped)}건 (산에서 멀어 산행으로 볼 수 없음):")
        for sid, n, mtn, d in dropped[:8]:
            print(f"  {sid[:8]}  심박 {n:>6,}  {str(mtn or '?'):<6} {d:>7,.0f}m")
        if len(dropped) > 8:
            print(f"  … 외 {len(dropped) - 8}건")

    # 세션별 '어느 산인가' 를 넘긴다 — A1 위험 POI 커버리지 판정에 쓴다.
    src = SS.DbSessionSource(eng, [p[0] for p in picked],
                             session_mountain={p[0]: p[2] for p in picked})

    print("\n정박점 게이트:")
    for k, v in src.gate_report().items():
        print(f"  {'✅' if v['emitted'] else '❌'} {k:18s} {v['anchor_origin'][:70]}")

    cols = src.emitted_cols()
    print(f"\n방출 컬럼 {len(cols)}개 / 전체 {len(SS.ALL_COLUMNS)}개")

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=cols)
        w.writeheader()
        meta = src.stream(w.writerow)

    meta["status"] = src.status(meta)
    meta["session_filter"] = {
        "near_poi_m": a.near_poi_m,
        "basis": ("세션 GPS 중심점 ↔ 최근접 POI(pois 전체). mountains 에 좌표가 "
                  "없어 POI 로 대리한다."),
        "kept": [{"session_id": s, "n_hr": n, "mountain": m, "poi_dist_m": d}
                 for s, n, m, d in picked],
        "dropped": [{"session_id": s, "n_hr": n, "mountain": m, "poi_dist_m": d}
                    for s, n, m, d in dropped],
        "note": ("산행이 아닌 세션이 섞이면 F1 라벨 분포를 해석할 수 없다. "
                 "실측에서 심박 표본의 47% 가 산에서 3km 밖이었다."),
    }
    with open(os.path.splitext(a.out)[0] + "_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1, default=str)

    n_rows = sum(s["n_rows"] for s in meta["sessions"])
    print(f"\nwrote {a.out}  ({meta['n_sessions_emitted']}세션 · {n_rows}행)")
    if meta["skipped"]:
        print(f"\n건너뛴 세션 {len(meta['skipped'])}건:")
        for s in meta["skipped"][:8]:
            print(f"  {s['session_id']}  {s['reason'][:80]}")
    st = meta["status"]
    print(f"\n학습 투입 가능: {st['ready_for_training'] or '(없음)'}")
    print(f"신호 미방출   : {sorted(st['signals_not_emitted'])}")
    print("\n⚠️ 미방출은 정상이다 — 정박점 없는 신호를 억지로 채우지 않는다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
