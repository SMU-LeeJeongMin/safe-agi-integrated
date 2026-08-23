# -*- coding: utf-8 -*-
"""
test_db_session_source.py — DB 세션 소스 회귀 검사 (DB 없이)
==============================================================
`DbSessionSource` 의 **순수부**를 실제 F1 엔진에 통과시켜 검증한다.
DB 접속이 없는 환경(CI·다른 팀원)에서도 돌아야 하므로, DB read 는 건드리지 않고
`build_from_series` 가 만든 23컬럼 행을 입력으로 준다 — 실 경로와 같은 자료형이다.

## 무엇을 잡는가

  [1] 정박점 게이팅이 실제로 동작하는가  ← **핵심**
      폴백 정박점(trail·accident·age_risk)의 신호가 방출 목록에 들어가면 실패.
      컬럼을 만들어 놓고 값만 합성으로 채우면 _scenario_status 가 그 시나리오를
      READY 로 통과시킨다 — 10차에 잡은 '앵커 없이 MEASURED' 와 같은 사고다.

  [2] 미방출 신호는 **키 자체가 없다** (0·빈칸으로 채우지 않는다)

  [3] 시각축이 현지시각(KST)인가
      ts 는 UTC aware 로 나온다(to_utc 통과). clock_min·hour_of_day 는 일몰·박명
      판정에 쓰이므로 **현지시각**이어야 한다. UTC 를 그대로 쓰면 9시간 어긋난다.

  [4] label_origin 이 실측을 표시하는가
      합성은 전 행 "SCENARIO_VIRTUAL". 실측은 "MEASURED". 섞인 학습셋에서
      이 컬럼으로 갈라낼 수 있어야 한다.

  [5] 공간 신호가 실제로 계산됐는가 (상수·0 이 아니다)

  [6] status() 가 부분 방출을 READY 강등으로 반영하는가

  [7] 전국 위험 POI 집합(hazard_poi_all.json)을 단일 산 파일보다 우선하는가

  [8] 위험 POI 가 **없는 산**의 세션은 결측(NaN)으로 내는가  ← 핵심
      전국 집합에도 없는 산이 있다(화왕산·내연산·광교산 0점 · 산행 9세션 중 3).
      그 세션에서 거리를 계산하면 '가장 가까운 다른 산까지 272km' 가 나오고,
      R_OUTER 정규화에서 prox=0 → **'위험 없음'** 으로 읽힌다. 더 나쁘게는
      approaching_flag 가 272km 밖 위험점을 향해 1 로 켜진다.
      **'모른다' 와 '안전하다' 를 같은 값으로 내지 않는다.**
      [1][2] 의 정박점 게이팅(키 삭제)과는 다른 처리다 — 정박점은 있고 이 세션만
      커버가 안 되므로, 컬럼은 유지하고 값만 비운다.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta

_HERE = os.path.dirname(os.path.abspath(__file__))
_F1 = os.path.abspath(os.path.join(_HERE, "..", "F1"))
for _p in (_HERE, _F1):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import session_source as SS            # noqa: E402
import scenario_spec as SPEC           # noqa: E402
from features.build_features import build_from_series   # noqa: E402
from features.schema import PERSONA, COLUMNS as F1_COLUMNS  # noqa: E402

_fails = []


def check(cond, label, detail=""):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    if not cond:
        _fails.append(label)


def _make_f1_rows(src, at=None):
    """실 DB 세션을 모사한 시계열 → 검증된 F1 엔진 → 23컬럼 행.

    궤적은 **실측 위험 POI 근처**에 놓는다. 엉뚱한 곳에 두면 공간 신호가
    전부 포화(clip)돼 [5] 가 아무것도 검증하지 못한다.
    """
    if at is None:
        ctx = src.geo_context()
        hz_lat, hz_lon = float(ctx["hz_lat"][0]), float(ctx["hz_lon"][0])
    else:
        hz_lat, hz_lon = at
    t0 = datetime(2026, 8, 12, 4, 10)                 # naive = UTC (SAFE_TS_TZ=utc)
    n = 40
    hr, spo2, step, gps = [], [], [], []
    for m in range(n):
        t = t0 + timedelta(minutes=m)
        hr.append((t, 95.0 + (m % 11) * 2.0))
        if m % 7 == 0:
            spo2.append((t, 97.0))
        step.append((t, 80.0))
        # 위험 POI 를 향해 접근 → 멀어짐 (approaching_flag 가 양쪽을 다 타게)
        f = (m / (n - 1)) * 2.0
        off = abs(1.0 - f) * 0.0035
        for sec in (0, 30):
            gps.append((t + timedelta(seconds=sec),
                        hz_lat + off, hz_lon + off * 0.7, None))
    return build_from_series(
        "sess_test", hr, spo2, step, gps,
        hr_rest=PERSONA["resting_hr"], hr_std=PERSONA["resting_hr_std"],
        max_hr=PERSONA["max_hr"], heat_index=30.1, accident_prior=0.31,
        age_group="60s", gender="M")


def main():
    src = SS.DbSessionSource(engine=None, session_ids=["sess_test"])

    print("\n[1] 정박점 게이팅  ← 핵심")
    gates, rep = src.gates(), src.gate_report()
    for key, info in rep.items():
        origin = info["anchor_origin"]
        want = not origin.startswith(("PLACEHOLDER", "PENDING"))
        check(info["emitted"] == want, f"{key} 게이트가 정박 상태와 일치",
              f"{'방출' if info['emitted'] else '차단'} · {origin[:52]}")
    cols = set(src.emitted_cols())
    for key, sigs in SS.DbSessionSource._GATED.items():
        if not gates.get(key):
            leaked = [x for x in sigs if x in cols]
            check(not leaked, f"{key} 폴백 → 신호 미방출", f"누수 {leaked}" if leaked else "")

    print("\n[2] F1 엔진 통과 + 미방출 신호는 키 자체가 없다")
    f1_rows = _make_f1_rows(src)
    check(len(f1_rows) > 0, "F1 23컬럼 행 생성", f"{len(f1_rows)}행")
    check(list(f1_rows[0].keys()) == list(F1_COLUMNS), "F1 스키마 그대로")
    rows = src.rows_from_f1("sess_test", f1_rows,
                            {"age_group": "60s", "span_policy": {"action": "ok"}})
    check(len(rows) == len(f1_rows), "세션 행 수 = F1 행 수", f"{len(rows)}")
    keys = set(rows[0].keys())
    check(keys == cols, "행 키 = 방출 선언과 정확히 일치",
          f"차이 {sorted(keys ^ cols)}" if keys != cols else f"{len(keys)}개")
    for key, sigs in SS.DbSessionSource._GATED.items():
        if not gates.get(key):
            present = [x for x in sigs if x in keys]
            check(not present, f"{key} 신호가 행에 없다 (0 으로 채우지 않음)",
                  f"발견 {present}" if present else "")

    print("\n[3] 시각축이 현지시각(KST)")
    ts0 = f1_rows[0]["ts"]
    check(ts0.utcoffset() is not None and ts0.utcoffset().total_seconds() == 0,
          "F1 ts 는 UTC aware", str(ts0))
    want_hour = (ts0.hour + 9) % 24
    check(rows[0]["hour_of_day"] == want_hour,
          "hour_of_day 가 KST", f"UTC {ts0.hour}시 → {rows[0]['hour_of_day']}시 (기대 {want_hour})")
    check(rows[0]["clock_min"] == want_hour * 60 + ts0.minute,
          "clock_min 이 KST 자정 기준", f"{rows[0]['clock_min']}분")

    print("\n[4] label_origin 이 실측을 표시")
    check(all(r["label_origin"] == "MEASURED" for r in rows),
          "전 행 MEASURED (합성의 SCENARIO_VIRTUAL 과 구별)")

    print("\n[5] 공간 신호가 실제 계산됐다 (상수·0 아님)")
    for sig in ("dist_to_hazard_m", "dist_to_accident_cluster_m"):
        if sig in keys:
            vals = [r[sig] for r in rows]
            check(len(set(vals)) > 1, f"{sig} 가 분마다 변한다",
                  f"{min(vals):.1f} ~ {max(vals):.1f}")
    if "approaching_flag" in keys:
        af = {r["approaching_flag"] for r in rows}
        check(len(af) > 1, "approaching_flag 가 접근/이탈 양쪽을 탄다", f"{sorted(af)}")

    print("\n[6] status() — F1 만 READY, 나머지 8종은 자동 강등")
    # ⭐ **F1 이 READY 로 나오는 것이 정답이다.** DbSessionSource 가 F1 의 요구 신호
    #    9종(dynamic 6 + context 3)을 전부 방출하고 F1 은 ANCHOR_GATE 대상이 아니다.
    #    즉 **실 DB 세션으로 F1 학습셋을 만들 수 있다** — P2 의 목표가 이것이었다.
    #    나머지 8종은 공간·시간 신호가 모자라 signals_not_emitted 로 떨어져야 한다.
    st = src.status({"anchor_runtime": src.geo_context().get("anchor_origin", {})})
    check(st["ready_for_training"] == ["F1"], "READY = F1 하나",
          f"실측 {st['ready_for_training']}")
    f1_missing = st["signals_not_emitted"].get("F1", [])
    check(f1_missing == [], "F1 은 부족 신호 0 (dynamic 6 + context 3 충족)",
          f"부족 {f1_missing}" if f1_missing else "")
    others = set(SPEC.REGISTRY) - {"F1"}
    check(set(st["signals_not_emitted"]) == others,
          "나머지 8종은 전부 signals_not_emitted",
          f"{sorted(st['signals_not_emitted'])}")
    # 강등된 시나리오가 '무엇이 없어서' 강등됐는지 사유가 남아야 한다
    a1_missing = st["signals_not_emitted"].get("A1", [])
    check("off_trail_dist_m" in a1_missing and "slope_deg" in a1_missing,
          "A1 강등 사유가 구체적", f"부족 {a1_missing}")

    print("\n[7] 전국 위험 POI 집합을 우선한다 (단일 산 프레임 회피)")
    # 실측 확인: 실 DB 세션은 전국에 흩어져 있다(위도 33.36~37.59 · 경도 126.54~129.32).
    # 청계산 43점만 있으면 dist_to_hazard_m 중위가 25km · 최대 450km 가 나오고
    # R_OUTER=300m 정규화에서 전부 0 이 된다 — A1 공간축이 죽는다.
    # 전국 집합(hazard_poi_all.json)이 있으면 그쪽을 써야 한다.
    src2 = SS.DbSessionSource(engine=None, session_ids=["x"])
    before = src2.gate_report()["hazard_poi"]["anchor_origin"]
    check("⚠️" in before and "단일 산" in before,
          "전국 파일이 없으면 단일 산임을 경고한다", before[:58])

    import json as _json, tempfile, shutil
    tmp = tempfile.mkdtemp()
    try:
        shutil.copytree(os.path.join(_HERE, "data"), os.path.join(tmp, "data"),
                        dirs_exist_ok=True)
        # 서로 다른 산 3곳의 위험점을 심는다
        fake = [{"lat": 37.66, "lon": 126.98, "hazard_type": "cliff",
                 "evidence": "EXPLICIT", "mountain": "북한산"},
                {"lat": 38.12, "lon": 128.47, "hazard_type": "rockfall",
                 "evidence": "EXPLICIT", "mountain": "설악산"},
                {"lat": 35.34, "lon": 127.73, "hazard_type": "ice",
                 "evidence": "EXPLICIT", "mountain": "지리산"}]
        with open(os.path.join(tmp, "data", "hazard_poi_all.json"), "w",
                  encoding="utf-8") as f:
            _json.dump(fake, f, ensure_ascii=False)
        src3 = SS.DbSessionSource(engine=None, session_ids=["x"], data_dir=os.path.join(tmp, "data"))
        origin = src3.gate_report()["hazard_poi"]["anchor_origin"]
        check("hazard_poi_all.json" in origin, "전국 파일이 있으면 그쪽을 쓴다", origin[:62])
        check("3개 산" in origin, "산 개수를 출처에 기록", origin[:62])
        hz = src3.hazard_set()
        check(hz is not None and len(hz[0]) == 3, "전국 좌표가 실제로 실렸다",
              f"{len(hz[0])}점")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n[8] 위험 POI 가 없는 산 → NaN(모른다), 먼 거리(안전하다) 아님  ← 핵심")
    # 실측 확인 (2026-08-23 · 산행 9세션): 위험 POI 는 67개 산 608점이지만
    # 화왕산·내연산·광교산은 **0점**이고, 9세션 중 3세션이 그 산에 있다.
    # 게이트가 없으면 dist_to_hazard_m 이 '가장 가까운 다른 산까지 수십 km' 로
    # 나오고, R_OUTER 300m 정규화에서 prox=0 → **위험 없음** 으로 읽힌다.
    # 안전 시스템에서 '모른다' 와 '안전하다' 를 같은 값으로 내면 안 된다.
    import json as _j2, tempfile as _tf2, shutil as _sh2
    tmp2 = _tf2.mkdtemp()
    try:
        _sh2.copytree(os.path.join(_HERE, "data"), os.path.join(tmp2, "data"),
                      dirs_exist_ok=True)
        with open(os.path.join(tmp2, "data", "hazard_poi_all.json"), "w",
                  encoding="utf-8") as f:
            _j2.dump([{"lat": 37.66, "lon": 126.98, "hazard_type": "cliff",
                       "evidence": "EXPLICIT", "mountain": "북한산"}],
                     f, ensure_ascii=False)
        d2 = os.path.join(tmp2, "data")
        meta = {"age_group": "60s", "span_policy": {"action": "ok"}}

        cov = SS.DbSessionSource(engine=None, session_ids=["s"], data_dir=d2,
                                 session_mountain={"s": "북한산"})
        unc = SS.DbSessionSource(engine=None, session_ids=["s"], data_dir=d2,
                                 session_mountain={"s": "화왕산"})
        check(cov.hazard_mountains() == {"북한산"},
              "hazard_mountains() 가 실제 보유 산만 돌려준다",
              f"{sorted(cov.hazard_mountains())}")

        # 궤적은 **그 POI 바로 옆**에 둔다. 멀리 두면 커버/미커버 모두 먼 거리가
        # 나와 (c)·(d) 가 아무것도 가르지 못한다.
        f1r = _make_f1_rows(cov, at=(37.66, 126.98))
        r_cov = cov.rows_from_f1("s", f1r, meta)
        r_unc = unc.rows_from_f1("s", f1r, meta)

        # (a) 컬럼은 **살아 있어야** 한다 — 정박점 게이팅(키 삭제)과 다른 처리다.
        #     정박점이 없으면 그 신호는 전 세션에서 의미가 없으니 키를 지운다.
        #     여기는 정박점은 있고 **이 세션만** 커버가 안 되므로 결측으로 남긴다.
        check("dist_to_hazard_m" in r_unc[0],
              "(a) 미커버 세션도 컬럼은 유지 — 결측이지 미방출이 아니다")

        # (b) 미커버 = 전 행 빈칸
        blanks = [r["dist_to_hazard_m"] for r in r_unc]
        check(all(v == "" for v in blanks), "(b) 미커버 세션은 전 행 빈칸(NaN)",
              f"고유값 {sorted(set(map(str, blanks)))[:3]}")
        check(all(r["approaching_flag"] == "" for r in r_unc),
              "(b) approaching_flag 도 함께 빈칸 — 반쪽만 결측이면 더 위험하다")

        # (c) 커버 세션은 그대로 숫자 — 게이트가 정상 경로를 막지 않는다
        vals = [r["dist_to_hazard_m"] for r in r_cov]
        check(all(isinstance(v, float) for v in vals) and len(set(vals)) > 1,
              "(c) 커버 세션은 숫자로, 분마다 변한다",
              f"{min(vals):.1f} ~ {max(vals):.1f} m")
        check(min(vals) < 300.0,
              "(c) 커버 세션은 R_OUTER 300m 안까지 들어온다 (공간축이 살아 있다)",
              f"최소 {min(vals):.1f} m")

        # (d) 🔴 결함 주입 — 게이트를 끄면(=커버로 오인) 무엇이 나오는가.
        #     '먼 거리' 라는 **판정처럼 보이는 숫자**가 나와야 한다. 그것이
        #     이 게이트가 막는 대상이다. 나오지 않으면 이 검사가 무의미하다.
        #     궤적은 **실제 화왕산 좌표**(35.55,128.53)에 둔다 — POI 는 북한산에만
        #     있으므로 게이트를 끄면 수백 km 가 나온다.
        f1r_far = _make_f1_rows(unc, at=(35.552, 128.535))
        r_gated = unc.rows_from_f1("s", f1r_far, meta)
        check(all(r["dist_to_hazard_m"] == "" for r in r_gated),
              "(d) 화왕산 궤적 + 게이트 ON → 빈칸")
        bad = SS.DbSessionSource(engine=None, session_ids=["s"], data_dir=d2,
                                 session_mountain={"s": "화왕산"})
        bad.hazard_mountains = lambda: {"북한산", "화왕산"}     # 결함 주입
        v_bad = [r["dist_to_hazard_m"] for r in bad.rows_from_f1("s", f1r_far, meta)]
        check(all(isinstance(v, float) for v in v_bad) and min(v_bad) > 100_000,
              "(d) 게이트 OFF → 100km 넘는 '먼 거리' 가 채워진다 (결함 재현)",
              f"{min(v_bad)/1000:.0f} ~ {max(v_bad)/1000:.0f} km — "
              f"R_OUTER 300m 정규화에서 prox=0, 즉 '위험 없음' 으로 읽힌다")
        af_bad = {r["approaching_flag"] for r in bad.rows_from_f1("s", f1r_far, meta)}
        check(1.0 in af_bad or 1 in af_bad,
              "(d) 게이트 OFF → 272km 밖 위험점을 향해 '접근 중(1)' 이 켜진다",
              f"{sorted(af_bad)} — 거리 신호보다 이쪽이 더 나쁘다: "
              f"없는 위험에 대한 능동 판정이 만들어진다")

        # (e) 보고에 남는가 — 조용히 결측을 만들면 하류에서 원인을 못 찾는다.
        #     meta["hazard_coverage"]["sessions_uncovered"] 와 같은 식을 여기서 재현한다.
        hm = unc.hazard_mountains()
        uncovered = [sid for sid, m in unc.session_mountain.items() if m and m not in hm]
        check(uncovered == ["s"], "(e) 미커버 세션이 보고 대상으로 잡힌다",
              f"{uncovered} · 보유 산 {sorted(hm)}")
        covered_none = [sid for sid, m in cov.session_mountain.items() if m and m not in hm]
        check(covered_none == [], "(e) 커버 세션은 보고에 오르지 않는다")
    finally:
        _sh2.rmtree(tmp2, ignore_errors=True)

    print("\n" + "=" * 62)
    print(f" 결과: {'전항 PASS' if not _fails else f'{len(_fails)}건 실패 — {_fails}'}")
    print("=" * 62)
    return 1 if _fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
