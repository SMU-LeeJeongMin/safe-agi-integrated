# -*- coding: utf-8 -*-
"""
db_probe3 — P2 선행 결정 2건만 확정 (read-only)
================================================
`DbSessionSource` 를 쓰기 전에 반드시 정해야 하는 두 가지를 데이터로 결론낸다.
추측으로 어댑터를 쓰면 나중에 전량 재생성이다.

## [A] GPS 원천이 둘인데 어느 쪽인가

    session_gps_tracks        real 89,520,895행 / 46,132세션
    activity_samples.gps_*    real  1,279,167행 /    140세션

`db_adapter._load_gps()` 는 후자만 읽는다. 세션 수가 330배 차이라 정본이
바뀌면 P2 가 읽는 세션 집합 자체가 달라진다.

  A1  두 테이블의 세션 교집합 — 중복인가 보완인가
  A2  같은 세션에서 좌표가 일치하는가 (같은 궤적의 두 사본인지)
  A3  시간 해상도 — 초당 몇 점인가 (1분 리샘플 품질 결정)

## [B] ts 가 UTC 인가 KST 인가

`timestamp without time zone` 이라 저장 형태로는 판별되지 않는다.
2차 조사에서 **세션 시작 시각**이 10~12시에 극단적 최저라 UTC 정황이 나왔지만,
시작 시각은 아키타입 편향이 섞일 수 있다.

**더 강한 증거는 활동 자체의 일주기다.** 사람은 새벽 3시에 걷지 않는다.
걸음·심박이 실제로 일어난 시각의 분포를 보면 결론이 난다.

  B1  step_intervals 시각별 걸음 총량 — 활동 일주기
  B2  heart_rate_intervals 시각별 평균 심박 — 수면 시 낮아야 한다
  B3  emergency_triggers 시각 분포 — 사고는 낮에 많다

  판정: 활동 정점이 저장값 기준 0~6시면 → **UTC** (KST 9~15시)
        활동 정점이 저장값 기준 9~15시면 → **KST**

## [C] P2 어댑터가 알아야 할 것

  C1  env 값의 의미 — real/dev/unknown 비율
  C2  실세션의 신호 시간 범위 — 세션 길이·간격
  C3  session_id 가 테이블 간에 맞물리는가

안전: SELECT 만 · read-only 트랜잭션 · 개인 단위 조회 없음 · 집계만.
사용: python db_probe3.py    → db_probe3_result.{json,md}
"""
from __future__ import annotations

