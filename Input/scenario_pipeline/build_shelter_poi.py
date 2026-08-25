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

DATA_DIR = os.path.join(_HERE, "data")

# 코드 목록과 우선순위의 **정본은 location.REST_POI_PRIORITY** 다.
# ⚠️ `location` 은 패키지 상대 임포트(`from .common import ...`)를 쓰므로
#    반드시 `data_adapters.location` 으로 들여온다. 파일 경로로 직접 넣으면
#    ImportError 가 난다.
from data_adapters.location import REST_POI_PRIORITY  # noqa: E402

SHELTER_CODES = tuple(REST_POI_PRIORITY.keys())

# 접속과 질의는 **build_anchor_poi_db 의 것을 그대로 쓴다.**
# ⚠️ 처음에 여기서 SQL 을 따로 썼다가 컬럼명을 틀렸다 —
#      SELECT poi_nm, cate_cd, lat, lon, mntn_nm FROM pois
#    실제 스키마는 `pois.poi_name` 이고 산 이름은 `mountains.mountain_name`
#    조인이다. 실행하자마자 UndefinedColumn 으로 죽었다.
#    같은 질의를 두 벌 두면 한쪽이 낡는다 — REST_POI_PRIORITY 에 적용한 원칙을
#    질의에도 적용한다. 스키마가 바뀌면 build_anchor_poi_db 한 곳만 고친다.
import build_anchor_poi_db as PDB  # noqa: E402


def fetch(mountain=None, all_mountains=False):
    """읽기 전용 조회. 좌표·코드·이름만. 개인정보 후보 컬럼은 만지지 않는다."""
    eng = PDB._make_engine()
    with eng.connect() as c:
        return PDB.fetch_pois(c, list(SHELTER_CODES), mountain,
                              all_mountains or not mountain)


def to_points(rows):
    """`build_anchor_poi_db.fetch_pois` 의 dict 행 → 쉼터 POI 점."""
    out = []
    for r in rows:
        cd = str(r["cate_cd"]).strip()
        pri, label = REST_POI_PRIORITY.get(cd, (9, "기타"))
        name = str(r.get("poi_name") or "").strip()
        # 🔴 이름이 유형명과 같으면 안내 문구로 못 쓴다(200200 계곡 전량).
        name_usable = bool(name) and name != label and name not in label
        alt = r.get("altitude_m")
        out.append({
            "name": name, "cate_cd": cd, "poi_type": label, "priority": int(pri),
            "lat": round(float(r["lat"]), 7), "lon": round(float(r["lon"]), 7),
            "mountain": str(r.get("mountain_name")
                            or r.get("mountain_id") or "").strip(),
            # 고도는 없을 수 있다. 없는 값을 0 으로 만들지 않는다.
            "altitude_m": (None if alt is None else float(alt)),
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


# ══════════════════════════════════════════════════════════
#  Windows 파이프 자기방어 — 감싸 실행이 아니어도 죽지 않는다
# ══════════════════════════════════════════════════════════
# 🔴 [14차, 세 번째] 11차에 `build_anchor_sets._child_env()` 로 자식의
#    PYTHONIOENCODING 을 고정했다. 그런데 그건 **부르는 쪽**의 방어라,
#    이 스크립트를 직접 파이프로 돌리면(테스트·리다이렉트) 그대로 죽는다.
#
#      UnicodeEncodeError: 'cp949' codec can't encode character '\u26a0'
#
#    출력이 죽는 것과 계산이 틀린 것은 다르지만, **사람이 결과를 못 본다**는
#    점에서는 같다. 부르는 쪽에 기대지 않고 여기서도 막는다.
def _utf8_stdout():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


_utf8_stdout()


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
