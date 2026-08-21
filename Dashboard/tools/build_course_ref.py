# DTO-2 산별 JSON + 아이나비 코스 입구 목록 → 대시보드용 코스 참조표 생성 (1회 전처리)
#
# 사용법:
#   python Dashboard/tools/build_course_ref.py <DTO2_JSON_폴더> <오르다AI_100대명산.xlsx>
#
# 입력
#   DTO2_JSON_폴더  아이나비 DTO-2 배포본 (산별 JSON 120개, links/nodes 포함)
#   xlsx            오르다AI 100대명산 목록 (산코드, 산이름, 코스, 입구_lon, 입구_lat, 주소)
#
# 출력: Dashboard/assets/courses/
#   courses.json      코스별 규격 지표 (course_id, distance_m, est_min, difficulty 등)
#   course_lines.npz  코스별 폴리라인과 고도 프로파일 (lat, lon, alt, cum_m, off)
#
# 처리 절차
#   ① xlsx 입구 좌표를 DTO-2 노드에 최근접 매칭 (입구 노드 확정)
#   ② 입구 노드가 속한 연결 성분에서 최고 고도 노드를 정상 노드로 지정
#   ③ 입구 → 정상 최단 경로 탐색 (다익스트라, 가중치 length_m)
#   ④ 경로 링크에서 거리, 누적 상승, 평균 경사, 난이도, 인기도 산출
#
# 주의
#   코스 명칭은 아이나비 미제공 항목이라 "<산이름> N번 코스"로 생성하고
#   xlsx의 출발지 주소를 부제로 함께 보관 (실제 명칭 확보 시 name 필드만 교체)
#   DTO-2 또는 코스 목록이 갱신되면 이 스크립트를 다시 실행해 참조표만 교체

from __future__ import annotations

import glob
import heapq
import json
import math
import os
import sys
from collections import defaultdict

import numpy as np

OUT_DIR = os.path.join("Dashboard", "assets", "courses")

LINE_STEP_M = 25.0        # 폴리라인 축약 간격
ENTRANCE_SNAP_M = 2500.0  # 입구 좌표와 등산로 진입 노드 허용 거리
                          # (입구 좌표는 주차장, 들머리 기준이라 등산로 시작점과 수백 m 벌어짐)
