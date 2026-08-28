# -*- coding: utf-8 -*-
"""
db_probe8.py — `pois.cate_cd` 전수 분포 · F1 쉼터 정박 가능성
=============================================================
왜 필요한가
-----------
F1 의 DTO-5 출력에는 `nearest_shelter` 블록이 있다. 지금 그 값은
`Input/F1/data_adapters/location.py` 가 **shapefile** 에서 읽는다.

  REST_POI_PRIORITY = {"300200": 쉼터, "300700": 매점/휴게소,
                       "300900": 탐방지원센터, "300300": 약수터,
                       "600100": 전망대, "300100": 화장실,
                       "600000": 봉우리/명소, "200200": 계곡}

위험 POI 는 11차에 DB `pois.cate_cd` 실측 코드로 옮겼는데(이름 대리 제거)
**쉼터는 안 옮겼다.** 그리고 더 근본적으로 —
우리는 `pois` 의 코드 분포를 **한 번도 전수로 세어 본 적이 없다.**
700번대(위험)와 100000/200000(입구·정상)만 확인했다.
쉼터가 있는지, 다른 쓸 코드가 있는지는 모른다.

이 프로브가 답하는 것
  [1] pois.cate_cd 전수 분포 — 우리가 안 본 코드가 무엇인가
  [2] F1 쉼터 코드 8종이 DB 에 있는가 (있으면 정박 가능)
  [3] 북한산 기준 실제 점 수 · 좌표/고도 채움률
  [4] 이름 표본 (좌표는 찍지 않는다)

⚠️ 읽기 전용 · SELECT 만 · 집계만. 개인정보 후보 컬럼은 조회하지 않는다.

사용:
  cd Input/anchors
  python db_probe8.py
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


def show(t):
    print("\n" + "=" * 72); print(t); print("=" * 72)
    md.append("\n## " + t + "\n")


def rows(sql, **kw):
    with eng.connect() as c:
        return [dict(r._mapping) for r in c.execute(text(sql), kw)]


def table(rs, cols=None):
    if not rs:
        print("  (없음)"); md.append("(없음)\n"); return
    cols = cols or list(rs[0])
    w = {c: max(len(str(c)), *(len(str(r.get(c, ""))) for r in rs)) for c in cols}
    line = "  " + " | ".join(str(c).ljust(w[c]) for c in cols)
    print(line); print("  " + "-+-".join("-" * w[c] for c in cols))
    md.append("| " + " | ".join(cols) + " |")
    md.append("|" + "|".join("---" for _ in cols) + "|")
    for r in rs:
        print("  " + " | ".join(str(r.get(c, "")).ljust(w[c]) for c in cols))
        md.append("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")
    md.append("")


# ── 우리가 이미 쓰는 코드 (대조용) ───────────────────────────
KNOWN = {
    "700910": "A1 절벽", "700920": "A1 낙석", "700940": "A1 급경사",
    "700950": "A1 결빙", "700930": "A2 야생동물",
    "100000": "F3 들머리", "200000": "F3 정상",
}
# ── F1 DTO nearest_shelter 가 쓰는 코드 (규격 표27 · location.py) ──
REST = {
    "300200": "쉼터", "300700": "매점/휴게소", "300900": "탐방지원센터",
    "300300": "약수터", "600100": "전망대", "300100": "화장실",
    "600000": "봉우리/명소", "200200": "계곡",
}

show("[1] pois.cate_cd 전수 분포 — 우리가 안 본 코드가 무엇인가")
print("  ⚠️ 여태 700번대(위험)와 100000/200000(입구·정상)만 봤다.")
print("     쉼터가 있는지, 다른 쓸 코드가 있는지 한 번도 세지 않았다.\n")
rs = rows("""
    SELECT p.cate_cd,
           count(*) AS n,
           count(DISTINCT p.mountain_id) AS n_mtn,
           count(p.lat) AS n_lat,
           count(p.altitude_m) AS n_alt
    FROM pois p
    GROUP BY p.cate_cd
    ORDER BY count(*) DESC
""")
for r in rs:
    cd = str(r["cate_cd"] or "").strip()
    r["용도"] = KNOWN.get(cd) or (("F1 쉼터: " + REST[cd]) if cd in REST else "—")
table(rs, ["cate_cd", "n", "n_mtn", "n_lat", "n_alt", "용도"])
out["cate_cd_all"] = rs

show("[2] F1 nearest_shelter 코드가 DB 에 있는가")
have = {str(r["cate_cd"] or "").strip(): r["n"] for r in rs}
miss, ok = [], []
for cd, name in REST.items():
    (ok if have.get(cd) else miss).append({"cate_cd": cd, "이름": name,
                                           "n": have.get(cd, 0)})
print("  DB 에 있는 것"); table(ok, ["cate_cd", "이름", "n"])
print("\n  DB 에 없는 것 (shapefile 에만 있음)"); table(miss, ["cate_cd", "이름", "n"])
out["rest_in_db"], out["rest_missing"] = ok, miss

show("[3] 북한산 쉼터 후보 — 실제로 몇 점이 붙는가")
if ok:
    rs3 = rows("""
        SELECT p.cate_cd, count(*) AS n,
               count(p.lat) AS n_lat, count(p.altitude_m) AS n_alt
        FROM pois p LEFT JOIN mountains m ON m.mountain_id = p.mountain_id
        WHERE m.mountain_name = :mtn AND p.cate_cd = ANY(:codes)
        GROUP BY p.cate_cd ORDER BY count(*) DESC
    """, mtn="북한산", codes=[r["cate_cd"] for r in ok])
    for r in rs3:
        r["이름"] = REST.get(str(r["cate_cd"] or "").strip(), "—")
    table(rs3, ["cate_cd", "이름", "n", "n_lat", "n_alt"])
    out["bukhan_rest"] = rs3

    show("[4] 북한산 쉼터 이름 표본 (좌표는 찍지 않는다)")
    rs4 = rows("""
        SELECT p.cate_cd, p.poi_name
        FROM pois p LEFT JOIN mountains m ON m.mountain_id = p.mountain_id
        WHERE m.mountain_name = :mtn AND p.cate_cd = ANY(:codes)
        ORDER BY p.cate_cd, p.poi_id LIMIT 20
    """, mtn="북한산", codes=[r["cate_cd"] for r in ok])
    table(rs4, ["cate_cd", "poi_name"])
    out["bukhan_rest_names"] = rs4
else:
    print("  쉼터 코드가 DB 에 하나도 없다 — shapefile 경로를 유지해야 한다.")

p_json = os.path.join(_HERE, "db_probe8_result.json")
p_md = os.path.join(_HERE, "db_probe8_result.md")
json.dump(out, open(p_json, "w", encoding="utf-8"), ensure_ascii=False,
          indent=1, default=str)
open(p_md, "w", encoding="utf-8").write(
    "# db_probe8 — pois.cate_cd 전수 · F1 쉼터 정박 가능성\n" + "\n".join(md))
print(f"\nwrote {p_json}\nwrote {p_md}")
