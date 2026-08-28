# -*- coding: utf-8 -*-
"""
db_probe4 — "이 세션들이 정말 산행인가" (read-only)
=====================================================
실데이터 F1 라벨 분포를 해석하려면 **먼저 이 질문에 답해야 한다.**

실측 대조에서 이렇게 나왔다:
    합성 심박 p50 104.7 bpm  ← PAMAP2 등산 정박점(110~130) **밖**
    실측 심박 p50 123.2 bpm  ← 정박점 **안**

"실측이 정박점에 맞고 합성이 낮다" 는 해석이 가능한데, **실측 세션이 전부
산행일 때만 성립한다.** 그런데 걸림돌이 있다:

    steps_1min  p95 1,750 · max 3,990

분당 3,990 걸음은 물리적으로 불가능하다(초당 66걸음). 걷기가 아닌 활동이거나
`value_steps` 가 1분 합계가 아니다. 둘 중 어느 쪽인지에 따라 해석이 갈린다.

## 확인 항목

  [A] exercise_type 20/21/22 가 무엇인가
      A1  유형별 신호 특성 — 심박·걸음·세션길이·이동거리
      A2  유형별 산 분포 — 산행이면 mountain_id 가 붙어 있어야 한다
      A3  category 1/2 · source history/realtime 와의 교차

  [B] step_intervals.value_steps 의 의미
      B1  구간 길이(end-start)와 값의 관계 — 1분 합계인가 누적인가
      B2  세션 내 단조증가 여부 — 증가만 하면 누적이다
      B3  hiking_sessions.total_distance_m 와 걸음수 대조
          (성인 보폭 0.7m 가정 시 거리/0.7 ≈ 총걸음이어야 걷기다)

  [C] 세션이 실제로 이동했는가
      C1  GPS 총 이동거리 vs total_distance_m
      C2  고도 정보가 어디 있나 (mountains·pois 로 대리 가능한가)

안전: SELECT 만 · read-only · 개인 단위 조회 없음 · 집계만.
사용: python db_probe4.py   → db_probe4_result.{json,md}
"""
from __future__ import annotations

import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
# db_adapter 는 features.baseline_reference 를 import 하므로 F1/ 루트도 필요하다.
# (없으면 ModuleNotFoundError: No module named 'features' — 실제로 겪었다)
_F1 = os.path.abspath(os.path.join(_HERE, "..", "F1"))
_DBA = os.path.join(_F1, "data_adapters")
for _p in (_HERE, _F1, _DBA):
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


def probe4(conn):
    R = {}

    # ── [A] exercise_type 이 무엇인가 ────────────────────────
    R["A1_type_signals"] = q(conn, """
        SELECT s.exercise_type, count(DISTINCT s.session_id) AS n_sessions,
               round(avg(s.total_distance_m)::numeric, 0) AS dist_avg_m,
               round(percentile_cont(0.5) WITHIN GROUP (
                     ORDER BY s.total_distance_m)::numeric, 0) AS dist_p50_m,
               round(avg(s.total_ascent_m)::numeric, 0) AS ascent_avg_m,
               round(percentile_cont(0.5) WITHIN GROUP (
                     ORDER BY extract(epoch FROM (s.end_time - s.start_time))/60
                     )::numeric, 1) AS span_p50_min
        FROM hiking_sessions s WHERE s.env='real'
        GROUP BY s.exercise_type ORDER BY n_sessions DESC
    """)
    R["A1b_type_hr"] = q(conn, """
        SELECT s.exercise_type, count(*) AS n_hr,
               round(percentile_cont(0.5) WITHIN GROUP (ORDER BY h.value_bpm)::numeric,1) AS hr_p50,
               round(percentile_cont(0.95) WITHIN GROUP (ORDER BY h.value_bpm)::numeric,1) AS hr_p95
        FROM heart_rate_intervals h
        JOIN hiking_sessions s ON s.session_id = h.session_id
        WHERE h.env='real' AND h.value_bpm > 0
        GROUP BY s.exercise_type ORDER BY n_hr DESC
    """)
    R["A2_type_mountain"] = q(conn, """
        SELECT exercise_type,
               count(*) FILTER (WHERE mountain_id IS NOT NULL AND mountain_id <> 'null') AS with_mountain,
               count(*) AS n_total
        FROM hiking_sessions WHERE env='real'
        GROUP BY exercise_type ORDER BY n_total DESC
    """)
    R["A3_type_cross"] = q(conn, """
        SELECT exercise_type, category, source, count(*) AS n
        FROM hiking_sessions WHERE env='real'
        GROUP BY exercise_type, category, source ORDER BY n DESC LIMIT 20
    """)

    # ── [B] value_steps 의 의미 ─────────────────────────────
    R["B1_step_interval_len"] = q(conn, """
        SELECT round(extract(epoch FROM (end_time - start_time))::numeric, 1) AS interval_sec,
               count(*) AS n,
               round(percentile_cont(0.5) WITHIN GROUP (ORDER BY value_steps)::numeric,1) AS steps_p50,
               round(max(value_steps)::numeric, 0) AS steps_max
        FROM step_intervals WHERE env='real'
        GROUP BY interval_sec ORDER BY n DESC LIMIT 12
    """)
    R["B2_monotonic"] = q(conn, """
        -- 세션 안에서 value_steps 가 단조증가하면 '누적'이다
        WITH t AS (
          SELECT session_id, start_time, value_steps,
                 lag(value_steps) OVER (PARTITION BY session_id ORDER BY start_time) AS prev
          FROM step_intervals WHERE env='real')
        SELECT count(*) AS n_pairs,
               count(*) FILTER (WHERE value_steps >= prev) AS n_nondecreasing,
               round(100.0 * count(*) FILTER (WHERE value_steps >= prev)
                     / NULLIF(count(*),0), 1) AS pct_nondecreasing
        FROM t WHERE prev IS NOT NULL
    """)
    R["B3_steps_vs_distance"] = q(conn, """
        SELECT s.session_id,
               s.total_distance_m,
               sum(st.value_steps) AS steps_sum,
               max(st.value_steps) AS steps_max,
               round((s.total_distance_m / NULLIF(sum(st.value_steps),0))::numeric, 3) AS m_per_step_if_sum,
               round((s.total_distance_m / NULLIF(max(st.value_steps),0))::numeric, 3) AS m_per_step_if_max
        FROM hiking_sessions s JOIN step_intervals st ON st.session_id = s.session_id
        WHERE s.env='real' AND s.total_distance_m > 0
        GROUP BY s.session_id, s.total_distance_m
        HAVING sum(st.value_steps) > 0
        ORDER BY s.total_distance_m DESC LIMIT 15
    """)

    # ── [C] 실제로 이동했는가 · 고도는 어디에 ────────────────
    R["C1_gps_vs_distance"] = q(conn, """
        SELECT s.session_id, s.total_distance_m, s.total_ascent_m,
               count(a.sample_id) AS n_gps,
               round((max(a.gps_lat) - min(a.gps_lat))::numeric, 5) AS lat_span,
               round((max(a.gps_lon) - min(a.gps_lon))::numeric, 5) AS lon_span
        FROM hiking_sessions s
        JOIN activity_samples a ON a.session_id = s.session_id AND a.gps_lat IS NOT NULL
        WHERE s.env='real'
        GROUP BY s.session_id, s.total_distance_m, s.total_ascent_m
        ORDER BY count(a.sample_id) DESC LIMIT 12
    """)
    R["C2_ascent_availability"] = q(conn, """
        SELECT count(*) AS n_sessions,
               count(total_ascent_m) AS with_ascent,
               round(percentile_cont(0.5) WITHIN GROUP (ORDER BY total_ascent_m)::numeric,0) AS ascent_p50,
               round(percentile_cont(0.95) WITHIN GROUP (ORDER BY total_ascent_m)::numeric,0) AS ascent_p95,
               max(total_ascent_m) AS ascent_max
        FROM hiking_sessions WHERE env='real'
    """)
    return R