import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_DBA = os.path.abspath(os.path.join(_HERE, "..", "F1", "data_adapters"))
for _p in (_HERE, _DBA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sqlalchemy import text  # noqa: E402


def _make_engine():
    try:
        from db_adapter import make_engine
        return make_engine()
    except Exception:
        from dotenv import load_dotenv
        from sqlalchemy import create_engine
        load_dotenv()
        h, p = os.environ.get("SAFE_DB_HOST"), os.environ.get("SAFE_DB_PORT", "5432")
        n = os.environ.get("SAFE_DB_NAME", "safe_db")
        u, w = os.environ.get("SAFE_DB_USER"), os.environ.get("SAFE_DB_PASSWORD")
        if not all([h, u, w]):
            raise RuntimeError("DB 접속정보 없음 — 프로젝트 루트 .env 확인")
        return create_engine(
            f"postgresql+psycopg2://{u}:{w}@{h}:{p}/{n}",
            connect_args={"options": "-c default_transaction_read_only=on"})


def q(conn, sql, **p):
    try:
        return [dict(r._mapping) for r in conn.execute(text(sql), p)]
    except Exception as e:
        return [{"_error": str(e)[:200]}]


def probe3(conn):
    R = {}

    # ── [A] GPS 원천 ────────────────────────────────────────
    R["A1_session_overlap"] = q(conn, """
        WITH a AS (SELECT DISTINCT session_id FROM activity_samples
                   WHERE gps_lat IS NOT NULL),
             g AS (SELECT DISTINCT session_id FROM session_gps_tracks)
        SELECT (SELECT count(*) FROM a) AS only_or_both_activity,
               (SELECT count(*) FROM g) AS only_or_both_tracks,
               (SELECT count(*) FROM a JOIN g USING (session_id)) AS both,
               (SELECT count(*) FROM a WHERE session_id NOT IN (SELECT session_id FROM g)) AS activity_only,
               (SELECT count(*) FROM g WHERE session_id NOT IN (SELECT session_id FROM a)) AS tracks_only
    """)
    # 같은 세션에서 좌표가 같은가 — 같은 궤적의 두 사본인지 확인
    R["A2_coord_agreement"] = q(conn, """
        WITH shared AS (
          SELECT a.session_id FROM (SELECT DISTINCT session_id FROM activity_samples
                                    WHERE gps_lat IS NOT NULL) a
          JOIN (SELECT DISTINCT session_id FROM session_gps_tracks) g USING (session_id)
          LIMIT 5)
        SELECT s.session_id,
               (SELECT count(*) FROM activity_samples x
                 WHERE x.session_id=s.session_id AND x.gps_lat IS NOT NULL) AS n_activity,
               (SELECT count(*) FROM session_gps_tracks y
                 WHERE y.session_id=s.session_id) AS n_tracks,
               (SELECT round(avg(x.gps_lat)::numeric,5) FROM activity_samples x
                 WHERE x.session_id=s.session_id AND x.gps_lat IS NOT NULL) AS act_lat_avg,
               (SELECT round(avg(y.lat)::numeric,5) FROM session_gps_tracks y
                 WHERE y.session_id=s.session_id) AS trk_lat_avg
        FROM shared s
    """)
    R["A3_gps_resolution"] = q(conn, """
        SELECT 'session_gps_tracks' AS src, session_id,
               count(*) AS n, min(ts) AS t0, max(ts) AS t1,
               round(extract(epoch FROM (max(ts)-min(ts)))::numeric
                     / GREATEST(count(*)-1,1), 2) AS sec_per_point
        FROM session_gps_tracks GROUP BY session_id
        HAVING count(*) > 50 ORDER BY n DESC LIMIT 5
    """)
    R["A3b_gps_resolution_activity"] = q(conn, """
        SELECT 'activity_samples' AS src, session_id,
               count(*) AS n, min(ts) AS t0, max(ts) AS t1,
               round(extract(epoch FROM (max(ts)-min(ts)))::numeric
                     / GREATEST(count(*)-1,1), 2) AS sec_per_point
        FROM activity_samples WHERE gps_lat IS NOT NULL
        GROUP BY session_id HAVING count(*) > 50 ORDER BY n DESC LIMIT 5
    """)

    # ── [B] ts 시간대 — 활동 일주기 ─────────────────────────
    R["B1_steps_by_hour"] = q(conn, """
        SELECT extract(hour FROM start_time)::int AS hh,
               count(*) AS n_rows, sum(value_steps) AS total_steps,
               round(avg(value_steps)::numeric, 1) AS avg_steps
        FROM step_intervals WHERE env='real' AND value_steps > 0
        GROUP BY hh ORDER BY hh
    """)
    R["B2_hr_by_hour"] = q(conn, """
        SELECT extract(hour FROM start_time)::int AS hh,
               count(*) AS n, round(avg(value_bpm)::numeric, 1) AS avg_bpm,
               round(percentile_cont(0.5) WITHIN GROUP (ORDER BY value_bpm)::numeric,1) AS p50_bpm
        FROM heart_rate_intervals WHERE env='real' AND value_bpm > 0
        GROUP BY hh ORDER BY hh
    """)
    R["B3_triggers_by_hour"] = q(conn, """
        SELECT extract(hour FROM trigger_ts)::int AS hh, trigger_type, count(*) AS n
        FROM emergency_triggers GROUP BY hh, trigger_type ORDER BY hh, trigger_type
    """)

    # ── [C] P2 어댑터 준비 ──────────────────────────────────
    R["C1_env_breakdown"] = q(conn, """
        SELECT 'hiking_sessions' AS tbl, env, count(*) AS n FROM hiking_sessions GROUP BY env
        UNION ALL SELECT 'heart_rate_intervals', env, count(*) FROM heart_rate_intervals GROUP BY env
        UNION ALL SELECT 'step_intervals', env, count(*) FROM step_intervals GROUP BY env
        UNION ALL SELECT 'spo2_intervals', env, count(*) FROM spo2_intervals GROUP BY env
        UNION ALL SELECT 'activity_samples', env, count(*) FROM activity_samples GROUP BY env
        ORDER BY tbl, env
    """)
    R["C2_signal_span"] = q(conn, """
        SELECT h.session_id,
               count(*) AS n_hr,
               min(h.start_time) AS hr_t0, max(h.start_time) AS hr_t1,
               round(extract(epoch FROM (max(h.start_time)-min(h.start_time)))::numeric/60, 1) AS span_min,
               round(extract(epoch FROM (max(h.start_time)-min(h.start_time)))::numeric
                     / GREATEST(count(*)-1,1), 1) AS sec_per_sample
        FROM heart_rate_intervals h WHERE h.env='real'
        GROUP BY h.session_id HAVING count(*) > 100
        ORDER BY n_hr DESC LIMIT 10
    """)
    R["C3_session_join"] = q(conn, """
        SELECT
          (SELECT count(DISTINCT session_id) FROM heart_rate_intervals WHERE env='real') AS hr_sessions,
          (SELECT count(DISTINCT session_id) FROM heart_rate_intervals h WHERE h.env='real'
             AND EXISTS (SELECT 1 FROM hiking_sessions s WHERE s.session_id=h.session_id)) AS hr_with_session_row,
          (SELECT count(DISTINCT session_id) FROM heart_rate_intervals h WHERE h.env='real'
             AND EXISTS (SELECT 1 FROM session_gps_tracks g WHERE g.session_id=h.session_id)) AS hr_with_tracks,
          (SELECT count(DISTINCT session_id) FROM heart_rate_intervals h WHERE h.env='real'
             AND EXISTS (SELECT 1 FROM activity_samples a WHERE a.session_id=h.session_id
                          AND a.gps_lat IS NOT NULL)) AS hr_with_activity_gps
    """)
    return R


def _verdict(R):
    """[B] 활동 일주기에서 시간대를 판정한다."""
    rows = R.get("B1_steps_by_hour") or []
    if not rows or "_error" in rows[0]:
        return "판정 불가 (걸음 조회 실패)"
    try:
        best = max(rows, key=lambda r: int(r["total_steps"] or 0))
        hh = int(best["hh"])
    except Exception:
        return "판정 불가"
    kst = (hh + 9) % 24
    if 8 <= hh <= 16:
        return (f"걸음 정점이 저장값 {hh}시 → **KST 가능성**. "
                f"(UTC 라면 KST {kst}시가 되어 활동 정점으로는 부자연스럽다)")
    return (f"걸음 정점이 저장값 {hh}시 → **UTC 가능성**. "
            f"UTC {hh}시 = KST {kst}시로 읽으면 활동 정점이 자연스럽다. "
            f"KST 저장이라면 {hh}시에 걸음이 가장 많다는 뜻이라 비현실적이다.")


def to_md(R):
    T = {
        "A1_session_overlap": "[A1] GPS 두 테이블의 세션 교집합",
        "A2_coord_agreement": "[A2] 같은 세션의 좌표가 일치하는가",
        "A3_gps_resolution": "[A3] session_gps_tracks 시간 해상도",
        "A3b_gps_resolution_activity": "[A3b] activity_samples 시간 해상도",
        "B1_steps_by_hour": "[B1] 시각별 걸음 — 활동 일주기 ★",
        "B2_hr_by_hour": "[B2] 시각별 평균 심박 (수면 시 낮아야 함)",
        "B3_triggers_by_hour": "[B3] 시각별 긴급 트리거",
        "C1_env_breakdown": "[C1] 테이블별 env 분포",
        "C2_signal_span": "[C2] 실세션 신호 시간 범위",
        "C3_session_join": "[C3] session_id 가 테이블 간에 맞물리는가",
    }
    L = ["# db_probe3 — P2 선행 결정", "",
         "## ⭐ 시간대 판정", "", _verdict(R), ""]
    for k, rows in R.items():
        L.append(f"## {T.get(k, k)}\n")
        if not rows:
            L.append("_(결과 없음)_\n"); continue
        if "_error" in rows[0]:
            L.append(f"⚠️ 실패: `{rows[0]['_error']}`\n"); continue
        cols = list(rows[0].keys())
        L.append("| " + " | ".join(cols) + " |")
        L.append("|" + "---|" * len(cols))
        for r in rows[:40]:
            L.append("| " + " | ".join(str(r.get(c, ""))[:60] for c in cols) + " |")
        L.append("")
    return "\n".join(L)


def main():
    eng = _make_engine()
    with eng.connect() as conn:
        R = probe3(conn)
    json.dump(R, open("db_probe3_result.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)
    open("db_probe3_result.md", "w", encoding="utf-8").write(to_md(R))
    ok = sum(1 for v in R.values() if v and "_error" not in v[0])
    print(f"확인 완료 → db_probe3_result.json / .md   (성공 {ok}/{len(R)})")
    print(f"\n⭐ 시간대 판정: {_verdict(R)}")
    for k, v in R.items():
        if v and "_error" in v[0]:
            print(f"  ⚠️ {k}: {v[0]['_error'][:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())