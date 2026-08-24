# -*- coding: utf-8 -*-
"""
session_source.py — 세션 행 생산자 추상 (합성 · DB)
====================================================
`out/all_sessions.csv`(57컬럼 분단위 세션)를 만드는 주체를 인터페이스 뒤로 옮긴다.

## 왜 필요한가

이 파이프라인의 세션 생산자는 `scenario_synth.build_sessions()` 하나뿐이었고,
그건 100% 합성 생성기다. 실측 DB 세션이 도착해도 **넣을 자리가 없다.**
DB 경로를 따로 만들면 파생 계산이 두 벌이 되고, 검증 스위트 104항은
합성 쪽에만 걸린 채 남는다.

같은 인터페이스 뒤에 두면:
  · 검증 스위트가 실측 세션에도 그대로 적용된다
  · 파생 계산(derive.py)을 두 소스가 공유한다
  · 부분 방출 시 `_scenario_status` 가 자동으로 READY 를 강등한다

## 부분 방출 규약 — 이 파일의 핵심

**만들지 못하는 신호는 0 이나 빈칸으로 채우지 않는다. 키 자체를 뺀다.**

`scenario_synth._scenario_status(emitted_cols, geo_ctx)` 가 이미
방출되지 않은 신호를 가진 시나리오를 `signals_not_emitted` 로 분리하고,
`ANCHOR_GATE` 가 폴백 앵커 시나리오를 READY 에서 강등한다.
빈칸을 채우면 이 장치가 통째로 무력화되고, 근거 없는 학습셋이
"투입 가능" 으로 표시된다 — 10차 검토가 잡은 바로 그 사고다.

`test_missing_representation.py` 가 고정한 규약도 같은 방향이다:
NULL·"null"·센서 0 값은 유효값으로 새면 안 되고, 특히 0 bpm 유입은
심박 경고를 죽이는 **false negative** 방향이라 가장 위험하다.

## 구현체

| 소스 | 상태 | 방출 |
|---|---|---|
| `SynthSessionSource` | 가동 | 57컬럼 전량 · 9종 READY 6 |
| `DbSessionSource` | **가동 (P2)** | 28컬럼(신호 16) · **F1 READY** |

`DbSessionSource` 는 정박점 상태를 런타임에 읽어 방출 집합을 정한다. 현재 데이터
기준으로 F1 의 요구 신호 9종이 전부 나오므로 **실 DB 세션으로 F1 학습셋을 만들 수
있다.** 나머지 8종은 공간·시간 신호가 모자라 자동 강등된다 — 그게 정상이다.

러너: `python run_db_sessions.py`
"""
from __future__ import annotations

import csv
import json
import os
from typing import Callable, Iterable

import scenario_synth as SYNTH


# 세션 CSV 의 컬럼 규격 — 단일 출처는 scenario_synth
ALL_COLUMNS = SYNTH.META + SYNTH.DYN + SYNTH.CTX


class SessionSource:
    """57컬럼 분단위 세션 행의 생산자.

    구현체는 `stream()` 또는 `to_csv()` 중 하나만 재정의해도 되지만,
    `emitted_cols()` 는 **반드시** 실제로 채우는 컬럼만 반환해야 한다.
    선언과 실제가 어긋나면 게이트가 거짓 통과한다.
    """

    source_id = "abstract"

    def emitted_cols(self) -> list[str]:
        """이 소스가 실제로 값을 채우는 컬럼. `_scenario_status` 의 입력."""
        raise NotImplementedError

    def stream(self, emit: Callable[[dict], None]) -> dict:
        """행을 하나씩 `emit` 으로 흘리고 meta dict 를 반환한다."""
        raise NotImplementedError

    def to_csv(self, out_csv: str) -> tuple[str, dict]:
        """행 스트림을 CSV 로 떨군다. 기본 구현은 `stream()` 위에 얹는다."""
        os.makedirs(os.path.dirname(out_csv) or ".", exist_ok=True)
        cols = self.emitted_cols()
        with open(out_csv, "w", newline="", encoding="utf-8") as fp:
            w = csv.DictWriter(fp, fieldnames=cols)
            w.writeheader()
            meta = self.stream(w.writerow)
        return out_csv, meta

    def status(self, meta: dict) -> dict:
        """방출 컬럼 + 앵커 런타임 상태로 READY / 격리 / 미방출을 판정한다.

        판정 로직은 `scenario_synth._scenario_status` 하나뿐이다 — 소스가
        늘어도 게이트는 한 곳이다.
        """
        geo_ctx = {"anchor_origin": meta.get("anchor_runtime") or {}}
        return SYNTH._scenario_status(self.emitted_cols(), geo_ctx)


class SynthSessionSource(SessionSource):
    """기존 `build_sessions()` 를 인터페이스 뒤로 옮긴 것. 동작 변경 없음.

    ⚠️ `to_csv()` 는 `build_sessions` 의 파일 쓰기 경로를 **그대로** 쓴다.
    기본 구현(stream 위에 CSV 를 얹는 것)으로 우회하지 않는 이유는,
    그 경로가 이미 학습셋을 만들어 온 검증된 경로이기 때문이다.
    래핑이 출력 바이트를 바꾸지 않는다는 것은 `test_session_source.py`
    가 매번 확인한다.
    """

    source_id = "synth"

    def __init__(self, n_sessions=400, n_min=45, data_dir="data",
                 seed=20260804, focus=None, focus_boost=4.0):
        self.kw = dict(n_sessions=n_sessions, n_min=n_min, data_dir=data_dir,
                       seed=seed, focus=focus, focus_boost=focus_boost)

    def emitted_cols(self) -> list[str]:
        return list(ALL_COLUMNS)

    def stream(self, emit):
        _, meta = SYNTH.build_sessions(sink=emit, **self.kw)
        return meta

    def to_csv(self, out_csv="out/all_sessions.csv"):
        return SYNTH.build_sessions(out_csv=out_csv, **self.kw)


