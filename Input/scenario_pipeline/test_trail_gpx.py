# -*- coding: utf-8 -*-
"""
test_trail_gpx.py — 공식 GPX 적재 회귀 검사 (파일 없이)
=========================================================
`build_trail_gpx.py` 를 **합성 GPX** 로 검증한다. data.go.kr 파일을 받기 전에,
그리고 받은 뒤에도 CI 에서 돌 수 있어야 하므로 실물에 의존하지 않는다.

## 무엇을 잡는가

  [1] 경사·거리 산수가 맞는가 — 손계산과 대조
  [2] 🔴 고도 없는 트랙 → `slope_deg` 가 **None** 인가 (0 이 아니라)
      '평지' 와 '고도 모름' 을 같은 값으로 내면 A1·F4 가 완경사로 오판한다.
  [3] 짧은 구간(<MIN_LINK_M)은 링크로 만들지 않는가
      10m 미만에서는 경사가 고도 잡음에 지배된다.
  [4] 비현실적 경사(>MAX_SLOPE_DEG)는 None 인가
  [5] 산 이름 미매칭 파일을 **버리지 않고 보고**하는가
  [6] 산출이 DB `trail_nodes`/`trail_links` 스키마와 맞는가
"""
from __future__ import annotations

import math
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import build_trail_gpx as G    # noqa: E402

_fails = []


def check(cond, label, detail=""):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    if not cond:
        _fails.append(label)


def write_gpx(path, name, pts):
    def pt(p):
        la, lo, ele = p
        e = "" if ele is None else f"<ele>{ele:.1f}</ele>"
        return f'<trkpt lat="{la:.6f}" lon="{lo:.6f}">{e}</trkpt>'
    with open(path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0"?>'
                '<gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">'
                f'<trk><name>{name}</name><trkseg>'
                + "".join(pt(p) for p in pts) + "</trkseg></trk></gpx>")


