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
import sys
import unicodedata as _ud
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

# 🔴 구간 상한 — 이 위는 **끊긴 자리**이지 등산로 구간이 아니다.
#
# 한 GPX 파일 안에 서로 떨어진 코스가 한 <trkseg> 로 이어붙어 있다.
# 실측(관악산·북한산·청계산·지리산·화왕산 31,592구간):
#
#      0~ 50m   99.79% 의 구간 · 총연장의 **19.3%**
#     100m+      1.86% 의 구간 · 총연장의 **79.8%**   ← 점프
#     p98 = 67.2m · p99 = 536.7m · max = 3,485m
#
# 1.86% 의 구간이 총연장의 80% 를 만든다. p98 과 p99 사이가 8배 벌어지는
# 것이 자연스러운 경계다. 100m 로 끊으면 5개 산 670km → 136km 로,
# 산당 27km 라는 현실적인 값이 된다.
#
# 이으면 안 되는 이유는 격자에서 폴리라인을 거부한 것과 같다 —
# **연결되지 않은 점을 이으면 산을 가로지르는 가짜 선분이 생긴다.**
# 3km 짜리 '링크' 의 경사는 3km 에 걸친 값이라 아무 뜻이 없다.
MAX_LINK_M = 100.0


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

    # <desc>tour_id=3046</desc> — DB stg_poi_raw.tour_id 와 같은 키다.
    # 이름이 아니라 **ID 로 대조**할 수 있는 자리라 함께 뽑아 기록한다.
    tour_id = None
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] == "desc" and "tour_id=" in (el.text or ""):
            tour_id = (el.text or "").split("tour_id=", 1)[1].strip()
            break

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
    return (tracks, tour_id), None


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


# 폴더 이름에 붙는 행정 접미 — 떼고 나서 정확 일치를 다시 본다.
# 데이터셋 실측: "지리산 국립공원" · "속리산 국립공원" · "가야산 국립공원"
NAME_SUFFIXES = ("국립공원", "도립공원", "군립공원", "자연휴양림", "생태공원")


def nfc(x):
    """macOS 압축 파일은 한글이 **NFD(자모 분리)** 로 들어온다.

    NFC 로 정규화하지 않으면 '화왕산'(NFC) 이 '화왕산'(NFD) 과 다른 문자열이라
    **706개 전부 미매칭**이 된다. 실측에서 그랬다.
    """
    return _ud.normalize("NFC", str(x or ""))


def match_mountain(folder_name, names):
    """폴더 이름 → 산 이름. **정확 일치만** 채택한다.

    이 데이터셋은 폴더 하나가 산 하나다(`01_GPX/화왕산/3046-1.gpx`).
    그래서 부분 문자열로 맞추면 안 된다 — 실측 함정 두 개:

        '백수리산'   에 '수리산' 이 들어 있다  → 다른 산의 등산로가 붙는다
        '사량도 지리산' 에 '지리산' 이 들어 있다 → 통영 섬 산이 지리산이 된다

    부분 일치는 **틀린 산에 조용히 붙는다.** 정확 일치가 아니면 None 이고,
    호출부가 그것을 목록으로 보고한다.

    행정 접미('국립공원' 등)만 떼고 다시 본다 — '지리산 국립공원' → '지리산'.
    """
    fn = nfc(folder_name).strip()
    known = {nfc(n): n for n in names if n}
    if fn in known:
        return known[fn]
    for suf in NAME_SUFFIXES:
        if fn.endswith(suf):
            base = fn[: -len(suf)].strip()
            if base in known:
                return known[base]
    return None


