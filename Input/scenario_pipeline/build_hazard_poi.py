# -*- coding: utf-8 -*-
"""
build_hazard_poi.py — 청계산 POI 원천에서 A1 위험 지점 정박점을 만든다.

배경 (7/10 회의 안건 2 — "A1 방향 전체가 여기 달림")
  A1 의 위치 축은 `PLACEHOLDER:offset_from_trail` 이었다. 사유는 "청계산 POI 의
  절벽·낙석 코드(CATE_CD) 재검증 대기". 그런데 확인해 보니 **데이터는 이미
  저장소에 있었다** — `Input/F1/data_raw/poi_1961.{shp,dbf,shx,prj,cpg}` (539행,
  전량 청계산). DB 에서 새로 뽑을 필요가 없었다.

회의록이 의심한 두 결함은 **둘 다 사실이다.** 실측으로 확인했다.
  ① CATE_CD 전량 공백 (539/539). 7/2 원천 분석에서 정리한 코드 체계에는
     `700900 위험구간 경고 — 낙석·결빙구간·추락주의` 가 분명히 있는데,
     이 파일에는 코드가 안 채워져 있다. → **코드로는 못 뽑는다.**
  ② dbf 필드명 뒤바뀜: `XCRD` 가 37.37~37.46(위도), `YCRD` 가 126.99~127.10(경도).
     → **dbf 좌표를 쓰면 안 된다.** shp geometry 는 (경도, 위도) 로 정상이다.
     `F1/data_adapters/location.py` 가 이미 같은 결론에 도달해 geometry 를 쓴다.

그래서 이름(`POI_NM`)으로 뽑는다. 그리고 여기가 이 스크립트의 핵심 판단이다.

무엇을 '위험 지점' 으로 볼 것인가
  이름에 **낙석·추락·절벽·결빙은 0건**이다. 원천 코드 체계에 700900 대역이 있어도
  이 산 파일에는 그 이름이 없다. 근거 없는 값을 만들지 않는다는 원칙대로라면
  여기서 멈춰야 하지만, 두 종류의 실측 표지가 남아 있다.

    ⓐ 명시적 위험 표기 — `위험지` · `위험지역`
    ⓑ **추락방지 시설** — 팬스 · 펜스 · 안전로프 · 안전울타리 · 안전띠
    ⓒ **경계·차단 시설** — 철조망 · 철망 · 경계석 (등급 한 단계 아래)

  ⓑ 를 쓰는 근거: **관리주체가 추락 위험이 있다고 판단해 시설을 설치한 지점**이다.

  ⓒ 를 ⓑ 와 나눈 이유 (10차 검토 반영): 서울 인접 능선의 철조망·철망은 군사·사유지
  경계인 경우가 압도적이고 경계석은 측량 표석이다. 같은 파일의 `곡점경계석`·
  `T.P기준석`·`삼각점`·`표석`·`안테나`·`새집` 이 그 해석을 지지한다. 추락방지라고
  단정할 수 없으므로 `WEAK_PROXY` 로 내리고 유형도 분리한다 — 낙석 코드가 없다고
  추락방지 시설을 rockfall 로 부르지 않기로 한 것과 **같은 규율**이다.
  지점은 버리지 않는다(이탈 경계로서 위험 관련 정보는 있다).
  낙석 코드의 대리지표이지 낙석 코드 자체가 아니므로 등급은 `MEASURED` 가 아니라
  **`OUTCOME_PROXY`** 다(A5 의 severity 와 같은 성격 — 결과물로 원인을 대신 읽는다).
  A1 이 종전에 쓰던 "지정로에서 66m 옆" 이라는 값에는 아무 근거가 없었으므로,
  이건 분명한 승격이다.

  ⚠️ **낙석(rockfall) 은 여기서 정박되지 않는다.** 추락방지 시설을 낙석 지점이라고
     이름 붙이면 그건 근거 조작이다. `hazard_type` 은 실제 표지대로만 쓰고,
     낙석은 미정박으로 남긴다(`hazard_type` 은 판정에 들어가지 않는 표시용 컬럼이라
     A1 점수에는 영향이 없다).

사용:
  python build_hazard_poi.py                 # data/hazard_poi.json 생성
  python build_hazard_poi.py --report        # 생성 없이 분류 결과만 출력
"""
from __future__ import annotations
import argparse, json, os, sys
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
SHP = os.path.join(_HERE, "..", "F1", "data_raw", "poi_1961.shp")
OUT = os.path.join(_HERE, "data", "hazard_poi.json")

