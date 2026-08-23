# -*- coding: utf-8 -*-
"""
db_probe2 — 1차 조사에서 드러난 열린 질문만 좁혀서 확인 (read-only)
=====================================================================
1차(`db_probe.py`)는 테이블·컬럼·널률을 확정했다. 그 결과 **조달 대기로 분류해
둔 축 몇 개가 이미 DB 에 있을 가능성**이 드러났다. 이 스크립트는 그 가능성만
좁혀서 확인한다.

확인 항목 (각각 왜 필요한지)

  [1] pois.cate_cd 700번대의 실제 이름
      → A1 의 마지막 PLACEHOLDER(낙석·절벽·결빙). 저장소 shapefile 은 CATE_CD 가
        전량 공백이라 "이름에 낙석 0건" 으로 미정박이었는데, DB pois 는 코드가
        채워져 있고 700910~701000 대역이 존재한다.

  [2] 산별 POI 분포 · 북한산 존재 여부
      → '외부 조달' 1순위였던 북한산 POI(poi_1787). DB 에 이미 있으면 조달 불필요.

  [3] emergency_triggers 의 T-1/T-2/T-3 값 분포
      → E1 무응답 임계. ANCHOR_LEDGER 는 '서버 계약 T-3 를 앵커로' 라고만 적었는데
        실측 1,436건이 있다. 임계를 문헌이 아니라 실측으로 정박할 수 있다.

  [4] activity_samples 가속도 크기 분포
      → E1 낙상 충격 임계(현재 PENDING 2.5g). 정상 활동 분포를 알아야 임계를 잡는다.

  [5] users.chronic_conditions 키 분포  (집계만 · 개인 단위 조회 없음)
      → A5 severity 의 '질환 가중 PENDING'. 사고데이터엔 질환이 없지만 users 엔 있다.

  [6] hiking_sessions.raw_payload 의 시간대 표기
      → 미결 사항 ①. ts 가 timestamp without time zone 이라 UTC/KST 미확정이고,
        heat_index·일몰 판정에 직접 영향.

  [7] env='real' 실세션 인벤토리
      → 학습 가능한 실측 세션이 실제로 몇 건인지. 문서는 1건이라 적혀 있다.

  [8] session_gps_tracks vs activity_samples
      → GPS 원천이 둘이다. 어느 쪽을 읽어야 하는지 결정해야 한다.

안전
  - SELECT 만. 커넥션마다 default_transaction_read_only=on.
  - 개인 단위 행을 뽑지 않는다. 전부 집계·분위수·상위 N 이다.
  - chronic_conditions 는 **키 이름과 건수만** 센다(값·사용자 매핑 없음).

사용
  python db_probe2.py                 # → db_probe2_result.{json,md}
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
        h = os.environ.get("SAFE_DB_HOST")
        p = os.environ.get("SAFE_DB_PORT", "5432")
        n = os.environ.get("SAFE_DB_NAME", "safe_db")
        u = os.environ.get("SAFE_DB_USER")
        w = os.environ.get("SAFE_DB_PASSWORD")
        if not all([h, u, w]):
            raise RuntimeError(
                "DB 접속정보 없음. 프로젝트 루트 .env 에 "
                "SAFE_DB_HOST / SAFE_DB_USER / SAFE_DB_PASSWORD 를 설정하세요.")
        return create_engine(
            f"postgresql+psycopg2://{u}:{w}@{h}:{p}/{n}",
            connect_args={"options": "-c default_transaction_read_only=on"})


def q(conn, sql, **params):
    """SELECT 결과를 dict 목록으로. 실패해도 죽지 않고 사유를 남긴다."""
    try:
        return [dict(r._mapping) for r in conn.execute(text(sql), params)]
    except Exception as e:
        return [{"_error": str(e)[:200]}]


def probe2(conn):
    R = {}

    # [1] 700번대 POI 의 실제 이름 — A1 낙석·절벽·결빙
    R["poi_700_names"] = q(conn, """
        SELECT cate_cd, count(*) AS n,
               (array_agg(DISTINCT poi_name))[1:12] AS sample_names
        FROM pois WHERE cate_cd LIKE '7%'
        GROUP BY cate_cd ORDER BY cate_cd
    """)
    # 이름으로 직접 찾기 (코드 체계와 무관하게)
    R["poi_hazard_keywords"] = q(conn, """
        SELECT kw, count(*) AS n FROM (
          SELECT unnest(ARRAY['낙석','절벽','결빙','추락','위험','급경사','미끄럼']) AS kw
        ) k, pois p
        WHERE p.poi_name LIKE '%'||k.kw||'%'
        GROUP BY kw ORDER BY n DESC
    """)

    # [2] 산별 POI 분포 — 북한산 있나
    R["poi_by_mountain"] = q(conn, """
        SELECT p.mountain_id, m.mountain_name, count(*) AS n_poi
        FROM pois p LEFT JOIN mountains m ON m.mountain_id = p.mountain_id
        GROUP BY p.mountain_id, m.mountain_name
        ORDER BY n_poi DESC LIMIT 25
    """)
    R["poi_raw_mountains"] = q(conn, """
        SELECT mntn_nm, tour_id, count(*) AS n
        FROM stg_poi_raw
        WHERE mntn_nm LIKE '%북한%' OR mntn_nm LIKE '%청계%'
           OR mntn_nm LIKE '%설악%' OR mntn_nm LIKE '%지리%'
        GROUP BY mntn_nm, tour_id ORDER BY n DESC LIMIT 20
    """)

    # [3] E1 무응답 — T-1/T-2/T-3 실측 분포
    R["emergency_triggers"] = q(conn, """
        SELECT trigger_type, count(*) AS n,
               round(min(trigger_value)::numeric, 3) AS v_min,
               round(percentile_cont(0.25) WITHIN GROUP (ORDER BY trigger_value)::numeric, 3) AS p25,
               round(percentile_cont(0.50) WITHIN GROUP (ORDER BY trigger_value)::numeric, 3) AS p50,
               round(percentile_cont(0.95) WITHIN GROUP (ORDER BY trigger_value)::numeric, 3) AS p95,
               round(max(trigger_value)::numeric, 3) AS v_max,
               count(DISTINCT session_id) AS n_sessions
        FROM emergency_triggers GROUP BY trigger_type ORDER BY trigger_type
    """)

    # [4] E1 낙상 — 가속도 크기 분포 (정상 활동 배경)
    R["acc_magnitude"] = q(conn, """
        SELECT count(*) AS n,
               round(percentile_cont(0.50) WITHIN GROUP (ORDER BY g)::numeric, 3) AS p50,
               round(percentile_cont(0.95) WITHIN GROUP (ORDER BY g)::numeric, 3) AS p95,
               round(percentile_cont(0.99) WITHIN GROUP (ORDER BY g)::numeric, 3) AS p99,
               round(percentile_cont(0.999) WITHIN GROUP (ORDER BY g)::numeric, 3) AS p999,
               round(max(g)::numeric, 3) AS g_max
        FROM (SELECT sqrt(acc_x*acc_x + acc_y*acc_y + acc_z*acc_z) AS g
              FROM activity_samples LIMIT 200000) t
    """)

    # [5] A5 질환 가중 — 키 분포만 (개인 단위 조회 없음)
    R["chronic_keys"] = q(conn, """
        SELECT k AS condition_key, count(*) AS n_users
        FROM users u, LATERAL json_array_elements_text(
               CASE WHEN json_typeof(u.chronic_conditions)='array'
                    THEN u.chronic_conditions ELSE '[]'::json END) k
        GROUP BY k ORDER BY n_users DESC LIMIT 30
    """)
    R["chronic_shape"] = q(conn, """
        SELECT json_typeof(chronic_conditions) AS json_type, count(*) AS n
        FROM users GROUP BY 1 ORDER BY n DESC
    """)

    # [6] 시간대 — raw_payload 안의 표기 흔적
    R["payload_keys"] = q(conn, """
        SELECT k AS payload_key, count(*) AS n
        FROM hiking_sessions s, LATERAL json_object_keys(
               CASE WHEN json_typeof(s.raw_payload)='object'
                    THEN s.raw_payload ELSE '{}'::json END) k
        GROUP BY k ORDER BY n DESC LIMIT 40
    """)
    R["ts_hour_dist"] = q(conn, """
        SELECT env, extract(hour FROM start_time)::int AS hh, count(*) AS n
        FROM hiking_sessions WHERE env='real'
        GROUP BY env, hh ORDER BY hh
    """)

    # [7] env='real' 실세션 인벤토리
    R["real_sessions"] = q(conn, """
        SELECT s.session_id,
               count(DISTINCT h.interval_id) AS n_hr,
               count(DISTINCT p.interval_id) AS n_spo2,
               count(DISTINCT st.interval_id) AS n_step,
               min(s.start_time) AS t0, max(s.end_time) AS t1
        FROM hiking_sessions s
        LEFT JOIN heart_rate_intervals h ON h.session_id = s.session_id
        LEFT JOIN spo2_intervals p       ON p.session_id = s.session_id
        LEFT JOIN step_intervals st      ON st.session_id = s.session_id
        WHERE s.env='real'
        GROUP BY s.session_id
        HAVING count(DISTINCT h.interval_id) > 0
        ORDER BY n_hr DESC LIMIT 30
    """)

    # [8] GPS 원천 둘 중 어느 쪽인가
    R["gps_sources"] = q(conn, """
        SELECT 'activity_samples' AS src, env, count(*) AS n_rows,
               count(DISTINCT session_id) AS n_sessions
        FROM activity_samples WHERE gps_lat IS NOT NULL GROUP BY env
        UNION ALL
        SELECT 'session_gps_tracks', env, count(*), count(DISTINCT session_id)
        FROM session_gps_tracks GROUP BY env
    """)

    return R


def to_md(R):
    L = ["# db_probe2 — 좁힌 확인 결과", ""]
    titles = {
        "poi_700_names": "[1] pois cate_cd 700번대 (A1 낙석·절벽·결빙)",
        "poi_hazard_keywords": "[1b] 위험 키워드 POI 이름 검색",
        "poi_by_mountain": "[2] 산별 POI 분포",
        "poi_raw_mountains": "[2b] 원천 POI 산 이름 (북한산 존재?)",
        "emergency_triggers": "[3] E1 무응답 — T-1/T-2/T-3 실측",
        "acc_magnitude": "[4] E1 낙상 — 가속도 크기 분포",
        "chronic_keys": "[5] A5 질환 가중 — 키 분포",
        "chronic_shape": "[5b] chronic_conditions 형태",
        "payload_keys": "[6] raw_payload 키 (시간대 단서)",
        "ts_hour_dist": "[6b] env=real 세션 시작 시각 분포",
        "real_sessions": "[7] env=real 실세션 인벤토리",
        "gps_sources": "[8] GPS 원천 비교",
    }
    for k, rows in R.items():
        L.append(f"## {titles.get(k, k)}\n")
        if not rows:
            L.append("_(결과 없음)_\n"); continue
        if "_error" in rows[0]:
            L.append(f"⚠️ 조회 실패: `{rows[0]['_error']}`\n"); continue
        cols = list(rows[0].keys())
        L.append("| " + " | ".join(cols) + " |")
        L.append("|" + "---|" * len(cols))
        for r in rows[:40]:
            L.append("| " + " | ".join(str(r.get(c, ""))[:70] for c in cols) + " |")
        L.append("")
    return "\n".join(L)


def main():
    eng = _make_engine()
    with eng.connect() as conn:
        R = probe2(conn)
    with open("db_probe2_result.json", "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1, default=str)
    with open("db_probe2_result.md", "w", encoding="utf-8") as f:
        f.write(to_md(R))
    print("확인 완료 →  db_probe2_result.json / .md")
    ok = sum(1 for v in R.values() if v and "_error" not in v[0])
    print(f"  성공 {ok}/{len(R)} 항목")
    for k, v in R.items():
        if v and "_error" in v[0]:
            print(f"  ⚠️ {k}: {v[0]['_error'][:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
