"""
extract_anchor — 앵커 산출 단일 진입점
=====================================================================
앵커를 소스마다 새로 짜지 않는다. 어댑터를 등록하고 CLI 인자만 바꾼다.

사용
  # 1) 스키마 조사 — 다운로드한 파일의 실제 컬럼을 먼저 확인한다 (추측 금지)
  python extract_anchor.py --probe "~/Downloads/ASF_발생현황.csv"

  # 2) 앵커 산출
  python extract_anchor.py --source wildlife \
      asf=~/dl/asf.csv rescue=~/dl/rescue.csv roadkill_nie=~/dl/nie.csv

  # 3) 등록 어댑터 목록
  python extract_anchor.py --list

  # 4) 합성 픽스처로 전체 경로 검사 (실데이터 없이 코드 검증)
  python extract_anchor.py --selftest

출력 위치
  기본 --out-dir 은 각 시나리오의 data_raw/ 를 따른다(Phase 1 관례).
  파이프라인이 읽는 *_anchor.json 은 scenario_pipeline/data/ 로 복사해야 한다.
"""
from __future__ import annotations

import argparse
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from anchor_kit import print_probe, probe  # noqa: E402

# ── 어댑터 레지스트리 ────────────────────────────────────────
# 신규 앵커는 adapters/ 에 1파일 추가 + 여기 1행 등록이면 끝난다.
ADAPTERS = {
    "wildlife": dict(module="adapters.wildlife",
                     desc="A2 야생동물 출몰 — ASF·구조센터·로드킬 4종",
                     out="A2/data_raw"),
    "weather": dict(module="adapters.weather",
                    desc="E2 기상 — 사고 시점 관측 (하단만 정박 · 극한기상 부재 확인)",
                    out="F1/data_raw", default_ok=True),
    # 아래는 같은 규격으로 이어서 붙인다 (Day 2)
    # "fall":    A2 → E1 낙상 임계 (DB 가속도 × FallAllD/UR/SisFall 교차)
    # ⚠️ "weather" 의 극한기상 정점은 아직 비어 있다 — Open-Meteo Archive +
    #    기상청 ASOS 극한사례가 붙어야 E2 정점·WX_RISK_THRESHOLD 가 정박된다.
    # "terrain": 지형 전국 (DEM + 전국등산로표준데이터 + 국립공원 선형시설)
    # "hazard":  A1 위험구역 (국립공원 위험지역 공간데이터)
    # "visitor": A5 밀도 분모 (국립공원기본통계 · KOSIS 탐방객)
}


def _resolve_out(rel: str) -> str:
    return os.path.abspath(os.path.join(_HERE, "..", rel))


def run_adapter(name: str, kv: list[str], out_dir: str | None) -> int:
    if name not in ADAPTERS:
        print(f"미등록 어댑터: {name}\n등록: {', '.join(ADAPTERS)}")
        return 2
    spec = ADAPTERS[name]
    paths = {}
    for item in kv:
        if "=" not in item:
            print(f"인자 형식은 source=경로 입니다: {item}")
            return 2
        k, v = item.split("=", 1)
        paths[k.strip()] = os.path.expanduser(v.strip())
    for k, v in paths.items():
        if not os.path.exists(v):
            print(f"파일 없음: {k} → {v}")
            return 2
    # default_ok 어댑터는 원천이 저장소 안에 있어 경로 인자가 필요 없다.
    # (weather 는 Input/F1/data_raw/현황데이터_필수선택_정제.csv 를 직접 찾는다)
    if not paths and not spec.get("default_ok"):
        print("소스 경로를 하나 이상 넘기세요 (source=경로)")
        return 2

    mod = __import__(spec["module"], fromlist=["build"])
    target = out_dir or _resolve_out(spec["out"])
    res = mod.build(paths, target)
    print(f"\n[{name}] {'통과' if res.get('passed') else '검산 실패'} "
          f"· 지점 {res.get('n', 0):,} · 클러스터 {res.get('clusters', 0)}")
    return 0 if res.get("passed") else 1


def selftest() -> int:
    """합성 픽스처로 정규화→클러스터→검산→저장 전 경로를 검사한다.

    kasi_sunset._selftest() 와 같은 취지 — 실데이터·키 없이 코드가 도는지 먼저 본다.
    """
    import tempfile

    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(20260818)
    tmp = tempfile.mkdtemp(prefix="anchor_selftest_")

    # 북한산·청계산 부근에 군집 2개 + 배경 산포
    def cluster_pts(lat0, lon0, n, spread=0.0006):
        return (lat0 + rng.normal(0, spread, n), lon0 + rng.normal(0, spread, n))

    la1, lo1 = cluster_pts(37.6590, 126.9779, 60)
    la2, lo2 = cluster_pts(37.4448, 127.0533, 40)
    lab = rng.uniform(37.3, 37.8, 30), rng.uniform(126.8, 127.3, 30)

    lat = np.concatenate([la1, la2, lab[0]])
    lon = np.concatenate([lo1, lo2, lab[1]])
    n = len(lat)
    species = rng.choice(["고라니", "멧돼지", "너구리", "오소리", "직박구리"],
                         n, p=[0.40, 0.22, 0.20, 0.10, 0.08])
    months = rng.choice(range(1, 13), n)
    dates = [f"2025-{m:02d}-15" for m in months]

    p_rescue = os.path.join(tmp, "rescue.csv")
    pd.DataFrame({"위도": lat, "경도": lon, "종명": species,
                  "구조일자": dates}).to_csv(p_rescue, index=False,
                                            encoding="utf-8-sig")

    # ASF 는 종 컬럼이 없고 전부 멧돼지 — default_species 경로 검사
    boar = rng.integers(0, n, 70)
    p_asf = os.path.join(tmp, "asf.csv")
    pd.DataFrame({"위도": lat[boar], "경도": lon[boar],
                  "발생일자": [dates[i] for i in boar]}).to_csv(
        p_asf, index=False, encoding="utf-8-sig")

    print(f"[selftest] 픽스처: {tmp}")
    out = os.path.join(tmp, "out")
    rc = run_adapter("wildlife", [f"asf={p_asf}", f"rescue={p_rescue}"], out)
    print(f"\n[selftest] 산출물: {sorted(os.listdir(out)) if os.path.isdir(out) else '없음'}")
    return rc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", metavar="FILE", help="스키마 조사만 수행")
    ap.add_argument("--source", metavar="NAME", help="실행할 어댑터")
    ap.add_argument("kv", nargs="*", help="source=경로 형태 인자")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.list:
        print("등록 어댑터")
        for k, v in ADAPTERS.items():
            print(f"  {k:<10} {v['desc']}\n{'':<12}→ {_resolve_out(v['out'])}")
        return 0
    if a.selftest:
        return selftest()
    if a.probe:
        print_probe(probe(os.path.expanduser(a.probe)))
        return 0
    if a.source:
        return run_adapter(a.source, a.kv, a.out_dir)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
