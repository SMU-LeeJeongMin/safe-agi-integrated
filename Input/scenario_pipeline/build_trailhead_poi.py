# -*- coding: utf-8 -*-
"""
build_trailhead_poi.py — 들머리·정상 정박점 (F3 잔여거리의 기준점)
=================================================================
왜 필요한가
-----------
`_trail_arc_length` 의 docstring 이 이미 경고하고 있었다.

    "index 0 = 들머리로 간주.
     ⚠️ 실측 trail_network.json 연결 시 노드 순서가 들머리→정상 방향인지 확인 필요"

**그 확인 없이 공식 GPX 를 연결했다.** GPX 트랙은 기록한 사람이 어느 방향으로
걸었는지에 달려 있다. 정상에서 내려오며 기록했다면 index 0 이 정상이고,
그러면 `descent_dist_m`("들머리까지 남은 거리")가 **정확히 거꾸로** 나온다.
북한산 이설 후 F3 '즉시 하산' 이 175건 → 32,743건(34.8%)으로 뛴 것이
이것으로 설명될 수 있다.

방향을 **가정하지 않고 정박한다.** safe_db `pois` 에 코드가 있다.

    cate_cd = 100000   들머리·입구   (634건 · "성불교 입구" · "OO 등산로")
    cate_cd = 200000   정상·봉우리   (339건 · "도솔봉" · "매봉")

⚠️ **코드가 유형을 정한다** — 이름으로 "입구" 를 찾지 않는다. 청계산 shapefile
   에서 이름 대리로 43점을 만들었다가 대리 38점이 된 그 방식으로 돌아가지 않는다.

사용:
  python build_trailhead_poi.py --mountain 북한산
  python build_trailhead_poi.py --mountain 북한산 --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

DATA_DIR = os.path.join(_HERE, "data")

# 코드 → 유형. **코드가 정본이다.**
TRAILHEAD_CODE = "100000"     # 들머리·입구
SUMMIT_CODE = "200000"        # 정상·봉우리


def _make_engine():
    """build_anchor_poi_db 와 같은 경로. 읽기 전용 연결."""
    from build_anchor_poi_db import _make_engine as mk
    return mk()


def fetch(conn, mountain):
    from sqlalchemy import text
    sql = text("""
        SELECT p.poi_id, m.mountain_name, p.poi_name, p.cate_cd,
               p.lat, p.lon, p.altitude_m
        FROM pois p LEFT JOIN mountains m ON m.mountain_id = p.mountain_id
        WHERE p.cate_cd = ANY(:codes) AND m.mountain_name = :mtn
        ORDER BY p.cate_cd, p.poi_id
    """)
    rows = conn.execute(sql, {"codes": [TRAILHEAD_CODE, SUMMIT_CODE],
                              "mtn": mountain}).mappings().all()
    return [dict(r) for r in rows]


def build(mountain, out_dir=DATA_DIR, dry_run=False):
    eng = _make_engine()
    with eng.connect() as c:
        rows = fetch(c, mountain)
    head = [r for r in rows if str(r["cate_cd"]) == TRAILHEAD_CODE]
    peak = [r for r in rows if str(r["cate_cd"]) == SUMMIT_CODE]
    print(f"{mountain}: 들머리 {len(head)}점 · 정상 {len(peak)}점")
    for tag, rs in (("들머리", head), ("정상", peak)):
        if rs:
            alt = [float(r["altitude_m"]) for r in rs if r["altitude_m"] is not None]
            rng = f" · 고도 {min(alt):.0f}~{max(alt):.0f}m" if alt else " · 고도 없음"
            print(f"   {tag}: " + ", ".join(str(r["poi_name"])[:12] for r in rs[:5])
                  + (" …" if len(rs) > 5 else "") + rng)
    if not head:
        raise SystemExit(
            f"{mountain} 에 cate_cd={TRAILHEAD_CODE}(들머리) POI 가 없습니다.\n"
            "  → 이 산으로는 잔여거리 기준점을 정박할 수 없습니다. "
            "방향을 가정하는 대신 그대로 두십시오(등급이 PLACEHOLDER 로 남습니다).")

    def _pt(r):
        return {"lat": round(float(r["lat"]), 7), "lon": round(float(r["lon"]), 7),
                "poi_name": str(r["poi_name"] or ""),
                "altitude_m": (None if r["altitude_m"] is None
                               else round(float(r["altitude_m"]), 1))}

    # 파일 순서가 결과를 바꾼 전례가 있다 — 처음부터 정규 순서로 쓴다.
    obj = {"mountain": mountain,
           "trailheads": sorted([_pt(r) for r in head],
                                key=lambda p: (p["lat"], p["lon"], p["poi_name"])),
           "summits": sorted([_pt(r) for r in peak],
                             key=lambda p: (p["lat"], p["lon"], p["poi_name"])),
           "anchor_origin": (f"MEASURED:safe_db pois.cate_cd={TRAILHEAD_CODE} 들머리 "
                             f"{len(head)}점 · {SUMMIT_CODE} 정상 {len(peak)}점 "
                             "— 이름 대리 없이 코드가 유형을 정함"),
           "note": ("등산로 폴리라인의 어느 끝이 들머리인지 판정하는 데 쓴다. "
                    "GPX 트랙 방향은 기록자에 달려 있어 가정할 수 없다.")}
    if dry_run:
        print("  (dry-run — 파일을 쓰지 않습니다)")
        return None
    os.makedirs(out_dir, exist_ok=True)
    p = os.path.join(out_dir, "trailhead_poi.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    print(f"wrote {p}")
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mountain", required=True)
    ap.add_argument("--out", default=DATA_DIR)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    build(a.mountain, a.out, a.dry_run)


if __name__ == "__main__":
    main()
