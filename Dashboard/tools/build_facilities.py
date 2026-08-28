# 국립공원공단 탐방로 시설(계단, 교량) 좌표 전처리
# 공단 시설 CSV 두 개를 지도 표기용 경량 asset으로 변환
# 실행: python Dashboard/tools/build_facilities.py <계단.csv> <교량.csv>
# 산출: Dashboard/assets/poi/facilities.csv.gz (kind, name, lat, lon, length_m)
# 커버리지는 국립공원 권역 한정 (공단 자료 특성). DB 무수정 원칙 유지

from __future__ import annotations

import csv
import gzip
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_PATH = REPO_ROOT / "Dashboard" / "assets" / "poi" / "facilities.csv.gz"

# 대한민국 위경도 유효 범위 (좌표 오기재 행 제외)
LAT_RANGE = (33.0, 39.5)
LON_RANGE = (124.5, 132.0)


def load(path: Path, kind: str) -> list[tuple[str, str, float, float, float]]:
    rows: list[tuple[str, str, float, float, float]] = []
    with open(path, encoding="cp949", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        idx = {name: i for i, name in enumerate(header)}
        for row in reader:
            try:
                lon = float(row[idx["X좌표"]])
                lat = float(row[idx["Y좌표"]])
            except (TypeError, ValueError, KeyError, IndexError):
                continue
            if not (LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]):
                continue
            try:
                length = float(row[idx["구축물길이"]] or 0)
            except (TypeError, ValueError):
                length = 0.0
            name = row[idx["시설물명칭"]].strip() if "시설물명칭" in idx else kind
            rows.append((kind, name or kind, round(lat, 7), round(lon, 7), round(length, 1)))
    return rows


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("사용법: python Dashboard/tools/build_facilities.py <계단.csv> <교량.csv>")
    rows = load(Path(sys.argv[1]), "계단") + load(Path(sys.argv[2]), "교량")
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT_PATH, "wt", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["kind", "name", "lat", "lon", "length_m"])
        writer.writerows(rows)
    stairs = sum(1 for r in rows if r[0] == "계단")
    print(f"계단 {stairs}건, 교량 {len(rows) - stairs}건 저장: {OUT_PATH}")


if __name__ == "__main__":
    main()