# 등산로에서 이만큼 넘게 떨어지면 최근접 노드의 고도를 쓰지 않는다.
# 100m 밖 노드의 고도는 **남의 고도**다 — 산에서 100m 는 수십 m 고도차다.
# (격자 off_trail 이 30m 를 '등산로 위' 로 보는 것보다 느슨하게 잡는다.
#  고도는 등산로에 정확히 붙어 있지 않아도 대역이 맞으면 쓸 만하기 때문이다)
ELEV_MAX_SNAP_M = 100.0

# 과거 부하 정규화 기준 — 연 산행 횟수. 주 1회(52회/년)를 상한 1.0 으로 본다.
# [PROJECT_DERIVED] users 에 부하 컬럼이 없어 total_sessions/경험연수로 유도한다.
PAST_LOAD_REF_PER_YEAR = 52.0


def _argmin_to(lat, lon, tlat, tlon, chunk=4096):
    """각 점에서 가장 가까운 대상의 **인덱스**. derive.nearest_cell_dist_m 의 짝."""
    import numpy as np
    from geo_engine import haversine_m
    lat = np.asarray(lat, float); lon = np.asarray(lon, float)
    out = np.empty(len(lat), dtype=int)
    for i in range(0, len(lat), chunk):
        sl = slice(i, i + chunk)
        d = haversine_m(lat[sl][:, None], lon[sl][:, None],
                        tlat[None, :], tlon[None, :])
        out[sl] = d.argmin(axis=1)
    return out


