# -*- coding: utf-8 -*-
"""
hrband.py — 실측 산행 세션의 심박 대역·hr_z 분포 측정 (읽기 전용)

11차에 합성 산행 심박을 PAMAP2 110~130bpm 에 정박했다. safe_db 에 실측이
있으므로, 정박점을 EXTERNAL_ANCHORED(PAMAP2) → MEASURED(실측)로 올릴 수 있다.

실행:
    cd <repo>\Input\scenario_pipeline
    $env:PYTHONPATH="$PWD;$PWD\..\F1"
    python hrband.py

읽기 전용이다 (default_transaction_read_only=on · SELECT 만).
"""
import os, sys, json
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.abspath(os.path.join(_HERE, "..", "F1"))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sqlalchemy import create_engine, text
from features.baseline_reference import get_baseline

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(_HERE, ".env"))
except Exception:
    pass

URL = ("postgresql+psycopg2://{u}:{p}@{h}:{P}/{d}".format(
    u=os.environ["SAFE_DB_USER"], p=os.environ["SAFE_DB_PASSWORD"],
    h=os.environ["SAFE_DB_HOST"], P=os.environ.get("SAFE_DB_PORT", "5432"),
    d=os.environ["SAFE_DB_NAME"]))
eng = create_engine(URL, connect_args={
    "options": "-c default_transaction_read_only=on"})

# run_db_sessions 가 고른 산행 세션과 같은 조건: env='real' · 심박 표본 200건 이상
Q = text("""
    SELECT s.session_id, COUNT(*) AS n, AVG(h.value_bpm) AS avg_bpm,
           PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY h.value_bpm) AS p50,
           PERCENTILE_CONT(0.05) WITHIN GROUP (ORDER BY h.value_bpm) AS p05,
           PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY h.value_bpm) AS p95,
           MAX(u.age_group) AS age_group, MAX(u.gender) AS gender
      FROM heart_rate_intervals h
      JOIN hiking_sessions s ON s.session_id = h.session_id
      LEFT JOIN users u ON u.user_id = s.user_id
     WHERE s.env = 'real' AND h.value_bpm BETWEEN 40 AND 210
     GROUP BY s.session_id
    HAVING COUNT(*) >= 200
     ORDER BY n DESC
     LIMIT 40
""")

with eng.connect() as c:
    rows = [dict(r._mapping) for r in c.execute(Q)]

print(f"세션 {len(rows)}건\n")
print(f"{'session_id':34s} {'n':>7s} {'p05':>7s} {'p50':>7s} {'p95':>7s}  age/gender")
for r in rows[:20]:
    print(f"{r['session_id']:34s} {r['n']:7d} {r['p05']:7.1f} {r['p50']:7.1f} "
          f"{r['p95']:7.1f}  {r['age_group']}/{r['gender']}")

p50s = np.array([float(r["p50"]) for r in rows])
print("\n" + "=" * 66)
print("■ 세션별 중위심박의 분포 — 이것이 '산행 강도 심박 대역' 이다")
for q in (10, 25, 50, 75, 90):
    print(f"    p{q:<3d} = {np.percentile(p50s, q):6.1f} bpm")
print(f"\n    PAMAP2 정박 (현행 합성): 110 ~ 130 bpm")
print(f"    실측 사분위        : {np.percentile(p50s,25):.1f} ~ {np.percentile(p50s,75):.1f} bpm")

b = get_baseline(None, None)          # age_group 대부분 null → 성인 폴백
rest, std = b["resting_hr"], b["resting_std"]
print(f"\n■ hr_z_personal = (hr - {rest}) / {std}   [KNHANES {b['resting_source'][:38]}]")
for q in (25, 50, 75):
    v = np.percentile(p50s, q)
    print(f"    실측 p{q:<3d} {v:6.1f} bpm → hr_z {(v - rest) / std:5.2f}")
print(f"    합성 정박 대역        → hr_z {(110-rest)/std:5.2f} ~ {(130-rest)/std:5.2f}")

print("\n■ 결론 판정")
lo, hi = np.percentile(p50s, 25), np.percentile(p50s, 75)
if abs(lo - 110) <= 8 and abs(hi - 130) <= 8:
    print("    ✅ PAMAP2 밴드와 실측 사분위가 일치 — 정박점을 MEASURED 로 승격 가능")
else:
    print(f"    ⚠️ 어긋남 — HIKE_HR_LO/HI 를 {lo:.0f}/{hi:.0f} 로 재정박해야 한다")
    print("       (a1_session_synth.HIKE_HR_LO / HIKE_HR_HI)")

json.dump({"n_sessions": len(rows),
           "session_p50_bpm": [float(x) for x in p50s],
           "band_p25_p75": [float(lo), float(hi)],
           "baseline": {"rest": rest, "std": std}},
          open("out/hrband_result.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("\n→ out/hrband_result.json 저장")