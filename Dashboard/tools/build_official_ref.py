# 국립공원공단 탐방로 등급제와 코스 참조표의 기하 매칭 전처리
#
# 목적: 코스 난이도(hard4_frac 5분위, C등급 파생값)를 공단 공식 등급제 점수와
#       대조해 외부 준거를 확보. 코스명 매칭이 아니라 선형 매칭이므로
#       아이나비 코스명 부재와 무관하게 동작
#
# 원천: 국립공원공단_국립공원 탐방로 공간데이터 (공공데이터포털, 2017-09-28)
#       구간(국립공원관리번호)별 좌표점 목록과 등급제 점수(난이도 1~5 연속값)
#       점수는 공단 등급제(경사도 0.286, 거리 0.196, 암릉 0.193, 노면 0.169,
#       소요시간 0.154 가중 합산, 2018-10-01 등급제 정보 문서)로 산출된 값
#
# 방법: 코스 폴리라인을 25 m 간격 표본점으로 나누고, 각 표본점에서 50 m 이내
#       최근접 공단 구간 변(edge)을 탐색. 표본점 적중 비율이 커버리지이며
#       커버리지 70% 이상을 매칭 성립으로 봄. 코스의 공식 점수는 적중 표본점이
#       속한 변의 점수를 표본점 수로 가중 평균한 값
#
# 실행: python Dashboard/tools/build_official_ref.py <공단_공간데이터.csv>
# 산출: Dashboard/assets/courses/official_knps.json
# DB 무수정 원칙 유지. 1회 전처리이며 앱은 산출 JSON만 읽음

from __future__ import annotations

import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
COURSE_DIR = REPO_ROOT / "Dashboard" / "assets" / "courses"
OUT_PATH = COURSE_DIR / "official_knps.json"

SAMPLE_M = 25.0      # 코스 표본점 간격
SNAP_M = 50.0        # 매칭 허용 거리
MIN_COVER = 0.70     # 매칭 성립 커버리지 하한
MIN_RATED = 0.50     # 점수 집계 성립에 필요한 평가 구간(점수 0 초과) 비중 하한
EDGE_BREAK_M = 200.0 # 연속 좌표점 사이가 이보다 멀면 별개 선분으로 취급
CELL_M = 100.0       # 최근접 탐색 격자 셀 크기

# 공단 등급제 등급 경계 (탐방로 등급제 정보 문서, 2018-10-01)
# 점수합계 1~1.10 매우쉬움 / ~1.60 쉬움 / ~2.60 보통 / ~3.1 어려움 / 3.1 이상 매우어려움
OFFICIAL_CUTS = (1.10, 1.60, 2.60, 3.10)
OFFICIAL_LABELS = {1: "매우쉬움", 2: "쉬움", 3: "보통", 4: "어려움", 5: "매우어려움"}

# 등거리 원통 투영 기준 위도 (한반도 중부). 50 m 허용 오차 판정에는 충분한 근사
LAT0 = 36.5
M_PER_DEG_LAT = 110_540.0
M_PER_DEG_LON = 111_320.0 * math.cos(math.radians(LAT0))