# 이름 → (hazard_type, 등급, 설명). 순서가 우선순위다(앞이 먼저 잡는다).
# 명시 표기를 시설 표지보다 앞에 둔다 — '위험지' 가 팬스보다 직접적인 근거다.
RULES = [
    ("위험지역", "danger_zone", "EXPLICIT", "명시적 위험 표기"),  # 앵커 1순위
    ("위험지",   "danger_zone", "EXPLICIT", "명시적 위험 표기"),
    # ── 추락방지 시설 (이름이 용도를 말한다) ──
    ("안전울타리", "fall_barrier", "PROXY", "추락방지 울타리"),
    ("안전로프",  "fall_barrier", "PROXY", "추락방지 로프"),
    ("안전띠",    "fall_barrier", "PROXY", "추락방지 띠"),
    ("팬스철조망", "fall_barrier", "PROXY", "추락방지 팬스+철조망"),
    ("팬스",     "fall_barrier", "PROXY", "추락방지 팬스"),
    ("펜스",     "fall_barrier", "PROXY", "추락방지 펜스"),
    # ── 경계·차단 시설 (용도가 추락방지라고 단정할 수 없다) ──
    # [10차 검토 반영] 종전에는 철조망·철망·경계석까지 fall_barrier 로 묶었다.
    # 그런데 서울 인접 능선의 철조망·철망은 군사·사유지 경계인 경우가 압도적이고
    # 경계석은 측량 표석이다. 같은 파일의 이름들이 그 해석을 지지한다 —
    # `곡점경계석`·`T.P기준석`·`삼각점`·`표석`·`안테나`·`새집`.
    # 낙석 코드가 없다고 추락방지 시설을 rockfall 로 부르지 않기로 한 것과 같은
    # 규율을 여기에도 적용한다: **용도가 다른 시설을 한 유형으로 뭉치지 않는다.**
    # 유형은 나누되 지점은 버리지 않는다(경계 시설도 '지정로 이탈 경계' 로서
    # 위험 관련 정보를 갖는다). A1 은 hazard_type 을 판정에 쓰지 않으므로 점수
    # 영향은 없고, 근거 등급 표기만 정확해진다.
    ("철조망",   "boundary_barrier", "WEAK_PROXY", "경계·차단 철조망(군사·사유지 가능)"),
    ("철망",     "boundary_barrier", "WEAK_PROXY", "경계·차단 철망(군사·사유지 가능)"),
    ("경계석",   "boundary_marker",  "WEAK_PROXY", "측량·경계 표석"),
]

# 정박되지 않는 유형 — 실측 표지가 0건임을 **명시적으로 기록**한다.
# 비워 두면 "확인 안 함" 과 "확인했고 없음" 이 구별되지 않는다.
NOT_ANCHORED = {
    "rockfall": "이름에 '낙석' 0건. 원천 코드 체계 700900 대역에는 있으나 "
                "이 파일은 CATE_CD 전량 공백이라 코드로 못 뽑는다.",
    "cliff":    "이름에 '절벽'·'추락' 0건. 추락방지 시설(fall_barrier)로 대리한다.",
    "ice":      "이름에 '결빙' 0건.",
}


def classify(name):
    for kw, htype, grade, desc in RULES:
        if kw in name:
            return htype, grade, desc, kw
    return None


def read_poi(shp_path):
    """shp geometry 에서 (이름, 위도, 경도) 를 읽는다.

    dbf 의 XCRD/YCRD 를 쓰지 않는 이유는 모듈 docstring ② 참조.
    """
    import shapefile
    r = shapefile.Reader(shp_path, encoding="utf-8")
    flds = [f[0] for f in r.fields[1:]]
    ix = {f: i for i, f in enumerate(flds)}
    recs, shps = r.records(), r.shapes()
    out, swap_evidence = [], {"xcrd": [], "ycrd": []}
    for i, sh in enumerate(shps):
        if not sh.points:
            continue
        lon, lat = sh.points[0]                  # geometry 는 (경도, 위도)
        rec = recs[i]
        out.append({"name": str(rec[ix["POI_NM"]]).strip(),
                    "lat": float(lat), "lon": float(lon),
                    "cate_cd": str(rec[ix["CATE_CD"]]).strip(),
                    "mountain": str(rec[ix["MNTN_NM"]]).strip()})
        swap_evidence["xcrd"].append(float(rec[ix["XCRD"]]))
        swap_evidence["ycrd"].append(float(rec[ix["YCRD"]]))
    return out, swap_evidence


