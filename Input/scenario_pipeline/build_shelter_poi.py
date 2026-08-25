# -*- coding: utf-8 -*-
"""
build_shelter_poi.py — F1 `nearest_shelter` 정박점 (DB `pois` 코드 기반)
=========================================================================
DTO-5 의 `nearest_shelter` 블록은 지금까지 **청계산 shapefile** 에서만 나왔다.
11차에 A1 위험 POI 를 DB `pois.cate_cd` 실측 코드로 옮겼는데 **쉼터는 안 옮겼다.**
그래서 대상 산을 북한산으로 바꾼 뒤에도 쉼터만 청계산 것을 보고 있었다.

`db_probe8` 이 8종 코드가 DB 에 전부 있음을 전수로 확인했다(북한산 기준).

    300200  쉼터          1,937 전국 /  190 북한산    우선순위 1
    300900  탐방지원센터    194        /    7          1
    300700  매점           150        /   12          2
    300300  약수터         138        /   15          2
    300100  화장실         448        /   51          3
    600100  전망대          55        /    1          3
    600000  봉우리/명소   3,509        /  248          4
    200200  계곡           119        /   21          4

우선순위는 `Input/F1/data_adapters/location.REST_POI_PRIORITY` 가 정본이다 —
여기서 다시 적지 않는다. **같은 표를 두 벌 두면 한쪽이 낡는다.**

## 🔴 200200 계곡의 이름이 전부 "계곡" 이다

`db_probe8` 실측: 119건 전량 `poi_nm == "계곡"`. 지도에 찍을 수는 있으나
안내 문구("○○계곡으로 이동하십시오")로는 못 쓴다. 그래서 **이름이 유형명과
같은 점은 `name_usable=False` 로 표시**해 내보낸다 — 버리지 않고, 쓸 수 없다는
사실을 값으로 들고 간다.

## 등급

`MEASURED`. 좌표와 코드가 DB 실측이다. 다만 **쉼터의 개방 여부·운영 시간은
`pois` 에 없다** — "쉼터가 거기 있다" 는 실측이고 "지금 쓸 수 있다" 는 아니다.
그 사실을 anchor_origin 에 남긴다.

## 사용

    python build_shelter_poi.py --mountain 북한산 --out data_bukhan
"""
from __future__ import annotations

