# -*- coding: utf-8 -*-
"""
db_probe5.py — 등산로를 GPS 궤적에서 유도할 수 있는가 (읽기 전용)

trail_links 는 1행 더미다. 외부 조달(한국등산트레킹지원센터 GPX 등) 전에,
DB 에 이미 있는 **실측 GPS 궤적**으로 등산로망을 만들 수 있는지 먼저 잰다.
되면 정박점 등급이 MEASURED 가 되고, 공식 데이터가 없는 산(청계산·수리산·
광교산 — 100대명산 미포함)도 덮을 수 있다.

    off_trail_dist_m     (A1)  지나간 적 있는 경로까지의 거리
    remaining_dist_m     (F4)  궤적을 따라 남은 거리
    expected_descent_min (F3)  궤적 길이 / 실측 보행속도

재는 것
  [1] 컬럼 목록 — 고도 컬럼이 있는가 (문서에는 '없다' 로 기록돼 있다)
  [2] session_gps_tracks 의 성격 — env·세션수·시간범위
  [3] 산별 실측 GPS 점 수 — 어느 산이 궤적으로 덮이는가
  [4] 격자 점유 — 궤적이 '선' 을 이루는가 '점' 으로 흩어지는가   <-- 핵심
  [5] trail_links / trail_nodes 실물과 geometry 형식

안전 규약: read-only 트랜잭션 · SELECT 만 · 개인 단위 조회 없음 · 집계만.

실행 (어디서 돌려도 된다 — .env 를 상위 폴더까지 거슬러 찾는다):
    cd <repo>\\Input\\anchors
    python db_probe5.py
"""
import os
import sys
import json

_HERE = os.path.dirname(os.path.abspath(__file__))

# ── .env 탐색 — 이 폴더부터 저장소 루트까지 거슬러 올라간다 ──
def _load_env():
    try:
        from dotenv import load_dotenv
    except ImportError:
        print("python-dotenv 없음 → 환경변수를 직접 읽는다 "
              "(pip install python-dotenv)")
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

_env = _load_env()
print(f".env: {_env or '(못 찾음 — 환경변수 사용)'}")

need = ["SAFE_DB_USER", "SAFE_DB_PASSWORD", "SAFE_DB_HOST", "SAFE_DB_NAME"]
miss = [k for k in need if not os.environ.get(k)]
if miss:
    sys.exit(f"환경변수 없음: {miss} — .env 위치를 확인하세요")

from sqlalchemy import create_engine, text  # noqa: E402

eng = create_engine(
    "postgresql+psycopg2://{u}:{p}@{h}:{P}/{d}".format(
        u=os.environ["SAFE_DB_USER"], p=os.environ["SAFE_DB_PASSWORD"],
        h=os.environ["SAFE_DB_HOST"], P=os.environ.get("SAFE_DB_PORT", "5432"),
        d=os.environ["SAFE_DB_NAME"]),
    connect_args={"options": "-c default_transaction_read_only=on"})

out, md = {}, []


def show(title):
    print("\n" + "=" * 72)
    print(title)
    print("=" * 72)
    md.append("\n## " + title + "\n")


def rows(sql, **kw):
    with eng.connect() as c:
        return [dict(r._mapping) for r in c.execute(text(sql), kw)]


def table(rs, cols=None):
    if not rs:
        print("  (없음)")
        md.append("(없음)\n")
        return
    cols = cols or list(rs[0].keys())
    print("  " + " | ".join(cols))
    md.append("| " + " | ".join(cols) + " |")
    md.append("|" + "---|" * len(cols))
    for r in rs:
        vals = [("" if r.get(c) is None else str(r.get(c)))[:34] for c in cols]
        print("    " + " | ".join(vals))
        md.append("| " + " | ".join(vals) + " |")


# ── [1] 컬럼 목록 ────────────────────────────────────────────
show("[1] 컬럼 목록 — 고도 컬럼이 있는가")
for t in ("session_gps_tracks", "activity_samples", "trail_links", "trail_nodes"):
    rs = rows("""SELECT column_name, data_type FROM information_schema.columns
                  WHERE table_name = :t ORDER BY ordinal_position""", t=t)
    line = ", ".join(f"{r['column_name']}:{r['data_type'][:9]}" for r in rs)
    print(f"\n  -- {t} ({len(rs)}컬럼)")
    print("     " + (line or "(테이블 없음)"))
    md.append(f"\n### {t}\n\n`{line}`\n")
    out.setdefault("columns", {})[t] = [r["column_name"] for r in rs]

alt = [c for cs in out["columns"].values() for c in cs
       if any(k in c.lower() for k in ("alt", "elev", "height", "asl", "고도"))]
print(f"\n  >> 고도 후보 컬럼: {alt or '없음'}")
md.append(f"\n**고도 후보 컬럼: {alt or '없음'}**\n")
out["altitude_candidates"] = alt

# ── [2] session_gps_tracks 성격 ──────────────────────────────
show("[2] session_gps_tracks 의 성격 — dev 궤적을 쓸 수 있는가")
# 시각 컬럼은 ts 다 (recorded_at 아님 — probe5 1회차에서 확인).
r2 = rows("""SELECT env, count(*) n, count(DISTINCT session_id) n_sess,
                    min(ts)::date d0, max(ts)::date d1
               FROM session_gps_tracks GROUP BY env ORDER BY n DESC""")
table(r2)
out["gps_tracks_env"] = r2

