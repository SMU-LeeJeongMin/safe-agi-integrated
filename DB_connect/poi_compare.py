"""POI 비교: Dashboard/assets/poi/pois.csv.gz  vs  safe_db.pois  (SELECT 전용, 수정 없음)

DB 전환 1순위(지도 POI)의 사전 점검. 아래를 확인한다.
  1) 건수, poi_id 중복
  2) 한쪽에만 있는 poi_id 와 그 행 내용 (테스트 POI 990001~990005, 좌표 0 더미 포함 여부 표시)
  3) 양쪽에 있는 poi_id 의 컬럼별 값 일치 여부
  4) DB 행 중 카테고리 코드표(core.poi_ref.CATEGORIES)에 없는 코드

사용 (레포 루트에서)
    python DB_connect/poi_compare.py
    python DB_connect/poi_compare.py --out poi_compare.txt

규칙
  - SELECT 한 번만 실행한다. 엔진은 core/db_source._engine() 재사용 (읽기 전용 옵션).
  - pois 테이블에는 env 컬럼이 없어 env='real' 조건을 걸 수 없다 (참조 테이블).
  - 접속 정보는 출력하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import logging
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (REPO_ROOT, REPO_ROOT / "Dashboard"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

CSV_PATH = REPO_ROOT / "Dashboard" / "assets" / "poi" / "pois.csv.gz"
COLUMNS = ("poi_id", "mountain_id", "poi_name", "cate_cd", "lat", "lon", "altitude_m", "description")
TEST_POI_IDS = {str(n) for n in range(990001, 990006)}  # 11/17 PoC 청계산 테스트 POI
FLOAT_TOL = 1e-6
SAMPLE_LIMIT = 10
ROW_LIMIT = 40


# ---------- 정규화 (CSV 문자열과 DB 타입을 같은 형태로) ----------
def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _num(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    return float(value)


def normalize(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "poi_id": _text(row.get("poi_id")),
        "mountain_id": _text(row.get("mountain_id")),
        "poi_name": _text(row.get("poi_name")),
        "cate_cd": _text(row.get("cate_cd")),
        "lat": _num(row.get("lat")),
        "lon": _num(row.get("lon")),
        "altitude_m": _num(row.get("altitude_m")),
        "description": _text(row.get("description")),
    }


def load_csv(path: Path = CSV_PATH) -> list[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return [normalize(row) for row in csv.DictReader(handle)]


def load_db() -> list[dict[str, Any]]:
    from sqlalchemy import text

    from core.db_source import _engine

    sql = text("SELECT poi_id, mountain_id, poi_name, cate_cd, lat, lon, altitude_m, description "
               "FROM pois ORDER BY poi_id")
    with _engine().connect() as conn:
        return [normalize(dict(row)) for row in conn.execute(sql).mappings().all()]


# ---------- 비교 (순수 함수: 단위 시험 가능) ----------
def same_value(column: str, left: Any, right: Any) -> bool:
    if column in ("lat", "lon", "altitude_m"):
        if left is None or right is None:
            return left is None and right is None
        return abs(left - right) <= FLOAT_TOL
    return left == right


def compare(csv_rows: list[dict[str, Any]], db_rows: list[dict[str, Any]]) -> dict[str, Any]:
    csv_ids = Counter(r["poi_id"] for r in csv_rows)
    db_ids = Counter(r["poi_id"] for r in db_rows)
    csv_map = {r["poi_id"]: r for r in csv_rows}
    db_map = {r["poi_id"]: r for r in db_rows}
    only_csv = sorted(set(csv_map) - set(db_map), key=_sort_key)
    only_db = sorted(set(db_map) - set(csv_map), key=_sort_key)
    common = sorted(set(csv_map) & set(db_map), key=_sort_key)

    mismatch: dict[str, list[tuple[str, Any, Any]]] = {c: [] for c in COLUMNS if c != "poi_id"}
    for pid in common:
        for column in mismatch:
            if not same_value(column, csv_map[pid][column], db_map[pid][column]):
                mismatch[column].append((pid, csv_map[pid][column], db_map[pid][column]))
    return {
        "csv_count": len(csv_rows), "db_count": len(db_rows),
        "csv_dup": {k: v for k, v in csv_ids.items() if v > 1},
        "db_dup": {k: v for k, v in db_ids.items() if v > 1},
        "only_csv": [csv_map[p] for p in only_csv],
        "only_db": [db_map[p] for p in only_db],
        "common": len(common),
        "mismatch": mismatch,
    }


def _sort_key(pid: str):
    return (0, int(pid)) if pid.isdigit() else (1, pid)


def _flags(row: dict[str, Any]) -> str:
    marks = []
    if row["poi_id"] in TEST_POI_IDS:
        marks.append("테스트POI(PoC)")
    if not row["lat"] or not row["lon"]:
        marks.append("좌표0 더미")
    return ", ".join(marks) or "-"


def _row_text(row: dict[str, Any]) -> str:
    desc = row["description"]
    desc = desc[:30] + "…" if len(desc) > 30 else desc
    return (f"poi_id={row['poi_id']} 산={row['mountain_id']} 코드={row['cate_cd']} "
            f"이름={row['poi_name'] or '(없음)'} 위치=({row['lat']}, {row['lon']}) "
            f"고도={row['altitude_m']} 설명={desc or '(없음)'}  [{_flags(row)}]")


def main() -> int:
    parser = argparse.ArgumentParser(description="pois.csv.gz 와 DB pois 비교 (SELECT 전용)")
    parser.add_argument("--out", help="출력을 이 파일에도 저장 (커밋하지 말 것)")
    args = parser.parse_args()

    lines: list[str] = []

    def emit(text: str = "") -> None:
        print(text)
        lines.append(text)

    emit("=" * 62)
    emit("POI 비교: pois.csv.gz  vs  safe_db.pois")
    emit("=" * 62)

    if not CSV_PATH.exists():
        emit(f"[실패] CSV 자산 없음: {CSV_PATH.relative_to(REPO_ROOT)}")
        return 1
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        emit("[실패] python-dotenv 미설치. pip install -r Dashboard/requirements.txt")
        return 1
    missing = [k for k in ("SAFE_DB_HOST", "SAFE_DB_USER", "SAFE_DB_PASSWORD") if not os.environ.get(k)]
    if missing:
        emit("[실패] 접속 정보 누락: " + ", ".join(missing))
        return 1
    logging.getLogger("streamlit").setLevel(logging.ERROR)

    csv_rows = load_csv()
    try:
        db_rows = load_db()
    except Exception as exc:
        message = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        for key in ("SAFE_DB_PASSWORD", "SAFE_DB_USER", "SAFE_DB_HOST"):
            value = os.environ.get(key)
            if value:
                message = message.replace(value, "***")
        emit(f"[실패] DB 조회 오류 ({type(exc).__name__}): {message}")
        return 1

    result = compare(csv_rows, db_rows)
    emit(f"CSV {result['csv_count']:,}행  /  DB {result['db_count']:,}행  "
         f"(차이 {result['db_count'] - result['csv_count']:+,})")
    emit(f"poi_id 중복: CSV {len(result['csv_dup'])}건, DB {len(result['db_dup'])}건")
    emit(f"양쪽에 있는 poi_id: {result['common']:,}건")

    for title, key in (("CSV에만 있는 행", "only_csv"), ("DB에만 있는 행", "only_db")):
        rows = result[key]
        emit("-" * 62)
        emit(f"{title}: {len(rows):,}건")
        for row in rows[:ROW_LIMIT]:
            emit("  " + _row_text(row))
        if len(rows) > ROW_LIMIT:
            emit(f"  ... 외 {len(rows) - ROW_LIMIT:,}건 생략")

    emit("-" * 62)
    emit("공통 poi_id 컬럼별 값 불일치 (좌표, 고도는 오차 1e-6 허용)")
    total = 0
    for column, items in result["mismatch"].items():
        total += len(items)
        emit(f"  {column:<12} {len(items):>6,}건")
        for pid, left, right in items[:SAMPLE_LIMIT]:
            emit(f"      poi_id={pid}  CSV={left!r}  DB={right!r}")
    if total == 0:
        emit("  -> 공통 행은 모든 컬럼이 일치")

    emit("-" * 62)
    try:
        from core import poi_ref
        unknown = Counter(r["cate_cd"] for r in db_rows if r["cate_cd"] not in poi_ref.CATEGORIES)
        emit("DB에서 카테고리 코드표(poi_ref.CATEGORIES)에 없는 코드: "
             + (", ".join(f"{k}({v}건)" for k, v in sorted(unknown.items())) if unknown else "없음"))
    except Exception as exc:
        emit(f"(카테고리 코드표 확인 생략: {type(exc).__name__})")

    emit("=" * 62)
    emit("판정")
    only_db_flags = [_flags(r) for r in result["only_db"]]
    emit(f"  테스트 POI(990001~990005) 포함: DB쪽 {sum('테스트' in f for f in only_db_flags)}건")
    emit(f"  좌표 0 더미 포함: DB쪽 {sum('더미' in f for f in only_db_flags)}건")
    emit(f"  CSV에만 있는 행: {len(result['only_csv'])}건 (0이어야 DB가 상위집합)")

    if args.out:
        Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"저장: {args.out}  (커밋하지 말 것)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
