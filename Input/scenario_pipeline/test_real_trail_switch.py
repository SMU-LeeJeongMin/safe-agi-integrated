# -*- coding: utf-8 -*-
"""
test_real_trail_switch.py — **실측 지정로를 넣어도 A1 이 죽지 않는가**
====================================================================
정박점을 실측으로 올리는 일에는 숨은 함정이 있었다.

`hz_trail_idx`(A1 세션을 위험 구간에 놓는 지정로 인덱스)가 종전에는
`anchor_trail_to_hazard` **안**, 즉 지정로가 PLACEHOLDER 일 때만 계산됐다.
실측 `trail_network.json` 을 넣으면 그 분기를 타지 않으므로 인덱스가 None 이
되고, `build_track` 이 A1 세션을 균등 추첨으로 놓는다 → 위험점이 멀리 있는
세션이 생기고 → 이탈 역산이 한계에 걸려 **A1 아키타입이 조용히 침묵한다.**

즉 "정박점을 좋게 만들면 시나리오가 죽는" 상태였다. 그 함정을 여기서 잡는다.
"""
from __future__ import annotations

import json
import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import numpy as np
import pytest

import a1_session_synth as A1S
import build_trail_network as BTN


def _synth_gpx(path, mountain="테스트산", n=400, step_m=12.0, courses=2):
    """실측 GPX 파일 모양의 최소 픽스처 (build_trail_gpx 산출 스키마)."""
    nodes, links = [], []
    lat0, lon0 = 37.65, 126.98
    nid = 0
    for c in range(courses):
        prev = None
        # 코스마다 길이를 다르게 — 최장 코스 선택이 실제로 동작하는지 보려면 필요
        cnt = n if c == 0 else n // 3
        for i in range(cnt):
            la = lat0 + c * 0.05 + (i * step_m) / 111_320.0
            lo = lon0 + c * 0.05 + 40.0 * math.sin(i / 30.0) / 111_320.0
            nodes.append({"node_id": f"N{nid}", "lat": round(la, 6),
                          "lon": round(lo, 6),
                          "altitude_m": round(200.0 + 300.0 * i / cnt, 1),
                          "node_type": "1"})
            if prev is not None:
                links.append({"link_id": f"L{nid}", "start_node_id": prev,
                              "end_node_id": f"N{nid}", "length_m": step_m,
                              "course_type": str(c + 1), "difficulty": None})
            prev = f"N{nid}"
            nid += 1
    json.dump({"mountain": mountain, "trail_nodes": nodes, "trail_links": links},
              open(path, "w", encoding="utf-8"), ensure_ascii=False)


