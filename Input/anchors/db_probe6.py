# -*- coding: utf-8 -*-
"""
db_probe6.py — 궤적 밀도 재측정 (probe5 [4] 정정)  · 읽기 전용
================================================================
probe5 가 두 가지를 틀렸다. 여기서 고쳐 다시 잰다.

  ① [4] 의 세션 귀속에 **거리 필터가 없었다.**
     '가장 가까운 산' 만 보고 붙여서, 40km 떨어진 세션이 광교산으로 들어갔다.
     결과 dlat 0.359(약 40km) · "179km" 는 무의미한 수다.
     [3] 청계산 109,158점 vs [4] 837,274점 의 불일치가 그 증거였다.

  ② 재료를 잘못 골랐다.
     probe5 는 activity_samples(2.2M점 · 686세션)만 봤다. probe5 [2] 가
     session_gps_tracks 를 **env='real' 89,520,895점 · 46,132세션** 으로
     확인했다 (P1 문서의 'dev' 는 LIMIT 20000 무순서 표본의 오판이었다).
     등산로 유도의 재료는 이쪽이다.

이번에 재는 것

  [1] 인덱스 — 89.5M 테이블을 좌표로 긁을 수 있는가
  [2] 산 반경 3km 안의 점·격자·세션          <-- 핵심
  [3] 격자 점유 편중 — '선' 인가 '점' 인가

판정 기준
  선(등산로)이면 격자가 넓게 퍼지고 점/격자 비가 낮다.
  점(휴식·시작점)이면 격자가 적고 소수 격자에 점이 몰린다.

안전 규약: read-only 트랜잭션 · SELECT 만 · 개인 단위 조회 없음 · 집계만.
⚠️ 89.5M 행을 훑는다. 산 하나에 수십 초 걸릴 수 있다.
"""
import os
import sys
import json
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
TARGETS = ["청계산", "광교산", "관악산", "북한산"]
RADIUS_KM = 3.0


def _load_env():
    try:
        from dotenv import load_dotenv
    except ImportError:
        return None
    d = _HERE
    for _ in range(6):
        p = os.path.join(d, ".env")
        if os.path.exists(p):
            load_dotenv(p)
            return p
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    return None


print(f".env: {_load_env() or '(환경변수 사용)'}")
need = ["SAFE_DB_USER", "SAFE_DB_PASSWORD", "SAFE_DB_HOST", "SAFE_DB_NAME"]
miss = [k for k in need if not os.environ.get(k)]
if miss:
    sys.exit(f"환경변수 없음: {miss}")

from sqlalchemy import create_engine, text  # noqa: E402

eng = create_engine(
    "postgresql+psycopg2://{u}:{p}@{h}:{P}/{d}".format(
        u=os.environ["SAFE_DB_USER"], p=os.environ["SAFE_DB_PASSWORD"],
        h=os.environ["SAFE_DB_HOST"], P=os.environ.get("SAFE_DB_PORT", "5432"),
        d=os.environ["SAFE_DB_NAME"]),
    connect_args={"options": "-c default_transaction_read_only=on"})

out, md = {}, []


def show(t):
    print("\n" + "=" * 72); print(t); print("=" * 72)
    md.append("\n## " + t + "\n")


def rows(sql, **kw):
    with eng.connect() as c:
        return [dict(r._mapping) for r in c.execute(text(sql), kw)]


def table(rs, cols=None):
    if not rs:
        print("  (없음)"); md.append("(없음)\n"); return
    cols = cols or list(rs[0].keys())
    print("  " + " | ".join(cols))
    md.append("| " + " | ".join(cols) + " |")
    md.append("|" + "---|" * len(cols))
    for r in rs:
        v = [("" if r.get(c) is None else str(r.get(c)))[:30] for c in cols]
        print("    " + " | ".join(v))
        md.append("| " + " | ".join(v) + " |")


# ── [1] 인덱스 ───────────────────────────────────────────────
show("[1] 인덱스 — 좌표로 긁을 수 있는가")
r1 = rows("""SELECT tablename, indexname, indexdef FROM pg_indexes
              WHERE tablename IN ('session_gps_tracks','activity_samples','pois')
              ORDER BY tablename, indexname""")
for r in r1:
    print(f"    {r['tablename']:20s} {r['indexdef'][:110]}")
    md.append(f"- `{r['tablename']}` {r['indexdef'][:110]}")
out["indexes"] = r1
has_geo = any(("lat" in r["indexdef"] or "lon" in r["indexdef"])
              for r in r1 if r["tablename"] == "session_gps_tracks")
print(f"\n  >> session_gps_tracks 좌표 인덱스: {'있음' if has_geo else '없음 (전체 스캔)'}")

# ── 산 중심 좌표 ─────────────────────────────────────────────
show("[2] 대상 산 중심 좌표 (pois 평균)")
cen = rows("""SELECT m.mountain_name mtn, avg(p.lat) lat, avg(p.lon) lon,
                     count(*) n_poi
                FROM pois p JOIN mountains m ON m.mountain_id = p.mountain_id
               WHERE m.mountain_name = ANY(:names)
               GROUP BY 1 ORDER BY 1""", names=TARGETS)
table(cen, ["mtn", "lat", "lon", "n_poi"])
out["centers"] = cen
if not cen:
    sys.exit("대상 산을 pois 에서 못 찾았다 — 이름을 확인하세요")

