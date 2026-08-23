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


def pick_sessions(engine, limit, min_hr, env="real"):
    """심박 표본이 충분한 실세션을 고른다. 많은 순."""
    sql = """
        SELECT h.session_id, count(*) AS n_hr
        FROM heart_rate_intervals h
        WHERE h.env = :env AND h.value_bpm > 0
          AND EXISTS (SELECT 1 FROM hiking_sessions s WHERE s.session_id = h.session_id)
          AND EXISTS (SELECT 1 FROM activity_samples a
                       WHERE a.session_id = h.session_id AND a.gps_lat IS NOT NULL)
        GROUP BY h.session_id
        HAVING count(*) >= :min_hr
        ORDER BY n_hr DESC LIMIT :lim
    """
    with engine.connect() as conn:
        rows = conn.execute(text(sql),
                            {"env": env, "min_hr": min_hr, "lim": limit}).all()
    return [(r[0], int(r[1])) for r in rows]


def main(argv=None):
    ap = argparse.ArgumentParser(description="실 DB 세션 → 세션 CSV")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--min-hr", type=int, default=250,
                    help="심박 표본 하한 (기본 250 — 1분 격자에 의미가 있으려면)")
    ap.add_argument("--session", default=None, help="특정 session_id 만")
    ap.add_argument("--env", default="real")
    ap.add_argument("--out", default=os.path.join(OUT, "db_sessions.csv"))
    a = ap.parse_args(argv)

    from db_adapter import make_engine
    eng = make_engine()

    if a.session:
        picked = [(a.session, -1)]
    else:
        picked = pick_sessions(eng, a.limit, a.min_hr, a.env)
        if not picked:
            print(f"조건에 맞는 세션이 없습니다 (env={a.env} · 심박 ≥ {a.min_hr}).")
            return 1
    print(f"대상 세션 {len(picked)}건")
    for sid, n in picked[:10]:
        print(f"  {sid}  심박 {n if n >= 0 else '?'}")
    if len(picked) > 10:
        print(f"  … 외 {len(picked) - 10}건")

    src = SS.DbSessionSource(eng, [p[0] for p in picked])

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
