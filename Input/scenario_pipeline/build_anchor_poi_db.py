# -*- coding: utf-8 -*-
"""
build_anchor_poi_db.py — A1 위험 POI · A2 야생동물 출몰 정박점 (DB 코드 기반)
=============================================================================
`build_hazard_poi.py`(청계산 shapefile · 이름 기반 대리)를 **DB `pois` 의
`cate_cd` 실측 코드**로 교체한다.

## 왜 교체하는가

저장소 shapefile(`poi_1961.shp` · 청계산 539행)은 `CATE_CD` 가 전량 공백이라
이름으로 대리할 수밖에 없었다. 그래서 철조망·경계석을 `WEAK_PROXY` 로 끌어와
43점을 만들었고, 낙석·절벽·결빙은 "확인했고 없음" 으로 `PENDING` 이었다.

**DB `pois` 는 같은 원천의 코드가 살아 있는 판본이다** (16,000행 · 121개 산).
700번대가 의미 단위로 쪼개져 있어 대리가 필요 없다.

  700910  절벽 · 낭떠러지 · 추락위험        →  A1 cliff      (196)
  700920  낙석주의 · 너덜지대 · 산사태       →  A1 rockfall   (160)
  700950  결빙구간 · 상습결빙 · 미끄럼빙판    →  A1 ice        ( 37)
  700940  급경사 · 급사면                  →  A1 steep      (215)
  700930  곰 · 멧돼지 · 유기견 · 뱀         →  A2 sighting   ( 60)

→ A1 의 마지막 `PENDING` 3종(낙석·절벽·결빙)이 실측으로 정박하고,
  A2 의 `dist_to_sighting_m` · `animal_risk_grade` 가 정박한다.

⚠️ **A2 가 완전 해제되는 것은 아니다.** POI 는 상시 출몰 구역 **표지**이지
   시각이 찍힌 목격 이벤트가 아니다. `sighting_recency_h` 는 여전히 PENDING.

## 원칙 준수

- **이름을 근거로 유형을 붙이지 않는다.** 유형은 `cate_cd` 가 정한다.
  이름은 종(species) 판정에만 쓰고, 매칭 실패는 그대로 기록한다.
- 코드에 없는 유형을 만들어내지 않는다. 낙석 코드가 없는 산은 낙석이 없는 것이다.
- 산출물 포맷은 기존 `hazard_poi.json` 과 **동일**하다 (`load_geo_context` 무수정).

## 사용

    python build_anchor_poi_db.py                    # 기본 대상 산
    python build_anchor_poi_db.py --mountain 북한산
    python build_anchor_poi_db.py --all-mountains    # 전 산 (정박점 후보 조사용)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_DBA = os.path.abspath(os.path.join(_HERE, "..", "F1", "data_adapters"))
for _p in (_HERE, _DBA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sqlalchemy import text  # noqa: E402
import a2_params as AP2      # noqa: E402

DATA_DIR = os.path.join(_HERE, "data")

# ── cate_cd → A1 위험 유형 (코드가 유형을 정한다 · 이름 아님) ──────────
HAZARD_CODES = {
    "700910": ("cliff",    "EXPLICIT", "절벽·낭떠러지·추락 위험 표기"),
    "700920": ("rockfall", "EXPLICIT", "낙석·너덜·산사태 위험 표기"),
    "700950": ("ice",      "EXPLICIT", "결빙·미끄럼 위험 표기"),
    "700940": ("steep",    "EXPLICIT", "급경사·급사면 위험 표기"),
}
SIGHTING_CODE = "700930"     # 야생동물 출몰 (A2)

# ── POI 이름 → ANIMAL_RISK_TABLE 종 (A2) ────────────────────────────
# 이름을 유형 판정이 아니라 **종 판정**에만 쓴다. 코드가 이미 '야생동물' 을 확정했고,
# 남은 것은 어느 종이냐다. 매칭 실패는 species=None 으로 남겨 기록한다.
SPECIES_KEYWORDS = [
    ("곰",     ["곰"]),
    ("멧돼지", ["멧돼지", "산돼지"]),
    ("들개",   ["유기견", "들개", "야생견"]),
    ("독사",   ["뱀", "독사", "살모사", "독충"]),
    ("고라니", ["고라니"]),
    ("너구리", ["너구리"]),
]


def _make_engine():
    try:
        from db_adapter import make_engine
        return make_engine()
    except Exception:
        from dotenv import load_dotenv
        from sqlalchemy import create_engine
        load_dotenv()
        h, p = os.environ.get("SAFE_DB_HOST"), os.environ.get("SAFE_DB_PORT", "5432")
        n = os.environ.get("SAFE_DB_NAME", "safe_db")
        u, w = os.environ.get("SAFE_DB_USER"), os.environ.get("SAFE_DB_PASSWORD")
        if not all([h, u, w]):
            raise RuntimeError("DB 접속정보 없음 — 프로젝트 루트 .env 를 확인하세요.")
        return create_engine(
            f"postgresql+psycopg2://{u}:{w}@{h}:{p}/{n}",
            connect_args={"options": "-c default_transaction_read_only=on"})


def match_species(poi_name):
    """POI 이름 → ANIMAL_RISK_TABLE 종. 못 맞추면 None (억지로 배정하지 않는다)."""
    nm = str(poi_name or "")
    for species, kws in SPECIES_KEYWORDS:
        if any(k in nm for k in kws):
            return species
    return None


def fetch_pois(conn, codes, mountain=None, all_mountains=False):
    sql = """
        SELECT p.poi_id, p.mountain_id, m.mountain_name, p.poi_name,
               p.cate_cd, p.lat, p.lon, p.altitude_m
        FROM pois p LEFT JOIN mountains m ON m.mountain_id = p.mountain_id
        WHERE p.cate_cd = ANY(:codes)
          AND p.lat IS NOT NULL AND p.lon IS NOT NULL
    """
    params = {"codes": list(codes)}
    if not all_mountains and mountain:
        sql += " AND m.mountain_name = :mtn"
        params["mtn"] = mountain
    sql += " ORDER BY p.mountain_id, p.cate_cd, p.poi_id"
    return [dict(r._mapping) for r in conn.execute(text(sql), params)]


def build_hazard(rows):
    """A1 위험 POI. 유형은 cate_cd 가 정한다."""
    out = []
    for r in rows:
        typ, ev, note = HAZARD_CODES[str(r["cate_cd"])]
        out.append({
            "lat": round(float(r["lat"]), 6),
            "lon": round(float(r["lon"]), 6),
            "hazard_type": typ,
            "evidence": ev,
            "poi_name": r["poi_name"],
            "matched": str(r["cate_cd"]),      # 근거는 코드다 (이름 아님)
            "note": note,
            "mountain": r["mountain_name"] or r["mountain_id"],
            "poi_id": r["poi_id"],
            "altitude_m": r["altitude_m"],
        })
    return out


def build_sighting(rows):
    """A2 야생동물 출몰. 종은 이름으로 판정하되 실패를 숨기지 않는다."""
    out = []
    for r in rows:
        sp = match_species(r["poi_name"])
        grade = None
        if sp is not None:
            try:
                grade = round(float(AP2.animal_risk_grade(sp)), 4)
            except Exception:
                grade = None
        out.append({
            "lat": round(float(r["lat"]), 6),
            "lon": round(float(r["lon"]), 6),
            "species": sp,                       # None = 종 미상 (억지 배정 금지)
            "animal_risk_grade": grade,          # 계절 미적용 기본값
            "poi_name": r["poi_name"],
            "matched": SIGHTING_CODE,
            "mountain": r["mountain_name"] or r["mountain_id"],
            "poi_id": r["poi_id"],
        })
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="A1·A2 정박점 추출 (DB cate_cd 기반)")
    ap.add_argument("--mountain", default="북한산",
                    help="대상 산 이름 (기본 북한산 — POI 1,006점으로 최다)")
    ap.add_argument("--all-mountains", action="store_true",
                    help="전 산에서 추출 → hazard_poi_all.json (DB 소스 전용)")
    ap.add_argument("--out", default=DATA_DIR)
    a = ap.parse_args(argv)

    eng = _make_engine()
    with eng.connect() as conn:
        hz_rows = fetch_pois(conn, list(HAZARD_CODES), a.mountain, a.all_mountains)
        sg_rows = fetch_pois(conn, [SIGHTING_CODE], a.mountain, a.all_mountains)

    hazard = build_hazard(hz_rows)
    sighting = build_sighting(sg_rows)

    os.makedirs(a.out, exist_ok=True)
    scope = "전 산" if a.all_mountains else a.mountain

    # 🔴 **파일명을 나눈다.** 전국 POI 를 hazard_poi.json 에 그대로 쓰면 합성 경로가
    #    깨진다 — load_geo_context 가 그 파일의 산 이름으로 대상 산을 정하는데
    #    121개가 들어오면 임의로 하나가 뽑히고, anchor_trail_to_hazard 는
    #    위험점 수의 제곱으로 도는 루프라 16,000점에서 사실상 멈춘다.
    #    합성은 **한 산 프레임**이 전제이고, 전국 집합은 DB 소스 전용이다.
    suffix = "_all" if a.all_mountains else ""
    hz_name = f"hazard_poi{suffix}.json"
    sg_name = f"sighting_poi{suffix}.json"

    # ── 유형별 집계 (정박 성공/실패를 그대로 드러낸다) ──
    by_type = {}
    for h in hazard:
        by_type[h["hazard_type"]] = by_type.get(h["hazard_type"], 0) + 1
    by_species = {}
    for s in sighting:
        k = s["species"] or "(종 미상)"
        by_species[k] = by_species.get(k, 0) + 1

    meta = {
        "anchor_origin": (
            f"MEASURED:safe_db pois.cate_cd 실측 코드 ({scope}) — "
            "이름 대리 없이 코드가 유형을 정함"),
        "source": "safe_db public.pois (16,000행 · 121개 산)",
        "scope": scope,
        "code_map": {k: v[0] for k, v in HAZARD_CODES.items()},
        "sighting_code": SIGHTING_CODE,
        "counts": {"hazard": len(hazard), "sighting": len(sighting)},
        "hazard_by_type": by_type,
        "sighting_by_species": by_species,
        "scope_note": ("전국 집합 — DB 소스 전용. 합성 경로는 한 산 프레임이 전제라 "
                       "이 파일을 쓰면 안 된다." if a.all_mountains
                       else f"단일 산({a.mountain}) — 합성·DB 양쪽에서 쓸 수 있다."),
        "supersedes": (
            "build_hazard_poi.py (청계산 shapefile 이름 기반 43점 · "
            "CATE_CD 전량 공백으로 EXPLICIT 5 + PROXY 23 + WEAK_PROXY 15 대리). "
            "코드가 살아 있으므로 철조망·경계석 대리가 불필요해졌다."),
        "still_pending": {
            "A2_sighting_recency_h": (
                "POI 는 상시 출몰 구역 표지이지 시각이 찍힌 목격 이벤트가 아니다. "
                "최근 목격 경과시간은 여전히 만들 수 없다."),
            "species_unmatched": by_species.get("(종 미상)", 0),
        },
        "generated_by": "build_anchor_poi_db.py",
    }

    # ⚠️ hazard_poi_meta.json 을 **함께** 갱신한다.
    #    이 파일은 build_hazard_poi.py(청계산 shapefile 판)가 만든 것이고,
    #    dataset_manifest 가 정박점 origin 을 여기서 읽는다. 갱신하지 않으면
    #    북한산 55점(전량 EXPLICIT)을 실어 놓고도 매니페스트가
    #    "청계산 POI 539행 → 이름 기반 43개" 라고 말한다(11차 실측).
    #    같은 정박점을 두 파일이 말하면 늘 한쪽이 낡는다.
    _outs = [(hz_name, hazard), (sg_name, sighting),
             (f"anchor_poi_db_meta{suffix}.json", meta)]
    if not a.all_mountains:
        _outs.append(("hazard_poi_meta.json", meta))
    for name, obj in _outs:
        with open(os.path.join(a.out, name), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)

    print(f"=== A1 위험 POI ({scope}) — {len(hazard)}점 ===")
    for t, n in sorted(by_type.items(), key=lambda x: -x[1]):
        print(f"  {t:10s} {n:4d}")
    if not hazard:
        print("  ⚠️ 0점 — 이 산에는 해당 코드의 POI 가 없다.")
    print(f"\n=== A2 야생동물 출몰 ({scope}) — {len(sighting)}점 ===")
    for s, n in sorted(by_species.items(), key=lambda x: -x[1]):
        print(f"  {s:10s} {n:4d}")
    if by_species.get("(종 미상)"):
        print(f"  ⚠️ 종 미상 {by_species['(종 미상)']}점 — 억지로 배정하지 않았다.")
    print(f"\nwrote {a.out}/{hz_name} · {sg_name} · anchor_poi_db_meta{suffix}.json"
          + ("" if a.all_mountains else " · hazard_poi_meta.json(갱신)"))
    if a.all_mountains:
        print("\n📌 전국 집합은 **DB 소스 전용**이다 (hazard_poi_all.json).")
        print("   합성 경로가 쓰는 hazard_poi.json 은 건드리지 않았다 —")
        print("   한 산 프레임이 전제라 전국 집합을 넣으면 깨진다.")
    else:
        print(f"\n📌 hazard_poi.json 을 덮어썼다 (대상 산 {a.mountain}).")
        print("   되돌리려면 python build_hazard_poi.py (청계산 shapefile 판)")
    print("\n⚠️ A2 sighting_recency_h 는 여전히 PENDING (POI 는 상시 표지 · 시각 없음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
