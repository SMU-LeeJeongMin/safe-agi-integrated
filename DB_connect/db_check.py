"""safe_db 연결 점검 + DB 전환 대상 테이블 현황 (SELECT 전용, 수정 없음)

DB 전환 작업의 1단계 도구. 대시보드와 같은 엔진(core/db_source._engine)을
재사용하므로, 여기서 연결되면 대시보드 실시간 모드도 같은 설정으로 연결된다.

사용 (레포 루트에서)
    python DB_connect/db_check.py                 연결 점검만
    python DB_connect/db_check.py --inventory     + 테이블/컬럼/행 수 현황
    python DB_connect/db_check.py --inventory --out db_inventory.txt

규칙
  - SELECT 만 실행한다. 엔진은 default_transaction_read_only=on 으로 연결된다.
  - env 컬럼이 있는 테이블은 항상 env = 'real' 로 센다.
    shared_feature_minutes / shared_feature_windows 는 feature_version 도 함께 건다.
  - 출력에 접속 정보(호스트, 계정, 비밀번호)를 찍지 않는다. 오류 문구도 가려서 찍는다.
    그래도 출력을 공유하기 전에 한 번 훑어볼 것.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (REPO_ROOT, REPO_ROOT / "Dashboard"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

FEATURE_VERSION = "shared-auto-v3-20260929-poi"
SHARED_FEATURE_TABLES = ("shared_feature_minutes", "shared_feature_windows")
REQUIRED_ENV = ("SAFE_DB_HOST", "SAFE_DB_USER", "SAFE_DB_PASSWORD")
STATEMENT_TIMEOUT_MS = 15000
EXACT_COUNT_LIMIT = 1_000_000  # env 컬럼이 없는 테이블은 추정 행 수가 이보다 작을 때만 정확히 센다

# 전환 대상(문서 "대시보드 DB 전환") -> 대응이 예상되는 테이블 후보
TARGETS = [
    ("세션 신호, 분 단위 라벨 (all_sessions.csv, all_windows_w1.csv)",
     ["hiking_sessions", "activity_samples", "heart_rate_intervals", "spo2_intervals",
      "shared_feature_minutes", "shared_feature_windows"]),
    ("DTO-5 추론 결과 (dto5_sequence.json)", ["inference_results"]),
    ("지도 POI (pois.csv.gz)", ["pois"]),
    ("기준 분포, 사용자 (refdist, 연령대)", ["reference_distributions", "users"]),
    ("등산로 (trail_index.npz 등, 서버 적재 시 교체 가능)", ["trail_nodes", "trail_links"]),
]


def _quote(name: str) -> str:
    """카탈로그에서 읽은 식별자를 안전하게 인용"""
    return '"' + name.replace('"', '""') + '"'


def _mask(message: str) -> str:
    """오류 문구에서 접속 정보 값을 가림"""
    for key in ("SAFE_DB_PASSWORD", "SAFE_DB_USER", "SAFE_DB_HOST"):
        value = os.environ.get(key)
        if value:
            message = message.replace(value, "***")
    return message


def _hint(message: str) -> str:
    lowered = message.lower()
    if "timed out" in lowered or "timeout" in lowered:
        return "서버에 닿지 않음. 이 PC에서 서버로 접근이 허용되는지(방화벽, VPN, 허용 IP) 확인"
    if "password authentication failed" in lowered:
        return "계정 또는 비밀번호 불일치. .env 값을 확인"
    if "pg_hba.conf" in lowered:
        return "서버가 이 PC의 접속을 허용하지 않음. 서버 담당자에게 허용 요청"
    if "refused" in lowered:
        return "해당 주소/포트에서 DB가 응답하지 않음. 주소, 포트 확인"
    if "does not exist" in lowered:
        return "DB 이름 또는 계정이 서버에 없음. SAFE_DB_NAME, SAFE_DB_USER 확인"
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="safe_db 연결 점검 (SELECT 전용)")
    parser.add_argument("--inventory", action="store_true", help="테이블, 컬럼, 행 수 현황까지 출력")
    parser.add_argument("--out", help="출력을 이 파일에도 저장 (커밋하지 말 것)")
    args = parser.parse_args()

    lines: list[str] = []

    def emit(text: str = "") -> None:
        print(text)
        lines.append(text)

    emit("=" * 62)
    emit("safe_db 연결 점검")
    emit("=" * 62)

    # 1) 접속 정보 존재 확인 (값은 찍지 않음)
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        emit("[실패] python-dotenv 미설치. pip install -r Dashboard/requirements.txt")
        return 1
    missing = [key for key in REQUIRED_ENV if not os.environ.get(key)]
    if missing:
        emit("[실패] 접속 정보 누락: " + ", ".join(missing))
        emit("       DB_connect/.env.example 을 레포 루트에 .env 로 복사하고 값을 채울 것")
        return 1
    emit("[확인] SAFE_DB_* 접속 정보가 설정되어 있음 (값은 표시하지 않음)")

    # 2) 엔진 생성: 대시보드와 같은 함수 재사용
    logging.getLogger("streamlit").setLevel(logging.ERROR)
    try:
        from sqlalchemy import text

        from core.db_source import _engine
    except ImportError as exc:
        emit(f"[실패] 패키지 부족: {exc}")
        emit("       pip install -r Dashboard/requirements.txt")
        return 1
    engine = _engine()

    # 3) 연결과 읽기 전용 확인
    try:
        with engine.connect() as conn:
            db_name, read_only, version = conn.execute(text(
                "SELECT current_database(), current_setting('transaction_read_only'), "
                "split_part(version(), ' ', 2)"
            )).one()
    except Exception as exc:
        message = _mask(str(exc)).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        emit(f"[실패] 연결 오류 ({type(exc).__name__}): {message}")
        hint = _hint(message)
        if hint:
            emit(f"       -> {hint}")
        return 1
    emit(f"[성공] 연결됨: DB={db_name}, PostgreSQL {version}")
    emit(f"       읽기 전용 세션: {read_only}  (on 이어야 정상)")

    if not args.inventory:
        emit("-" * 62)
        emit("현황까지 보려면 --inventory 를 붙일 것")
        _save(args.out, lines)
        return 0

    # 4) 테이블 현황
    with engine.connect() as conn:
        estimates = {
            row[0]: int(row[1] or 0)
            for row in conn.execute(text(
                "SELECT relname, n_live_tup FROM pg_stat_user_tables WHERE schemaname = 'public'"
            ))
        }
        columns: dict[str, list[tuple[str, str]]] = {}
        for table, column, dtype in conn.execute(text(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'public' ORDER BY table_name, ordinal_position"
        )):
            columns.setdefault(table, []).append((column, dtype))

    def count(table: str, where: str = "", params: dict | None = None) -> str:
        sql = f"SELECT count(*) FROM {_quote(table)}" + (f" WHERE {where}" if where else "")
        try:
            with engine.connect() as conn:
                conn.exec_driver_sql(f"SET statement_timeout = {STATEMENT_TIMEOUT_MS}")
                return f"{conn.execute(text(sql), params or {}).scalar():,}"
        except Exception as exc:
            return "시간 초과" if "timeout" in str(exc).lower() or "canceling" in str(exc).lower() else "오류"

    emit("=" * 62)
    emit("1. public 테이블 현황")
    emit("   (env 컬럼이 있으면 env='real' 행 수, 없으면 전체 행 수)")
    emit("-" * 62)
    emit(f"{'테이블':<30}{'env 컬럼':<10}{'행 수':>14}")
    real_counts: dict[str, str] = {}
    for table in sorted(columns):
        names = [c for c, _ in columns[table]]
        has_env = "env" in names
        if has_env:
            if table in SHARED_FEATURE_TABLES and "feature_version" in names:
                shown = count(table, "env = 'real' AND feature_version = :v", {"v": FEATURE_VERSION})
                label = shown + " *"
            else:
                shown = count(table, "env = 'real'")
                label = shown
        elif estimates.get(table, 0) < EXACT_COUNT_LIMIT:
            shown = count(table)
            label = shown
        else:
            shown = f"~{estimates.get(table, 0):,}"
            label = shown + " (추정)"
        real_counts[table] = shown
        emit(f"{table:<30}{'있음' if has_env else '없음':<10}{label:>14}")
    emit(f"   * feature_version = '{FEATURE_VERSION}' 조건 포함")

    # 5) 전환 대상 매핑
    emit("=" * 62)
    emit("2. 전환 대상별 테이블 존재 여부")
    emit("-" * 62)
    for title, tables in TARGETS:
        emit(title)
        for table in tables:
            if table in columns:
                emit(f"   있음  {table}  ({real_counts.get(table, '?')}행)")
            else:
                emit(f"   없음  {table}")

    # 6) 대상 테이블 컬럼
    emit("=" * 62)
    emit("3. 대상 테이블 컬럼 (CSV 컬럼과 대조용)")
    emit("-" * 62)
    seen: set[str] = set()
    for _, tables in TARGETS:
        for table in tables:
            if table in columns and table not in seen:
                seen.add(table)
                emit(f"[{table}]")
                emit("   " + ", ".join(name for name, _ in columns[table]))

    _save(args.out, lines)
    return 0


def _save(path: str | None, lines: list[str]) -> None:
    if not path:
        return
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"저장: {path}  (커밋하지 말 것)")


if __name__ == "__main__":
    sys.exit(main())