# ── [3] 산별 실측 GPS 점 수 ──────────────────────────────────
show("[3] 산별 실측 GPS 점 수 — 세션 중심점의 최근접 POI 산으로 귀속")
Q3 = """
WITH cen AS (
  SELECT session_id, avg(gps_lat) lat, avg(gps_lon) lon, count(*) n
    FROM activity_samples WHERE gps_lat IS NOT NULL GROUP BY 1
), att AS (
  SELECT c.n, m.mountain_name mtn,
         (6371000*2*asin(sqrt(power(sin(radians(p.lat-c.lat)/2),2)
          + cos(radians(c.lat))*cos(radians(p.lat))
            *power(sin(radians(p.lon-c.lon)/2),2)))) d
    FROM cen c
    CROSS JOIN LATERAL (SELECT pp.mountain_id, pp.lat, pp.lon FROM pois pp
                        ORDER BY power(pp.lat-c.lat,2)+power(pp.lon-c.lon,2)
                        LIMIT 1) p
    LEFT JOIN mountains m ON m.mountain_id = p.mountain_id
)
SELECT mtn, count(*) n_sess, sum(n) n_pts, round(min(d)) d_min_m
  FROM att WHERE d <= 1000 GROUP BY 1 ORDER BY n_pts DESC LIMIT 15
"""
r3 = rows(Q3)
table(r3)
out["per_mountain"] = r3

# ── [4] 격자 점유 ────────────────────────────────────────────
show("[4] 격자 점유 — 10m 격자에서 궤적이 선을 이루는가   <-- 핵심")
print("  덮인 격자 수가 많고 점/격자 비가 낮으면 '넓게 훑은 선',")
print("  격자 수가 적고 비가 높으면 '한 자리에 오래 머문 점' 이다.")
Q4 = """
WITH cen AS (
  SELECT session_id, avg(gps_lat) lat, avg(gps_lon) lon
    FROM activity_samples WHERE gps_lat IS NOT NULL GROUP BY 1
), sess AS (
  SELECT c.session_id FROM cen c
   CROSS JOIN LATERAL (SELECT pp.mountain_id, pp.lat, pp.lon FROM pois pp
                       ORDER BY power(pp.lat-c.lat,2)+power(pp.lon-c.lon,2)
                       LIMIT 1) p
   LEFT JOIN mountains m ON m.mountain_id = p.mountain_id
   WHERE m.mountain_name = :mtn
)
SELECT count(*) n_pts,
       count(DISTINCT (round(gps_lat/0.00009)::text||'_'||
                       round(gps_lon/0.000113)::text)) n_cells_10m,
       count(DISTINCT (round(gps_lat/0.00045)::text||'_'||
                       round(gps_lon/0.000565)::text)) n_cells_50m,
       round((max(gps_lat)-min(gps_lat))::numeric, 5) dlat,
       round((max(gps_lon)-min(gps_lon))::numeric, 5) dlon
  FROM activity_samples
 WHERE gps_lat IS NOT NULL AND session_id IN (SELECT session_id FROM sess)
"""
grid = []
for mtn in [x["mtn"] for x in r3 if x["mtn"]][:4]:
    g = rows(Q4, mtn=mtn)[0]
    g["mtn"] = mtn
    n = int(g["n_pts"] or 0)
    c10 = int(g["n_cells_10m"] or 0)
    g["pts_per_cell"] = round(n / c10, 1) if c10 else None
    g["span_km_10m"] = round(c10 * 10 / 1000, 2)   # 아주 거친 상한
    grid.append(g)
table(grid, ["mtn", "n_pts", "n_cells_10m", "n_cells_50m",
             "pts_per_cell", "span_km_10m", "dlat", "dlon"])
out["grid"] = grid

# ── [5] trail 테이블 실물 ────────────────────────────────────
show("[5] trail_links / trail_nodes 실물")
for t in ("trail_links", "trail_nodes"):
    print(f"\n  -- {t}")
    md.append(f"\n### {t}\n")
    try:
        for r in rows(f"SELECT * FROM {t} LIMIT 3"):
            s = {k: (str(v)[:60] if v is not None else None) for k, v in r.items()}
            line = json.dumps(s, ensure_ascii=False)[:320]
            print("    " + line)
            md.append("`" + line + "`\n")
    except Exception as e:
        print("    " + str(e)[:120])

# ── 판정 ─────────────────────────────────────────────────────
show("판정")
lines = []
if alt:
    lines.append(f"고도: 컬럼 있음 {alt} — trail_nodes.altitude_m 이다. "
                 "스키마는 완성돼 있고 데이터만 비었다 → GPX 적재로 붙는다")
else:
    lines.append("고도: 컬럼 없음 → GPX(고도 포함) 또는 DEM 조달이 필요하다")
if grid:
    best = max(grid, key=lambda g: int(g["n_cells_10m"] or 0))
    c10 = int(best["n_cells_10m"] or 0)
    lines.append(f"최대 커버: {best['mtn']} — 10m 격자 {c10}칸 "
                 f"(길이 상한 약 {best['span_km_10m']}km) · 점/칸 {best['pts_per_cell']}")
    lines.append("→ 궤적으로 등산로망 유도 가능" if c10 >= 2000
                 else "→ 커버가 얇다. 공식 GPX 를 정본으로, 궤적은 검증용")
for L in lines:
    print("  " + L)
    md.append("- " + L)

os.makedirs(os.path.join(_HERE, "out"), exist_ok=True)
with open(os.path.join(_HERE, "out", "db_probe5_result.json"), "w",
          encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1, default=str)
with open(os.path.join(_HERE, "out", "db_probe5_result.md"), "w",
          encoding="utf-8") as f:
    f.write("# db_probe5 — 등산로를 GPS 궤적에서 유도할 수 있는가\n" + "\n".join(md))
print(f"\n-> {os.path.join(_HERE, 'out')} 에 db_probe5_result.json · .md 저장")
