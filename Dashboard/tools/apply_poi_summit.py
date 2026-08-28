# POI 정상(cate_cd 200000) 실좌표를 코스 참조표에 반영하는 1회 후처리
#
# 실행
#   python Dashboard/tools/apply_poi_summit.py
#
# 입력
#   Dashboard/assets/poi/poi_summit_entrance.csv   safe_db pois에서 내보낸 정상, 입구 전량
#   Dashboard/assets/courses/courses.json          build_course_ref.py 산출 참조표
#   Dashboard/assets/courses/course_lines.npz      코스 폴리라인
#
# 출력
#   courses.json의 각 코스에 아래 필드를 추가 (기존 필드는 보존)
#     summit_source        "poi" 또는 "approx"
#     poi_summit_name      POI 정상 명칭
#     poi_summit_lat/lon   POI 정상 실좌표
#     poi_summit_alt_m     POI 정상 고도
#     poi_summit_snap_m    코스 선형과의 최단 거리
#     poi_summit_frac      코스 경로상 위치 비율 (0 = 입구, 1 = 도착점)
#
# 채택 규칙
#   산별 POI 정상 중 코스 선형에서 SNAP_M 이내에 붙는 것만 후보로 삼고
#   그 후보 중 고도가 가장 높은 지점을 채택함
#
#   "최고 고도 POI 정상"을 그냥 쓰지 않는 이유
#     POI의 mountain_id가 인접 산줄기 봉우리까지 함께 묶고 있어
#     삼악산(750)의 최고 고도 정상이 북배산 정상(865m)으로 나오는 등
#     별개 산의 봉우리가 섞임. 코스 선형 스냅으로 걸러야 함
#
# 기존 summit_lat, summit_lon, summit_alt_m은 그대로 둠
#   이 값은 등산로망 최고 고도 노드이며 코스의 실제 도착점임
#   목적지가 정상이 아닐 수도 있다는 규격 확인(2026-08-19)에 따라
#   정상과 도착점을 분리해 둘 다 표기하는 구조로 유지함

from __future__ import annotations

import csv
import json
import math
import os
from collections import defaultdict

import numpy as np

BASE = os.path.join("Dashboard", "assets")
POI_CSV = os.path.join(BASE, "poi", "poi_summit_entrance.csv")
COURSE_JSON = os.path.join(BASE, "courses", "courses.json")
LINE_NPZ = os.path.join(BASE, "courses", "course_lines.npz")

SUMMIT_CODE = "200000"
SNAP_M = 150.0        # 코스 선형과 이 거리 이내인 POI 정상만 채택
NEAR_END_FRAC = 0.95  # 이 비율 이상이면 도착점과 사실상 같은 지점으로 봄
R_EARTH_M = 6371008.8


def load_poi_summits(path: str) -> dict[str, list[dict]]:
    """산코드별 POI 정상 목록 적재"""
    result: dict[str, list[dict]] = defaultdict(list)
    with open(path, encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            if row["cate_cd"] != SUMMIT_CODE:
                continue
            # 좌표 0 행(오염 데이터)과 숫자가 아닌 산코드는 제외
            if not str(row["mountain_id"]).isdigit():
                continue
            try:
                lat, lon = float(row["lat"]), float(row["lon"])
                alt = float(row["altitude_m"])
            except (TypeError, ValueError):
                continue
            if lat == 0.0 or lon == 0.0:
                continue
            result[str(row["mountain_id"])].append({
                "name": row["poi_name"].strip(),
                "lat": lat, "lon": lon, "alt_m": alt,
            })
    return result


def snap_to_line(lat: float, lon: float,
                 line_lat: np.ndarray, line_lon: np.ndarray) -> tuple[float, int]:
    """폴리라인 정점 중 최단 거리와 그 정점 index (하버사인 벡터 연산)"""
    la = np.radians(line_lat)
    lo = np.radians(line_lon)
    p = math.radians(lat)
    q = math.radians(lon)
    term = (np.sin((la - p) / 2) ** 2
            + np.cos(p) * np.cos(la) * np.sin((lo - q) / 2) ** 2)
    dist = 2 * R_EARTH_M * np.arcsin(np.sqrt(np.clip(term, 0.0, 1.0)))
    index = int(np.argmin(dist))
    return float(dist[index]), index


def main() -> None:
    with open(COURSE_JSON, encoding="utf-8") as handle:
        data = json.load(handle)
    courses = data["courses"]

    lines = np.load(LINE_NPZ)
    lat_all, lon_all = lines["lat"], lines["lon"]
    cum_all, off = lines["cum_m"], lines["off"]

    summits = load_poi_summits(POI_CSV)

    # 코스 목록 순서가 폴리라인 오프셋 index (course_ref.py와 동일 규약)
    by_mountain: dict[str, list[tuple[int, dict]]] = defaultdict(list)
    for index, course in enumerate(courses):
        by_mountain[str(course["mountain_id"])].append((index, course))

    adopted_mountains = 0
    passthrough = 0
    for mountain_id, entries in by_mountain.items():
        candidates = []
        for poi in summits.get(mountain_id, []):
            best = None
            for index, _ in entries:
                start, end = off[index], off[index + 1]
                dist, point = snap_to_line(
                    poi["lat"], poi["lon"], lat_all[start:end], lon_all[start:end])
                if best is None or dist < best[0]:
                    best = (dist, index, point)
            if best is not None and best[0] <= SNAP_M:
                candidates.append((poi, best))

        if not candidates:
            for _, course in entries:
                course["summit_source"] = "approx"
            continue

        adopted_mountains += 1
        poi, (dist, index, point) = max(candidates, key=lambda item: item[0]["alt_m"])
        start, end = off[index], off[index + 1]
        segment = cum_all[start:end]
        total = float(segment[-1])
        frac = float(segment[point]) / total if total > 0 else 1.0
        if frac < NEAR_END_FRAC:
            passthrough += 1

        for _, course in entries:
            course["summit_source"] = "poi"
            course["poi_summit_name"] = poi["name"]
            course["poi_summit_lat"] = round(poi["lat"], 6)
            course["poi_summit_lon"] = round(poi["lon"], 6)
            course["poi_summit_alt_m"] = int(round(poi["alt_m"]))
            course["poi_summit_snap_m"] = int(round(dist))
            course["poi_summit_frac"] = round(frac, 3)

    meta = data.setdefault("meta", {})
    meta["poi_summit_source"] = "safe_db pois cate_cd=200000 (2026-08-19 내보내기)"
    meta["poi_summit_snap_m"] = SNAP_M
    meta["poi_summit_mountains"] = adopted_mountains
    meta["poi_summit_note"] = (
        "코스 선형 %.0fm 이내에 붙는 POI 정상 중 최고 고도 지점을 채택. "
        "summit_source가 approx인 산은 등산로망 최고 고도 노드 근사 유지"
        % SNAP_M
    )

    with open(COURSE_JSON, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, separators=(",", ":"))

    total_mountains = len(by_mountain)
    print("POI 정상 채택 %d산 / 전체 %d산 (근사 유지 %d산)"
          % (adopted_mountains, total_mountains, total_mountains - adopted_mountains))
    print("정상이 도착점보다 앞에 있는 산 %d개 (경로가 정상을 지나 계속 이어짐)" % passthrough)


if __name__ == "__main__":
    main()
