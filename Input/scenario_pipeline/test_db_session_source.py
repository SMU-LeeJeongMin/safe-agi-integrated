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


def _make_f1_rows(src):
    """실 DB 세션을 모사한 시계열 → 검증된 F1 엔진 → 23컬럼 행.

    궤적은 **실측 위험 POI 근처**에 놓는다. 엉뚱한 곳에 두면 공간 신호가
    전부 포화(clip)돼 [5] 가 아무것도 검증하지 못한다.
    """
    ctx = src.geo_context()
    hz_lat, hz_lon = float(ctx["hz_lat"][0]), float(ctx["hz_lon"][0])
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

    print("\n" + "=" * 62)
    print(f" 결과: {'전항 PASS' if not _fails else f'{len(_fails)}건 실패 — {_fails}'}")
    print("=" * 62)
    return 1 if _fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
