# -*- coding: utf-8 -*-
"""
build_accident_points.py — 사고 **실좌표**를 정박점으로 (accident PLACEHOLDER 해소)
==================================================================================
`accident_density` 는 여태 정박점이 없었다. `load_geo_context` 가
`accident_points.json` 이 없으면 **위험 POI 주변에 난수를 뿌려** 사고점을
만들어 냈다(`PLACEHOLDER:hazard_clustered`). 즉 A1 의 사고 밀도 축은
'사고가 어디서 나는가' 가 아니라 '위험 표지가 어디 있는가' 를 재고 있었다.

왜 여태 못 했는가 — **대상 산에 사고가 없었다.**
  소방청 산악사고 31,526건을 산별로 세면 청계산 0건이다(실측).
  좌표는 처음부터 있었다(x_4326 / y_4326). 없었던 것은 *그 산의* 사고다.
  대상 산을 사고가 있는 산으로 옮기면 그대로 정박점이 된다.

⚠️ 산을 섞지 않는다. 전국 사고점을 그대로 실으면 세션 좌표계(한 산)와
   프레임이 어긋나 밀도가 전 구간 0 이 된다 — A5 가 좌표계 불일치로 겪은 것과
   같은 사고다. **한 산만** 뽑는다.

사용:
  python build_accident_points.py --mountain 북한산
  python build_accident_points.py --mountain 북한산 --dry-run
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
MIN_POINTS = 30      # 이보다 적으면 밀도 축이 표본 잡음이 된다


def build(mountain: str, out_dir: str = DATA_DIR, dry_run: bool = False):
    import accident_cluster as AC
    df = AC.load_accidents()
    sub = df[(df["mt"] == mountain) & df["lat"].notna() & df["lon"].notna()]
    n = len(sub)
    print(f"{mountain}: 좌표 유효 사고 {n:,}건 / 전체 {len(df):,}건")
    if n == 0:
        raise SystemExit(
            f"{mountain} 의 사고 기록이 0건입니다.\n"
            "  → 이 산으로는 accident 정박점을 만들 수 없습니다. "
            "diag_mountain.py 로 사고가 있는 산을 고르십시오.")
    if n < MIN_POINTS:
        print(f"  ⚠️ 표본 {n}건 — {MIN_POINTS}건 미만입니다. 밀도 축이 "
              "표본 잡음을 재게 됩니다. 등급을 그대로 믿지 마십시오.")

    pts = [{"lat": round(float(r.lat), 7), "lon": round(float(r.lon), 7),
            "elev": (None if r.elev != r.elev else round(float(r.elev), 1)),
            "slope_deg": (None if r.slope_deg != r.slope_deg
                          else round(float(r.slope_deg), 2)),
            "sev_key": str(r.sev_key), "mountain": mountain}
           for r in sub.itertuples()]
    # ⚠️ 파일 순서가 학습셋을 바꾼 사고가 있었다(11차). 처음부터 정규 순서로 쓴다.
    pts.sort(key=lambda p: (p["lat"], p["lon"], p["sev_key"]))

    lat = [p["lat"] for p in pts]
    lon = [p["lon"] for p in pts]
    print(f"  좌표 범위  lat {min(lat):.4f}~{max(lat):.4f} · "
          f"lon {min(lon):.4f}~{max(lon):.4f}")
    sev = {}
    for p in pts:
        sev[p["sev_key"]] = sev.get(p["sev_key"], 0) + 1
    print(f"  사고 유형  {dict(sorted(sev.items(), key=lambda kv: -kv[1]))}")
    n_elev = sum(1 for p in pts if p["elev"] is not None)
    n_slope = sum(1 for p in pts if p["slope_deg"] is not None)
    print(f"  고도 있음 {n_elev:,} · 경사 있음 {n_slope:,}")

    if dry_run:
        print("  (dry-run — 파일을 쓰지 않습니다)")
        return None
    os.makedirs(out_dir, exist_ok=True)
    p = os.path.join(out_dir, "accident_points.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(pts, f, ensure_ascii=False)
    print(f"wrote {p}  ({n:,}점 · {os.path.getsize(p)/1024:.0f} KB)")
    meta = {"anchor_origin": (f"MEASURED:소방청 산악사고 {mountain} {n:,}건 실좌표 "
                              f"(x_4326/y_4326 · 전국 {len(df):,}건에서 이 산만)"),
            "mountain": mountain, "n_points": n,
            "lat_range": [min(lat), max(lat)], "lon_range": [min(lon), max(lon)],
            "severity_counts": sev,
            "not_anchored": {
                "age": "사고 CSV 33컬럼에 연령 항목이 없다 — age_risk 는 여전히 정박 불가",
            }}
    pm = os.path.join(out_dir, "accident_points_meta.json")
    with open(pm, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print(f"wrote {pm}")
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