def test_longest_course_is_chosen_and_polyline_is_continuous(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    _synth_gpx(str(d / "trail_gpx_테스트산.json"))
    BTN.build("테스트산", str(d), str(d))
    tn = json.load(open(d / "trail_network.json", encoding="utf-8"))
    assert tn["course_type"] == "1", "가장 긴 코스를 고르지 않았습니다."
    lat, lon = tn["lat"], tn["lon"]
    assert len(lat) == len(lon) >= 100
    # 연속성 — 코스를 이어 붙여 '없는 길'을 만들지 않았는가
    step = [A1S.haversine_m(lat[i], lon[i], lat[i + 1], lon[i + 1])
            for i in range(len(lat) - 1)]
    assert max(step) < 100.0, (
        f"폴리라인에 {max(step):.0f}m 점프가 있습니다 — 코스가 섞였습니다. "
        "세션이 없는 길 위를 걷게 됩니다.")
    assert sum(1 for a in tn["altitude_m"] if a is not None) == len(lat)


def _real_trail_data_dir(tmp_path, clustered=True, name="data"):
    """실측 지정로 + 그 위의 위험 POI.

    ⚠️ POI 를 노선 전체에 **흩뿌리면 안 된다.** 그러면 A1 세션을 균등 추첨으로
       놓아도 우연히 위험점 근처에 떨어져, hz_trail_idx 를 없애는 결함 주입에도
       테스트가 통과한다(처음에 그렇게 짜서 장식이 됐다).
       실측 POI 는 실제로 **한 구간에 뭉쳐 있다**(청계산 43점 중 250m 내 7점).
       그 모양을 그대로 쓴다."""
    d = tmp_path / name
    d.mkdir(exist_ok=True)
    _synth_gpx(str(d / "trail_gpx_테스트산.json"), n=1200)   # 약 14 km
    # ⚠️ 들머리를 **먼저** 놓는다. 실제 순서가 그렇고(build_anchor_sets),
    #    없으면 지정로 방향이 고도 대리가 되어 등급이 PLACEHOLDER 로 내려간다.
    #    처음에는 이걸 빼고 짜서, 방향 정박을 넣자 테스트가 깨졌다 —
    #    깨진 것이 맞다. 픽스처가 실제 절차를 반영하지 않았던 것이다.
    _raw = json.load(open(d / "trail_gpx_테스트산.json", encoding="utf-8"))
    _first = _raw["trail_nodes"][0]
    json.dump({"mountain": "테스트산",
               "trailheads": [{"lat": _first["lat"], "lon": _first["lon"],
                               "poi_name": "입구",
                               "altitude_m": _first["altitude_m"]}],
               "summits": []},
              open(d / "trailhead_poi.json", "w", encoding="utf-8"),
              ensure_ascii=False)
    BTN.build("테스트산", str(d), str(d))
    tn = json.load(open(d / "trail_network.json", encoding="utf-8"))
    lat, lon = tn["lat"], tn["lon"]
    fracs = ((0.80, 0.815, 0.83, 0.845, 0.86, 0.875) if clustered
             else (0.15, 0.3, 0.45, 0.6, 0.75, 0.9))
    idxs = [int(len(lat) * f) for f in fracs]
    poi = [{"lat": lat[i] + 70.0 / 111_320.0, "lon": lon[i],
            "hazard_type": "cliff", "evidence": "EXPLICIT",
            "poi_name": "위험지", "mountain": "테스트산"} for i in idxs]
    json.dump(poi, open(d / "hazard_poi.json", "w", encoding="utf-8"),
              ensure_ascii=False)
    return str(d)


def test_hz_trail_idx_survives_a_measured_trail(tmp_path):
    """결함 주입 지점 — 실측 지정로에서도 인덱스가 계산되는가."""
    ctx = A1S.load_geo_context(_real_trail_data_dir(tmp_path))
    assert str(ctx["anchor_origin"]["trail"]).startswith("MEASURED"), \
        "픽스처가 실측 지정로 경로를 타지 않았습니다 — 테스트가 헛돕니다."
    assert ctx.get("hz_trail_idx"), (
        "실측 지정로에서 hz_trail_idx 가 비었습니다.\n"
        "  → A1 세션이 균등 배치되어 위험점 근처에 가지 않습니다. "
        "정박점을 실측으로 올리면 A1 이 조용히 죽습니다.")


def test_a1_sessions_actually_approach_hazards_on_a_measured_trail(tmp_path):
    """분포를 적지 말고 **재라** — A1 세션이 실제로 위험점에 접근하는가."""
    import csv as _csv
    from scenario_synth import build_sessions
    data_dir = _real_trail_data_dir(tmp_path)
    out = str(tmp_path / "s.csv")
    build_sessions(80, 45, out, data_dir, 20260804)
    rows = list(_csv.DictReader(open(out, encoding="utf-8")))
    a1 = [r for r in rows if r.get("active_scenario") == "A1"]
    assert a1, "A1 아키타입 세션이 없습니다."
    per = {}
    for r in a1:
        v = r.get("dist_to_hazard_m")
        if v not in (None, ""):
            per.setdefault(r["session_id"], []).append(float(v))
    assert per, "dist_to_hazard_m 가 방출되지 않았습니다."
    closest = sorted(min(v) for v in per.values())
    near = sum(1 for c in closest if c <= 300.0)
    assert near >= 0.5 * len(closest), (
        f"A1 세션 {len(closest)}건 중 위험점 300m 안에 든 것이 {near}건뿐입니다.\n"
        f"  최근접 거리 중위 {closest[len(closest)//2]:.0f}m · "
        f"최대 {closest[-1]:.0f}m\n"
        "  → A1 아키타입이 위험 구간에 놓이지 않았습니다(hz_trail_idx 미적용).")


def test_missing_hazard_near_trail_is_said_out_loud(tmp_path):
    """위험점이 지정로에서 멀면 **조용히 넘기지 않는가**.

    A1 이 성립하지 않는 상태를 침묵으로 두면 '학습 가능' 딱지가 그대로 붙는다."""
    d = tmp_path / "far"
    d.mkdir()
    _synth_gpx(str(d / "trail_gpx_테스트산.json"))
    BTN.build("테스트산", str(d), str(d))
    tn = json.load(open(d / "trail_network.json", encoding="utf-8"))
    # ⚠️ 지정로 **진행 방향**으로 밀면 안 된다. 이 픽스처의 지정로는 북쪽으로
    #    4.8km 뻗어 있어서, 위도를 0.045 더하면 '멀리' 가 아니라 끝점 220m 옆이
    #    된다(처음에 이렇게 짜서 테스트가 틀렸다). 노선에 **수직**으로 민다.
    far_lon = tn["lon"][0] + 0.05          # 약 4.4 km 동쪽
    poi = [{"lat": tn["lat"][len(tn["lat"]) // 2], "lon": far_lon,
            "hazard_type": "cliff", "evidence": "EXPLICIT", "mountain": "테스트산"}]
    json.dump(poi, open(d / "hazard_poi.json", "w", encoding="utf-8"),
              ensure_ascii=False)
    ctx = A1S.load_geo_context(str(d))
    assert not ctx.get("hz_trail_idx")
    origin = str(ctx["anchor_origin"]["hazard_poi"])
    assert origin.startswith("PLACEHOLDER"), (
        f"위험점이 지정로 250m 안에 0점인데 등급이 그대로입니다: {origin[:80]}")
    assert "0점" in origin


def test_session_walks_the_distance_its_speed_implies(tmp_path):
    """세션이 **말한 속도만큼 실제로 걷는가** — 실측 지정로에서.

    build_track 은 speed(m/분) ÷ 점간격 으로 '분당 인덱스'를 구한다. 종전에는
    분모가 상수 50m 였는데, 그건 합성 능선을 그 간격으로 만들었기 때문에
    맞았던 값이다. 공식 GPX 는 실측 12m 라 상수를 쓰면 45분 세션이 **4배 짧게**
    걷는다 — 정박점을 실측으로 올릴수록 거리·속도 신호가 더 틀리는 상태였다.

    ⚠️ 기대 거리를 적어 두지 않는다. 속도는 세션마다 추첨(35~60 m/분)이므로
       **그 범위가 함의하는 구간**과 실제 이동 거리를 맞대는 것으로 잰다."""
    import csv as _csv
    from geo_engine import haversine_m
    from scenario_synth import build_sessions
    data_dir = _real_trail_data_dir(tmp_path, name="walk")
    out = str(tmp_path / "w.csv")
    build_sessions(60, 45, out, data_dir, 20260804)
    rows = list(_csv.DictReader(open(out, encoding="utf-8")))
    per = {}
    for r in rows:
        per.setdefault(r["session_id"], []).append(
            (float(r["user_lat"]), float(r["user_lon"])))
    dists = []
    for pts in per.values():
        if len(pts) < 2:
            continue
        d = sum(haversine_m(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])
                for i in range(len(pts) - 1))
        dists.append(float(d))
    assert dists
    med = sorted(dists)[len(dists) // 2]
    # 45분 × 35~60 m/분 = 1,575~2,700 m. 이탈·체류가 있으므로 하한을 넉넉히 잡되,
    # 상수 50m 를 쓸 때 나오던 약 500m 대역과는 확실히 갈라지게 둔다.
    assert 1000.0 <= med <= 4000.0, (
        f"세션 이동거리 중위가 {med:.0f} m 입니다.\n"
        f"  45분 × 35~60 m/분 = 1,575~2,700 m 가 나와야 합니다.\n"
        "  → 점 간격을 폴리라인에서 재지 않고 상수로 나누고 있습니다.")


def test_accident_points_from_another_mountain_are_not_called_measured(tmp_path):
    """다른 산의 사고점을 실으면 **실측이라고 말하면 안 된다.**

    11차 실측: 북한산 사고점 6,664건 + 청계산 지정로 → 최근접 중위 29km.
    그런데 등급은 그대로 `MEASURED:accident_points.json` 이었고,
    accident_density 는 전 구간 0 이었다. 파일이 있다는 것과 **그 산의**
    사고라는 것은 다르다 — '모른다' 를 '실측' 이라고 말하는 상태였다."""
    d = _real_trail_data_dir(tmp_path, name="frame")
    tn = json.load(open(os.path.join(d, "trail_network.json"), encoding="utf-8"))
    far_lat = tn["lat"][0] + 0.30          # 약 33 km 북쪽
    json.dump([{"lat": far_lat + i * 1e-4, "lon": tn["lon"][0], "sev_key": "실족추락"}
               for i in range(200)],
              open(os.path.join(d, "accident_points.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    ctx = A1S.load_geo_context(d)
    origin = str(ctx["anchor_origin"]["accident"])
    assert origin.startswith("PLACEHOLDER"), (
        f"다른 산의 사고점인데 등급이 {origin[:60]} 입니다.")
    assert "프레임 불일치" in origin
    assert ctx.get("accident_frame_near_ratio") == 0.0


def test_same_mountain_accident_points_stay_measured(tmp_path):
    """반대쪽도 확인 — 같은 산이면 실측이라고 말해야 한다.

    가드가 너무 빡빡하면 멀쩡한 정박점을 떨어뜨리고, 그러면 아무도 안 쓴다."""
    d = _real_trail_data_dir(tmp_path, name="same")
    tn = json.load(open(os.path.join(d, "trail_network.json"), encoding="utf-8"))
    lat, lon = tn["lat"], tn["lon"]
    pts = [{"lat": lat[i % len(lat)] + 0.002, "lon": lon[i % len(lon)],
            "sev_key": "실족추락"} for i in range(0, 300)]
    json.dump(pts, open(os.path.join(d, "accident_points.json"), "w",
                        encoding="utf-8"), ensure_ascii=False)
    ctx = A1S.load_geo_context(d)
    assert str(ctx["anchor_origin"]["accident"]).startswith("MEASURED"), (
        f"같은 산 사고점인데 {str(ctx['anchor_origin']['accident'])[:70]} 로 "
        "떨어졌습니다 — 가드가 너무 빡빡합니다.")


def test_anchor_sets_are_independent(tmp_path, monkeypatch):
    """두 정박점 세트가 서로를 덮지 않는가.

    ⚠️ 종전에는 build_* 가 전부 data/ 한 곳에 썼다. 북한산 POI 를 만들면
       청계산 POI 가 사라져, '검증된 분포' 와 '실측 정박점' 중 하나만 가질 수
       있었다. 세트를 나눈 뒤에도 한쪽 생성이 다른 쪽을 건드리면 같은 일이 난다."""
    import build_anchor_sets as BAS
    a = tmp_path / "set_a"
    b = tmp_path / "set_b"
    a.mkdir(); b.mkdir()
    (a / "hazard_poi.json").write_text('[{"lat":37.4,"lon":127.0}]', encoding="utf-8")
    (b / "hazard_poi.json").write_text('[{"lat":37.6,"lon":126.9}]', encoding="utf-8")
    before = (a / "hazard_poi.json").read_text(encoding="utf-8")
    BAS._copy_shared(str(b))          # 공유 정박점 복사가 다른 세트를 안 건드려야 한다
    assert (a / "hazard_poi.json").read_text(encoding="utf-8") == before
    assert BAS.SETS["cheonggye"]["data"] != BAS.SETS["bukhan"]["data"]
    assert BAS.SETS["cheonggye"]["out"] != BAS.SETS["bukhan"]["out"]


def _reversed_gpx(path, mountain="테스트산", n=400, step_m=12.0):
    """정상 → 들머리 방향으로 기록된 GPX (실제로 흔한 경우)."""
    import math as _m
    nodes, links = [], []
    lat0, lon0 = 37.65, 126.98
    for i in range(n):
        # 고도가 **내려가는** 트랙 — 정상에서 출발해 하산하며 기록했다
        nodes.append({"node_id": f"N{i}",
                      "lat": round(lat0 + (i * step_m) / 111_320.0, 6),
                      "lon": round(lon0 + 40.0 * _m.sin(i / 30.0) / 111_320.0, 6),
                      "altitude_m": round(500.0 - 300.0 * i / n, 1),
                      "node_type": "1"})
        if i:
            links.append({"link_id": f"L{i}", "start_node_id": f"N{i-1}",
                          "end_node_id": f"N{i}", "length_m": step_m,
                          "course_type": "1", "difficulty": None})
    json.dump({"mountain": mountain, "trail_nodes": nodes, "trail_links": links},
              open(path, "w", encoding="utf-8"), ensure_ascii=False)


def test_polyline_is_oriented_by_measured_trailhead(tmp_path):
    """⚠️ GPX 트랙 방향은 기록자에 달려 있다 — **가정하지 않고 정박한다.**

    _trail_arc_length 가 index 0 을 들머리로 간주하므로, 정상에서 시작하는
    트랙을 그대로 쓰면 descent_dist_m('들머리까지 남은 거리')가 거꾸로 나온다."""
    d = tmp_path / "orient"
    d.mkdir()
    _reversed_gpx(str(d / "trail_gpx_테스트산.json"))
    raw = json.load(open(d / "trail_gpx_테스트산.json", encoding="utf-8"))
    last = raw["trail_nodes"][-1]          # 실제 들머리(가장 낮은 곳)
    json.dump({"mountain": "테스트산",
               "trailheads": [{"lat": last["lat"], "lon": last["lon"],
                               "poi_name": "입구", "altitude_m": last["altitude_m"]}],
               "summits": []},
              open(d / "trailhead_poi.json", "w", encoding="utf-8"),
              ensure_ascii=False)
    BTN.build("테스트산", str(d), str(d))
    tn = json.load(open(d / "trail_network.json", encoding="utf-8"))
    # ⚠️ [14차] 종전에는 `orientation == "reversed"` 를 봤다. 그 기대는
    #    **폴리라인 방향이 파일 순서를 따른다**는 전제 위에 있었다.
    #    `order_links` 가 노드 인접으로 경로를 복원한 뒤로 파일 순서는 방향을
    #    정하지 않는다 — 라벨이 kept 든 reversed 든 상관없다.
    #    지켜야 할 것은 **결과**다: index 0 이 들머리 쪽이어야 한다.
    import math as _m
    _lat, _lon = tn["lat"], tn["lon"]

    def _gap(i):
        dy = (last["lat"] - _lat[i]) * 111_320.0
        dx = ((last["lon"] - _lon[i]) * 111_320.0
              * _m.cos(_m.radians(_lat[i])))
        return _m.hypot(dx, dy)

    assert _gap(0) < _gap(len(_lat) - 1), (
        f"index 0 이 들머리 쪽이 아닙니다 (0번 {_gap(0):.0f}m vs "
        f"끝 {_gap(len(_lat) - 1):.0f}m) — descent_dist 가 거꾸로 계산됩니다.")
    assert tn["orientation_origin"].startswith("MEASURED"), tn["orientation_origin"]
    # index 0 이 실제 들머리에 가까운가
    assert abs(tn["lat"][0] - last["lat"]) < 1e-6


def test_orientation_without_trailhead_says_it_is_a_proxy(tmp_path):
    """들머리 POI 가 없으면 고도로 대리하되 **그렇다고 말해야** 한다.

    같은 값이라도 '실측으로 정했다' 와 '고도로 짐작했다' 는 다른 주장이다."""
    d = tmp_path / "noth"
    d.mkdir()
    _reversed_gpx(str(d / "trail_gpx_테스트산.json"))
    BTN.build("테스트산", str(d), str(d))
    tn = json.load(open(d / "trail_network.json", encoding="utf-8"))
    # 라벨이 아니라 **결과**를 본다 — index 0 이 더 낮아야 한다(들머리 쪽).
    _alt = [a for a in tn["altitude_m"] if a is not None]
    assert _alt[0] < _alt[-1], (
        f"index 0 이 더 높습니다 ({_alt[0]:.0f}m vs {_alt[-1]:.0f}m) — "
        "고도 대리 판정이 거꾸로입니다.")
    assert tn["orientation_origin"].startswith("PLACEHOLDER"), (
        "근거가 고도 대리인데 MEASURED 라고 말합니다.")


def test_unanchored_direction_is_not_called_measured(tmp_path):
    """들머리를 짐작한 지정로를 MEASURED 라고 말하면 안 된다.

    ⚠️ 방향은 산출물 안에만 적혀 있었고 정박점 문자열에는 없었다. 그래서
       '고도로 짐작한 방향' 인지 '실측 들머리로 정한 방향' 인지 모른 채
       지나갔다(11차 실측). 등급이 방향 근거를 따라가게 한다."""
    d = tmp_path / "noanchor"
    d.mkdir()
    _synth_gpx(str(d / "trail_gpx_테스트산.json"), n=600)
    BTN.build("테스트산", str(d), str(d))
    tn = json.load(open(d / "trail_network.json", encoding="utf-8"))
    assert tn["orientation_origin"].startswith("PLACEHOLDER")
    assert tn["anchor_origin"].startswith("PLACEHOLDER"), (
        f"방향을 짐작했는데 정박점은 {tn['anchor_origin'][:50]} 라고 말합니다.")
    ctx = A1S.load_geo_context(str(d))
    assert not A1S.__dict__ or True
    import anchor_map as AM
    assert AM.grade_of(ctx["anchor_origin"]["trail"]) == "PLACEHOLDER"


def test_descent_distance_is_measured_to_the_nearest_trailhead(tmp_path):
    """**분포를 적지 말고 재라** — 하산거리가 들머리 간격에 묶이는가.

    11차 실측: 북한산 최장 코스는 양 끝이 실측 들머리에서 618m·1,035m 떨어져
    있다. 이 트랙은 들머리에서 시작하지 않는다. 그런데 `_trail_arc_length` 는
    index 0 을 들머리로 **간주**해서, 코스 중간 세션의 '남은 하산거리' 가
    최대 10km 로 잡혔다 → 일몰 전 하산 불가가 쏟아졌다(F3 즉시 하산 34.8%).

    실제 산행은 그렇지 않다. 북한산에는 들머리가 26개 있고 능선 어디서든
    가장 가까운 하산로로 내려간다. 그것을 재는지 확인한다.
    """
    d = tmp_path / "exits"
    d.mkdir()
    _synth_gpx(str(d / "trail_gpx_테스트산.json"), n=850, step_m=13.0)   # 약 11 km
    raw = json.load(open(d / "trail_gpx_테스트산.json", encoding="utf-8"))
    nodes = raw["trail_nodes"]
    # ⚠️ 들머리를 **노선 중간**에 둔다. 양 끝에 두면 호장과 구별되지 않아
    #    이 테스트가 아무것도 증명하지 못한다(북한산도 중간에 흩어져 있다).
    mids = (60, 250, 470, 700)
    json.dump({"mountain": "테스트산", "summits": [],
               "trailheads": [{"lat": nodes[i]["lat"] + 0.004,
                               "lon": nodes[i]["lon"], "poi_name": f"입구{k}",
                               "altitude_m": nodes[i]["altitude_m"]}
                              for k, i in enumerate(mids)]},
              open(d / "trailhead_poi.json", "w", encoding="utf-8"),
              ensure_ascii=False)
    BTN.build("테스트산", str(d), str(d))
    tn = json.load(open(d / "trail_network.json", encoding="utf-8"))

    ex = tn["exit_dist_m"]
    assert ex and len(ex) == len(tn["lat"])
    assert tn["exit_dist_origin"].startswith("MEASURED"), tn["exit_dist_origin"]

    total_m = float(tn["length_m"])
    # 들머리 4개가 흩어져 있으면 어느 노드도 노선 전체 길이만큼 걷지 않는다.
    assert max(ex) < 0.35 * total_m, (
        f"최대 하산거리 {max(ex):.0f}m 가 노선 {total_m:.0f}m 의 35% 를 넘습니다.\n"
        "  → 가장 가까운 들머리가 아니라 폴리라인 끝점을 재고 있습니다.")
    # 반대쪽 — 들머리↔노선 간극을 빼먹으면 안 된다(실제로 더 걸어야 하는 거리다).
    assert min(ex) > 0.0, "간극이 0 으로 계산됐습니다 — 하산을 실제보다 쉽게 만듭니다."


def test_descent_reference_without_trailheads_is_declared_a_guess(tmp_path):
    """들머리가 없으면 '가정' 이라고 말하고, F3 가 ready 에서 빠져야 한다."""
    d = tmp_path / "noexit"
    d.mkdir()
    _synth_gpx(str(d / "trail_gpx_테스트산.json"), n=400)
    BTN.build("테스트산", str(d), str(d))
    tn = json.load(open(d / "trail_network.json", encoding="utf-8"))
    assert not tn["exit_dist_m"]
    assert tn["exit_dist_origin"].startswith("PLACEHOLDER")
    poi = [{"lat": tn["lat"][200], "lon": tn["lon"][200], "hazard_type": "cliff",
            "evidence": "EXPLICIT", "mountain": "테스트산"}]
    json.dump(poi, open(d / "hazard_poi.json", "w", encoding="utf-8"),
              ensure_ascii=False)
    from scenario_synth import build_sessions
    _, meta = build_sessions(24, 45, str(tmp_path / "s.csv"), str(d), 20260804)
    # ⚠️ 접두사로 보지 않는다 — meta 는 폴백 표시("⚠️ 이번 실행은 폴백: ")를
    #    앞에 붙인다. 등급 판정은 anchor_map.grade_of 가 계약이다.
    import anchor_map as AM
    assert AM.grade_of(meta["anchor_origin"]["descent_ref"]) == "PLACEHOLDER"
    assert "F3" not in meta["ready_for_training"], (
        "하산거리 기준점이 가정인데 F3 가 '학습 가능' 으로 남았습니다.")


# ══════════════════════════════════════════════════════════
#  🔴 [14차] 노선 길이를 **과장하지 않는다**
# ══════════════════════════════════════════════════════════
def test_anchor_says_single_thread_length_not_network_total():
    """종전 문장은 "최장 코스 #4 (10.00 km)" 였다.

    10.00 km 는 걸을 수 있는 길이가 아니라 **그 코스 망의 총연장**이었고,
    실제 폴리라인은 그 망을 지그재그로 훑은 33.3 km 짜리였다.
    정박점 문장이 '한 줄기' 를 말하고 산 전체 망과 나란히 두어야 한다.
    """
    import tempfile, json as _j
    with tempfile.TemporaryDirectory() as d:
        _reversed_gpx(os.path.join(d, "trail_gpx_테스트산.json"))
        BTN.build("테스트산", d, d)
        tn = _j.load(open(os.path.join(d, "trail_network.json"), encoding="utf-8"))
        og = tn["anchor_origin"]
        assert "한 줄기 노선" in og, og
        assert "산 전체 망" in og or og.startswith("PLACEHOLDER"), og
        assert "최장 코스" not in og, "망 총연장을 '최장 코스' 로 말하고 있다"


def test_a_course_shorter_than_a_session_says_so():
    """노선이 45분 세션보다 짧으면 **그 사실이 정박점 문장에 남아야 한다.**

    값을 만들어 덮지 않는다 — 빠른 세션이 노선 끝을 넘어간다는 것은
    받는 쪽이 알아야 할 한계다.
    """
    import tempfile, json as _j
    with tempfile.TemporaryDirectory() as d:
        # 짧은 노선 하나만 있는 GPX
        nodes, links = [], []
        for i in range(21):
            nodes.append({"node_id": f"n{i}", "lat": 37.60 + i * 2e-4,
                          "lon": 126.95, "altitude_m": 200.0 + i * 5})
        for i in range(20):
            links.append({"start_node_id": f"n{i}", "end_node_id": f"n{i+1}",
                          "length_m": 90.0, "course_type": "1"})
        _j.dump({"trail_nodes": nodes, "trail_links": links},
                open(os.path.join(d, "trail_gpx_짧은산.json"), "w", encoding="utf-8"))
        try:
            BTN.build("짧은산", d, d)
        except SystemExit as e:
            # 최소 길이 미달로 멈추는 것도 정당한 동작 — 다만 이유를 말해야 한다
            assert "단일 경로" in str(e) or "망" in str(e), str(e)
            return
        tn = _j.load(open(os.path.join(d, "trail_network.json"), encoding="utf-8"))
        assert "45분 세션" in tn["anchor_origin"], tn["anchor_origin"]