class DbSessionSource(SessionSource):
    """safe_db 실측 세션 → 57컬럼 중 **산출 가능한 것만** 방출한다.

    ## 재사용 원칙 — 새로 만들지 않는다

      db_adapter.load_session   실 DB read + 세션 길이 상한
      run_features_db.run       기상·baseline·프로필 결정 + build_from_series
      derive.a1_spatial         공간 신호 (합성 경로와 같은 함수)
      derive.nearest_cluster    실좌표 최근접 클러스터

    F1 의 1분 집계·보간·GPS속도·과부하 판정은 이미 검증된 경로다. 여기서 다시
    쓰지 않고 그대로 통과시킨다.

    ## 🔴 정박점 런타임 게이팅 — 이 클래스의 핵심

    **정박점이 폴백이면 그 신호를 방출하지 않는다.** 컬럼을 만들어 놓고 값만
    합성으로 채우면 `_scenario_status` 가 그 시나리오를 READY 로 통과시킨다 —
    10차에 잡은 '앵커 없이 MEASURED 라고 말한다' 와 같은 사고다.

    현재 데이터 기준 방출/미방출:

      ✅ hazard_poi   있음   → dist_to_hazard_m · approaching_flag
      ✅ cluster      MEASURED → dist_to_accident_cluster_m · accident_cluster_density
                                · accident_severity
      ❌ trail        PLACEHOLDER (합성 능선) → off_trail_dist_m 미방출
      ❌ accident     PLACEHOLDER (합성 산포) → accident_density 미방출
      ❌ age_risk     PLACEHOLDER            → age_risk_weight 미방출
      ❌ altitude     **DB 에 컬럼 자체가 없음** → altitude_m · slope_deg 미방출

    activity_samples 는 acc_x/y/z 와 gps_lat/lon 만 있고 **고도 컬럼이 없다**
    (2026-08-23 스키마 조사). 그래서 경사·고도 축은 DB 만으로 만들 수 없다.

    ## label_origin 이 처음으로 의미를 갖는다

    합성 경로는 전 행에 "SCENARIO_VIRTUAL" 을 박는다. 실측 행은 "MEASURED" 다.
    두 소스가 섞인 학습셋에서 이 컬럼으로 갈라낼 수 있다.
    """

    source_id = "db"

    # 항상 방출 (F1 검증 경로가 만드는 것 + 시각)
    _BASE_META = ["session_id", "minute_idx", "persona_name", "age", "gender",
                  "situation", "active_scenario", "user_lat", "user_lon",
                  "label_origin", "param_versions", "clock_min"]
    _BASE_DYN = ["hr_mean_bpm", "hr_ratio_maxhr", "hr_z_personal",
                 "spo2_min_pct", "steps_1min", "speed_mean_mpm",
                 "descent_speed_mpm"]
    _BASE_CTX = ["cumulative_min", "heat_index", "accident_prior", "hour_of_day"]

    # 정박점 → 그 정박점이 있어야만 방출되는 신호
    _GATED = {
        "hazard_poi": ["dist_to_hazard_m", "approaching_flag"],
        "accident_cluster": ["dist_to_accident_cluster_m",
                             "accident_cluster_density", "accident_severity"],
        "trail": ["off_trail_dist_m"],
        "elevation": ["slope_deg", "altitude_m"],
        "user_fitness": ["fitness_level", "past_load"],
        "trail_route": ["remaining_dist_m", "trail_difficulty",
                        "expected_descent_min", "min_to_sunset",
                        "sunset_margin_min"],
        "accident": ["accident_density"],
        "age_risk": ["age_risk_weight"],
    }

    def __init__(self, engine, session_ids, *, data_dir="data",
                 heatwave_date="2023-08-04", weather_hour=14,
                 session_mountain=None):
        self.engine = engine
        self.session_ids = list(session_ids)
        # {session_id: 산이름}. A1 위험 POI 커버리지 판정용.
        self.session_mountain = dict(session_mountain or {})
        self._hz_mtn = None                 # hazard_mountains() 캐시
        self._grid = None                   # trail_grid() 캐시
        self._grid_low = []                 # 표본 얇은 산
        self._gpx = {}                      # trail_gpx() 산별 캐시
        self._gpx_idx = None                # 색인
        self._off_trail_summary = {}        # 세션별 실측 off_trail 요약
        self._elev_summary = {}             # 세션별 고도·경사 스냅 요약
        self._users_has_fitness = True      # users.fitness_level 사용 가능 여부
        self.data_dir = data_dir
        self.heatwave_date = heatwave_date
        self.weather_hour = weather_hour
        self._ctx = None
        self._gates = None
        self._hz = None

    # ── 정박점 상태 ────────────────────────────────────────
    def geo_context(self):
        """load_geo_context 를 1회 적재하고 캐시한다."""
        if self._ctx is None:
            import a1_session_synth as A1S
            self._ctx = A1S.load_geo_context(self.data_dir)
        return self._ctx

    def hazard_set(self):
        """위험 POI 좌표 집합. **전국 집합이 있으면 그쪽을 쓴다.**

        합성 경로는 `hazard_poi.json`(한 산 프레임)을 쓴다 — 궤적·지정로·POI 가
        한 산 안에서 정합해야 하기 때문이다. 하지만 실 DB 세션은 **전국에 흩어져
        있다.** 실측 확인(16세션): 세션 좌표가 위도 33.36~37.59 · 경도 126.54~129.32
        인데 청계산 43점만 있으니 `dist_to_hazard_m` 중위가 **25km**, 최대 **450km**
        가 나왔다. R_OUTER=300m 로 정규화하면 전부 0 — A1 공간축이 죽는다.

        `build_anchor_poi_db.py --all-mountains` 가 만든 `hazard_poi_all.json`
        (121산 16,000점 중 위험 코드)이 있으면 그것을 쓴다.

        반환: (lat배열, lon배열, type목록, 출처문자열) · 없으면 None
        """
        if self._hz is not None:
            return self._hz or None
        import numpy as np
        p_all = os.path.join(self.data_dir, "hazard_poi_all.json")
        if os.path.exists(p_all):
            hp = json.load(open(p_all, encoding="utf-8"))
            if hp:
                mts = sorted({str(h.get("mountain", "")) for h in hp if h.get("mountain")})
                self._hz = (np.array([h["lat"] for h in hp], float),
                            np.array([h["lon"] for h in hp], float),
                            [h.get("hazard_type", "cliff") for h in hp],
                            f"MEASURED:hazard_poi_all.json ({len(hp)}점 · {len(mts)}개 산 "
                            f"· cate_cd 실측 코드)")
                return self._hz
        ctx = self.geo_context()
        if ctx.get("hz_lat") is not None and len(ctx["hz_lat"]):
            self._hz = (ctx["hz_lat"], ctx["hz_lon"], ctx["hz_type"],
                        str(ctx.get("anchor_origin", {}).get("hazard_poi"))
                        + "  ⚠️ 단일 산 집합 — 전국 세션에는 맞지 않는다"
                          " (hazard_poi_all.json 권장)")
            return self._hz
        self._hz = ()
        return None

    def hazard_mountains(self):
        """위험 POI 를 **실제로 가진** 산 이름 집합.

        실측 확인 (2026-08-23 · 산행 9세션):

            북한산 55점 · 관악산 8 · 수리산 6 · 청계산 5 · 지리산 1 · 한라산 1
            **화왕산 0 · 내연산 0 · 광교산 0**   ← 9세션 중 3세션이 여기다

        위험 POI 가 없는 산에서 `dist_to_hazard_m` 을 내면 **다른 산까지의
        거리**(수십 km)가 나온다. R_OUTER 300m 정규화에서 prox=0 이 되므로
        오작동은 아니지만, **"위험 정보가 없다" 와 "안전하다" 가 구분되지 않는다.**
        안전 시스템에서 이 둘을 섞으면 안 된다 — 전자는 미지, 후자는 판정이다.
        """
        if getattr(self, "_hz_mtn", None) is not None:
            return self._hz_mtn
        if self.hazard_set() is None:
            self._hz_mtn = set()
            return self._hz_mtn
        p_all = os.path.join(self.data_dir, "hazard_poi_all.json")
        got = None
        if os.path.exists(p_all):
            try:
                with open(p_all, encoding="utf-8") as f:
                    got = {str(h.get("mountain", "")) for h in json.load(f)
                           if h.get("mountain")}
            except Exception:
                got = None
        if got is None:
            ctx = self.geo_context()
            got = {str(ctx.get("target_mountain") or "")}
        self._hz_mtn = got
        return got

    def trail_grid(self):
        """등산로 격자 — 실측 GPS 궤적에서 유도한 '지나간 자리' 의 집합.

        `build_trail_grid.py` 가 만드는 `trail_grid_all.json` 을 읽는다.
        없으면 None 이고, 그러면 `trail` 게이트가 종전대로 합성 능선
        (PLACEHOLDER)에 걸려 `off_trail_dist_m` 이 방출되지 않는다.

        왜 폴리라인이 아니라 격자인가 — derive.nearest_cell_dist_m 참조.
        수백 세션이 겹쳐 만든 점 집합에는 경로 순서가 없다.

        반환: {산이름: (lat배열, lon배열)} · 없으면 None
        """
        if self._grid is not None:
            return self._grid or None
        import numpy as np
        p = os.path.join(self.data_dir, "trail_grid_all.json")
        if not os.path.exists(p):
            self._grid = {}
            return None
        try:
            with open(p, encoding="utf-8") as f:
                obj = json.load(f)
        except Exception:
            self._grid = {}
            return None
        got, low = {}, []
        for gd in obj.get("grids", []):
            cells = gd.get("cells") or []
            if not cells:
                continue
            mn = str(gd.get("mountain"))
            cen = gd.get("center") or [None, None]
            got[mn] = {
                "lat": np.array([c[0] for c in cells], float),
                "lon": np.array([c[1] for c in cells], float),
                # 격자가 유효한 범위. 이 원반 밖에서는 격자가 아무 말도 하지 않는다.
                "center": (float(cen[0]), float(cen[1])) if cen[0] is not None else None,
                "radius_m": float(gd.get("radius_km") or 6.0) * 1000.0,
            }
            if gd.get("coverage_confidence") == "LOW":
                low.append(f"{mn}(점잔존 {gd.get('pts_retained_pct')}%)")
        self._grid = got
        self._grid_low = low
        return got or None

    def gpx_index(self):
        """공식 GPX 색인. 실제 노드·링크는 산별 파일에 있다.

        `build_trail_gpx.py` 가 101개 산을 적재하면 합계 150MB 다. 통합 파일에
        다 넣으면 소비부가 필요 없는 산까지 메모리에 올린다. 색인만 읽고
        **세션이 있는 산만** 뒤에서 연다.
        """
        if self._gpx_idx is not None:
            return self._gpx_idx or None
        p = os.path.join(self.data_dir, "trail_gpx_all.json")
        if not os.path.exists(p):
            self._gpx_idx = {}
            return None
        try:
            with open(p, encoding="utf-8") as f:
                self._gpx_idx = json.load(f).get("index") or {}
        except Exception:
            self._gpx_idx = {}
        return self._gpx_idx or None

    def trail_gpx(self, mountain):
        """산 하나의 GPX 고도·경사. 필요할 때 파일을 연다(지연 로딩).

        반환: dict(node_lat, node_lon, node_alt, link_lat, link_lon, link_slope,
                   center, radius_m) · 없으면 None

        경사는 **링크 중점**에서 찾는다. 링크는 두 노드를 잇는 구간이고,
        궤적의 한 점이 어느 구간 위에 있는지가 그 점의 경사다.

        ⚠️ 고도·경사가 None 인 노드·링크는 **배열에서 뺀다.** 0 으로 채우면
           '해발 0m' 와 '평지' 가 되고, 그건 모른다는 뜻이 아니다.
        """
        mn = str(mountain or "")
        if mn in self._gpx:
            return self._gpx[mn]
        idx = self.gpx_index() or {}
        ent = idx.get(mn)
        if not ent:
            self._gpx[mn] = None
            return None
        import numpy as np
        p = os.path.join(self.data_dir, ent.get("file") or f"trail_gpx_{mn}.json")
        if not os.path.exists(p):
            self._gpx[mn] = None
            return None
        try:
            with open(p, encoding="utf-8") as f:
                obj = json.load(f)
        except Exception:
            self._gpx[mn] = None
            return None
        nd = [n for n in obj.get("trail_nodes", []) if n.get("altitude_m") is not None]
        lk = [l for l in obj.get("trail_links", []) if l.get("slope_deg") is not None]
        if not nd:
            self._gpx[mn] = None
            return None
        nlat = np.array([n["lat"] for n in nd], float)
        nlon = np.array([n["lon"] for n in nd], float)
        # ── 호장 — 각 링크 끝점이 그 트랙 시작점(들머리)에서 얼마나 왔나 ──
        #    GPX 트랙은 들머리에서 정상 방향으로 기록돼 있다. 그래서 '남은
        #    거리'(하산 잔여)는 시작점까지의 호장이다.
        #    course_type 이 트랙 번호이므로 그 단위로 끊어 누적한다 —
        #    트랙을 이어 누적하면 다른 코스 길이가 섞인다.
        arc, cur, prev_ct = [], 0.0, None
        for l in lk:
            ct = l.get("course_type")
            if ct != prev_ct:
                cur, prev_ct = 0.0, ct
            cur += float(l.get("length_m") or 0.0)
            arc.append(cur)
        got = {
            "node_lat": nlat, "node_lon": nlon,
            "node_alt": np.array([n["altitude_m"] for n in nd], float),
            "link_lat": np.array([(l["geometry"][0]["lat"]
                                   + l["geometry"][-1]["lat"]) / 2 for l in lk], float),
            "link_lon": np.array([(l["geometry"][0]["lon"]
                                   + l["geometry"][-1]["lon"]) / 2 for l in lk], float),
            "link_slope": np.array([l["slope_deg"] for l in lk], float),
            "link_arc_m": np.array(arc, float),
            # difficulty 1~4 → 0~1. 없으면 NaN (경사를 모르면 난이도도 모른다)
            "link_diff": np.array(
                [np.nan if l.get("difficulty") is None
                 else (float(l["difficulty"]) - 1.0) / 3.0 for l in lk], float),
            # 프레임 — 노드가 실제로 덮는 범위. 그 밖에서는 아무 말도 하지 않는다.
            "center": (float(nlat.mean()), float(nlon.mean())),
        }
        self._gpx[mn] = got
        return got

    def gpx_origin(self):
        """GPX 정박점 출처. 없으면 None."""
        idx = self.gpx_index()
        if not idx:
            return None
        n_l = sum(int(v.get("links_with_slope") or 0) for v in idx.values())
        km = sum(float(v.get("total_length_km") or 0) for v in idx.values())
        return (f"MEASURED:trail_gpx_all.json ({len(idx)}개 산 · 링크 {n_l:,} · "
                f"{km:,.0f}km · 한국등산·트레킹지원센터 공식 GPX — 고도 포함)")

    def trail_grid_origin(self):
        """격자 출처 문자열. 없으면 종전 합성 능선 상태를 그대로 돌려준다.

        표본이 얇은 산(`coverage_confidence: LOW`)은 출처에 함께 적는다.
        격자가 등산로를 다 못 덮으면 `off_trail_dist_m` 이 **과대**해진다 —
        길 위인데 이탈로 읽힌다. 조용히 넘기면 하류에서 원인을 못 찾는다.
        """
        gd = self.trail_grid()
        if gd is None:
            return None
        n = sum(len(v["lat"]) for v in gd.values())
        s = (f"MEASURED:trail_grid_all.json ({n:,}칸 · {len(gd)}개 산 · "
             f"session_gps_tracks env=real 궤적 유도 — 고도 없음)")
        low = getattr(self, "_grid_low", None) or []
        if low:
            s += f" ⚠️ 표본 얇음: {', '.join(low)} — off_trail 과대 가능"
        return s

    @staticmethod
    def _anchor_ok(origin):
        """폴백이면 False. PLACEHOLDER·PENDING 접두가 판정 기준이다
        (_scenario_status 의 ANCHOR_GATE 와 같은 규약)."""
        return not str(origin or "").startswith(("PLACEHOLDER", "PENDING"))

    def gates(self):
        """정박점별 방출 여부. {정박점키: bool}"""
        if self._gates is None:
            ao = self.geo_context().get("anchor_origin", {})
            self._gates = {k: self._anchor_ok(ao.get(k)) for k in self._GATED}
            # 위험 POI 는 전국 집합이 있으면 그쪽 상태를 따른다
            self._gates["hazard_poi"] = self.hazard_set() is not None
            # 등산로는 실측 격자가 있으면 통과한다. 합성 능선(PLACEHOLDER)은
            # 실 세션 좌표와 프레임이 다르므로 그것으로는 통과시키지 않는다.
            if self.trail_grid() is not None:
                self._gates["trail"] = True
            # 고도·경사는 공식 GPX 가 있을 때만. 궤적은 고도를 주지 못한다.
            self._gates["elevation"] = self.gpx_index() is not None
            # 코스 신호(잔여거리·난이도·하산시간·일몰)도 GPX 가 있어야 나온다.
            self._gates["trail_route"] = self.gpx_index() is not None
            # 체력·부하는 세션 meta 에 users 컬럼이 실려 와야 한다. 첫 세션에서
            # 판정할 수 없으므로(아직 안 읽었다) 스키마 존재로 본다 — 값이 없는
            # 세션은 행 단계에서 NaN 이 된다.
            self._gates["user_fitness"] = self._users_has_fitness
        return self._gates

    def emitted_cols(self):
        cols = list(self._BASE_META) + list(self._BASE_DYN) + list(self._BASE_CTX)
        for key, sigs in self._GATED.items():
            if self.gates().get(key):
                cols += sigs
        return cols

    def gate_report(self):
        """무엇을 왜 못 냈는지. meta 에 실어 조용한 누락을 막는다."""
        ao = dict(self.geo_context().get("anchor_origin", {}))
        hz = self.hazard_set()
        if hz is not None:
            ao["hazard_poi"] = hz[3]          # 실제로 쓴 집합의 출처
        tg = self.trail_grid_origin()
        if tg:
            ao["trail"] = tg
        # 고도는 궤적이 못 준다. GPX 가 없으면 그 사실을 정박점 상태로 적는다 —
        # 비워 두면 게이트 판정이 '폴백이 아님' 으로 새어 통과한다.
        ao["user_fitness"] = (
            "MEASURED:users.fitness_level (4단계 0~3 · 널률 0%) + "
            "PROJECT_DERIVED:past_load = total_sessions / 경험연수 / 52"
            if self._users_has_fitness else
            "PENDING:users.fitness_level 부재")
        ao["trail_route"] = (
            (self.gpx_origin() + " + OFFICIAL_DERIVED:NOAA 일몰 계산")
            if self.gpx_origin() else
            "PENDING:trail_gpx_all.json 부재 — 잔여거리·난이도는 등산로 노선이 있어야 한다")
        ao["elevation"] = self.gpx_origin() or (
            "PENDING:trail_gpx_all.json 부재 — session_gps_tracks 에 고도 컬럼이 "
            "없어 궤적으로는 못 얻는다. build_trail_gpx.py 로 공식 GPX 적재 필요")
        return {k: {"emitted": bool(self.gates().get(k)),
                    "signals": v,
                    "anchor_origin": str(ao.get(k))}
                for k, v in self._GATED.items()}

    # ── 순수부 — DB 없이 테스트 가능 ────────────────────────
    def rows_from_f1(self, session_id, f1_rows, meta):
        """F1 23컬럼 행 + 세션 meta → 세션 CSV 행.

        **DB 를 건드리지 않는다.** 인자만 주면 도는 순수 함수라
        test_db_session_source 가 합성 입력으로 검증한다.
        """
        import numpy as np
        import derive as D
        import a5_params as A5P
        import f3_params as F3P
        from features.resample import KST

        if not f1_rows:
            return []
        ctx, g = self.geo_context(), self.gates()
        lat = np.array([r["user_lat"] for r in f1_rows], float)
        lon = np.array([r["user_lon"] for r in f1_rows], float)
        # 시각축(현지시각 자정 기준 분) — 행 루프와 **같은 정의**를 쓴다.
        # 두 곳에서 따로 계산하면 일몰 여유와 hour_of_day 가 갈라진다.
        clock_min_arr = np.array(
            [(r["ts"].astimezone(KST).hour * 60.0
              + r["ts"].astimezone(KST).minute) for r in f1_rows], float)

        # 공간 신호 — 정박점이 있는 것만
        spatial = {}
        # 🔴 이 세션이 있는 산에 위험 POI 가 있는가.
        #    없으면 dist_to_hazard_m 을 **NaN 으로 방출**한다 — 0 이나 먼 거리로
        #    채우면 '위험 없음' 으로 읽힌다. NaN 은 '모른다' 이고, 그게 사실이다.
        #    (spo2 미측정과 같은 처리 — 윈도우 엔진이 NaN 을 세어 보고한다)
        mtn = self.session_mountain.get(session_id)
        covered = (mtn is None) or (mtn in self.hazard_mountains())
        if g.get("hazard_poi") and not covered:
            spatial["dist_to_hazard_m"] = np.full(len(lat), np.nan)
            spatial["approaching_flag"] = np.full(len(lat), np.nan)
        elif g.get("hazard_poi"):
            hz_lat, hz_lon, hz_type, _hz_src = self.hazard_set()
            a1 = D.a1_spatial(
                lat, lon, np.zeros(len(lat)),          # 고도 없음 → slope 는 미방출
                hz_lat=hz_lat, hz_lon=hz_lon, hz_type=hz_type,
                trail_lat=ctx["trail_lat"], trail_lon=ctx["trail_lon"],
                acc_lat=ctx["acc_lat"], acc_lon=ctx["acc_lon"],
                age=0, age_risk_table=ctx.get("age_risk_table"),
                acc_radius_m=200.0, acc_density_cap=ctx.get("acc_density_cap") or 19.0)
            spatial["dist_to_hazard_m"] = a1["dist_to_hazard_m"]
            spatial["approaching_flag"] = a1["approaching_flag"]
            if g.get("accident"):
                spatial["accident_density"] = a1["accident_density"]

        # 🔴 등산로 이탈 — 실측 격자로만 낸다.
        #    a1_spatial 이 낸 off_trail_dist_m 은 **합성 능선** 기준이라 실
        #    세션 좌표와 프레임이 다르다(수십 km 가 나온다). 쓰지 않는다.
        #    위험 POI 와 같은 이유로 **산별 커버리지**를 본다 — 격자가 없는
        #    산의 세션은 NaN 이다. '이탈 안 함'(0)과 '모른다'는 다르다.
        if g.get("trail"):
            gd = self.trail_grid() or {}
            cells = gd.get(mtn) if mtn else None
            if cells is None and len(gd) == 1 and mtn is None:
                cells = next(iter(gd.values()))   # 산 미지정 + 격자 1개면 그것
            if cells is None:
                spatial["off_trail_dist_m"] = np.full(len(lat), np.nan)
                self._off_trail_summary[session_id] = {
                    "mountain": mtn, "status": "NO_GRID"}
            else:
                ot = D.nearest_cell_dist_m(lat, lon, cells["lat"], cells["lon"])
                # 🔴 프레임 밖은 NaN 이다 — '이탈' 이 아니다.
                #    격자는 산 중심 반경 R 원반에 대해서만 만들어졌다. 그 밖에서는
                #    격자가 아무 말도 하지 않는다. 그런데도 거리를 내면
                #    실측 화왕산 세션처럼 **246km** 가 나오고, 그것이 '최대 이탈'
                #    로 읽힌다. GPS 글리치거나 이동 구간이지 이탈이 아니다.
                #    (세션 span 정책은 시간으로만 자르고 공간으로는 안 자른다)
                #    윈도우 엔진이 원값으로 mean·std 를 내므로 한 점이 그 창의
                #    통계를 통째로 망가뜨린다. 학습셋에 넣으면 안 된다.
                n_out = 0
                if cells["center"] is not None:
                    dc = D.nearest_cell_dist_m(
                        lat, lon, np.array([cells["center"][0]]),
                        np.array([cells["center"][1]]))
                    outside = dc > cells["radius_m"]
                    n_out = int(outside.sum())
                    if n_out:
                        ot = np.where(outside, np.nan, ot)
                spatial["off_trail_dist_m"] = ot
                # 이 세션의 궤적이 실제로 격자 위에 있었는가 — 매 실행 기록.
                # 빌드 시점 점 잔존율은 세션 성능을 예측하지 못했다. 이쪽이 근거다.
                ok = ot[~np.isnan(ot)]
                rec = {"mountain": mtn, "n_min": int(len(ot)),
                       "n_outside_frame": n_out}
                if len(ok):
                    rec.update({
                        "p50_m": round(float(np.percentile(ok, 50)), 1),
                        "p95_m": round(float(np.percentile(ok, 95)), 1),
                        "max_m": round(float(ok.max()), 1),
                        # 등산로 위로 볼 수 있는 폭(격자 10m + GPS 오차) 안에 든 비율
                        "on_trail_pct": round(100.0 * float((ok <= 30.0).mean()), 1),
                    })
                else:
                    rec["status"] = "ALL_OUTSIDE_FRAME"
                self._off_trail_summary[session_id] = rec
        # 고도·경사 — 공식 GPX 에서만 나온다. 궤적은 고도를 주지 못한다.
        if g.get("elevation"):
            gx = self.trail_gpx(mtn) if mtn else None
            if gx is None:
                spatial["altitude_m"] = np.full(len(lat), np.nan)
                spatial["slope_deg"] = np.full(len(lat), np.nan)
                self._elev_summary[session_id] = {"mountain": mtn,
                                                  "status": "NO_GPX"}
            else:
                # 가장 가까운 노드의 고도 · 가장 가까운 링크의 경사.
                # 등산로에서 멀면 그 값은 이 사람의 것이 아니다 → 프레임 검사.
                dn = D.nearest_cell_dist_m(lat, lon, gx["node_lat"], gx["node_lon"])
                i_n = _argmin_to(lat, lon, gx["node_lat"], gx["node_lon"])
                alt = gx["node_alt"][i_n]
                if len(gx["link_slope"]):
                    i_l = _argmin_to(lat, lon, gx["link_lat"], gx["link_lon"])
                    slp = gx["link_slope"][i_l]
                else:
                    slp = np.full(len(lat), np.nan)
                # 등산로에서 ELEV_MAX_SNAP_M 넘게 떨어지면 NaN.
                # 그 거리에서 최근접 노드의 고도를 갖다 쓰면 남의 고도다.
                far = dn > ELEV_MAX_SNAP_M
                alt = np.where(far, np.nan, alt)
                slp = np.where(far, np.nan, slp)
                spatial["altitude_m"] = alt
                spatial["slope_deg"] = slp
                ok_a = alt[~np.isnan(alt)]
                self._elev_summary[session_id] = {
                    "mountain": mtn, "n_min": int(len(alt)),
                    "n_too_far": int(far.sum()),
                    "alt_p50_m": round(float(np.percentile(ok_a, 50)), 1) if len(ok_a) else None,
                    "alt_range_m": [round(float(ok_a.min()), 1),
                                    round(float(ok_a.max()), 1)] if len(ok_a) else None,
                    "snap_p50_m": round(float(np.percentile(dn, 50)), 1),
                }

        # 체력·과거부하 — users 실측. 없으면 NaN (평균으로 채우지 않는다).
        if g.get("user_fitness"):
            fl = meta.get("fitness_level")
            # DB 는 0~3 4단계다(probe1 실측). 스펙은 0~1 이므로 /3.
            fit = np.nan if fl is None else float(np.clip(float(fl) / 3.0, 0, 1))
            # 과거 부하 — '최근 얼마나 많이 다녔나'. total_sessions 를
            # 경험연수로 나눠 연간 빈도로 보고, F4 가 쓰는 0~1 로 누른다.
            # ⚠️ 이건 유도값이다. users 에 부하 컬럼이 따로 없다.
            ts_, hy = meta.get("total_sessions"), meta.get("hiking_experience_years")
            if ts_ is None:
                pl = np.nan
            else:
                per_yr = float(ts_) / max(float(hy or 1.0), 1.0)
                pl = float(np.clip(per_yr / PAST_LOAD_REF_PER_YEAR, 0, 1))
            spatial["fitness_level"] = np.full(len(lat), fit)
            spatial["past_load"] = np.full(len(lat), pl)

        # 코스 신호 — 잔여거리·난이도·하산시간·일몰. GPX 노선에서 나온다.
        if g.get("trail_route"):
            gx = self.trail_gpx(mtn) if mtn else None
            if gx is None or not len(gx["link_arc_m"]):
                for k in self._GATED["trail_route"]:
                    spatial[k] = np.full(len(lat), np.nan)
            else:
                i_l = _argmin_to(lat, lon, gx["link_lat"], gx["link_lon"])
                dl = D.nearest_cell_dist_m(lat, lon, gx["link_lat"], gx["link_lon"])
                far = dl > ELEV_MAX_SNAP_M
                # 잔여거리 = 가장 가까운 링크의 호장 = 들머리까지 되짚어 갈 거리.
                # GPX 트랙은 들머리 → 정상 방향이므로 호장이 곧 하산 잔여다.
                rem = np.where(far, np.nan, gx["link_arc_m"][i_l])
                spatial["remaining_dist_m"] = rem
                spatial["trail_difficulty"] = np.where(far, np.nan,
                                                       gx["link_diff"][i_l])
                # 하산 예상시간 — 개인 하산속도 추정(인과적)으로 나눈다.
                # 합성과 **같은 함수**를 쓴다(derive). 두 경로가 갈라지지 않게.
                sp_obs = np.array([r.get("descent_speed_mpm") or 0.0
                                   for r in f1_rows], float)
                exp_d, _pers = D.expected_descent_min(
                    np.nan_to_num(rem, nan=0.0), sp_obs,
                    min_samples=F3P.DESCENT_SPEED_MIN_SAMPLES,
                    factor=F3P.DESCENT_SPEED_FACTOR,
                    floor_mpm=F3P.DESCENT_SPEED_FLOOR_MPM,
                    no_obs_fallback_mpm=F3P.GIS_FLINK_WALK_SPEED_MPM)
                exp_d = np.where(far, np.nan, exp_d)
                spatial["expected_descent_min"] = exp_d
                # 일몰 — 천문 계산(NOAA). API 키가 필요 없다.
                #   dark_eff = 시민박명 종료 − 지형차폐보정
                import kasi_sunset as KS
                d0 = f1_rows[0]["ts"]
                dark = KS.ACTIVE_PROVIDER.dark_eff_clock_min(
                    np.random.default_rng(0), float(np.nanmean(lat)),
                    float(np.nanmean(lon)),
                    d0.date() if hasattr(d0, "date") else None)
                m2s, marg = D.sunset_signals(clock_min_arr, float(dark), exp_d)
                spatial["min_to_sunset"] = m2s
                spatial["sunset_margin_min"] = marg

        if g.get("accident_cluster"):
            nc = D.nearest_cluster(lat, lon, ctx.get("cl_geo"), ctx.get("cl_joint"),
                                   r_outer=A5P.R_CLUSTER_OUTER)
            if nc is None:
                # 🔴 게이트는 통과했는데 좌표가 없어 계산이 안 되는 경우.
                #    구버전 accident_cluster_anchor.json 에는 center_lat/lon 이 없다
                #    (10차 이전 판본). 그러면 헤더에는 컬럼이 있는데 값이 전부 빈칸인
                #    CSV 가 나온다 — **선언과 실제가 어긋나는 조용한 누락**이고,
                #    이 프로젝트가 반복해서 잡아 온 바로 그 유형이다.
                #    → 조용히 넘기지 않고 명시적으로 실패시킨다.
                raise RuntimeError(
                    "accident_cluster 정박점은 있다고 나오는데 클러스터 좌표를 읽을 수 "
                    "없습니다 (center_lat/lon 부재 — 구버전 앵커 파일).\n"
                    "  → python accident_cluster.py 를 다시 실행해 앵커를 재생성하세요.\n"
                    f"  현재 anchor_origin: {ctx.get('anchor_origin', {}).get('accident_cluster')}")
            spatial["dist_to_accident_cluster_m"] = nc[0]
            spatial["accident_cluster_density"] = nc[1]
            spatial["accident_severity"] = nc[2]

        # 하산 속도 — 합성과 같은 함수
        speed = np.array([r["speed_mean_mpm"] for r in f1_rows], float)
        desc_speed, _ = D.observed_descent_speed(speed, window_min=3)

        cols = set(self.emitted_cols())
        # ⚠️ resolve_profile 은 users.age_group 을 **null 그대로** 반환한다
        #    (PERSONA 대체를 하지 않는 것이 규약). 실측 age_group 은 99.99% null 이다.
        #    없는 나이를 0 으로 채우면 모델이 '0세'라는 실수를 그대로 먹는다 —
        #    결측 표현 규약(test_missing_representation)이 금지하는 바로 그 형태다.
        #    → 없으면 빈칸으로 둔다. 나이가 필요한 축은 이 소스에서 방출하지 않는다.
        age_group = str(meta.get("age_group") or "")
        age_num = int(age_group[:2]) + 5 if age_group[:2].isdigit() else ""
        pname = f"db_{str(session_id)[:8]}"
        pv = f"db-source|span={meta.get('span_policy', {}).get('action', '?')}"

        out = []
        for i, r in enumerate(f1_rows):
            ts = r["ts"]                                   # UTC aware (to_utc 통과)
            loc = ts.astimezone(KST)                       # 시각축은 현지시각
            row = {
                "session_id": session_id, "minute_idx": i,
                "persona_name": pname, "age": age_num,
                "gender": r.get("gender", ""), "situation": "real",
                "active_scenario": "none",
                "user_lat": r["user_lat"], "user_lon": r["user_lon"],
                "label_origin": "MEASURED",                # 합성은 SCENARIO_VIRTUAL
                "param_versions": pv,
                "clock_min": round(loc.hour * 60.0 + loc.minute, 1),
                "hour_of_day": loc.hour,
                "hr_mean_bpm": r["hr_mean_bpm"], "hr_ratio_maxhr": r["hr_ratio_maxhr"],
                "hr_z_personal": r["hr_z_personal"], "spo2_min_pct": r["spo2_min_pct"],
                "steps_1min": r["steps_1min"], "speed_mean_mpm": r["speed_mean_mpm"],
                "descent_speed_mpm": round(float(desc_speed[i]), 2),
                "cumulative_min": r["cumulative_min"], "heat_index": r["heat_index"],
                "accident_prior": r["accident_prior"],
            }
            for k, arr in spatial.items():
                v = float(arr[i])
                row[k] = "" if v != v else round(v, 4)      # NaN → 빈칸(결측)
            out.append({k: v for k, v in row.items() if k in cols})
        # 선언(emitted_cols)과 실제 행 키가 어긋나면 즉시 실패한다.
        # 어긋난 채로 CSV 를 쓰면 헤더에는 컬럼이 있고 값은 빈칸인 표가 나가고,
        # 하류는 그것을 '방출됐다'고 읽는다.
        if out:
            missing = sorted(cols - set(out[0].keys()))
            if missing:
                raise RuntimeError(
                    f"방출 선언과 실제 행이 어긋납니다. 선언했으나 값이 없는 컬럼: "
                    f"{missing}\n  → 정박점 게이트와 계산 경로가 불일치합니다.")
        return out

    # ── DB 경로 ────────────────────────────────────────────
    def stream(self, emit):
        from run_features_db import run
        done, skipped = [], []
        for sid in self.session_ids:
            try:
                # 🔴 실측 경로는 **그 세션의 실제 날짜·시각** 기상을 쓴다.
                #    데모 기본값(2023-08-04 폭염일)을 2026년 세션에 주입하면
                #    heat_index 중위가 35.6℃ 로 올라가 env 항이 부풀고
                #    F1 라벨 분포가 정상 41.7% → 32.3% 로 밀린다(민감도 분석).
                f1_rows, report = run(self.engine, sid,
                                      heatwave_date=self.heatwave_date,
                                      weather_hour=self.weather_hour,
                                      use_session_time=True)
            except Exception as e:                     # 세션 하나가 전체를 막지 않게
                skipped.append({"session_id": sid, "reason": f"{type(e).__name__}: {e}"[:160]})
                continue
            if not f1_rows:
                skipped.append({"session_id": sid, "reason": "F1 행 0개 (신호 없음)"})
                continue
            meta = {"age_group": report["profile"]["age_group"],
                    "span_policy": report.get("span_policy", {})}
            rows = self.rows_from_f1(sid, f1_rows, meta)
            for r in rows:
                emit(r)
            done.append({"session_id": sid, "n_rows": len(rows),
                         "baseline_source": report.get("baseline_source"),
                         "signal_counts": report.get("signal_counts")})
        return {
            "source": self.source_id,
            "n_sessions_requested": len(self.session_ids),
            "n_sessions_emitted": len(done),
            "sessions": done, "skipped": skipped,
            "emitted_cols": self.emitted_cols(),
            "anchor_gates": self.gate_report(),
            "elevation_coverage": {
                "per_session": self._elev_summary,
                "mountains_with_gpx": sorted(self.gpx_index() or {}),
                "note": ("고도·경사는 공식 GPX 에서만 나온다. 궤적은 주지 못한다. "
                         f"등산로에서 {ELEV_MAX_SNAP_M:.0f}m 넘게 떨어진 분은 "
                         "NaN 이다 — 남의 고도를 갖다 쓰지 않는다."),
            },
            "trail_coverage": {
                # 🔴 세션별 실측 off_trail 분포가 **진짜 신뢰도**다.
                #    빌드 시점의 점 잔존율은 세션 성능을 예측하지 못했다 —
                #    실측: 지리산 잔존 47.7%(LOW) 인데 세션 7.3m,
                #          수리산 잔존 54.0%(OK) 인데 세션 275.6m.
                #    격자가 촘촘한 것과 '그 사람이 간 길이 덮였나' 는 다른 문제다.
                "per_session_off_trail": self._off_trail_summary,
                "mountains_with_grid": sorted((self.trail_grid() or {})),
                "sessions_uncovered": [
                    {"session_id": sid, "mountain": m}
                    for sid, m in self.session_mountain.items()
                    if m and m not in (self.trail_grid() or {})],
                "low_confidence": list(getattr(self, "_grid_low", []) or []),
                "note": ("격자가 없는 산의 세션은 off_trail_dist_m 을 NaN 으로 낸다. "
                         "격자를 그 산으로 확장하려면 "
                         "`python build_trail_grid.py --from-sessions`."),
            },
            "hazard_coverage": {
                "mountains_with_hazard_poi": sorted(self.hazard_mountains())[:20],
                "sessions_uncovered": [
                    {"session_id": sid, "mountain": m}
                    for sid, m in self.session_mountain.items()
                    if m and m not in self.hazard_mountains()],
                "note": ("위험 POI 가 없는 산의 세션은 dist_to_hazard_m 을 NaN 으로 "
                         "낸다. '위험 없음'이 아니라 '모른다'이기 때문이다."),
            },
            "anchor_runtime": dict(self.geo_context().get("anchor_origin") or {}),
            "note": ("정박점이 폴백인 신호는 방출하지 않았다. "
                     "_scenario_status 가 그만큼 READY 를 자동 강등한다."),
        }


def get_source(kind="synth", **kw) -> SessionSource:
    """소스 팩토리. 호출부가 문자열 하나로 생산자를 고른다."""
    if kind == "synth":
        return SynthSessionSource(**kw)
    if kind == "db":
        return DbSessionSource(**kw)
    raise ValueError(f"알 수 없는 세션 소스: {kind!r} (synth | db)")
