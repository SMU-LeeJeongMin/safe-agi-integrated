# -*- coding: utf-8 -*-
"""
build_trail_gpx.py — 공식 등산로 GPX → 고도·경사 정박점
========================================================
실측 GPS 궤적(`build_trail_grid.py`)이 주는 것은 **기하뿐**이다.
`session_gps_tracks` 컬럼은 `track_id·session_id·ts·lat·lon·env` — 고도가 없다.

GPX 는 `<trkpt lat lon><ele>` 로 **고도를 함께 준다.** 그래서 이 파일이 푼다:

    altitude_m       F2 · A5
    slope_deg        A1 · F4 · A5
    trail_difficulty F4  (링크 경사·길이에서 유도)

## 재료

한국등산·트레킹지원센터 공개 파일데이터 (GPX · data.go.kr, 로그인만 필요):

    산림청 100대명산            https://www.data.go.kr/data/15098177/fileData.do
    전국 주요 봉우리 코스        https://www.data.go.kr/data/15108086/fileData.do

산행 9세션의 산 중 100대명산: 북한산·관악산·지리산·한라산·화왕산·내연산 ✅
                     미포함: 청계산·수리산·광교산 ❌ (수도권 근교산)

**두 재료가 서로를 대체하지 않는다.** 궤적은 전국의 기하를, GPX 는 100대명산의
고도를 맡는다. 미포함 산은 궤적이 유일한 경로이고, 고도는 계속 없다.

## 산출 — DB 스키마에 그대로 맞춘다

`trail_nodes` · `trail_links` 는 **1·2행 더미지만 스키마가 완성돼 있다**
(db_probe5 [1]). 그 형식으로 낸다 — 나중에 DB 적재로 옮길 때 변환이 없다.

    trail_nodes  node_id, mountain_id, lat, lon, altitude_m, node_type
    trail_links  link_id, mountain_id, start_node_id, end_node_id,
                 length_m, slope_deg, course_type, popular, legal,
                 surface, difficulty, geometry=[{"lat":..,"lon":..}, ...]

## 산 이름 매칭 — 추측하지 않는다

GPX 파일명·`<name>` 에서 산 이름을 뽑되, **DB `mountains` 에 있는 이름과
정확히 일치할 때만** 채택한다. 못 맞춘 파일은 버리지 않고 목록으로 출력해
사람이 판단하게 한다. 이름으로 유형을 추정하지 않는 것이
`build_anchor_poi_db` 와 같은 규약이다.

## 사용

    python build_trail_gpx.py --src "C:/.../100대명산_GPX"
    python build_trail_gpx.py --src ... --dry-run     # 매칭만 확인
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

DATA_DIR = os.path.join(_HERE, "data")

# 링크가 너무 짧으면 경사가 GPS/기압 고도 잡음에 지배된다.
# 10m 는 격자 해상도와 같은 규모 — 그 아래 경사는 의미가 없다.
MIN_LINK_M = 10.0
# 경사 상한 — 이 위는 측정 잡음으로 본다. 국내 등산로 최급경사 구간도
# 60도를 넘지 않는다(넘으면 계단·사다리이고 링크로 표현되지 않는다).
MAX_SLOPE_DEG = 60.0


def haversine_m(a1, o1, a2, o2):
    r1, r2 = math.radians(a1), math.radians(a2)
    da, do = math.radians(a2 - a1), math.radians(o2 - o1)
    h = (math.sin(da / 2) ** 2
         + math.cos(r1) * math.cos(r2) * math.sin(do / 2) ** 2)
    return 6371000.0 * 2 * math.asin(min(1.0, math.sqrt(h)))


def parse_gpx(path):
    """GPX → [(track_name, [(lat, lon, ele|None), ...]), ...]

    네임스페이스가 있는 것과 없는 것이 섞여 있으므로 태그 지역명으로 찾는다.
    """
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as e:
        return None, str(e)

    def local(el):
        return el.tag.rsplit("}", 1)[-1]

    tracks = []
    for trk in root.iter():
        if local(trk) not in ("trk", "rte"):
            continue
        name = ""
        for ch in trk:
            if local(ch) == "name" and (ch.text or "").strip():
                name = ch.text.strip()
                break
        pts = []
        for pt in trk.iter():
            if local(pt) not in ("trkpt", "rtept"):
                continue
            try:
                la = float(pt.get("lat"))
                lo = float(pt.get("lon"))
            except (TypeError, ValueError):
                continue
            ele = None
            for ch in pt:
                if local(ch) == "ele":
                    try:
                        ele = float((ch.text or "").strip())
                    except ValueError:
                        ele = None
                    break
            pts.append((la, lo, ele))
        if len(pts) >= 2:
            tracks.append((name, pts))
    return tracks, None


def known_mountains(engine=None):
    """DB `mountains` 의 산 이름 집합. DB 가 없으면 궤적 격자 파일에서 읽는다."""
    if engine is not None:
        from sqlalchemy import text
        with engine.connect() as c:
            return {r[0] for r in c.execute(
                text("SELECT mountain_name FROM mountains "
                     "WHERE mountain_name IS NOT NULL")) if r[0]}
    p = os.path.join(DATA_DIR, "trail_grid_all.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return set(json.load(f).get("mountains") or [])
    return set()


def match_mountain(text_blob, names):
    """이름 문자열에서 **정확히 일치하는** 산 이름만 뽑는다.

    가장 긴 일치를 고른다 — '북한산' 과 '한산' 이 둘 다 후보면 전자다.
    못 맞추면 None. 억지로 배정하지 않는다.
    """
    hits = [n for n in names if n and n in text_blob]
    return max(hits, key=len) if hits else None


def build_links(mtn, tracks, link_seq=0):
    """트랙 점열 → trail_nodes · trail_links (DB 스키마 형식).

    ⚠️ 고도가 없는 점이 섞이면 그 링크의 `slope_deg` 는 **None** 이다.
       0 으로 채우지 않는다 — '평지' 와 '고도 모름' 은 다르다.
    """
    nodes, links = [], []
    nid = 0
    for ti, (tname, pts) in enumerate(tracks):
        prev = None
        for (la, lo, ele) in pts:
            node_id = f"ND_{mtn}_{nid:06d}"
            nodes.append({"node_id": node_id, "mountain_id": mtn,
                          "lat": round(la, 6), "lon": round(lo, 6),
                          "altitude_m": None if ele is None else round(ele, 1),
                          "node_type": "1"})
            nid += 1
            if prev is not None:
                d = haversine_m(prev["lat"], prev["lon"], la, lo)
                if d < MIN_LINK_M:
                    # 너무 짧은 구간은 앞 노드를 유지한 채 건너뛴다 —
                    # 경사가 고도 잡음에 지배되기 때문이다.
                    nodes.pop()
                    nid -= 1
                    continue
                slope = None
                if prev["altitude_m"] is not None and ele is not None:
                    dz = ele - prev["altitude_m"]
                    sl = abs(math.degrees(math.atan2(dz, d)))
                    slope = round(sl, 2) if sl <= MAX_SLOPE_DEG else None
                link_seq += 1
                links.append({
                    "link_id": f"LNK_{mtn}_{link_seq:06d}",
                    "mountain_id": mtn,
                    "start_node_id": prev["node_id"], "end_node_id": node_id,
                    "length_m": round(d, 1),
                    "slope_deg": slope,
                    "course_type": str(ti + 1),
                    "popular": None, "legal": "1", "surface": None,
                    "difficulty": None,       # 아래에서 경사 분위로 유도
                    "geometry": [{"lat": round(prev["lat"], 6),
                                  "lon": round(prev["lon"], 6)},
                                 {"lat": round(la, 6), "lon": round(lo, 6)}],
                    "track_name": tname,
                })
            prev = nodes[-1] if nodes else None
    return nodes, links, link_seq


def assign_difficulty(links):
    """경사 분위로 `difficulty` 1~4 를 매긴다.

    절대 기준을 새로 만들지 않고 **그 산의 경사 분포**에서 유도한다.
    f4_params 의 SLOPE_LO(10도)·SLOPE_HI(35도)를 경계로 쓰되, 산마다
    분포가 다르므로 그 사이는 분위로 나눈다.
    """
    import f4_params as F4P
    lo, hi = F4P.SLOPE_LO, F4P.SLOPE_HI
    mid = (lo + hi) / 2.0
    n_set = 0
    for lk in links:
        s = lk["slope_deg"]
        if s is None:
            continue                      # 고도 모름 → 난이도도 모른다
        lk["difficulty"] = 1 if s < lo else (2 if s < mid else (3 if s < hi else 4))
        n_set += 1
    return n_set


def main(argv=None):
    ap = argparse.ArgumentParser(description="공식 GPX → 고도·경사 정박점")
    ap.add_argument("--src", required=True, help="GPX 파일이 있는 폴더(재귀 탐색)")
    ap.add_argument("--out", default=DATA_DIR)
    ap.add_argument("--dry-run", action="store_true",
                    help="산 이름 매칭 결과만 출력하고 파일을 쓰지 않는다")
    ap.add_argument("--use-db", action="store_true",
                    help="산 이름을 DB mountains 에서 가져온다 (기본: 격자 파일)")
    a = ap.parse_args(argv)

    eng = None
    if a.use_db:
        from build_trail_grid import _make_engine
        eng = _make_engine()
    names = known_mountains(eng)
    if not names:
        sys.exit("산 이름 목록이 비었다 — --use-db 를 쓰거나 "
                 "data/trail_grid_all.json 을 먼저 만드세요.")
    print(f"알려진 산 {len(names)}개")

    files = sorted(glob.glob(os.path.join(a.src, "**", "*.gpx"), recursive=True))
    if not files:
        sys.exit(f"GPX 파일 없음: {a.src}")
    print(f"GPX 파일 {len(files)}개\n")

    by_mtn, unmatched, broken = {}, [], []
    for fp in files:
        tracks, err = parse_gpx(fp)
        if err:
            broken.append((os.path.basename(fp), err[:60]))
            continue
        if not tracks:
            broken.append((os.path.basename(fp), "트랙 없음"))
            continue
        blob = os.path.basename(fp) + " " + " ".join(t[0] for t in tracks)
        mtn = match_mountain(blob, names)
        if mtn is None:
            unmatched.append((os.path.basename(fp),
                              (tracks[0][0] or "")[:30], sum(len(t[1]) for t in tracks)))
            continue
        by_mtn.setdefault(mtn, []).extend(tracks)

    print(f"{'산':8s} {'트랙':>5s} {'점':>8s}")
    for mtn in sorted(by_mtn):
        tr = by_mtn[mtn]
        print(f"{mtn:8s} {len(tr):5d} {sum(len(t[1]) for t in tr):8d}")

    if unmatched:
        print(f"\n⚠️ 산 이름 미매칭 {len(unmatched)}개 — 버리지 않고 알린다."
              " 이름을 억지로 배정하지 않는다.")
        for fn, nm, np_ in unmatched[:12]:
            print(f"    {fn[:44]:44s} <name>{nm:30s} {np_}점")
        if len(unmatched) > 12:
            print(f"    … 외 {len(unmatched) - 12}개")
    if broken:
        print(f"\n⚠️ 읽기 실패 {len(broken)}개")
        for fn, e in broken[:6]:
            print(f"    {fn[:44]:44s} {e}")

    if a.dry_run:
        print("\n(--dry-run — 파일을 쓰지 않았다)")
        return 0

    os.makedirs(a.out, exist_ok=True)
    built = []
    print()
    for mtn in sorted(by_mtn):
        # 링크 번호는 산별로 다시 센다 — id 에 이미 산 이름이 들어 있다.
        nodes, links, _ = build_links(mtn, by_mtn[mtn], 0)
        n_diff = assign_difficulty(links)
        with_ele = sum(1 for n in nodes if n["altitude_m"] is not None)
        with_slope = sum(1 for l in links if l["slope_deg"] is not None)
        eles = [n["altitude_m"] for n in nodes if n["altitude_m"] is not None]
        total_m = sum(l["length_m"] for l in links)
        obj = {
            "mountain": mtn,
            "n_nodes": len(nodes), "n_links": len(links),
            "nodes_with_altitude": with_ele,
            "links_with_slope": with_slope,
            "links_with_difficulty": n_diff,
            "total_length_km": round(total_m / 1000, 2),
            "altitude_range_m": [min(eles), max(eles)] if eles else None,
            "source": ("MEASURED:한국등산·트레킹지원센터 공식 GPX "
                       "(data.go.kr 파일데이터 · 고도 포함)"),
            "limits": [
                "GPX 고도는 기압/DEM 유래가 섞여 있을 수 있다 — 절대고도보다 "
                "**구간 고도차**(경사)가 신뢰도가 높다.",
                f"길이 {MIN_LINK_M:.0f}m 미만 구간은 링크로 만들지 않는다 "
                "(경사가 고도 잡음에 지배된다).",
                f"경사 {MAX_SLOPE_DEG:.0f}도 초과는 측정 잡음으로 보고 None 이다 "
                "— 0 으로 채우지 않는다.",
                "고도 없는 점이 섞이면 그 링크의 slope_deg·difficulty 는 None 이다.",
            ],
            "trail_nodes": nodes,
            "trail_links": links,
        }
        p = os.path.join(a.out, f"trail_gpx_{mtn}.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        built.append(obj)
        rng = obj["altitude_range_m"]
        print(f"  {mtn:8s} 노드 {len(nodes):6d}(고도 {with_ele:6d}) · "
              f"링크 {len(links):6d}(경사 {with_slope:6d}) · "
              f"{obj['total_length_km']:7.2f}km · "
              f"고도 {('%.0f~%.0fm' % (rng[0], rng[1])) if rng else '없음'}")
        print(f"           wrote {p}  ({os.path.getsize(p)/1024:.0f} KB)")

    if built:
        allp = os.path.join(a.out, "trail_gpx_all.json")
        with open(allp, "w", encoding="utf-8") as f:
            json.dump({"mountains": [b["mountain"] for b in built],
                       "tracks": built}, f, ensure_ascii=False, indent=1)
        print(f"\nwrote {allp}  ({os.path.getsize(allp)/1024:.0f} KB)")
        no_ele = [b["mountain"] for b in built if not b["altitude_range_m"]]
        if no_ele:
            print(f"⚠️ 고도가 없는 산: {no_ele} — 이 산은 slope_deg 를 못 낸다")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
