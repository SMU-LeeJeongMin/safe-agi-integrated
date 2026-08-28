# DTO-2 산별 JSON → 대시보드용 경량 등산로 참조표 생성 (1회 전처리 스크립트)
#
# 사용법:
#   python Dashboard/tools/build_trail_ref.py <DTO2_JSON_폴더>
#
# 입력: 아이나비 DTO-2 배포본(산별 JSON 120개, 각 파일에 links/nodes 포함)
# 출력: Dashboard/assets/trails/
#   trail_index.npz  최근접 판정용 지점 격자 (약 100m 축약, lat/lon/mid)
#   trail_lines.npz  지도 표시용 링크 폴리라인 (약 25m 간격 축약, 좌표열 + 오프셋 + mid)
#   mountains.json   mid → {name, mountain_id, raw_id}
#
# DTO-2가 갱신되면 이 스크립트를 다시 실행해 참조표만 교체.
# 서버 trail_nodes, trail_links에 실적재되면 monitor/trail_ref.py의 조회 대상만 DB로 교체 가능.

from __future__ import annotations

import glob
import json
import math
import os
import sys

import numpy as np

OUT_DIR = os.path.join("Dashboard", "assets", "trails")

GRID_DIGITS = 3      # 판정용 격자 자릿수 (약 100m)
LINE_STEP_M = 25.0   # 표시용 폴리라인 축약 간격


def thin_polyline(geom: list[dict], min_m: float = LINE_STEP_M) -> list[dict]:
    """폴리라인을 약 min_m 간격으로 솎아냄 (양 끝점 보존)"""
    if len(geom) <= 2:
        return geom
    keep = [geom[0]]
    for point in geom[1:-1]:
        prev = keep[-1]
        dlat = (point["lat"] - prev["lat"]) * 111320.0
        dlon = (point["lon"] - prev["lon"]) * 111320.0 * math.cos(math.radians(prev["lat"]))
        if math.hypot(dlat, dlon) >= min_m:
            keep.append(point)
    keep.append(geom[-1])
    return keep


def build(src_dir: str) -> None:
    files = sorted(glob.glob(os.path.join(src_dir, "*.json")))
    if not files:
        raise SystemExit(f"DTO-2 JSON을 찾을 수 없음: {src_dir}")
    os.makedirs(OUT_DIR, exist_ok=True)

    mountains: list[dict] = []
    node_lat: list[float] = []
    node_lon: list[float] = []
    node_mid: list[int] = []
    line_lat: list[float] = []
    line_lon: list[float] = []
    line_off: list[int] = [0]
    line_mid: list[int] = []

    for mid, path in enumerate(files):
        # DTO-2 배포본은 UTF-8 BOM 포함이라 utf-8-sig로 읽음
        with open(path, encoding="utf-8-sig") as fh:
            data = json.load(fh)
        raw_id = str(data.get("mountain_id") or "")
        num_id = raw_id.split("_")[-1] if "_" in raw_id else raw_id
        mountains.append({
            "name": data.get("mountain_name"),
            "mountain_id": num_id,   # DB mountains.mountain_id와 동일 체계
            "raw_id": raw_id,
        })

        # 판정용: 노드와 링크 좌표를 같은 격자로 축약 (중복 제거)
        grid: set[tuple[float, float]] = set()
        for node in (data.get("nodes") or []):
            grid.add((round(node["lat"], GRID_DIGITS), round(node["lon"], GRID_DIGITS)))
        for link in (data.get("links") or []):
            for point in (link.get("geometry") or []):
                grid.add((round(point["lat"], GRID_DIGITS), round(point["lon"], GRID_DIGITS)))
        for lat, lon in grid:
            node_lat.append(lat)
            node_lon.append(lon)
            node_mid.append(mid)

        # 표시용: 링크별 폴리라인 축약 후 좌표열에 연결
        for link in (data.get("links") or []):
            thinned = thin_polyline(link.get("geometry") or [])
            if len(thinned) < 2:
                continue
            for point in thinned:
                line_lat.append(point["lat"])
                line_lon.append(point["lon"])
            line_off.append(len(line_lat))
            line_mid.append(mid)

    np.savez_compressed(
        os.path.join(OUT_DIR, "trail_index.npz"),
        lat=np.asarray(node_lat, dtype=np.float32),
        lon=np.asarray(node_lon, dtype=np.float32),
        mid=np.asarray(node_mid, dtype=np.int16),
    )
    np.savez_compressed(
        os.path.join(OUT_DIR, "trail_lines.npz"),
        lat=np.asarray(line_lat, dtype=np.float32),
        lon=np.asarray(line_lon, dtype=np.float32),
        off=np.asarray(line_off, dtype=np.int32),
        mid=np.asarray(line_mid, dtype=np.int16),
    )
    with open(os.path.join(OUT_DIR, "mountains.json"), "w", encoding="utf-8") as fh:
        json.dump(mountains, fh, ensure_ascii=False, indent=1)

    print(
        f"산 {len(mountains)}개, 판정 지점 {len(node_lat):,}개, "
        f"폴리라인 {len(line_mid):,}개 ({len(line_lat):,}점) → {OUT_DIR}"
    )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("사용법: python Dashboard/tools/build_trail_ref.py <DTO2_JSON_폴더>")
    build(sys.argv[1])