# ── [3] 반경 안 궤적 밀도 ────────────────────────────────────
show(f"[3] 반경 {RADIUS_KM}km 안의 궤적 밀도 — session_gps_tracks(real)  <-- 핵심")
print("  격자가 넓게 퍼지고 점/격자 비가 낮으면 '선'(등산로),")
print("  격자가 적고 비가 높으면 '점'(휴식·시작점).")
DLAT = RADIUS_KM / 111.0
Q = """
SELECT count(*) n_pts,
       count(DISTINCT session_id) n_sess,
       count(DISTINCT (round(lat/0.00009)::text||'_'||
                       round(lon/0.000113)::text)) c10,
       count(DISTINCT (round(lat/0.00045)::text||'_'||
                       round(lon/0.000565)::text)) c50
  FROM session_gps_tracks
 WHERE env = 'real'
   AND lat BETWEEN :la0 AND :la1
   AND lon BETWEEN :lo0 AND :lo1
"""
dens = []
for c in cen:
    la, lo = float(c["lat"]), float(c["lon"])
    import math
    dlon = DLAT / max(math.cos(math.radians(la)), 1e-6)
    t0 = time.time()
    g = rows(Q, la0=la - DLAT, la1=la + DLAT, lo0=lo - dlon, lo1=lo + dlon)[0]
    el = time.time() - t0
    n, c10, c50 = int(g["n_pts"] or 0), int(g["c10"] or 0), int(g["c50"] or 0)
    dens.append({
        "mtn": c["mtn"], "n_sess": int(g["n_sess"] or 0), "n_pts": n,
        "cells_10m": c10, "cells_50m": c50,
        "pts_per_cell": round(n / c10, 1) if c10 else None,
        # 50m 격자 한 칸을 50m 길이로 보면 등산로 총연장의 거친 상한
        "trail_km_ub": round(c50 * 50 / 1000, 1),
        "sec": round(el, 1),
    })
    print(f"    {c['mtn']} 완료 ({el:.1f}s)")
table(dens, ["mtn", "n_sess", "n_pts", "cells_10m", "cells_50m",
             "pts_per_cell", "trail_km_ub", "sec"])
out["density"] = dens

# ── [4] 편중 — 상위 격자에 얼마나 몰리는가 ───────────────────
show("[4] 격자 점유 편중 — 상위 1% 격자가 점의 몇 %를 갖는가")
print("  선이면 고르게 퍼진다(낮은 %). 점이면 소수 격자에 몰린다(높은 %).")
best = max(dens, key=lambda d: d["cells_50m"]) if dens else None
if best:
    c = next(x for x in cen if x["mtn"] == best["mtn"])
    la, lo = float(c["lat"]), float(c["lon"])
    import math
    dlon = DLAT / max(math.cos(math.radians(la)), 1e-6)
    Q4 = """
    WITH cells AS (
      SELECT round(lat/0.00045)::text||'_'||round(lon/0.000565)::text cell,
             count(*) n
        FROM session_gps_tracks
       WHERE env='real' AND lat BETWEEN :la0 AND :la1
         AND lon BETWEEN :lo0 AND :lo1
       GROUP BY 1
    ), r AS (
      SELECT n, ntile(100) OVER (ORDER BY n DESC) pct FROM cells
    )
    SELECT sum(n) FILTER (WHERE pct = 1) top1,
           sum(n) FILTER (WHERE pct <= 10) top10,
           sum(n) total, count(*) n_cells FROM r
    """
    g = rows(Q4, la0=la - DLAT, la1=la + DLAT, lo0=lo - dlon, lo1=lo + dlon)[0]
    tot = float(g["total"] or 1)
    sk = {"mtn": best["mtn"], "n_cells_50m": int(g["n_cells"] or 0),
          "top1_pct": round(100 * float(g["top1"] or 0) / tot, 1),
          "top10_pct": round(100 * float(g["top10"] or 0) / tot, 1)}
    table([sk])
    out["skew"] = sk

# ── 판정 ─────────────────────────────────────────────────────
show("판정")
lines = []
for d in dens:
    verdict = ("선 — 등산로 유도 가능" if d["cells_50m"] >= 400 and
               (d["pts_per_cell"] or 999) < 400 else "얇음 — 공식 GPX 우선")
    lines.append(f"{d['mtn']}: 50m 격자 {d['cells_50m']}칸 "
                 f"(총연장 상한 {d['trail_km_ub']}km) · 세션 {d['n_sess']} · "
                 f"점/칸 {d['pts_per_cell']} → {verdict}")
if out.get("skew"):
    s = out["skew"]
    lines.append(f"편중({s['mtn']}): 상위 1% 격자가 점의 {s['top1_pct']}% · "
                 f"상위 10% 가 {s['top10_pct']}% "
                 f"— 낮을수록 고르게 퍼진 '선'")
for L in lines:
    print("  " + L); md.append("- " + L)

os.makedirs(os.path.join(_HERE, "out"), exist_ok=True)
with open(os.path.join(_HERE, "out", "db_probe6_result.json"), "w",
          encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1, default=str)
with open(os.path.join(_HERE, "out", "db_probe6_result.md"), "w",
          encoding="utf-8") as f:
    f.write("# db_probe6 — 궤적 밀도 재측정\n" + "\n".join(md))
print(f"\n-> {os.path.join(_HERE, 'out')} 에 db_probe6_result.json · .md 저장")
