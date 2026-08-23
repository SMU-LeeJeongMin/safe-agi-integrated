# -*- coding: utf-8 -*-
"""
hrband2.py — 실측 **산행** 세션의 심박 대역 (읽기 전용)

hrband.py 는 env='real' 만 걸어서 비산행 세션(산 POI 3km 초과)이 섞였다.
이 스크립트는 run_db_sessions.pick_sessions 를 그대로 불러 **파이프라인이
실제로 쓰는 세션 집합**에 대고 잰다. 같은 필터, 같은 표본이어야 정박점이 된다.

또 하나 고친 것: hrband.py 는 원 표본(초 단위)의 분위수를 냈다. 합성
HIKE_HR_LO/HI 는 **분 단위 심박**을 기술하므로 여기서는 분 평균으로 집계한다.

실행:
    cd <repo>\\Input\\scenario_pipeline
    $env:PYTHONPATH="$PWD;$PWD\\..\\F1"
    python hrband2.py
"""
import os, sys, json
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.abspath(os.path.join(_HERE, "..", "F1"))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sqlalchemy import create_engine, text
from features.baseline_reference import get_baseline
from run_db_sessions import pick_sessions
import a1_session_synth as A1S

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(_HERE, ".env"))
except Exception:
    pass

eng = create_engine(
    "postgresql+psycopg2://{u}:{p}@{h}:{P}/{d}".format(
        u=os.environ["SAFE_DB_USER"], p=os.environ["SAFE_DB_PASSWORD"],
        h=os.environ["SAFE_DB_HOST"], P=os.environ.get("SAFE_DB_PORT", "5432"),
        d=os.environ["SAFE_DB_NAME"]),
    connect_args={"options": "-c default_transaction_read_only=on"})

kept, dropped = pick_sessions(eng, limit=20, min_hr=250, near_poi_m=500.0)
print(f"산행 세션 {len(kept)}건 채택 · 비산행 {len(dropped)}건 제외\n")
if dropped:
    print("  제외(산 POI 초과):")
    for sid, n, mtn, d in dropped[:8]:
        print(f"    {sid[:12]}… {n:6d}건  {mtn}  {d/1000:.1f}km")

# 분 평균으로 집계 — 합성 밴드와 같은 단위
# ⚠️ heart_rate_intervals 의 시각 컬럼은 `start_time` 이다 (`ts` 는 activity_samples).
#    db_adapter.py 상단 표가 정본이다: heart_rates → heart_rate_intervals (start_time, value_bpm)
Q = text("""
    SELECT date_trunc('minute', start_time) AS m, AVG(value_bpm) AS bpm
      FROM heart_rate_intervals
     WHERE session_id = :sid AND value_bpm BETWEEN 40 AND 210
     GROUP BY 1 ORDER BY 1
""")

per_sess, all_min = [], []
print(f"\n{'session_id':14s} {'분':>6s} {'p05':>7s} {'p50':>7s} {'p95':>7s}  산")
with eng.connect() as c:
    for sid, n, mtn, d in kept:
        v = np.array([float(r[1]) for r in c.execute(Q, {"sid": sid})])
        if len(v) < 20:
            continue
        per_sess.append((sid, mtn, v))
        all_min.append(v)
        print(f"{sid[:12]+'…':14s} {len(v):6d} {np.percentile(v,5):7.1f} "
              f"{np.percentile(v,50):7.1f} {np.percentile(v,95):7.1f}  {mtn}")

med = np.array([np.percentile(v, 50) for _, _, v in per_sess])
allv = np.concatenate(all_min)

print("\n" + "=" * 68)
print("■ 세션별 중위심박 — 합성 HIKE_HR_LO/HI 와 같은 단위(세션 강도)")
for q in (10, 25, 50, 75, 90):
    print(f"    p{q:<3d} = {np.percentile(med, q):6.1f} bpm")
print("\n■ 전체 분 단위 심박 — 합성 hr_mean_bpm 분포와 대조")
for q in (5, 25, 50, 75, 95):
    print(f"    p{q:<3d} = {np.percentile(allv, q):6.1f} bpm")

lo, hi = float(np.percentile(med, 25)), float(np.percentile(med, 75))
print(f"\n    현행 합성 정박 (PAMAP2): {A1S.HIKE_HR_LO:.0f} ~ {A1S.HIKE_HR_HI:.0f} bpm")
print(f"    실측 산행 사분위        : {lo:.1f} ~ {hi:.1f} bpm")

b = get_baseline(None, None)
rest, std = b["resting_hr"], b["resting_std"]
print(f"\n■ hr_z_personal = (hr - {rest}) / {std}")
print(f"    실측 사분위 → hr_z {(lo-rest)/std:5.2f} ~ {(hi-rest)/std:5.2f}")
print(f"    현행 정박   → hr_z {(A1S.HIKE_HR_LO-rest)/std:5.2f} ~ "
      f"{(A1S.HIKE_HR_HI-rest)/std:5.2f}")

print("\n■ 판정")
ok = abs(lo - A1S.HIKE_HR_LO) <= 8 and abs(hi - A1S.HIKE_HR_HI) <= 8
if ok:
    print("    ✅ PAMAP2 밴드가 실측 산행 사분위와 일치 — MEASURED 로 승격 가능")
else:
    print(f"    ⚠️ HIKE_HR_LO/HI 재정박 후보: {lo:.0f} / {hi:.0f}")
print(f"    (세션 {len(per_sess)}개 · 분 {len(allv)}개 — 표본이 작으면 사분위가 흔들린다)")

os.makedirs("out", exist_ok=True)
json.dump({"n_sessions": len(per_sess),
           "sessions": [{"session_id": s, "mountain": m, "n_min": len(v),
                         "p50": float(np.percentile(v, 50))}
                        for s, m, v in per_sess],
           "session_median_bpm": [float(x) for x in med],
           "band_p25_p75": [lo, hi],
           "all_minutes_p": {str(q): float(np.percentile(allv, q))
                             for q in (5, 25, 50, 75, 95)},
           "baseline": {"rest": rest, "std": std},
           "current_anchor": [A1S.HIKE_HR_LO, A1S.HIKE_HR_HI]},
          open("out/hrband2_result.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("\n→ out/hrband2_result.json 저장")