import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_F1 = os.path.abspath(os.path.join(_HERE, "..", "F1"))
_DBA = os.path.join(_F1, "data_adapters")
for _p in (_HERE, _F1, _DBA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sqlalchemy import text  # noqa: E402

DATA_DIR = os.path.join(_HERE, "data")

# 코드 목록과 우선순위의 **정본은 location.REST_POI_PRIORITY** 다.
# ⚠️ `location` 은 패키지 상대 임포트(`from .common import ...`)를 쓰므로
#    반드시 `data_adapters.location` 으로 들여온다. 파일 경로로 직접 넣으면
#    ImportError 가 난다.
from data_adapters.location import REST_POI_PRIORITY  # noqa: E402

SHELTER_CODES = tuple(REST_POI_PRIORITY.keys())


def _make_engine():
    try:
        from db_adapter import make_engine
        return make_engine()
    except Exception:
        from dotenv import load_dotenv
        from sqlalchemy import create_engine
        load_dotenv()
        h = os.environ.get("SAFE_DB_HOST")
        p = os.environ.get("SAFE_DB_PORT", "5432")
        u = os.environ.get("SAFE_DB_USER")
        w = os.environ.get("SAFE_DB_PASSWORD")
        d = os.environ.get("SAFE_DB_NAME", "safe_db")
        if not (h and u and w):
            raise SystemExit(
                "DB 접속 정보가 없습니다 — .env 에 SAFE_DB_* 를 두십시오. "
                "(키는 코드·명령행에 적지 않습니다)")
        return create_engine(f"postgresql+psycopg2://{u}:{w}@{h}:{p}/{d}",
                             connect_args={"options": "-c default_transaction_read_only=on"})


def fetch(mountain=None):
    """읽기 전용 조회. 좌표·코드·이름만. 개인정보 후보 컬럼은 만지지 않는다."""
    eng = _make_engine()
    q = ("SELECT poi_nm, cate_cd, lat, lon, mntn_nm FROM pois "
         "WHERE cate_cd = ANY(:codes) AND lat IS NOT NULL AND lon IS NOT NULL")
    params = {"codes": list(SHELTER_CODES)}
    if mountain:
        q += " AND mntn_nm LIKE :m"
        params["m"] = f"%{mountain}%"
    with eng.connect() as c:
        rows = c.execute(text(q), params).fetchall()
    return rows


def to_points(rows):
    out = []
    for nm, cd, lat, lon, mntn in rows:
        cd = str(cd).strip()
        pri, label = REST_POI_PRIORITY.get(cd, (9, "기타"))
        name = (nm or "").strip()
        # 🔴 이름이 유형명과 같으면 안내 문구로 못 쓴다(200200 계곡 전량).
        name_usable = bool(name) and name != label and name not in label
        out.append({
            "name": name, "cate_cd": cd, "poi_type": label, "priority": int(pri),
            "lat": round(float(lat), 7), "lon": round(float(lon), 7),
            "mountain": (mntn or "").strip(),
            "name_usable": name_usable,
        })
    # 재현성: 좌표·코드·이름 사전순. 파일이 실행마다 흔들리면 지문이 무의미하다.
    out.sort(key=lambda p: (p["lat"], p["lon"], p["cate_cd"], p["name"]))
    return out


def build_payload(points, mountain=None):
    counts = {}
    for p in points:
        counts[p["poi_type"]] = counts.get(p["poi_type"], 0) + 1
    unusable = sum(1 for p in points if not p["name_usable"])
    origin = (f"MEASURED:safe_db pois.cate_cd {len(SHELTER_CODES)}종 "
              f"→ {len(points)}점"
              + (f" ({mountain})" if mountain else " (전국)")
              + ". ⚠️ 개방 여부·운영 시간은 pois 에 없다 — '거기 있다' 는 실측이고 "
                "'지금 쓸 수 있다' 는 아니다"
              + (f". 🔴 이름을 안내에 쓸 수 없는 점 {unusable}건"
                 if unusable else ""))
    return {"points": points, "anchor_origin": origin, "grade": "MEASURED",
            "mountain": mountain or "", "counts": counts,
            "codes": list(SHELTER_CODES), "name_unusable": unusable}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mountain", default=None)
    ap.add_argument("--out", default=DATA_DIR)
    a = ap.parse_args()
    rows = fetch(a.mountain)
    pts = to_points(rows)
    if not pts:
        raise SystemExit(
            f"쉼터 POI 0점 — 산 이름({a.mountain!r})을 확인하십시오. "
            "0점을 파일로 쓰면 '쉼터가 없는 산' 과 '조회가 틀렸다' 가 구별되지 않습니다.")
    payload = build_payload(pts, a.mountain)
    os.makedirs(a.out, exist_ok=True)
    p = os.path.join(a.out, "shelter_poi.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(f"wrote data → {p}")
    print(f"   쉼터 POI {len(pts)}점 · {payload['grade']}")
    for k, v in sorted(payload["counts"].items(), key=lambda kv: -kv[1]):
        print(f"     {k:<12} {v:>5}")
    if payload["name_unusable"]:
        print(f"   🔴 이름을 안내에 쓸 수 없는 점 {payload['name_unusable']}건 "
              "(이름이 유형명과 동일 — 200200 계곡 등)")
    print("   ⚠️ 개방 여부·운영 시간 없음 — '있다' 는 실측, '쓸 수 있다' 는 아님")


if __name__ == "__main__":
    main()
