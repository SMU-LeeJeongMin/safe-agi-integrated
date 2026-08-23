-- db_probe.sql — safe_db 스키마 조사 (Python 없이 pgAdmin/DBeaver/psql 에서 실행)
-- ---------------------------------------------------------------------------
-- SELECT 만 발행한다. 데이터를 바꾸지 않으며 원천 행 값도 반환하지 않는다.
-- 결과를 CSV 로 내보내 db_schema_probe.csv 로 전달하면 추출 쿼리를 확정할 수 있다.
--
-- psql 사용 시:
--   psql -h <host> -U <user> -d safe_db -f db_probe.sql --csv -o db_schema_probe.csv
--
-- pgAdmin/DBeaver 사용 시: 아래 쿼리 실행 → 결과 그리드 우클릭 → CSV 내보내기

SELECT c.table_schema                                   AS "스키마",
       c.table_name                                     AS "테이블",
       c.ordinal_position                               AS "순서",
       c.column_name                                    AS "컬럼",
       c.data_type                                      AS "타입",
       c.is_nullable                                    AS "널허용",
       c.character_maximum_length                       AS "길이",
       -- 통계 추정 행수 (전수 스캔 없음. -1 이면 ANALYZE 미실행)
       COALESCE(s.n_live_tup, -1)                       AS "행수추정",
       -- 통계에서 읽는 널률·고유수 (ANALYZE 가 돌아 있으면 채워진다)
       ps.null_frac                                     AS "널률",
       ps.n_distinct                                    AS "고유수"
FROM information_schema.columns c
LEFT JOIN pg_stat_user_tables s
       ON s.schemaname = c.table_schema AND s.relname = c.table_name
LEFT JOIN pg_stats ps
       ON ps.schemaname = c.table_schema AND ps.tablename = c.table_name
      AND ps.attname = c.column_name
WHERE c.table_schema NOT IN ('pg_catalog', 'information_schema')
ORDER BY c.table_schema, c.table_name, c.ordinal_position;

-- ---------------------------------------------------------------------------
-- (선택) 정확한 행수가 필요하면 아래를 추가로 실행해 결과를 함께 전달하세요.
--
-- SELECT relname AS "테이블", n_live_tup AS "행수"
-- FROM pg_stat_user_tables ORDER BY n_live_tup DESC;
