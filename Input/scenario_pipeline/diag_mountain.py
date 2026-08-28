# -*- coding: utf-8 -*-
"""
diag_mountain.py — **대상 산을 바꾸면 정박점이 몇 개나 실측이 되는가**
====================================================================
왜 필요한가
-----------
지금 대상 산이 청계산인 이유는 단 하나다 — 10차에 실린 위험 POI shapefile 이
청계산 것이었고, `load_geo_context` 가 "데이터가 이긴다" 규칙으로 레지스트리
기본값(북한산)을 덮었기 때문이다. **선택이 아니라 사고(事故)에 가깝다.**

그 결과가 크다. 청계산은 소방청 산악사고 31,526건 중 **0건**이다.
그래서 `accident` 정박점이 PLACEHOLDER(위험 POI 주변 합성 산포)이고,
A1 이 근거 없는 시나리오로 남아 있다.

이 도구는 산마다 **네 정박점이 실제로 있는지**를 세어 순위를 매긴다.
어느 산으로 옮길지는 재서 정할 일이지 추정할 일이 아니다.

  사고점    소방청 31,526건 중 그 산의 좌표 유효 건수      → accident
  위험 POI  hazard_poi_all.json (cate_cd 실측 코드)        → hazard_poi
  등산로    trail_gpx_all.json 색인 (공식 GPX)             → trail · elevation
  클러스터  accident_cluster_anchor.json                    → accident_cluster

사용:
  python diag_mountain.py                 # 상위 후보 순위
  python diag_mountain.py --mountain 북한산 --compare 청계산
"""
from __future__ import annotations

import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

DATA = os.path.join(_HERE, "data")


def _load_json(name):
    p = os.path.join(DATA, name)
    if not os.path.exists(p):
        return None
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def accident_counts():
    """산별 사고 건수(좌표 유효분만). 좌표가 없으면 정박점이 될 수 없다."""
    try:
        import accident_cluster as AC
        df = AC.load_accidents()
    except Exception as e:
        print(f"  ⚠️ 사고 CSV 를 못 읽었습니다: {e}")
        return {}
    ok = df[df["lat"].notna() & df["lon"].notna()]
    return ok["mt"].value_counts().to_dict()


def poi_counts():
    """위험 POI 수. 전국 집합이 없으면 **단일 산 파일이라도** 센다.

    ⚠️ 현재 대상 산(청계산)은 단일 산 파일에만 있다. 그것을 빼고 순위를 매기면
       '지금 쓰는 산' 이 표에서 사라져 비교 자체가 안 된다 — 지금 무엇을 쓰고
       있는지 보이지 않는 표는 이설 판단에 쓸 수 없다."""
    hp = _load_json("hazard_poi_all.json")
    src = "hazard_poi_all.json"
    if not hp:
        hp = _load_json("hazard_poi.json")
        src = "hazard_poi.json(단일 산 · 대리 등급)"
    if not hp:
        return {}, "없음"
    out, ev = {}, {}
    for h in hp:
        m = str(h.get("mountain", "")) or "?"
        out[m] = out.get(m, 0) + 1
        e = str(h.get("evidence", "?")).upper()
        ev.setdefault(m, {})[e] = ev.setdefault(m, {}).get(e, 0) + 1
    poi_counts.evidence = ev
    return out, f"{src} {len(hp)}점 · {len(out)}개 산"


def gpx_index():
    idx = _load_json("trail_gpx_all.json")
    if not idx:
        return {}, "없음"
    d = idx.get("index") or {}
    return d, f"{len(d)}개 산"


def grid_mountains():
    g = _load_json("trail_grid_all.json")
    if not g:
        return set()
    return set(g.get("mountains") or [])


def cluster_counts():
    a = _load_json("accident_cluster_anchor.json")
    if not a:
        return {}
    out = {}
    for j in (a.get("joint") or []):
        m = str(j.get("mountain", "")) or "?"
        out[m] = out.get(m, 0) + 1
    return out


def survey():
    acc = accident_counts()
    poi, poi_note = poi_counts()
    gpx, gpx_note = gpx_index()
    grid = grid_mountains()
    clu = cluster_counts()
    names = set(acc) | set(poi) | set(gpx) | grid | set(clu)
    rows = []
    for m in names:
        have = sum([bool(acc.get(m)), bool(poi.get(m)),
                    bool(gpx.get(m)), bool(clu.get(m))])
        rows.append({"mountain": m, "n_anchors": have,
                     "accident": acc.get(m, 0), "poi": poi.get(m, 0),
                     "gpx": gpx.get(m), "grid": m in grid,
                     "clusters": clu.get(m, 0)})
    rows.sort(key=lambda r: (-r["n_anchors"], -r["accident"], -r["poi"]))
    return rows, {"poi": poi_note, "gpx": gpx_note}


def show(rows, notes, limit=15, focus=()):
    print(f"■ 원천  위험 POI {notes['poi']} · 공식 GPX {notes['gpx']}")
    print(f"{'산':<8}{'앵커':>4}{'사고점':>8}{'위험POI':>8}{'GPX노드':>9}"
          f"{'고도있음':>9}{'격자':>5}{'클러스터':>7}")
    seen = set()
    for r in rows[:limit] + [r for r in rows if r["mountain"] in focus]:
        if r["mountain"] in seen:
            continue
        seen.add(r["mountain"])
        g = r["gpx"] or {}
        print(f"{r['mountain']:<8}{r['n_anchors']:>4}/4{r['accident']:>7,}"
              f"{r['poi']:>8}{(g.get('n_nodes') or 0):>9,}"
              f"{(g.get('nodes_with_altitude') or 0):>9,}"
              f"{'O' if r['grid'] else '-':>5}{r['clusters']:>7}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mountain", help="이설 후보")
    ap.add_argument("--compare", help="현재 대상 산")
    ap.add_argument("--limit", type=int, default=15)
    a = ap.parse_args()

    rows, notes = survey()
    focus = tuple(x for x in (a.mountain, a.compare) if x)
    show(rows, notes, a.limit, focus)

    if a.mountain and a.compare:
        by = {r["mountain"]: r for r in rows}
        m, c = by.get(a.mountain), by.get(a.compare)
        print()
        for tag, r in ((a.compare, c), (a.mountain, m)):
            if r is None:
                print(f"  {tag}: 어느 원천에도 없습니다.")
                continue
            g = r["gpx"] or {}
            print(f"  {tag}")
            print(f"    사고점 {r['accident']:,}건 · 위험POI {r['poi']}점 · "
                  f"GPX {'있음' if g else '없음'}"
                  + (f"(노드 {g.get('n_nodes'):,} · 고도 {g.get('nodes_with_altitude'):,} · "
                     f"{g.get('total_length_km')}km)" if g else "")
                  + f" · 클러스터 {r['clusters']}개")
        ev = getattr(poi_counts, "evidence", {})
        for tag in (a.compare, a.mountain):
            if ev.get(tag):
                print(f"    {tag} POI 증거 등급: {ev[tag]}")
        if m and c:
            gained = [k for k in ("accident", "poi", "clusters")
                      if (m[k] or 0) > 0 and (c[k] or 0) == 0]
            if m["gpx"] and not c["gpx"]:
                gained.append("gpx")
            print(f"\n  → {a.compare} 에 없고 {a.mountain} 에 있는 정박점: "
                  f"{gained or '없음'}")


if __name__ == "__main__":
    main()
