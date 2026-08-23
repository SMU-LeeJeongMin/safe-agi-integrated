"""
db_probe — safe_db 스키마 조사 (read-only)
=====================================================================
목적: 정박점 추출 쿼리를 **추측으로 쓰지 않기 위해** 실 DB 의 테이블·컬럼·행수를
      먼저 확정한다. anchor_kit 원칙 1("스키마를 추측하지 않는다")의 DB 판이다.

안전 설계
  - SELECT 만 발행하고, 커넥션마다 default_transaction_read_only=on 을 강제한다
    (db_adapter.make_engine 과 동일 경로).
  - 접속정보는 .env 에서만 읽는다. CLI 인자로 비밀번호를 받지 않는다
    (셸 히스토리 노출 방지).
  - 개인정보 후보 컬럼(name/phone/email/addr/uuid/token/birth …)은 **표본값을
    아예 읽지 않는다.** 그 외 컬럼도 고유값 40개 이하일 때만 목록을 담는다
    (범주 코드값 확인용 — 자유서술·좌표는 담기지 않는다).

사용
  python db_probe.py                      # 전체 스키마 → db_schema_probe.{json,md}
  python db_probe.py --like trail          # 이름에 trail 이 들어간 테이블만
  python db_probe.py --schema public --out ./probe_out
  python db_probe.py --no-values           # 범주 표본값까지 생략 (최소 정보)

출력
  db_schema_probe.json   기계 판독용 (테이블 → 컬럼 → 타입/널률/고유수/표본)
  db_schema_probe.md     사람 판독용 요약표
이 두 파일만 전달하면 추출 쿼리를 확정할 수 있다. 원천 데이터는 담기지 않는다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_DBA = os.path.abspath(os.path.join(_HERE, "..", "F1", "data_adapters"))
for _p in (_HERE, _DBA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sqlalchemy import text  # noqa: E402

# 표본값을 절대 읽지 않는 컬럼명 패턴 (개인정보·자격증명·자유서술 후보)
PII_PAT = re.compile(
    r"(name|phone|tel|mobile|email|mail|addr|address|zip|birth|ssn|jumin|"
    r"passwd|password|pwd|token|secret|key|uuid|device|imei|memo|note|"
    r"comment|desc|content|text|url|photo|image|file)",
    re.I)
MAX_DISTINCT_FOR_VALUES = 40   # 이 이하일 때만 범주 목록을 담는다
SAMPLE_ROWS = 20_000           # 널률·고유수 추정 표본 (전수 스캔 방지)


def _make_engine():
    """db_adapter.make_engine 을 그대로 쓴다 (접속 규약 단일 출처)."""
    try:
        from db_adapter import make_engine
    except Exception:
        # data_adapters 가 features 를 import 하는 경로에서 실패할 수 있어 최소 재현
        from dotenv import load_dotenv
        from sqlalchemy import create_engine
        load_dotenv()
        host = os.environ.get("SAFE_DB_HOST")
        port = os.environ.get("SAFE_DB_PORT", "5432")
        db = os.environ.get("SAFE_DB_NAME", "safe_db")
        user = os.environ.get("SAFE_DB_USER")
        pw = os.environ.get("SAFE_DB_PASSWORD")
        if not all([host, user, pw]):
            raise RuntimeError(
                "DB 접속정보 없음. 프로젝트 루트 .env 에 "
                "SAFE_DB_HOST / SAFE_DB_USER / SAFE_DB_PASSWORD 를 설정하세요.")
        return create_engine(
            f"postgresql+psycopg2://{user}:{pw}@{host}:{port}/{db}",
            connect_args={"options": "-c default_transaction_read_only=on"})
    return make_engine()


def list_tables(conn, schema: str, like: str | None):
    q = """
        SELECT table_schema, table_name, table_type
        FROM information_schema.tables
        WHERE table_schema = :sch
    """
    if like:
        q += " AND table_name ILIKE :lk"
    q += " ORDER BY table_name"
    p = {"sch": schema}
    if like:
        p["lk"] = f"%{like}%"
    return [dict(r._mapping) for r in conn.execute(text(q), p)]


def list_columns(conn, schema: str, table: str):
    q = """
        SELECT column_name, data_type, is_nullable, character_maximum_length,
               numeric_precision, numeric_scale, ordinal_position
        FROM information_schema.columns
        WHERE table_schema = :sch AND table_name = :tbl
        ORDER BY ordinal_position
    """
    return [dict(r._mapping) for r in conn.execute(text(q), {"sch": schema, "tbl": table})]


def row_count(conn, schema: str, table: str) -> int | None:
    try:
        return int(conn.execute(
            text(f'SELECT count(*) FROM "{schema}"."{table}"')).scalar())
    except Exception:
        return None


def col_stats(conn, schema: str, table: str, col: str, want_values: bool):
    """널률·고유수·(저카디널리티 범주만) 값 목록. 표본 상한으로 전수 스캔 회피."""
    out = {}
    try:
        row = conn.execute(text(f'''
            SELECT count(*) AS n,
                   count("{col}") AS n_nonnull,
                   count(DISTINCT "{col}") AS n_distinct
            FROM (SELECT "{col}" FROM "{schema}"."{table}" LIMIT {SAMPLE_ROWS}) t
        ''')).one()._mapping
        n = int(row["n"])
        out["sampled"] = n
        out["null_rate"] = round(1.0 - (int(row["n_nonnull"]) / n), 4) if n else None
        out["n_distinct"] = int(row["n_distinct"])
    except Exception as e:
        out["error"] = str(e)[:120]
        return out

    if not want_values:
        return out
    if PII_PAT.search(col):
        out["values"] = "[생략: 개인정보 후보 컬럼]"
        return out
    if out.get("n_distinct") is None or out["n_distinct"] > MAX_DISTINCT_FOR_VALUES:
        return out
    try:
        vals = conn.execute(text(f'''
            SELECT DISTINCT "{col}"::text AS v
            FROM (SELECT "{col}" FROM "{schema}"."{table}" LIMIT {SAMPLE_ROWS}) t
            WHERE "{col}" IS NOT NULL
            ORDER BY 1 LIMIT {MAX_DISTINCT_FOR_VALUES}
        ''')).scalars().all()
        out["values"] = [str(v)[:60] for v in vals]
    except Exception as e:
        out["values_error"] = str(e)[:120]
    return out


def probe(schema="public", like=None, want_values=True):
    eng = _make_engine()
    rep = {"schema": schema, "filter_like": like, "tables": []}
    with eng.connect() as conn:
        ver = conn.execute(text("SELECT version()")).scalar()
        rep["server_version"] = str(ver)[:80]
        for t in list_tables(conn, schema, like):
            tbl = t["table_name"]
            entry = {"table": tbl, "type": t["table_type"],
                     "rows": row_count(conn, schema, tbl), "columns": []}
            for c in list_columns(conn, schema, tbl):
                st = col_stats(conn, schema, tbl, c["column_name"], want_values)
                entry["columns"].append({
                    "name": c["column_name"], "type": c["data_type"],
                    "nullable": c["is_nullable"], **st})
            rep["tables"].append(entry)
    return rep


def to_md(rep: dict) -> str:
    L = [f"# safe_db 스키마 조사 (schema={rep['schema']})", "",
         f"- 서버: `{rep.get('server_version','?')}`",
         f"- 테이블 {len(rep['tables'])}개",
         f"- 필터: {rep.get('filter_like') or '(전체)'}", ""]
    L.append("## 테이블 요약\n")
    L.append("| 테이블 | 행수 | 컬럼수 |")
    L.append("|---|---:|---:|")
    for t in rep["tables"]:
        L.append(f"| `{t['table']}` | {t['rows'] if t['rows'] is not None else '?'} "
                 f"| {len(t['columns'])} |")
    L.append("")
    for t in rep["tables"]:
        L.append(f"## `{t['table']}`  ({t['rows']}행)\n")
        L.append("| 컬럼 | 타입 | 널률 | 고유 | 값 |")
        L.append("|---|---|---:|---:|---|")
        for c in t["columns"]:
            v = c.get("values", "")
            if isinstance(v, list):
                v = ", ".join(v[:12]) + (" …" if len(c["values"]) > 12 else "")
            nr = c.get("null_rate")
            L.append(f"| `{c['name']}` | {c['type']} | "
                     f"{'' if nr is None else f'{nr:.1%}'} | "
                     f"{c.get('n_distinct','')} | {v} |")
        L.append("")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="safe_db 스키마 조사 (read-only)")
    ap.add_argument("--schema", default="public")
    ap.add_argument("--like", default=None, help="테이블명 부분일치 필터")
    ap.add_argument("--out", default=".", help="출력 폴더")
    ap.add_argument("--no-values", action="store_true",
                    help="범주 표본값도 생략 (최소 정보만)")
    a = ap.parse_args(argv)

    rep = probe(a.schema, a.like, want_values=not a.no_values)
    os.makedirs(a.out, exist_ok=True)
    pj = os.path.join(a.out, "db_schema_probe.json")
    pm = os.path.join(a.out, "db_schema_probe.md")
    with open(pj, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    with open(pm, "w", encoding="utf-8") as f:
        f.write(to_md(rep))
    print(f"테이블 {len(rep['tables'])}개 조사 완료")
    print(f"  {pj}")
    print(f"  {pm}")
    print("\n이 두 파일을 전달하면 추출 쿼리를 확정할 수 있습니다. "
          "원천 데이터·개인정보는 담기지 않습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