def main():
    NAMES = {"북한산", "관악산", "청계산"}
    tmp = tempfile.mkdtemp()

    print("\n[1] 경사·거리 산수")
    # 위도 0.00020(=22.2m) · 경도 0.00010 · 고도 +3.4m
    pts = [(37.6600 + i * 0.00020, 126.9800 + i * 0.00010, 420.0 + i * 3.4)
           for i in range(6)]
    write_gpx(os.path.join(tmp, "북한산_A.gpx"), "북한산 백운대", pts)
    (tr, tid), err = G.parse_gpx(os.path.join(tmp, "북한산_A.gpx"))
    check(err is None and len(tr) == 1 and len(tr[0][1]) == 6, "GPX 파싱")
    nodes, links, _, _nb = G.build_links("북한산", tr, 0)
    d_hand = math.hypot(0.00020 * 111000,
                        0.00010 * 111000 * math.cos(math.radians(37.66)))
    s_hand = math.degrees(math.atan2(3.4, d_hand))
    check(abs(links[0]["length_m"] - d_hand) < 0.5,
          "길이가 손계산과 일치", f"{links[0]['length_m']}m vs {d_hand:.1f}m")
    check(abs(links[0]["slope_deg"] - s_hand) < 0.05,
          "경사가 손계산과 일치", f"{links[0]['slope_deg']}° vs {s_hand:.2f}°")
    check(nodes[0]["altitude_m"] == 420.0, "고도가 노드에 실린다")

    print("\n[2] 🔴 고도 없는 트랙 → slope_deg = None (0 아님)")
    pts_no = [(37.4050 + i * 0.00018, 126.9370 + i * 0.00012, None) for i in range(6)]
    write_gpx(os.path.join(tmp, "관악산_B.gpx"), "관악산 연주대", pts_no)
    (tr2, _t2), _ = G.parse_gpx(os.path.join(tmp, "관악산_B.gpx"))
    n2, l2, _, _ = G.build_links("관악산", tr2, 0)
    check(all(x["slope_deg"] is None for x in l2),
          "전 링크 slope_deg = None", f"고유값 {sorted({str(x['slope_deg']) for x in l2})}")
    check(all(x["altitude_m"] is None for x in n2), "전 노드 altitude_m = None")
    check(all(x["length_m"] > 0 for x in l2), "길이는 그래도 나온다 (기하는 있다)")
    G.assign_difficulty(l2)
    check(all(x["difficulty"] is None for x in l2),
          "난이도도 None — 경사를 모르면 난이도를 모른다")
    # 결함 주입: 0 으로 채우면 어떻게 되는가
    import f4_params as F4P
    check(0.0 < F4P.SLOPE_LO,
          "🔴 0 으로 채우면 SLOPE_LO 아래 = '완경사' 로 읽힌다 (그래서 None 이다)",
          f"SLOPE_LO={F4P.SLOPE_LO}° · 0 은 난이도 1 이 된다")

    print("\n[3] 짧은 구간은 링크로 만들지 않는다")
    # 1m 간격 — MIN_LINK_M(10m) 미만
    tiny = [(37.6600 + i * 0.000009, 126.9800, 420.0 + i * 0.4) for i in range(8)]
    write_gpx(os.path.join(tmp, "청계산_C.gpx"), "청계산 원터골", tiny)
    (tr3, _t3), _ = G.parse_gpx(os.path.join(tmp, "청계산_C.gpx"))
    n3, l3, _, _ = G.build_links("청계산", tr3, 0)
    check(len(l3) == 0, f"1m 간격 8점 → 링크 0개 (MIN_LINK_M={G.MIN_LINK_M:.0f}m)",
          f"{len(l3)}개")
    # 만약 만들었다면 경사가 얼마나 튀는지 — 이 검사의 이유
    s_tiny = math.degrees(math.atan2(0.4, 1.0))
    check(s_tiny > 20.0,
          "🔴 1m 구간에서 고도 0.4m 잡음이면 경사가 튄다 (그래서 거른다)",
          f"{s_tiny:.1f}° — 실제로는 완만한 길이다")

    print("\n[3b] 🔴 끊긴 자리(>MAX_LINK_M)는 링크로 만들지 않는다")
    # 실측: GPX 한 파일 안에 최대 3,485m 점프가 있다. 구간의 1.86%%가
    # 총연장의 79.8%%를 만든다 — 이으면 산을 가로지르는 가짜 선분이 된다.
    jump = [(37.6600, 126.9800, 400.0), (37.6602, 126.9802, 402.0),
            (37.7000, 127.0300, 500.0),          # 약 5km 점프
            (37.7002, 127.0302, 502.0)]
    write_gpx(os.path.join(tmp, "북한산_E.gpx"), "북한산 점프", jump)
    (tr5, _t5), _ = G.parse_gpx(os.path.join(tmp, "북한산_E.gpx"))
    _n5, l5, _, nb = G.build_links("북한산", tr5, 0)
    check(nb == 1, "점프 1개를 끊긴 자리로 센다", f"n_break={nb}")
    check(all(x["length_m"] <= G.MAX_LINK_M for x in l5),
          f"전 링크가 {G.MAX_LINK_M:.0f}m 이하", f"최대 {max(x['length_m'] for x in l5):.1f}m")
    check(len(l5) == 2, "점프 전후 구간은 각각 살아남는다", f"{len(l5)}개")

    print("\n[4] 비현실적 경사는 None")
    steep = [(37.6600, 126.9800, 400.0), (37.6602, 126.9800, 500.0)]  # 22m 에 100m 상승
    write_gpx(os.path.join(tmp, "북한산_D.gpx"), "북한산 급경사", steep)
    (tr4, _t4), _ = G.parse_gpx(os.path.join(tmp, "북한산_D.gpx"))
    _n4, l4, _, _ = G.build_links("북한산", tr4, 0)
    raw = math.degrees(math.atan2(100.0, 22.2))
    check(len(l4) == 1 and l4[0]["slope_deg"] is None,
          f"경사 {raw:.0f}° > {G.MAX_SLOPE_DEG:.0f}° → None (0 이나 상한값 아님)",
          f"{l4[0]['slope_deg']}")

    print("\n[5] 🔴 폴더 이름 매칭 — 부분 일치로 틀린 산에 붙이지 않는다")
    import unicodedata as ud
    N2 = {"북한산", "수리산", "지리산"}
    check(G.match_mountain("북한산", N2) == "북한산", "정확 일치")
    # 실측 함정 — 이 데이터셋에 실제로 있는 폴더 이름이다
    check(G.match_mountain("백수리산", N2) is None,
          "'백수리산' → None  (부분 일치면 수리산에 붙는다)")
    check(G.match_mountain("사량도 지리산", N2) is None,
          "'사량도 지리산' → None  (통영 섬 산이 지리산이 되면 안 된다)")
    check(G.match_mountain("지리산 국립공원", N2) == "지리산",
          "행정 접미만 떼고 다시 본다", "'국립공원' 제거 → 지리산")
    check(G.match_mountain("무명봉", N2) is None, "모르는 산 → None")
    # 🔴 NFD — macOS 압축은 한글을 자모 분리해서 넣는다
    nfd = ud.normalize("NFD", "북한산")
    check(nfd != "북한산", "NFD 와 NFC 는 다른 문자열이다", f"len {len(nfd)} vs 3")
    check(G.match_mountain(nfd, N2) == "북한산",
          "NFD 폴더명도 매칭된다 (정규화 안 하면 706개 전부 미매칭)")

    print("\n[6] DB trail_nodes / trail_links 스키마 정합")
    want_n = {"node_id", "mountain_id", "lat", "lon", "altitude_m", "node_type"}
    want_l = {"link_id", "mountain_id", "start_node_id", "end_node_id", "length_m",
              "slope_deg", "course_type", "popular", "legal", "surface",
              "difficulty", "geometry"}
    check(want_n <= set(nodes[0]), "노드 컬럼 일치",
          f"부족 {sorted(want_n - set(nodes[0]))}" if not want_n <= set(nodes[0]) else "")
    check(want_l <= set(links[0]), "링크 컬럼 일치",
          f"부족 {sorted(want_l - set(links[0]))}" if not want_l <= set(links[0]) else "")
    g = links[0]["geometry"]
    check(isinstance(g, list) and all(set(x) == {"lat", "lon"} for x in g),
          "geometry 형식 = [{lat, lon}, …] (DB 더미 행과 동일)", f"{g}")
    ids = [n["node_id"] for n in nodes]
    check(len(ids) == len(set(ids)), "node_id 중복 없음")
    check(links[0]["start_node_id"] == nodes[0]["node_id"], "링크가 노드를 참조한다")

    print("\n" + "=" * 62)
    print(f" 결과: {'전항 PASS' if not _fails else f'{len(_fails)}건 실패 — {_fails}'}")
    print("=" * 62)
    return 1 if _fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
