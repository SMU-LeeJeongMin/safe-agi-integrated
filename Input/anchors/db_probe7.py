# -*- coding: utf-8 -*-
"""
db_probe7.py — 고도·경사가 DB 어디에 있는가 (읽기 전용)
=========================================================
probe5 는 `session_gps_tracks`·`activity_samples`·`trail_links`·`trail_nodes`
**4개 테이블만** 보고 "고도는 GPX 조달이 필요하다" 고 결론냈다. DB 는 24개
테이블이다. 나머지 20개를 안 봤다.

단서가 이미 있었다 — A5 정박점 설명:

    MEASURED:소방청 산악사고 31,526행 → DBSCAN 439 클러스터
             (density·severity·center_lat/lon·**elev·slope** 결합)

## 재는 것

  [1] 전 테이블 x 전 컬럼에서 **고도·경사로 보이는 이름** 전수 조사
  [2] 찾은 컬럼의 실제 채움률·값 범위  ← 이름만 있고 비어 있으면 소용없다
  [3] mountains · pois 전체 컬럼 (고도의 자연스러운 집)
  [4] 좌표를 가진 테이블 목록 — 고도를 좌표로 이어붙일 수 있는가

이름만 보고 판단하지 않는다. **채움률과 값 범위까지 본다** —
`trail_nodes.altitude_m` 은 이름은 맞지만 2행 더미였다.

읽기 전용 · SELECT 만 · 집계만.
"""
import os
import sys
import json

_HERE = os.path.dirname(os.path.abspath(__file__))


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

# 고도·경사로 보이는 이름 (한글 컬럼명도 대비)
ELEV_KEYS = ("alt", "elev", "height", "asl", "고도", "표고", "해발", "고저")
SLOPE_KEYS = ("slope", "grad", "incline", "경사", "구배")
GEO_KEYS = ("lat", "lon", "lng", "위도", "경도", "geom", "coord")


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
        v = [("" if r.get(c) is None else str(r.get(c)))[:32] for c in cols]
        print("    " + " | ".join(v))
        md.append("| " + " | ".join(v) + " |")


# ── [0] 전 컬럼 수집 ─────────────────────────────────────────
allcols = rows("""
    SELECT table_name, column_name, data_type
      FROM information_schema.columns
     WHERE table_schema = 'public'
     ORDER BY table_name, ordinal_position""")
tables = sorted({r["table_name"] for r in allcols})
print(f"\n공개 테이블 {len(tables)}개 · 컬럼 {len(allcols)}개")
out["n_tables"] = len(tables)


def hits(keys):
    return [r for r in allcols
            if any(k in r["column_name"].lower() for k in keys)]


# ── [1] 이름 전수 조사 ───────────────────────────────────────
show("[1] 고도·경사로 보이는 컬럼 — 전 테이블 전수")
ev, sl = hits(ELEV_KEYS), hits(SLOPE_KEYS)
print("\n  ■ 고도 후보")
table(ev, ["table_name", "column_name", "data_type"])
print("\n  ■ 경사 후보")
table(sl, ["table_name", "column_name", "data_type"])
out["elev_candidates"] = ev
out["slope_candidates"] = sl

# ── [2] 실제 채움률 ──────────────────────────────────────────
show("[2] 채움률·값 범위 — 이름만 있고 비어 있으면 소용없다")
stat = []
for r in ev + sl:
    t, c = r["table_name"], r["column_name"]
    if r["data_type"] in ("json", "jsonb", "ARRAY"):
        continue
    try:
        q = (f'SELECT count(*) n, count("{c}") nn, '
             f'min("{c}"::numeric) lo, max("{c}"::numeric) hi, '
             f'count(DISTINCT "{c}") nd FROM "{t}"')
        g = rows(q)[0]
        n, nn = int(g["n"] or 0), int(g["nn"] or 0)
        stat.append({"table": t, "column": c, "rows": n, "notnull": nn,
                     "fill_pct": round(100 * nn / n, 2) if n else 0.0,
                     "distinct": int(g["nd"] or 0),
                     "min": g["lo"], "max": g["hi"]})
    except Exception as e:
        stat.append({"table": t, "column": c, "rows": None, "notnull": None,
                     "fill_pct": None, "distinct": None,
                     "min": str(e)[:28], "max": ""})
table(stat, ["table", "column", "rows", "notnull", "fill_pct",
             "distinct", "min", "max"])
out["fill"] = stat

# ── [3] mountains · pois 전체 ────────────────────────────────
show("[3] mountains · pois 전체 컬럼 (고도의 자연스러운 집)")
for t in ("mountains", "pois"):
    cs = [r for r in allcols if r["table_name"] == t]
    if not cs:
        print(f"\n  -- {t} (없음)"); continue
    print(f"\n  -- {t} ({len(cs)}컬럼)")
    line = ", ".join(f"{r['column_name']}:{r['data_type'][:9]}" for r in cs)
    print("     " + line)
    md.append(f"\n### {t}\n\n`{line}`\n")
    try:
        s = rows(f'SELECT * FROM "{t}" LIMIT 2')
        for x in s:
            print("     " + json.dumps(
                {k: (str(v)[:24] if v is not None else None) for k, v in x.items()},
                ensure_ascii=False)[:280])
    except Exception as e:
        print("     " + str(e)[:100])

# ── [4] 좌표를 가진 테이블 ───────────────────────────────────
show("[4] 좌표를 가진 테이블 — 고도를 좌표로 이어붙일 수 있는가")
geo = {}
for r in hits(GEO_KEYS):
    geo.setdefault(r["table_name"], []).append(r["column_name"])
gl = [{"table": t, "coord_cols": ", ".join(c)[:44],
       "has_elev": any(x["table_name"] == t for x in ev),
       "has_slope": any(x["table_name"] == t for x in sl)}
      for t, c in sorted(geo.items())]
table(gl)
out["geo_tables"] = gl

# ── 판정 ─────────────────────────────────────────────────────
show("판정")
usable = [s for s in stat
          if s.get("notnull") and s["notnull"] > 100 and (s.get("distinct") or 0) > 5]
if usable:
    print("  ✅ 쓸 만한 고도·경사 컬럼이 있다 (100행 초과 · 값 6종 초과):")
    for s in usable:
        print(f"     {s['table']}.{s['column']}  {s['notnull']:,}행 "
              f"({s['fill_pct']}%) · {s['min']} ~ {s['max']}")
    md.append("**쓸 만한 컬럼 있음** — GPX 조달이 필요 없을 수 있다")
else:
    print("  ❌ 채워진 고도·경사 컬럼이 없다 — GPX 또는 DEM 조달이 필요하다")
    md.append("**채워진 고도·경사 없음** — 조달 필요")

os.makedirs(os.path.join(_HERE, "out"), exist_ok=True)
with open(os.path.join(_HERE, "out", "db_probe7_result.json"), "w",
          encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1, default=str)
with open(os.path.join(_HERE, "out", "db_probe7_result.md"), "w",
          encoding="utf-8") as f:
    f.write("# db_probe7 — 고도·경사가 DB 어디에 있는가\n" + "\n".join(md))
print(f"\n-> {os.path.join(_HERE, 'out')} 에 db_probe7_result.json · .md 저장")