def build_links(mtn, tracks, link_seq=0):
    """트랙 점열 → trail_nodes · trail_links (DB 스키마 형식).

    ⚠️ 고도가 없는 점이 섞이면 그 링크의 `slope_deg` 는 **None** 이다.
       0 으로 채우지 않는다 — '평지' 와 '고도 모름' 은 다르다.
    """
    nodes, links = [], []
    nid = 0
    n_break = 0     # 끊긴 자리 수 — 조용히 넘기지 않는다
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
                if d > MAX_LINK_M:
                    # 끊긴 자리 — 링크를 만들지 않고 **여기서 새로 시작**한다.
                    # (짧은 구간처럼 앞 노드를 유지하면 안 된다. 그러면 점프가
                    #  누적돼 더 긴 가짜 선분이 된다.)
                    n_break += 1
                    prev = nodes[-1]
                    continue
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
    return nodes, links, link_seq, n_break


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
    ap.add_argument("--mountain", action="append",
                    help="이 산만 적재한다 (여러 번 지정 가능). "
                         "미지정이면 매칭된 산 전부.")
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

    files = [f for f in sorted(glob.glob(
                 os.path.join(a.src, "**", "*.gpx"), recursive=True))
             # macOS 압축은 리소스 포크(._*)를 함께 넣는다. GPX 가 아니다.
             if "__MACOSX" not in f and not os.path.basename(f).startswith("._")]
    if not files:
        sys.exit(f"GPX 파일 없음: {a.src}")
    print(f"GPX 파일 {len(files)}개 (리소스 포크 제외)\n")

    by_mtn, unmatched, broken, tours = {}, {}, [], {}
    for fp in files:
        got, err = parse_gpx(fp)
        if err:
            broken.append((nfc(os.path.basename(fp)), err[:60]))
            continue
        tracks, tour_id = got
        if not tracks:
            broken.append((nfc(os.path.basename(fp)), "트랙 없음"))
            continue
        # 이 데이터셋은 **폴더 하나가 산 하나**다. 파일명은 tour_id 다.
        folder = nfc(os.path.basename(os.path.dirname(fp)))
        mtn = match_mountain(folder, names)
        if mtn is None:
            u = unmatched.setdefault(folder, [0, 0, set()])
            u[0] += 1
            u[1] += sum(len(t[1]) for t in tracks)
            if tour_id:
                u[2].add(tour_id)
            continue
        by_mtn.setdefault(mtn, []).extend(tracks)
        if tour_id:
            tours.setdefault(mtn, set()).add(tour_id)

    print(f"{'산':8s} {'트랙':>5s} {'점':>8s}")
    for mtn in sorted(by_mtn):
        tr = by_mtn[mtn]
        print(f"{mtn:8s} {len(tr):5d} {sum(len(t[1]) for t in tr):8d}")

    if unmatched:
        n_f = sum(v[0] for v in unmatched.values())
        print(f"\n⚠️ 산 이름 미매칭 폴더 {len(unmatched)}개 · 파일 {n_f}개 — "
              "버리지 않고 알린다. 부분 일치로 억지 배정하지 않는다.")
        print("   (예: '백수리산' 을 '수리산' 으로 붙이면 다른 산의 등산로가 섞인다)")
        for folder, (nf, npt, tset) in sorted(unmatched.items())[:15]:
            tt = ("tour_id " + ",".join(sorted(tset)[:3])) if tset else ""
            print(f"    {folder[:22]:22s} 파일 {nf:2d} · {npt:7d}점  {tt}")
        if len(unmatched) > 15:
            print(f"    … 외 {len(unmatched) - 15}개 폴더")
    if broken:
        print(f"\n⚠️ 읽기 실패 {len(broken)}개")
        for fn, e in broken[:6]:
            print(f"    {fn[:44]:44s} {e}")

    if a.dry_run:
        print("\n(--dry-run — 파일을 쓰지 않았다)")
        return 0

    os.makedirs(a.out, exist_ok=True)
    if a.mountain:
        want = {nfc(m) for m in a.mountain}
        skip = [m for m in by_mtn if nfc(m) not in want]
        for m in skip:
            by_mtn.pop(m)
        print(f"\n--mountain 지정 → {len(by_mtn)}개 산만 적재 "
              f"(제외 {len(skip)}개)")
    built = []
    print()
    for mtn in sorted(by_mtn):
        # 링크 번호는 산별로 다시 센다 — id 에 이미 산 이름이 들어 있다.
        nodes, links, _, n_break = build_links(mtn, by_mtn[mtn], 0)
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
            "n_breaks": n_break,
            "altitude_range_m": [min(eles), max(eles)] if eles else None,
            "tour_ids": sorted(tours.get(mtn, [])),
            "source": ("MEASURED:한국등산·트레킹지원센터 공식 GPX "
                       "(data.go.kr 파일데이터 · 고도 포함). "
                       "tour_id 는 DB stg_poi_raw.tour_id 와 같은 키 — "
                       "이름이 아니라 ID 로 대조할 수 있다."),
            "limits": [
                "GPX 고도는 기압/DEM 유래가 섞여 있을 수 있다 — 절대고도보다 "
                "**구간 고도차**(경사)가 신뢰도가 높다.",
                f"길이 {MIN_LINK_M:.0f}m 미만 구간은 링크로 만들지 않는다 "
                "(경사가 고도 잡음에 지배된다).",
                f"{MAX_LINK_M:.0f}m 초과 구간은 **끊긴 자리**로 보고 링크를 "
                "만들지 않는다. 한 파일 안에 떨어진 코스가 이어붙어 있고, "
                "그 1.86%%가 총연장의 79.8%%를 만든다(실측).",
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
        # 통합 파일은 **색인만** 담는다. 산 하나가 1~2MB 라 101개를 한 파일에
        # 넣으면 150MB 가 되고, 소비부가 필요 없는 산까지 메모리에 올린다.
        # 세션이 있는 산만 골라 읽을 수 있도록 파일명을 색인에 적는다.
        allp = os.path.join(a.out, "trail_gpx_all.json")
        idx = {"mountains": [b["mountain"] for b in built],
               "index": {b["mountain"]: {
                   "file": f"trail_gpx_{b['mountain']}.json",
                   "n_nodes": b["n_nodes"], "n_links": b["n_links"],
                   "nodes_with_altitude": b["nodes_with_altitude"],
                   "links_with_slope": b["links_with_slope"],
                   "total_length_km": b["total_length_km"],
                   "altitude_range_m": b["altitude_range_m"],
                   "n_breaks": b["n_breaks"],
                   "tour_ids": b["tour_ids"],
               } for b in built},
               "note": ("색인이다. 실제 노드·링크는 산별 파일에 있다 — "
                        "소비부는 필요한 산만 읽는다."),
               "source": built[0]["source"]}
        with open(allp, "w", encoding="utf-8") as f:
            json.dump(idx, f, ensure_ascii=False, indent=1)
        print(f"\nwrote {allp}  ({os.path.getsize(allp)/1024:.0f} KB · 색인)")
        tot_km = sum(b["total_length_km"] for b in built)
        tot_l = sum(b["n_links"] for b in built)
        print(f"  합계 {len(built)}개 산 · 링크 {tot_l:,} · {tot_km:,.0f}km")
        no_ele = [b["mountain"] for b in built if not b["altitude_range_m"]]
        if no_ele:
            print(f"⚠️ 고도가 없는 산: {no_ele} — 이 산은 slope_deg 를 못 낸다")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
