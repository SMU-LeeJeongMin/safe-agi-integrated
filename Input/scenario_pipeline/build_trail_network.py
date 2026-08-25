# -*- coding: utf-8 -*-
"""
build_trail_network.py — 공식 GPX 에서 **실측 지정로** 폴리라인 (trail PLACEHOLDER 해소)
====================================================================================
합성 세션의 지정로는 여태 만들어 낸 능선이었다.

    lat = REF_LAT + 60*sin(s/420)/111320      # PLACEHOLDER:generated_ridge_polyline

'완만한 사행(S자)' 이라는 형태 가정이 들어간 곡선이다. 그 위에서 계산된
`off_trail_dist_m` 은 **실제 등산로에서 얼마나 벗어났는가**가 아니라
'가상의 곡선에서 얼마나 벗어났는가' 였다.

`build_trail_gpx.py` 가 적재한 공식 GPX(산별 파일)에는 실측 노선이 있다.
그중 **가장 긴 코스 하나**를 뽑아 폴리라인으로 만든다.

왜 한 코스만 쓰는가
  GPX 한 산에는 여러 코스(track)가 들어 있고 서로 떨어져 있다. 전부 이어
  붙이면 코스 사이에 **없는 길**이 생기고, 세션이 그 위를 걷게 된다.
  `build_trail_gpx` 가 100m 초과 점프를 링크로 만들지 않은 것과 같은 이유다.
  세션은 45분(약 1.6~2.7km)이므로 한 코스로 충분하다.

⚠️ 고도도 함께 싣는다. GPX 노드는 고도를 가지고 있고(북한산 2,215/2,215),
   합성 고도장(altitude_field)은 PLACEHOLDER 다. 다만 **이 파일을 만드는 것과
   파이프라인이 그 고도를 쓰는 것은 별개**다 — 여기서는 싣기만 한다.

사용:
  python build_trail_network.py --mountain 북한산
  python build_trail_network.py --mountain 북한산 --dry-run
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
MIN_COURSE_M = 1500.0      # 세션 45분(35~60 m/분)이 들어갈 최소 길이


def _load_gpx(mountain, data_dir):
    p = os.path.join(data_dir, f"trail_gpx_{mountain}.json")
    if not os.path.exists(p):
        idx = os.path.join(data_dir, "trail_gpx_all.json")
        have = ""
        if os.path.exists(idx):
            try:
                have = ", ".join(sorted(json.load(open(idx, encoding="utf-8"))
                                        .get("index", {}))[:8]) + " …"
            except Exception:
                pass
        raise SystemExit(f"{p} 가 없습니다.\n  적재된 산: {have}\n"
                         "  → build_trail_gpx.py 를 먼저 실행하십시오.")
    return json.load(open(p, encoding="utf-8"))


def order_links(links):
    """링크를 **실제 경로 순서**로 잇는다.

    🔴 [14차] 종전에는 파일 순서를 그대로 썼다. 주석이 "build_trail_gpx 가
       트랙을 따라가며 순서대로 적었기 때문에 그 순서가 곧 노선이다" 라고
       적고 있었는데, **측정이 그것을 반증했다.**

           링크 길이 합(length_m)        10,001 m
           점을 순서대로 이어 잰 호장     33,333 m   (3.33배)

       파일 순서가 걷는 순서가 아니라서 폴리라인이 왔다 갔다 한다.
       그 위에서 계산한 `exit_dist`(하산 잔여거리)도 함께 틀려 있었다.

    복원 방법 — 노드 인접으로 경로를 걷는다.
      · 각 노드의 차수를 세고, 차수 1인 끝점에서 출발한다.
      · 끝점이 없으면(순환) 아무 데서나 시작한다.
      · 갈래가 있으면(차수 ≥3) 단일 경로가 아니다 — **가장 긴 경로**를 쓰고
        버린 링크 수와 길이를 **말한다.** 조용히 버리지 않는다.

    반환: (정렬된 링크, 사유 문자열, 버린 링크 수)
    """
    if len(links) <= 1:
        return list(links), "링크 1개 이하 — 정렬 불필요", 0

    adj = {}
    for i, l in enumerate(links):
        a, b = l.get("start_node_id"), l.get("end_node_id")
        if a is None or b is None or a == b:
            continue
        adj.setdefault(a, []).append((i, b))
        adj.setdefault(b, []).append((i, a))
    if not adj:
        return list(links), "노드 식별자가 없다 — 파일 순서 유지", 0

    # ── 연결 성분 중 가장 긴 것 ──────────────────────────────
    def component(start):
        seen_n, seen_l, stack = {start}, set(), [start]
        while stack:
            u = stack.pop()
            for li, v in adj.get(u, ()):
                seen_l.add(li)
                if v not in seen_n:
                    seen_n.add(v); stack.append(v)
        return seen_n, seen_l

    comps, visited = [], set()
    for n0 in sorted(adj, key=lambda x: (str(type(x)), str(x))):
        if n0 in visited:
            continue
        nodes_c, links_c = component(n0)
        visited |= nodes_c
        comps.append((nodes_c, links_c))
    _len = lambda ls: sum(float(links[i].get("length_m") or 0.0) for i in ls)
    comps.sort(key=lambda c: _len(c[1]), reverse=True)
    keep_nodes, keep_links = comps[0]
    dropped = len(links) - len(keep_links)

    # ── 그 성분에서 가장 긴 경로 (이중 BFS) ──────────────────
    def farthest(src):
        dist, prev_l, prev_n = {src: 0.0}, {}, {}
        order, qi = [src], 0
        while qi < len(order):
            u = order[qi]; qi += 1
            for li, v in adj.get(u, ()):
                if li not in keep_links or v in dist:
                    continue
                dist[v] = dist[u] + float(links[li].get("length_m") or 0.0)
                prev_l[v], prev_n[v] = li, u
                order.append(v)
        far = max(dist, key=lambda k: dist[k])
        return far, prev_l, prev_n

    # ⚠️ 재현성 — 집합 순회 순서에 기대지 않는다. 시작 노드를 **정렬해서**
    #    고른다. 여기가 흔들리면 폴리라인 방향이 실행마다 달라지고,
    #    이 저장소가 11차부터 지켜 온 '바이트 동일 재현' 이 깨진다.
    a, _, _ = farthest(min(keep_nodes, key=lambda x: (str(type(x)), str(x))))
    b, prev_l, prev_n = farthest(a)
    path, cur = [], b
    while cur in prev_l:
        path.append(prev_l[cur]); cur = prev_n[cur]
    path.reverse()
    if not path:
        return list(links), "경로를 복원하지 못했다 — 파일 순서 유지", 0

    dropped += len(keep_links) - len(path)

    # ── 링크 **방향**도 맞춘다 ────────────────────────────────
    # ⚠️ 순서만 맞추고 방향을 두면 폴리라인 조립부가 그것을 '끊긴 자리' 로
    #    읽어 점프를 넣는다(`if prev_end != l["start_node_id"]`).
    #    경로를 따라 걸으며 앞 링크의 끝점이 다음 링크의 시작점이 되게 뒤집는다.
    node_seq, cur = [], b
    while cur in prev_n:
        node_seq.append(cur); cur = prev_n[cur]
    node_seq.append(cur)
    node_seq.reverse()                      # 출발 노드 → 도착 노드

    out = []
    for li, u in zip(path, node_seq):       # u = 이 링크에 들어설 때의 노드
        l = dict(links[li])
        if l.get("start_node_id") != u:     # 반대로 적혀 있으면 뒤집는다
            l["start_node_id"], l["end_node_id"] = (
                l.get("end_node_id"), l.get("start_node_id"))
            l["_flipped"] = True
        out.append(l)
    n_flip = sum(1 for l in out if l.get("_flipped"))

    why = (f"노드 인접으로 경로 복원 — 링크 {len(out)}개 사용 · 방향 뒤집음 {n_flip}개"
           + (f" · **{dropped}개 버림**(갈래·다른 성분)" if dropped else ""))
    return out, why, dropped


def pick_longest_course(gpx):
    """코스별로 **걸을 수 있는 단일 경로**를 재서 가장 긴 것을 고른다.

    🔴 [14차 발견] `course_type` 하나가 **한 줄기 길이 아니라 망(網)**이다.
       북한산 실측:

           코스 '4'  링크 712개 · 길이 합 10,001 m
                     → 걸을 수 있는 최장 단일 경로 **1,125 m** (링크 79개)
                        나머지 633개는 갈래·다른 성분

       종전에는 **길이 합**으로 코스를 골랐다. 그래서 "공식 GPX 최장 코스
       10.00 km" 라고 말해 왔는데, 그건 걸을 수 있는 길이 아니라 그 망의
       총연장이었다. 파일 순서대로 이어 만든 폴리라인은 그 망을 지그재그로
       훑은 33.3 km 짜리였다.

       45분 세션이 걷는 것은 **한 줄기 길**이다. 그러므로 기준을 바꾼다 —
       합이 아니라 **최장 경로**로 고른다.

    ⚠️ 두 숫자를 함께 돌려준다(`sums`·`paths`). 합만 보면 다시 같은 착각을 한다.
    """
    links = gpx.get("trail_links") or []
    by = {}
    for l in links:
        by.setdefault(str(l.get("course_type")), []).append(l)
    if not by:
        raise SystemExit("trail_links 가 비었습니다.")
    sums = {k: sum(float(l.get("length_m") or 0.0) for l in v) for k, v in by.items()}
    paths, ordered = {}, {}
    for k, v in by.items():
        o, _why, _drop = order_links(v)
        ordered[k] = o
        paths[k] = sum(float(l.get("length_m") or 0.0) for l in o)

    # ── 코스를 **교차점에서** 잇는다 ──────────────────────────
    # 🔴 [14차] `course_type` 은 GPX 트랙 번호이지 산의 길이 아니다. 산에는
    #    등산로망이 하나 있고, 실제 산행은 **교차점에서 갈아타며** 걷는다.
    #    코스별로 따로 보면 북한산 최장 한 줄기가 2.32 km 밖에 안 나온다.
    #
    #    ⚠️ 이 파일의 종전 경고 "여러 코스를 이으면 코스 사이에 **없는 길**이
    #       생긴다" 는 여전히 옳다 — 다만 그것은 **끝과 끝을 그냥 붙일 때**의
    #       얘기다. 여기서는 붙이지 않는다. `order_links` 가 **같은 노드를
    #       공유하는 링크만** 잇는다(연결 성분). 공유 노드가 없으면 애초에
    #       다른 성분이라 이어지지 않는다 — 없는 길이 생길 수 없다.
    all_links = list(links)
    merged, merged_why, _md = order_links(all_links)
    merged_len = sum(float(l.get("length_m") or 0.0) for l in merged)

    best = max(sorted(paths), key=lambda k: paths[k])
    lens = {"sums": sums, "paths": paths,
            "merged_m": merged_len, "merged_why": merged_why,
            "per_course_best": best, "per_course_best_m": paths[best]}
    # 이어 걸어서 더 길어지면 그것이 실제 노선이다.
    if merged_len > paths[best] * 1.05:
        return "merged", merged, lens
    return best, ordered[best], lens


def _trailheads(search_dirs):
    """들머리 POI 목록. 산출 폴더 → 원본 폴더 순으로 찾는다."""
    for d in search_dirs:
        p = os.path.join(d, "trailhead_poi.json")
        if os.path.exists(p):
            try:
                th = json.load(open(p, encoding="utf-8")).get("trailheads") or []
            except Exception:
                th = []
            if th:
                return th
    return []


def _orient(lat, lon, alt, search_dirs, mountain):
    """폴리라인의 어느 끝이 들머리인가. 반환: ("kept"|"reversed", 근거 문자열)

    ⚠️ 무엇으로 판정했는지를 **함께** 돌려준다. 실측 들머리로 정한 것과
       고도로 짐작한 것은 같은 값이라도 다른 주장이다."""
    import math
    # 들머리 파일은 **산출 폴더 → 원본 폴더** 순으로 찾는다. 정박점 세트를 나눠
    # 만들 때 GPX 원본은 data/ 에 있고 들머리는 세트 폴더에 있기 때문이다.
    th = _trailheads(search_dirs)
    if True:
        if th:
            def near(la, lo):
                best = float("inf")
                for t in th:
                    dy = (t["lat"] - la) * 111_320.0
                    dx = (t["lon"] - lo) * 111_320.0 * math.cos(math.radians(la))
                    best = min(best, math.hypot(dx, dy))
                return best
            d0, d1 = near(lat[0], lon[0]), near(lat[-1], lon[-1])
            keep = d0 <= d1
            return (("kept" if keep else "reversed"),
                    f"MEASURED:들머리 POI {len(th)}점 — 시작점 {d0:.0f}m / "
                    f"끝점 {d1:.0f}m 중 가까운 쪽을 index 0 으로")
    av = [a for a in alt if a is not None]
    if len(av) >= 2 and alt[0] is not None and alt[-1] is not None:
        keep = float(alt[0]) <= float(alt[-1])
        return (("kept" if keep else "reversed"),
                f"PLACEHOLDER:고도 대리 — 시작 {alt[0]:.0f}m / 끝 {alt[-1]:.0f}m "
                "(들머리가 더 낮다는 가정. trailhead_poi.json 이 있으면 그것을 쓴다)")
    return ("kept", "PLACEHOLDER:판정 근거 없음 — GPX 파일 순서를 그대로 둔다")


def _exit_distance(lat, lon, trailheads):
    """각 노드에서 **가장 가까운 실측 들머리**까지의 하산거리(m).

    왜 필요한가 (11차 실측)
      `_trail_arc_length` 는 **index 0 을 들머리로 간주**한다. 그런데 북한산
      최장 코스는 양 끝이 실측 들머리에서 **618m · 1,035m** 떨어져 있다.
      이 트랙은 들머리에서 시작하지 않는다(능선 구간만 기록된 것으로 보인다).
      방향은 맞아도 **기준점이 틀렸다** — 그래서 코스 중간에 있는 세션의
      '들머리까지 남은 거리' 가 최대 10km 로 잡히고, 일몰 전 하산 불가가
      쏟아졌다(F3 즉시 하산 175 → 32,743건).

    실제 산행은 그렇지 않다. 북한산에는 들머리가 26개 있고, 능선 어디서든
    **가장 가까운 하산로**로 내려간다. 그것을 그대로 계산한다.

        exit_dist[i] = min over 들머리 t ( |arc[i] − arc[j_t]| + r_t )
        j_t = 들머리 t 에 가장 가까운 노드 · r_t = 그때 남는 직선거리

    ⚠️ r_t 를 빼지 않는다. 들머리가 노선에서 618m 떨어져 있으면 그 618m 는
       실제로 더 걸어야 하는 거리다. 0 으로 두면 하산을 실제보다 쉽게 만든다.
    """
    import math
    n = len(lat)
    seg = [0.0]
    for i in range(1, n):
        dy = (lat[i] - lat[i - 1]) * 111_320.0
        dx = ((lon[i] - lon[i - 1]) * 111_320.0
              * math.cos(math.radians(0.5 * (lat[i] + lat[i - 1]))))
        seg.append(seg[-1] + math.hypot(dx, dy))
    arc = seg
    best = [float("inf")] * n
    used = []
    for t in trailheads:
        jt, rt = 0, float("inf")
        for i in range(n):
            dy = (t["lat"] - lat[i]) * 111_320.0
            dx = (t["lon"] - lon[i]) * 111_320.0 * math.cos(math.radians(lat[i]))
            d = math.hypot(dx, dy)
            if d < rt:
                jt, rt = i, d
        used.append({"poi_name": t.get("poi_name", ""), "node": jt,
                     "gap_m": round(rt, 1)})
        base = arc[jt]
        for i in range(n):
            v = abs(arc[i] - base) + rt
            if v < best[i]:
                best[i] = v
    return [round(v, 1) for v in best], used, arc


def build(mountain, data_dir=DATA_DIR, out_dir=DATA_DIR, dry_run=False):
    gpx = _load_gpx(mountain, data_dir)
    nodes = {n["node_id"]: n for n in (gpx.get("trail_nodes") or [])}
    course, links, lens = pick_longest_course(gpx)
    sums, paths = lens["sums"], lens["paths"]
    total_m = (lens["merged_m"] if course == "merged" else paths[course])
    print(f"{mountain}: 코스 {len(sums)}개 — **걸을 수 있는 단일 경로**로 고릅니다")
    for k in sorted(paths, key=lambda x: -paths[x])[:6]:
        mark = "  ← 채택" if k == course else ""
        print(f"     코스 {k:<6} 망 총연장 {sums[k]/1000:6.2f} km · "
              f"최장 경로 {paths[k]/1000:6.2f} km{mark}")
    _mk = "  ← 채택" if course == "merged" else ""
    print(f"     {'교차점 연결':<6} 망 총연장 {sum(sums.values())/1000:6.2f} km · "
          f"최장 경로 {lens['merged_m']/1000:6.2f} km{_mk}")
    if course == "merged":
        print(f"     → 코스를 **교차점에서 갈아타며** 걸으면 "
              f"{lens['per_course_best_m']/1000:.2f} km → "
              f"{lens['merged_m']/1000:.2f} km. 없는 길을 만들지 않습니다 — "
              "같은 노드를 공유하는 링크만 잇습니다.")
    if sum(sums.values()) > total_m * 1.05:
        print(f"     ⚠️ 산 전체 망 {sum(sums.values())/1000:.2f} km 중 "
              f"{total_m/1000:.2f} km 만 한 줄기입니다 — 나머지는 갈래입니다.")
    print(f"  채택: {'교차점 연결 노선' if course == 'merged' else f'코스 {course!r}'}"
          f" · 한 줄기 {total_m/1000:.2f} km (링크 {len(links)}개)")
    if total_m < MIN_COURSE_M:
        raise SystemExit(
            f"걸을 수 있는 최장 단일 경로가 {total_m:.0f} m 로 "
            f"{MIN_COURSE_M:.0f} m 미만입니다.\n"
            "  ⚠️ 코스의 **망 총연장**과 혼동하지 마십시오 — 위 표에서 두 값이 "
            "크게 다르면\n"
            "     그 코스는 한 줄기 길이 아니라 갈래가 많은 망입니다.\n"
            "  → 45분 세션이 코스를 벗어납니다. 다른 산·다른 GPX 를 쓰거나, "
            "여러 코스를 잇는\n"
            "     규격(교차점에서 이어 걷기)을 먼저 정해야 합니다.")

    # 정렬된 링크를 이어 폴리라인을 만든다(끝점 = 다음 시작점).
    #
    # 🔴 [14차 발견 · 미해결] **파일 순서가 걷는 순서가 아니다.**
    #    북한산 실측: 링크 길이 합(length_m) 10.00 km 인데 이 폴리라인의 점을
    #    순서대로 이어 재면 **33.3 km** 다(3.3배). 링크가 노선을 따라 정렬돼
    #    있지 않아 폴리라인이 왔다 갔다 한다.
    #
    #    영향 범위 — 점 **순서**에 의존하는 모든 것:
    #      · _trail_arc_length / exit_dist  (하산 잔여거리)
    #      · build_relief_wave 의 극값 간격 (그래서 그쪽에 방어벽을 세웠다)
    #    영향 **없는** 것 — 점 **집합**만 쓰는 것:
    #      · 지정로 최근접거리(off_trail_dist_m) · 위험 POI 접합
    #
    #    ⚠️ 고치려면 링크를 노드 그래프로 이어 실제 경로 순서로 정렬해야 한다.
    #       그 전까지 **점 순서를 노선 순서로 가정하는 새 코드를 넣지 말 것.**
    #       build_relief_wave 가 length_m 와 대조해 3.3배 어긋나면 멈춘다.
    lat, lon, alt = [], [], []
    prev_end = None
    for l in links:
        s, e = nodes.get(l["start_node_id"]), nodes.get(l["end_node_id"])
        if s is None or e is None:
            continue
        if prev_end != l["start_node_id"]:
            lat.append(float(s["lat"])); lon.append(float(s["lon"]))
            alt.append(None if s.get("altitude_m") is None else float(s["altitude_m"]))
        lat.append(float(e["lat"])); lon.append(float(e["lon"]))
        alt.append(None if e.get("altitude_m") is None else float(e["altitude_m"]))
        prev_end = l["end_node_id"]

    # ── 방향 정박 ────────────────────────────────────────────
    # ⚠️ _trail_arc_length 는 **index 0 을 들머리로 간주**한다. 그런데 GPX 트랙의
    #    방향은 기록한 사람이 어느 쪽으로 걸었는지에 달려 있다. 정상에서 내려오며
    #    기록했다면 index 0 이 정상이고, 그러면 descent_dist_m("들머리까지 남은
    #    거리")가 정확히 거꾸로 나온다.
    #    **가정하지 않고 정박한다** — safe_db pois.cate_cd=100000(들머리) 실측 좌표
    #    에 어느 끝이 가까운지 본다. 그 파일이 없으면 고도로 대리하되(들머리가 낮다)
    #    등급을 낮춰 **말한다**. 조용히 가정하지 않는다.
    _TH = _trailheads((out_dir, data_dir))
    orient, orient_origin = _orient(lat, lon, alt, (out_dir, data_dir), mountain)
    if orient == "reversed":
        lat, lon, alt = lat[::-1], lon[::-1], alt[::-1]
    print(f"  방향: {orient}  ({orient_origin})")

    # ── 하산거리 기준점 ──────────────────────────────────────
    exit_dist, exit_used, arc = None, None, None
    if _TH:
        exit_dist, exit_used, arc = _exit_distance(lat, lon, _TH)
        print(f"  하산거리 기준: 실측 들머리 {len(_TH)}점 · "
              f"exit_dist p50 {sorted(exit_dist)[len(exit_dist)//2]:.0f}m "
              f"· max {max(exit_dist):.0f}m")
        gaps = sorted(u["gap_m"] for u in exit_used)
        print(f"     노선↔들머리 최단 간극 {gaps[0]:.0f}m (최대 {gaps[-1]:.0f}m)")
    else:
        print("  하산거리 기준: ⚠️ 들머리 POI 없음 — index 0 을 들머리로 **가정**한다")

    # ── 노선이 세션을 담을 만큼 긴가 ─────────────────────────
    # 45분 세션은 35~60 m/분으로 1,575~2,700 m 를 걷는다. 노선이 그보다 짧으면
    # 빠른 사람이 **끝을 넘어간다.** 값을 만들어 덮지 않고 사실을 적는다.
    network_m = sum(lens["sums"].values())
    _sess_max_m = 45 * 60.0
    _short_note = ""
    if total_m < _sess_max_m:
        _short_note = (f". 🔴 45분 세션 상한 보행거리 {_sess_max_m:,.0f} m 보다 "
                       f"노선이 짧다({total_m:,.0f} m) — 빠른 세션은 노선 끝을 "
                       "넘어선다. GPX 원본이 코스별로 끊겨 있어 한 줄기가 "
                       "여기까지다(교차점 연결로도 늘지 않았다)")
        print(f"  🔴 노선 {total_m:,.0f} m 가 45분 세션 상한 {_sess_max_m:,.0f} m "
              "보다 짧습니다 — 빠른 세션은 노선 끝을 넘어섭니다.")
        print("     GPX 원본이 코스별로 끊겨 있어 한 줄기가 여기까지입니다. "
              "정박점 문장에 그대로 적습니다.")

    n_alt = sum(1 for a in alt if a is not None)
    print(f"  폴리라인 점 {len(lat):,} · 고도 있음 {n_alt:,}"
          f" ({100.0*n_alt/max(len(alt),1):.1f}%)")
    print(f"  lat {min(lat):.4f}~{max(lat):.4f} · lon {min(lon):.4f}~{max(lon):.4f}")
    if n_alt:
        av = [a for a in alt if a is not None]
        print(f"  고도 {min(av):.0f}~{max(av):.0f} m")

    obj = {"lat": lat, "lon": lon, "altitude_m": alt,
           "mountain": mountain, "course_type": course,
           "orientation": orient, "orientation_origin": orient_origin,
           "exit_dist_m": exit_dist,
           "exit_dist_origin": (
               (f"MEASURED:실측 들머리 {len(_TH)}점까지의 노선 하산거리 "
                f"(노선↔들머리 간극 포함)") if exit_dist else
               "PLACEHOLDER:들머리 POI 없음 — 폴리라인 index 0 을 들머리로 가정"),
           "exit_trailheads": exit_used,
           "length_m": round(total_m, 1),
           # ⚠️ 방향 판정을 **정박점 문자열에 넣는다.** 산출물에만 적으면
           #    아무도 안 본다 — 실제로 11차에 방향이 '고도 대리' 인지 '실측
           #    들머리' 인지 모른 채로 지나갔다. 등급도 방향 근거를 따라간다:
           #    들머리를 짐작한 지정로는 MEASURED 라고 말할 수 없다.
           # ⚠️ [14차] 종전 문장은 "최장 코스 #4 (10.00 km)" 였다. 10.00 km 는
           #    걸을 수 있는 길이가 아니라 **그 코스 망의 총연장**이었고, 실제
           #    폴리라인은 그 망을 지그재그로 훑은 33.3 km 짜리였다.
           #    이제 **한 줄기 길이**를 적고, 산 전체 망과 나란히 둔다.
           "anchor_origin": ((f"MEASURED:공식 GPX {mountain} 한 줄기 노선 "
                              f"{total_m/1000:.2f} km (코스 #{course} · 점 {len(lat)}"
                              f" · 산 전체 망 {network_m/1000:.2f} km 중)"
                              f" · 방향 {orient}({orient_origin.split(':')[0]})"
                              + _short_note)
                             if orient_origin.startswith("MEASURED") else
                             (f"PLACEHOLDER:들머리 방향 미정박 — 공식 GPX "
                              f"{mountain} 한 줄기 노선 {total_m/1000:.2f} km "
                              f"(코스 #{course}) · {orient_origin}" + _short_note)),
           "note": ("한 코스만 쓴다. 여러 코스를 이으면 코스 사이에 없는 길이 "
                    "생기고 세션이 그 위를 걷는다."),
           "altitude_note": ("고도는 실려 있지만 파이프라인이 쓰는지는 별개다 — "
                             "altitude_field 는 아직 PLACEHOLDER 다.")}
    if dry_run:
        print("  (dry-run — 파일을 쓰지 않습니다)")
        return None
    os.makedirs(out_dir, exist_ok=True)
    p = os.path.join(out_dir, "trail_network.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    print(f"wrote {p}  ({os.path.getsize(p)/1024:.0f} KB)")
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mountain", required=True)
    ap.add_argument("--data-dir", default=DATA_DIR)
    ap.add_argument("--out", default=DATA_DIR)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    build(a.mountain, a.data_dir, a.out, a.dry_run)


if __name__ == "__main__":
    main()
