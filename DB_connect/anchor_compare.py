"""정박점 3종 대조: 지금 JSON  vs  pois 에서 같은 규칙으로 다시 뽑은 결과 (SELECT 전용, 수정 없음)

대상
    shelter_poi.json    쉼터 (REST_POI_PRIORITY 8종)
    hazard_poi.json     위험 지점 (700910, 700920, 700950, 700940)
    trailhead_poi.json  들머리 100000, 정상 200000
    sighting_poi.json   출몰 700930 (참고. 배포 스냅샷에는 없음)

추출 규칙은 Input/scenario_pipeline 의 생성 함수를 그대로 가져다 쓴다
(build_anchor_poi_db, build_shelter_poi, build_trailhead_poi). 범위는 북한산.

사용 (레포 루트에서)
    python DB_connect/anchor_compare.py --source csv
    python DB_connect/anchor_compare.py --source db
    python DB_connect/anchor_compare.py --source db --out anchor_compare.txt

비교 대상 JSON 은 대시보드와 같은 순서로 고른다
(Input/scenario_pipeline/data_bukhan, data, Dashboard/assets/anchors_bukhan).
--json-dir 로 폴더를 지정할 수 있다. JSON 파일은 읽기만 한다.

종료 코드: 0 = 3종 모두 일치, 2 = 불일치 있음, 1 = 실행 실패
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import logging
import math
import os
import sys
import types
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
PIPELINE = REPO_ROOT / "Input" / "scenario_pipeline"
for _p in (REPO_ROOT, REPO_ROOT / "Dashboard", PIPELINE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
sys.dont_write_bytecode = True  # Input 쪽에 __pycache__ 를 만들지 않음

CSV_PATH = REPO_ROOT / "Dashboard" / "assets" / "poi" / "pois.csv.gz"
JSON_DIRS = (PIPELINE / "data_bukhan", PIPELINE / "data",
             REPO_ROOT / "Dashboard" / "assets" / "anchors_bukhan")
MANIFEST = REPO_ROOT / "Dashboard" / "assets" / "trainset_bukhan" / "dataset_manifest.json"

MOUNTAIN = "북한산"
MOUNTAIN_ID = "1787"  # CSV 에는 산 이름이 없어 코드로 거름. DB 모드에서 이름과 대조함
TEST_POI_IDS = tuple(str(n) for n in range(990001, 990006))
SEED_MOUNTAIN_ID = "MNTN_001"
ROW_LIMIT = 20


# ---------- 원천 읽기 ----------
def _csv_all() -> list[dict[str, Any]]:
    with gzip.open(CSV_PATH, "rt", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _id_key(row: dict[str, Any]):
    return (str(row["cate_cd"]), int(row["poi_id"]))


def rows_from_csv(codes) -> list[dict[str, Any]]:
    """생성 스크립트의 SQL 과 같은 조건, 같은 순서를 CSV 에 적용"""
    out = []
    for r in _csv_all():
        if r["mountain_id"] != MOUNTAIN_ID or r["cate_cd"] not in codes:
            continue
        if r["lat"] == "" or r["lon"] == "":
            continue
        out.append({
            "poi_id": int(r["poi_id"]), "mountain_id": r["mountain_id"],
            "mountain_name": MOUNTAIN, "poi_name": r["poi_name"], "cate_cd": r["cate_cd"],
            "lat": float(r["lat"]), "lon": float(r["lon"]),
            "altitude_m": float(r["altitude_m"]) if r["altitude_m"] != "" else None,
        })
    return sorted(out, key=_id_key)


# ---------- 재추출 ----------
def extract(source: str, conn=None) -> dict[str, Any]:
    if source == "csv":
        # 생성 스크립트가 모듈 상단에서 sqlalchemy.text 를 import 함. CSV 모드는 SQL 을
        # 실행하지 않으므로 미설치 PC 에서는 빈 대체 모듈로 import 만 통과시킴
        try:
            import sqlalchemy  # noqa: F401
        except ImportError:
            stub = types.ModuleType("sqlalchemy")
            stub.text = str
            sys.modules["sqlalchemy"] = stub
    import build_anchor_poi_db as PDB
    import build_shelter_poi as SHB
    import build_trailhead_poi as THB

    hz_codes = list(PDB.HAZARD_CODES)
    th_codes = [THB.TRAILHEAD_CODE, THB.SUMMIT_CODE]

    if source == "db":
        def fetch(codes):
            return PDB.fetch_pois(conn, codes, MOUNTAIN)
        th_rows = THB.fetch(conn, MOUNTAIN)
        hz_rows = fetch(hz_codes)
        sh_rows = fetch(list(SHB.SHELTER_CODES))
        sg_rows = fetch([PDB.SIGHTING_CODE])
    else:
        th_rows = rows_from_csv(th_codes)
        hz_rows = rows_from_csv(hz_codes)
        sh_rows = rows_from_csv(SHB.SHELTER_CODES)
        sg_rows = rows_from_csv([PDB.SIGHTING_CODE])

    hazard = PDB.build_hazard(hz_rows)
    sighting = PDB.build_sighting(sg_rows)

    # 쉼터: 점 1개씩 만들어 원본 poi_id 를 붙인 뒤, 생성 함수와 같은 키로 정렬
    shelter = []
    for r in sh_rows:
        point = SHB.to_points([r])[0]
        shelter.append((str(r["poi_id"]), point))
    shelter.sort(key=lambda t: (t[1]["lat"], t[1]["lon"], t[1]["cate_cd"], t[1]["name"]))

    # 들머리, 정상: build_trailhead_poi.build() 안의 _pt 와 같은 변환
    def trail(code):
        points = []
        for r in th_rows:
            if str(r["cate_cd"]) != code:
                continue
            alt = r["altitude_m"]
            points.append((str(r["poi_id"]), {
                "lat": round(float(r["lat"]), 7), "lon": round(float(r["lon"]), 7),
                "poi_name": str(r["poi_name"] or ""),
                "altitude_m": None if alt is None else round(float(alt), 1),
            }))
        points.sort(key=lambda t: (t[1]["lat"], t[1]["lon"], t[1]["poi_name"]))
        return points

    return {
        "hazard": [(str(h["poi_id"]), h) for h in hazard],
        "shelter": shelter,
        "trailheads": trail(THB.TRAILHEAD_CODE),
        "summits": trail(THB.SUMMIT_CODE),
        "sighting": [(str(s["poi_id"]), s) for s in sighting],
    }


# ---------- JSON 읽기 ----------
def find_json(name: str, json_dir: str | None) -> Path | None:
    for directory in ([Path(json_dir)] if json_dir else JSON_DIRS):
        path = directory / name
        if path.is_file():
            return path
    return None


def load_json(path: Path | None) -> Any:
    if path is None:
        return None
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


# ---------- 비교 ----------
def _name(p: dict[str, Any]) -> str:
    return str(p.get("poi_name", p.get("name", "")))


def _code(p: dict[str, Any]) -> str:
    return str(p.get("cate_cd") or p.get("matched") or "")


def _dist(a: dict[str, Any], b: dict[str, Any]) -> float:
    return math.hypot(a["lat"] - b["lat"], a["lon"] - b["lon"])


def match_points(old: list[dict], new: list[tuple[str, dict]]):
    """JSON 점과 재추출 점을 짝지음. poi_id 가 JSON 에 있으면 ID,
    없으면 (코드, 이름)이 같은 점 중 가장 가까운 것"""
    remaining = list(new)
    pairs, only_json = [], []
    for point in old:
        if "poi_id" in point:
            cands = [i for i, (pid, _) in enumerate(remaining) if pid == str(point["poi_id"])]
        else:
            cands = [i for i, (_, q) in enumerate(remaining)
                     if _code(q) == _code(point) and _name(q) == _name(point)]
        if not cands:
            only_json.append(point)
            continue
        best = min(cands, key=lambda i: _dist(point, remaining[i][1]))
        pid, other = remaining.pop(best)
        pairs.append((pid, point, other))
    return pairs, only_json, remaining


def compare_kind(emit, title: str, old: list[dict], new: list[tuple[str, dict]]) -> int:
    pairs, only_json, only_new = match_points(old, new)
    dlat = [abs(a["lat"] - b["lat"]) for _, a, b in pairs]
    dlon = [abs(a["lon"] - b["lon"]) for _, a, b in pairs]
    moved = sum(1 for x, y in zip(dlat, dlon) if x or y)
    fields: Counter = Counter()
    for _, a, b in pairs:
        for key in set(a) | set(b):
            if a.get(key) != b.get(key):
                fields[key] += 1
    same_order = [p for p in old] == [q for _, q in new]

    emit("-" * 62)
    emit(f"[{title}] JSON {len(old):,}점  /  재추출 {len(new):,}점  /  짝 {len(pairs):,}점")
    emit(f"  좌표 차이: 위도 최대 {max(dlat, default=0):.7f}, 경도 최대 {max(dlon, default=0):.7f}, "
         f"0 이 아닌 점 {moved}개")
    emit("  값이 다른 필드: " + (", ".join(f"{k} {v}건" for k, v in sorted(fields.items())) or "없음"))
    emit(f"  순서까지 동일: {'예' if same_order else '아니오'}")
    for label, items in (("JSON 에만", only_json),
                         ("재추출에만", [{**q, "poi_id": pid} for pid, q in only_new])):
        emit(f"  {label} 있는 점: {len(items)}개")
        for p in items[:ROW_LIMIT]:
            emit(f"      poi_id={p.get('poi_id', '(JSON에 ID 없음)')} 코드={_code(p) or '-'} "
                 f"이름={_name(p) or '(없음)'} 위치=({p['lat']}, {p['lon']})")
        if len(items) > ROW_LIMIT:
            emit(f"      ... 외 {len(items) - ROW_LIMIT}개 생략")
    return len(only_json) + len(only_new) + sum(1 for _, a, b in pairs if a != b)


def check_dashboard_path(emit, source: str, result: dict[str, Any]) -> None:
    """전환 때 쓸 core.poi_ref 가 같은 점을 주는지 (산 코드로 거르는 방식)"""
    from core import poi_ref

    data = poi_ref._load_db() if source == "db" else poi_ref._load_file()
    items = data.get(MOUNTAIN_ID, [])
    emit("-" * 62)
    emit(f"[대시보드 경로] core.poi_ref 산 코드 {MOUNTAIN_ID} 조회와 재추출의 poi_id, 좌표, 이름 대조")
    for kind in ("hazard", "shelter", "trailheads", "summits", "sighting"):
        points = result[kind]
        by_id = {i["poi_id"]: i for i in items}
        bad = [pid for pid, p in points
               if pid not in by_id
               or abs(by_id[pid]["lat"] - p["lat"]) > 1e-6
               or abs(by_id[pid]["lon"] - p["lon"]) > 1e-6
               or (_name(p) and by_id[pid]["name"] != _name(p))]
        emit(f"  {kind:<11} {len(points):>4}점 중 불일치 {len(bad)}점")


def main() -> int:
    parser = argparse.ArgumentParser(description="정박점 JSON 재현 대조 (SELECT 전용)")
    parser.add_argument("--source", choices=("csv", "db"), required=True)
    parser.add_argument("--json-dir", help="비교할 JSON 폴더 (기본: 대시보드와 같은 탐색 순서)")
    parser.add_argument("--out", help="출력을 이 파일에도 저장 (커밋하지 말 것)")
    args = parser.parse_args()
    logging.disable(logging.WARNING)  # streamlit 실행 환경 밖이라는 경고를 숨김

    lines: list[str] = []

    def emit(text: str = "") -> None:
        print(text)
        lines.append(text)

    emit("=" * 62)
    emit(f"정박점 대조: JSON  vs  {'safe_db.pois' if args.source == 'db' else 'pois.csv.gz'} 재추출 "
         f"({MOUNTAIN})")
    emit("=" * 62)

    if args.source == "db":
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except ImportError:
            emit("[실패] python-dotenv 미설치. pip install -r Dashboard/requirements.txt")
            return 1
        missing = [k for k in ("SAFE_DB_HOST", "SAFE_DB_USER", "SAFE_DB_PASSWORD")
                   if not os.environ.get(k)]
        if missing:
            emit("[실패] 접속 정보 누락: " + ", ".join(missing))
            return 1
        try:
            from sqlalchemy import text

            from core.db_source import _engine

            with _engine().connect() as conn:
                ids = [str(r[0]) for r in conn.execute(
                    text("SELECT mountain_id FROM mountains WHERE mountain_name = :n"),
                    {"n": MOUNTAIN})]
                special = conn.execute(text(
                    "SELECT poi_id, mountain_id, cate_cd FROM pois "
                    "WHERE poi_id::text = ANY(:ids) OR mountain_id::text = :seed "
                    "ORDER BY 1"), {"ids": list(TEST_POI_IDS), "seed": SEED_MOUNTAIN_ID}).fetchall()
                result = extract("db", conn)
        except Exception as exc:
            message = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
            for key in ("SAFE_DB_PASSWORD", "SAFE_DB_USER", "SAFE_DB_HOST"):
                value = os.environ.get(key)
                if value:
                    message = message.replace(value, "***")
            emit(f"[실패] DB 조회 오류 ({type(exc).__name__}): {message}")
            return 1
        emit(f"mountains 에서 이름 '{MOUNTAIN}' 인 산 코드: {', '.join(ids) or '없음'} "
             f"(기대: {MOUNTAIN_ID} 하나)")
    else:
        special = [(r["poi_id"], r["mountain_id"], r["cate_cd"]) for r in _csv_all()
                   if r["poi_id"] in TEST_POI_IDS or r["mountain_id"] == SEED_MOUNTAIN_ID]
        result = extract("csv")

    extracted_ids = {pid for kind in result.values() for pid, _ in kind}
    emit(f"원천의 테스트 POI, 시드 행: {len(special)}건"
         + ("" if not special else " -> " + "; ".join(f"{a}(산 {b}, {c})" for a, b, c in special)))
    emit(f"재추출에 섞인 테스트 POI: {len(extracted_ids & set(TEST_POI_IDS))}건, "
         f"좌표 0 더미: {sum(1 for k in result.values() for _, p in k if not p['lat'] or not p['lon'])}건")

    paths = {n: find_json(f"{n}_poi.json", args.json_dir)
             for n in ("hazard", "shelter", "trailhead", "sighting")}
    for name, path in paths.items():
        shown = path.relative_to(REPO_ROOT) if path and path.is_relative_to(REPO_ROOT) else path
        emit(f"  {name + '_poi.json':<20} {shown or '(없음)'}")

    hazard = load_json(paths["hazard"])
    shelter = load_json(paths["shelter"])
    trail = load_json(paths["trailhead"])
    sighting = load_json(paths["sighting"])
    if hazard is None or shelter is None or trail is None:
        emit("[실패] 대조할 JSON 이 없습니다.")
        return 1

    diff = compare_kind(emit, "위험 hazard", hazard, result["hazard"])
    diff += compare_kind(emit, "쉼터 shelter", shelter["points"], result["shelter"])
    diff += compare_kind(emit, "들머리 trailheads", trail["trailheads"], result["trailheads"])
    diff += compare_kind(emit, "정상 summits", trail["summits"], result["summits"])
    if sighting is not None:
        compare_kind(emit, "출몰 sighting (참고)", sighting, result["sighting"])
    else:
        emit("-" * 62)
        species = Counter(str(p["species"] or "종 미상") for _, p in result["sighting"])
        emit(f"[출몰 sighting (참고)] JSON 없음. 재추출 {len(result['sighting'])}점 "
             f"({', '.join(f'{k} {v}' for k, v in species.items())})")

    emit("-" * 62)
    coords = Counter((p["lat"], p["lon"]) for _, p in result["shelter"])
    emit(f"쉼터 중 좌표가 완전히 겹치는 위치: {sum(1 for v in coords.values() if v > 1)}곳")

    # 학습셋을 만들 때 쓴 위험 지점과 같은 내용인지 (순서, 줄바꿈 무관 지문)
    try:
        import dataset_manifest as DM

        recorded = load_json(MANIFEST)["anchors"]["synth"]["hazard_poi.json"]["content_md5"]
        rebuilt = DM._md5_text(json.dumps(
            DM._canon([p for _, p in result["hazard"]]), sort_keys=True, ensure_ascii=False))
        emit(f"학습셋 매니페스트의 위험 지점 지문: JSON {'일치' if DM._content_md5(str(paths['hazard'])) == recorded else '불일치'}, "
             f"재추출 {'일치' if rebuilt == recorded else '불일치'}")
    except Exception as exc:
        emit(f"(매니페스트 지문 확인 생략: {type(exc).__name__})")

    try:
        check_dashboard_path(emit, args.source, result)
    except Exception as exc:
        emit(f"(대시보드 경로 확인 생략: {type(exc).__name__})")

    emit("=" * 62)
    emit(f"판정: 3종 {'모두 일치' if diff == 0 else f'불일치 {diff}건'}")

    if args.out:
        Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"저장: {args.out}  (커밋하지 말 것)")
    return 0 if diff == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