def to_md(R):
    T = {"A1_type_signals": "[A1] exercise_type 별 세션 특성",
         "A1b_type_hr": "[A1b] exercise_type 별 심박 ★",
         "A2_type_mountain": "[A2] exercise_type 별 산 정보 보유율",
         "A3_type_cross": "[A3] exercise_type × category × source",
         "B1_step_interval_len": "[B1] step_intervals 구간 길이별 값 ★",
         "B2_monotonic": "[B2] value_steps 가 단조증가하는가 (누적 판별) ★",
         "B3_steps_vs_distance": "[B3] 거리 ÷ 걸음 = 보폭? (0.5~0.9m 면 걷기)",
         "C1_gps_vs_distance": "[C1] GPS 좌표폭 vs 기록 거리",
         "C2_ascent_availability": "[C2] total_ascent_m 가용성 (고도 대리)"}
    L = ["# db_probe4 — 이 세션들이 정말 산행인가", ""]
    for k, rows in R.items():
        L.append(f"## {T.get(k,k)}\n")
        if not rows:
            L.append("_(결과 없음)_\n"); continue
        if "_error" in rows[0]:
            L.append(f"⚠️ 실패: `{rows[0]['_error']}`\n"); continue
        cols = list(rows[0].keys())
        L.append("| " + " | ".join(cols) + " |")
        L.append("|" + "---|" * len(cols))
        for r in rows[:30]:
            L.append("| " + " | ".join(str(r.get(c, ""))[:44] for c in cols) + " |")
        L.append("")
    return "\n".join(L)


def main():
    eng = _make_engine()
    with eng.connect() as conn:
        R = probe4(conn)
    json.dump(R, open("db_probe4_result.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)
    open("db_probe4_result.md", "w", encoding="utf-8").write(to_md(R))
    ok = sum(1 for v in R.values() if v and "_error" not in v[0])
    print(f"확인 완료 → db_probe4_result.json / .md   (성공 {ok}/{len(R)})")

    # 즉답 — 걸음이 누적인가
    b2 = R.get("B2_monotonic") or [{}]
    if "pct_nondecreasing" in b2[0]:
        p = float(b2[0]["pct_nondecreasing"] or 0)
        verdict = ("**누적값**으로 보인다 — 1분 합산은 틀린 처리다" if p > 95
                   else "구간값으로 보인다 (단조증가 아님)" if p < 70
                   else "혼재 — 세션별로 다를 수 있다")
        print(f"\n⭐ value_steps 단조증가 비율 {p}% → {verdict}")
    for k, v in R.items():
        if v and "_error" in v[0]:
            print(f"  ⚠️ {k}: {v[0]['_error'][:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