def build():
    if not os.path.exists(SHP):
        print(f"원천 없음: {SHP}", file=sys.stderr)
        return None
    pois, sw = read_poi(SHP)
    n = len(pois)
    cate_empty = sum(1 for p in pois if not p["cate_cd"])

    hits = []
    for p in pois:
        c = classify(p["name"])
        if not c:
            continue
        htype, grade, desc, kw = c
        hits.append({"lat": round(p["lat"], 6), "lon": round(p["lon"], 6),
                     "hazard_type": htype, "evidence": grade,
                     "poi_name": p["name"], "matched": kw, "note": desc,
                     "mountain": p["mountain"]})
    hits.sort(key=lambda h: (h["hazard_type"], h["lat"], h["lon"]))

    payload = {
        "anchor_origin": (
            "OUTCOME_PROXY:청계산 POI 539행 → 이름 기반 위험 지점 "
            f"{len(hits)}개 (명시 위험 표기 + 추락방지 시설). "
            "CATE_CD 전량 공백으로 코드 추출 불가 · dbf 좌표 뒤바뀜으로 "
            "shp geometry 사용"),
        "source": "Input/F1/data_raw/poi_1961.shp (539행 · 전량 청계산)",
        "defects_confirmed": {
            "cate_cd_empty": f"{cate_empty}/{n}행 공백 — 7/10 회의 안건 2 확인됨",
            "coord_field_swapped": (
                f"dbf XCRD {min(sw['xcrd']):.4f}~{max(sw['xcrd']):.4f}(위도) · "
                f"YCRD {min(sw['ycrd']):.4f}~{max(sw['ycrd']):.4f}(경도) "
                "— 필드명과 내용이 반대. shp geometry 로 우회"),
        },
        "not_anchored": NOT_ANCHORED,
        "counts": {},
        "points": hits,
    }
    for h in hits:
        k = f"{h['hazard_type']}/{h['evidence']}"
        payload["counts"][k] = payload["counts"].get(k, 0) + 1
    return payload


def report(payload):
    print(f"원천: {payload['source']}")
    for k, v in payload["defects_confirmed"].items():
        print(f"  [확인된 결함] {k}: {v}")
    print(f"\n분류 결과 — 위험 지점 {len(payload['points'])}개")
    for k, v in sorted(payload["counts"].items()):
        print(f"  {k:28s} {v:3d}")
    print("\n정박되지 않는 유형 (실측 표지 0건 — 확인했고 없음)")
    for k, v in payload["not_anchored"].items():
        print(f"  {k:10s} {v}")
    la = np.array([h["lat"] for h in payload["points"]])
    lo = np.array([h["lon"] for h in payload["points"]])
    print(f"\n좌표 범위: 위도 {la.min():.4f}~{la.max():.4f} · "
          f"경도 {lo.min():.4f}~{lo.max():.4f}")
    print("\n=== 명시적 위험 표기 ===")
    for h in payload["points"]:
        if h["evidence"] == "EXPLICIT":
            print(f"  {h['lat']:.6f}, {h['lon']:.6f}  {h['poi_name']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None,
                    help="산출 폴더(기본 data/). 정박점 세트를 나눠 만들 때 쓴다.")
    ap.add_argument("--report", action="store_true", help="생성 없이 결과만 출력")
    a = ap.parse_args()
    payload = build()
    if payload is None:
        return 1
    report(payload)
    if not a.report:
        # --out 이 주어지면 그 폴더에 쓴다(정박점 세트 분리용).
        out_path = (os.path.join(a.out, "hazard_poi.json") if getattr(a, "out", None)
                    else OUT)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        # a1_session_synth 로더는 리스트를 기대한다(h["lat"]/h["lon"]/h["hazard_type"]).
        # 메타를 같은 파일에 담으려면 dict 가 되어 로더가 깨지므로, 포인트 리스트를
        # 그대로 쓰고 메타는 별 파일로 낸다 — 접점을 바꾸지 않는다.
        json.dump(payload["points"], open(out_path, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        meta = out_path.replace(".json", "_meta.json")
        m = {k: v for k, v in payload.items() if k != "points"}
        json.dump(m, open(meta, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"\nwrote {os.path.relpath(out_path, _HERE)} ({len(payload['points'])}점)")
        print(f"wrote {os.path.relpath(meta, _HERE)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