MIN_COURSE_M = 400.0      # 이보다 짧은 경로는 코스로 인정하지 않음
R_EARTH_M = 6371008.8


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """두 좌표 사이 거리(m)"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH_M * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def thin_polyline(points: list[tuple[float, float, float]],
                  min_m: float = LINE_STEP_M) -> list[tuple[float, float, float]]:
    """(lat, lon, alt) 목록을 약 min_m 간격으로 솎아냄 (양 끝점 보존)"""
    if len(points) <= 2:
        return points
    keep = [points[0]]
    for point in points[1:-1]:
        prev = keep[-1]
        if haversine_m(prev[0], prev[1], point[0], point[1]) >= min_m:
            keep.append(point)
    keep.append(points[-1])
    return keep


def load_course_entrances(xlsx_path: str) -> dict[str, list[dict]]:
    """xlsx에서 산코드별 코스 입구 목록 적재.

    반환: {산코드: [{"course_no", "lon", "lat", "address"}]}
    산코드, 산이름 칸은 산의 첫 행에만 채워진 병합 서식이라 아래로 전파해서 읽음
    """
    import openpyxl

    workbook = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    sheet = workbook[workbook.sheetnames[0]]
    rows = list(sheet.iter_rows(values_only=True))
    header = [str(cell or "").strip() for cell in rows[0]]
    col = {name: idx for idx, name in enumerate(header)}

    entrances: dict[str, list[dict]] = defaultdict(list)
    current_code = ""
    for row in rows[1:]:
        code = str(row[col["산코드"]] or "").strip()
        if code:
            current_code = code
        course = str(row[col["코스"]] or "").strip()
        if not course or not current_code:
            continue
        lon, lat = row[col["입구_lon"]], row[col["입구_lat"]]
        if lon is None or lat is None:
            continue
        entrances[current_code].append({
            "course_no": course.split("-")[-1],
            "raw_course": course,
            "lon": float(lon),
            "lat": float(lat),
            "address": str(row[col["출발지 기준 주소"]] or "").strip(),
        })
    return entrances


def build_graph(links: list[dict]) -> tuple[dict, dict]:
    """링크 목록에서 인접 리스트와 링크 참조표를 생성.

    반환: (adjacency, link_by_pair)
      adjacency: {node_id: [(이웃 node_id, length_m, link_index)]}
    """
    adjacency: dict[str, list[tuple[str, float, int]]] = defaultdict(list)
    for index, link in enumerate(links):
        start, end = str(link.get("start_node")), str(link.get("end_node"))
        length = float(link.get("length_m") or 0.0)
        if not start or not end or length <= 0:
            continue
        adjacency[start].append((end, length, index))
        adjacency[end].append((start, length, index))
    return adjacency, {}


def largest_component(adjacency: dict) -> set[str]:
    """등산로 그래프에서 가장 큰 연결 성분의 노드 집합.

    입구 좌표를 단순 최근접 노드에 붙이면 주차장 주변 짧은 지선(고립 성분)에
    걸려 300m 코스가 나오는 사례가 있어, 산의 주 등산로망(최대 성분)으로 한정
    """
    seen: set[str] = set()
    best: set[str] = set()
    for start in adjacency:
        if start in seen:
            continue
        component = {start}
        queue = [start]
        while queue:
            node = queue.pop()
            for neighbor, _length, _index in adjacency.get(node, ()):
                if neighbor not in component:
                    component.add(neighbor)
                    queue.append(neighbor)
        seen |= component
        if len(component) > len(best):
            best = component
    return best


def shortest_path(adjacency: dict, source: str, target: str) -> list[int] | None:
    """source에서 target까지 최단 경로의 링크 index 목록 (다익스트라)"""
    dist = {source: 0.0}
    prev: dict[str, tuple[str, int]] = {}
    heap = [(0.0, source)]
    visited: set[str] = set()
    while heap:
        cost, node = heapq.heappop(heap)
        if node in visited:
            continue
        visited.add(node)
        if node == target:
            break
        for neighbor, length, index in adjacency.get(node, ()):
            new_cost = cost + length
            if new_cost < dist.get(neighbor, math.inf):
                dist[neighbor] = new_cost
                prev[neighbor] = (node, index)
                heapq.heappush(heap, (new_cost, neighbor))
    if target not in prev and target != source:
        return None
    path: list[int] = []
    cursor = target
    while cursor != source:
        parent, index = prev[cursor]
        path.append(index)
        cursor = parent
    path.reverse()
    return path


def path_geometry(links: list[dict], nodes: dict, path: list[int],
                  start_node: str) -> list[tuple[float, float, float]]:
    """경로 링크의 geometry를 진행 방향으로 이어붙임 (lat, lon, alt)"""
    points: list[tuple[float, float, float]] = []
    cursor = start_node
    for index in path:
        link = links[index]
        geometry = link.get("geometry") or []
        if not geometry:
            cursor = str(link.get("end_node")) if cursor == str(link.get("start_node")) else str(link.get("start_node"))
            continue
        segment = [(float(p["lat"]), float(p["lon"]), float(p.get("altitude_m") or 0.0)) for p in geometry]
        # geometry는 start_node → end_node 방향이라 역방향 통과 시 뒤집어 붙임
        if cursor == str(link.get("end_node")):
            segment.reverse()
            cursor = str(link.get("start_node"))
        else:
            cursor = str(link.get("end_node"))
        if points and segment and points[-1][:2] == segment[0][:2]:
            segment = segment[1:]
        points.extend(segment)
    return points


def summarize_path(links: list[dict], path: list[int],
                   geometry: list[tuple[float, float, float]]) -> dict:
    """경로 링크와 좌표열에서 코스 지표 산출"""
    total_m = sum(float(links[i].get("length_m") or 0.0) for i in path)
    total_m = max(total_m, 1.0)

    def weighted(field: str, default: float = 0.0, absolute: bool = False) -> float:
        numerator = 0.0
        for i in path:
            length = float(links[i].get("length_m") or 0.0)
            try:
                value = float(links[i].get(field) if links[i].get(field) is not None else default)
            except (TypeError, ValueError):
                value = default
            numerator += (abs(value) if absolute else value) * length
        return numerator / total_m

    def length_share(min_difficulty: float) -> float:
        """난이도가 기준 이상인 링크가 코스 전체 길이에서 차지하는 비중"""
        hard_m = 0.0
        for i in path:
            try:
                value = float(links[i].get("difficulty") or 0.0)
            except (TypeError, ValueError):
                continue
            if value >= min_difficulty:
                hard_m += float(links[i].get("length_m") or 0.0)
        return hard_m / total_m

    # 누적 상승: 고도 증가분만 합산 (측정 잡음 완화를 위해 1m 미만 변화는 무시)
    ascent_m = 0.0
    for prev, cur in zip(geometry, geometry[1:]):
        delta = cur[2] - prev[2]
        if delta >= 1.0:
            ascent_m += delta

    return {
        "distance_m": int(round(total_m)),
        "ascent_m": int(round(ascent_m)),
        # DTO-2 slope_deg는 링크 진행 방향(start→end) 기준 부호를 가지므로
        # 역방향 통과 시 상쇄됨. 지형 급경사 정도만 보려면 절대값 가중 평균이 맞음
        # (오르내림 방향은 ascent_m이 별도로 담당)
        "slope_deg_mean": round(weighted("slope_deg", absolute=True), 2),
        "difficulty_raw": round(weighted("difficulty", 2.0), 2),
        # 험한 구간 비중 (선호 난이도 대조의 실제 입력값)
        #   difficulty_raw(길이 가중 평균)는 링크 수백 개를 평균하면서 분산이
        #   사라져 399코스가 정수 4종(2,3,4,5)으로 붕괴함. 반대로 상위 분위수나
        #   최댓값은 모든 산이 난이도 5 구간을 하나씩 갖고 있어 전부 5로 포화됨.
        #   "험한 구간이 코스 길이의 몇 할인가"로 보면 0.00~1.00에 360종이 남아
        #   선호 난이도 대조가 실제로 순위를 움직임 (측정 2026-08-21)
        "hard4_frac": round(length_share(4.0), 4),
        "hard5_frac": round(length_share(5.0), 4),
        "popular_mean": round(weighted("popular"), 1),
        "link_count": len(path),
    }


def difficulty_cuts(courses: list[dict]) -> list[float]:
    """hard4_frac 5분위 경계 4개 (표기 난이도 1~5 배정 기준)

    절대 컷을 손으로 정하지 않고 참조표 자체의 분위로 잡음. DTO-2가 갱신되면
    이 스크립트를 다시 돌리는 것만으로 컷도 함께 따라감
    """
    values = sorted(float(c.get("hard4_frac") or 0.0) for c in courses)
    if len(values) < 5:
        return [0.305, 0.404, 0.516, 0.641]

    def quantile(p: float) -> float:
        position = p * (len(values) - 1)
        low = int(math.floor(position))
        high = min(low + 1, len(values) - 1)
        weight = position - low
        return values[low] * (1.0 - weight) + values[high] * weight

    return [round(quantile(p), 4) for p in (0.20, 0.40, 0.60, 0.80)]


def build(src_dir: str, xlsx_path: str) -> None:
    files = sorted(glob.glob(os.path.join(src_dir, "*.json")))
    if not files:
        raise SystemExit(f"DTO-2 JSON을 찾을 수 없음: {src_dir}")
    entrances_by_code = load_course_entrances(xlsx_path)
    os.makedirs(OUT_DIR, exist_ok=True)

    courses: list[dict] = []
    line_lat: list[float] = []
    line_lon: list[float] = []
    line_alt: list[float] = []
    line_cum: list[float] = []
    line_off: list[int] = [0]
    skipped: list[str] = []

    for path_json in files:
        # DTO-2 배포본은 UTF-8 BOM 포함이라 utf-8-sig로 읽음
        with open(path_json, encoding="utf-8-sig") as fh:
            data = json.load(fh)
        raw_id = str(data.get("mountain_id") or "")
        mountain_id = raw_id.split("_")[-1] if "_" in raw_id else raw_id
        mountain_name = data.get("mountain_name") or raw_id
        links = data.get("links") or []
        nodes = {str(n["node_id"]): n for n in (data.get("nodes") or [])}
        if not links or not nodes:
            continue

        adjacency, _ = build_graph(links)
        # 주 등산로망(최대 연결 성분)으로 한정해 진입 노드와 정상 노드를 잡음
        #
        # sorted 필수 — largest_component()는 문자열 집합을 돌려주고 파이썬 문자열
        # 해시는 실행마다 무작위화되므로, 정렬하지 않으면 아래 max()와 최근접 탐색의
        # 동점 처리가 실행마다 달라진다. 같은 입력으로 두 번 돌렸을 때 코스 36건의
        # 거리와 난이도가 바뀌는 것을 확인함 (2026-08-21)
        main_nodes = sorted(nid for nid in largest_component(adjacency) if nid in nodes)
        if len(main_nodes) < 2:
            continue
        # ② 정상 노드: 주 등산로망 최고 고도 노드 (산별 1회 산출)
        summit_node = max(main_nodes, key=lambda nid: float(nodes[nid].get("altitude_m") or 0.0))

        for entrance in entrances_by_code.get(mountain_id, []):
            label = f"{mountain_name} {entrance['raw_course']}"
            # ① 입구 좌표 최근접 진입 노드 (주 등산로망 내)
            best_node, best_dist = None, math.inf
            for node_id in main_nodes:
                node = nodes[node_id]
                d = haversine_m(entrance["lat"], entrance["lon"], node["lat"], node["lon"])
                if d < best_dist:
                    best_node, best_dist = node_id, d
            if best_node is None or best_dist > ENTRANCE_SNAP_M:
                skipped.append(f"{label} (진입 노드 {best_dist:,.0f}m)")
                continue
            if best_node == summit_node:
                skipped.append(f"{label} (진입 노드가 정상과 동일)")
                continue

            # ③ 최단 경로 탐색
            link_path = shortest_path(adjacency, best_node, summit_node)
            if not link_path:
                skipped.append(f"{label} (경로 없음)")
                continue

            geometry = path_geometry(links, nodes, link_path, best_node)
            if len(geometry) < 2:
                skipped.append(f"{label} (좌표열 부족)")
                continue
            metrics = summarize_path(links, link_path, geometry)
            if metrics["distance_m"] < MIN_COURSE_M:
                skipped.append(f"{label} ({metrics['distance_m']}m 단거리)")
                continue

            thinned = thin_polyline(geometry)
            cumulative = 0.0
            for idx, point in enumerate(thinned):
                if idx:
                    cumulative += haversine_m(thinned[idx - 1][0], thinned[idx - 1][1], point[0], point[1])
                line_lat.append(point[0])
                line_lon.append(point[1])
                line_alt.append(point[2])
                line_cum.append(cumulative)
            line_off.append(len(line_lat))

            summit = nodes[summit_node]
            courses.append({
                # course_id: 아이나비 코스 코드 원형 유지 (DTO-2, DTO-4 동일 코드 사용 원칙)
                "course_id": entrance["raw_course"],
                "mountain_id": mountain_id,
                "mountain_name": mountain_name,
                # 코스 명칭 미제공 항목. 아이나비 확보 시 이 필드만 교체
                "name": f"{mountain_name} {entrance['course_no']}번 코스",
                "entrance_address": entrance["address"],
                "entrance_lat": round(float(nodes[best_node]["lat"]), 6),
                "entrance_lon": round(float(nodes[best_node]["lon"]), 6),
                "entrance_alt_m": int(round(float(nodes[best_node].get("altitude_m") or 0.0))),
                "entrance_snap_m": int(round(best_dist)),
                "summit_lat": round(float(summit["lat"]), 6),
                "summit_lon": round(float(summit["lon"]), 6),
                "summit_alt_m": int(round(float(summit.get("altitude_m") or 0.0))),
                **metrics,
            })

    # 인기도 정규화 기준: 전체 코스 popular_mean의 5, 95 분위 (극단값 영향 차단)
    populars = np.asarray([c["popular_mean"] for c in courses], dtype=np.float64)
    p_low, p_high = (float(np.percentile(populars, 5)), float(np.percentile(populars, 95))) if len(populars) else (0.0, 1.0)

    meta = {
        "source": "DTO-2 산별 JSON + 아이나비 100대 명산 코스 입구 목록",
        "course_count": len(courses),
        "mountain_count": len({c["mountain_id"] for c in courses}),
        "popular_p05": round(p_low, 1),
        "popular_p95": round(p_high, 1),
        "difficulty_basis": "hard4_frac",
        "difficulty_cuts": difficulty_cuts(courses),
        "difficulty_note": (
            "표기 난이도 1~5는 난이도 4 이상 구간의 길이 비중(hard4_frac)을 "
            "전체 코스 5분위로 나눈 값. DTO-2 링크 난이도의 길이 가중 평균은 "
            "코스 간 분산이 사라져 대조 입력으로 쓰지 않음"
        ),
        "note": "코스 명칭은 아이나비 미제공 항목이라 생성값. 정상 노드는 연결 성분 최고 고도 노드 근사",
    }
    with open(os.path.join(OUT_DIR, "courses.json"), "w", encoding="utf-8") as fh:
        json.dump({"meta": meta, "courses": courses}, fh, ensure_ascii=False, indent=1)
    np.savez_compressed(
        os.path.join(OUT_DIR, "course_lines.npz"),
        lat=np.asarray(line_lat, dtype=np.float32),
        lon=np.asarray(line_lon, dtype=np.float32),
        alt=np.asarray(line_alt, dtype=np.float32),
        cum_m=np.asarray(line_cum, dtype=np.float32),
        off=np.asarray(line_off, dtype=np.int32),
    )
    print(
        f"산 {meta['mountain_count']}개, 코스 {len(courses)}건 "
        f"({len(line_lat):,}점) → {OUT_DIR}"
    )
    if skipped:
        print(f"제외 {len(skipped)}건:")
        for item in skipped[:20]:
            print(f"  - {item}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(
            "사용법: python Dashboard/tools/build_course_ref.py <DTO2_JSON_폴더> <오르다AI_100대명산.xlsx>"
        )
    build(sys.argv[1], sys.argv[2])