def to_xy(lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """위경도를 미터 평면 좌표로 변환"""
    return lon * M_PER_DEG_LON, lat * M_PER_DEG_LAT


def load_knps_edges(csv_path: Path):
    """공단 공간데이터에서 변(edge) 목록 구성

    반환: (ax, ay, bx, by, score, name) 배열 묶음.
    변의 점수는 시작 좌표점 행의 난이도를 그대로 씀 (구간 내 점수 변화 허용)
    """
    ax, ay, bx, by, score, names = [], [], [], [], [], []
    groups: dict[str, list[tuple[float, float, float, str]]] = defaultdict(list)
    with open(csv_path, encoding="cp949", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        idx = {name: i for i, name in enumerate(header)}
        i_id = idx["국립공원관리번호"]
        i_lat, i_lon = idx["위도"], idx["경도"]
        i_df = idx["난이도"]
        i_nm = idx["탐방코스(한글)"]
        for row in reader:
            try:
                lat, lon = float(row[i_lat]), float(row[i_lon])
                sc = float(row[i_df])
            except (TypeError, ValueError):
                continue
            groups[row[i_id]].append((lat, lon, sc, row[i_nm].strip()))
    for points in groups.values():
        for (lat1, lon1, sc, nm), (lat2, lon2, _, _) in zip(points, points[1:]):
            x1, y1 = lon1 * M_PER_DEG_LON, lat1 * M_PER_DEG_LAT
            x2, y2 = lon2 * M_PER_DEG_LON, lat2 * M_PER_DEG_LAT
            if (x2 - x1) ** 2 + (y2 - y1) ** 2 > EDGE_BREAK_M ** 2:
                continue
            ax.append(x1); ay.append(y1); bx.append(x2); by.append(y2)
            score.append(sc); names.append(nm)
    return (np.array(ax), np.array(ay), np.array(bx), np.array(by),
            np.array(score), names)


def build_grid(ax, ay, bx, by) -> dict[tuple[int, int], list[int]]:
    """변의 양 끝점이 걸치는 격자 셀에 변 index를 등록"""
    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i in range(len(ax)):
        cells = {
            (int(ax[i] // CELL_M), int(ay[i] // CELL_M)),
            (int(bx[i] // CELL_M), int(by[i] // CELL_M)),
        }
        for cell in cells:
            grid[cell].append(i)
    return grid


def nearest_edge(px, py, grid, ax, ay, bx, by):
    """표본점에서 SNAP_M 이내 최근접 변 index. 없으면 None"""
    cx, cy = int(px // CELL_M), int(py // CELL_M)
    best, best_d2 = None, SNAP_M ** 2
    for gx in (cx - 1, cx, cx + 1):
        for gy in (cy - 1, cy, cy + 1):
            for i in grid.get((gx, gy), ()):
                dx, dy = bx[i] - ax[i], by[i] - ay[i]
                seg2 = dx * dx + dy * dy
                if seg2 <= 1e-9:
                    t = 0.0
                else:
                    t = max(0.0, min(1.0, ((px - ax[i]) * dx + (py - ay[i]) * dy) / seg2))
                qx, qy = ax[i] + t * dx, ay[i] + t * dy
                d2 = (px - qx) ** 2 + (py - qy) ** 2
                if d2 < best_d2:
                    best, best_d2 = i, d2
    return best


def course_samples(lines: dict, index: int) -> tuple[np.ndarray, np.ndarray]:
    """코스 폴리라인을 누적 거리 기준 25 m 간격으로 재표본"""
    off = lines["off"]
    start, end = int(off[index]), int(off[index + 1])
    lat = lines["lat"][start:end]
    lon = lines["lon"][start:end]
    cum = lines["cum_m"][start:end]
    total = float(cum[-1]) if len(cum) else 0.0
    if total <= 0 or len(lat) < 2:
        return lat, lon
    targets = np.arange(0.0, total + SAMPLE_M / 2, SAMPLE_M)
    return np.interp(targets, cum, lat), np.interp(targets, cum, lon)


def spearman(a: list[float], b: list[float]) -> float | None:
    """스피어만 순위 상관 (동점은 평균 순위)"""
    if len(a) < 3:
        return None

    def rank(xs):
        order = sorted(range(len(xs)), key=lambda i: xs[i])
        out = [0.0] * len(xs)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
                j += 1
            for k in range(i, j + 1):
                out[order[k]] = (i + j) / 2 + 1
            i = j + 1
        return out

    ra, rb = rank(a), rank(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    da = math.sqrt(sum((x - ma) ** 2 for x in ra))
    db = math.sqrt(sum((y - mb) ** 2 for y in rb))
    if da == 0 or db == 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(ra, rb)) / (da * db)


def official_grade(score_value: float) -> int:
    """공단 등급제 점수를 5등급으로 변환"""
    return 1 + sum(score_value >= cut for cut in OFFICIAL_CUTS)


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("사용법: python Dashboard/tools/build_official_ref.py <공단_공간데이터.csv>")
    csv_path = Path(sys.argv[1])

    with open(COURSE_DIR / "courses.json", encoding="utf-8") as fh:
        course_data = json.load(fh)
    courses = course_data["courses"]
    lines = np.load(COURSE_DIR / "course_lines.npz")
    lines = {k: lines[k] for k in ("lat", "lon", "cum_m", "off")}

    ax, ay, bx, by, edge_score, edge_name = load_knps_edges(csv_path)
    grid = build_grid(ax, ay, bx, by)
    print(f"공단 탐방로 변 {len(ax):,}개 적재")

    results: dict[str, dict] = {}
    cuts = course_data.get("meta", {}).get("difficulty_cuts") or []
    for index, course in enumerate(courses):
        lat, lon = course_samples(lines, index)
        if len(lat) < 2:
            continue
        px, py = to_xy(lat, lon)
        hits: dict[int, int] = defaultdict(int)
        for x, y in zip(px, py):
            edge = nearest_edge(x, y, grid, ax, ay, bx, by)
            if edge is not None:
                hits[edge] += 1
        n_hit = sum(hits.values())
        coverage = n_hit / len(px)
        if n_hit == 0:
            continue
        # 점수 집계는 평가 구간(점수 0 초과)만 사용
        # 공단 데이터의 난이도 0은 등급제 미평가 구간이며(전체 좌표점의 15.3%)
        # 포함하면 평균이 아래로 끌려 대조가 왜곡됨
        rated = [(edge_score[i], cnt) for i, cnt in hits.items() if edge_score[i] > 0]
        n_rated = sum(cnt for _, cnt in rated)
        rated_frac = n_rated / len(px)
        if n_rated == 0:
            continue
        weighted = sum(s * cnt for s, cnt in rated) / n_rated
        name_weight: dict[str, int] = defaultdict(int)
        for i, cnt in hits.items():
            name_weight[edge_name[i]] += cnt
        top_names = sorted(name_weight, key=name_weight.get, reverse=True)[:2]
        ours = (sum(float(course.get("hard4_frac", 0.0)) > c for c in cuts) + 1) if cuts else None
        results[str(course["course_id"])] = {
            "coverage": round(coverage, 3),
            "rated_frac": round(rated_frac, 3),
            "matched": coverage >= MIN_COVER and rated_frac >= MIN_RATED,
            "official_score": round(float(weighted), 2),
            "official_grade": official_grade(float(weighted)),
            "official_label": OFFICIAL_LABELS[official_grade(float(weighted))],
            "knps_course_names": top_names,
            "our_grade": ours,
        }

    matched = {k: v for k, v in results.items() if v["matched"]}
    corr_score = spearman(
        [v["official_score"] for v in matched.values()],
        [float(next(c for c in courses if str(c["course_id"]) == k)["hard4_frac"])
         for k in matched],
    )
    corr_grade = spearman(
        [v["official_grade"] for v in matched.values()],
        [v["our_grade"] for v in matched.values()],
    )

    payload = {
        "meta": {
            "source": "국립공원공단 국립공원 탐방로 공간데이터 (공공데이터포털, 기준 2017-09-28)",
            "grading": "공단 탐방로 등급제 (경사도 0.286, 거리 0.196, 암릉 0.193, "
                       "노면 0.169, 소요시간 0.154 가중 합산, 2018-10-01 문서)",
            "method": f"코스 폴리라인 {SAMPLE_M:.0f}m 표본점의 {SNAP_M:.0f}m 이내 "
                      f"최근접 공단 구간 매칭. 커버리지 {MIN_COVER:.0%} 이상이고 "
                      f"평가 구간(점수 0 초과)이 {MIN_RATED:.0%} 이상일 때 매칭 성립",
            "official_cuts": list(OFFICIAL_CUTS),
            "matched_count": len(matched),
            "touched_count": len(results),
            "spearman_score_vs_hard4": round(corr_score, 3) if corr_score is not None else None,
            "spearman_grade_vs_grade": round(corr_grade, 3) if corr_grade is not None else None,
        },
        "courses": results,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)

    print(f"공단 권역 접촉 코스 {len(results)}건, 매칭(커버리지 {MIN_COVER:.0%} 이상) {len(matched)}건")
    print(f"스피어만 상관 — 공단 점수 vs hard4_frac: {corr_score}")
    print(f"스피어만 상관 — 공단 등급 vs 우리 등급: {corr_grade}")
    print(f"저장: {OUT_PATH}")


if __name__ == "__main__":
    main()
