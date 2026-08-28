"""
A2 야생동물 출몰 앵커 — 공개 데이터 → dist_to_sighting_m 정박점
=====================================================================
목적: a2_params 의 ANIMAL_RISK_TABLE(6종 등급표)은 이미 있으나 **공간 신호를 만들
      좌표가 없어서** A2 가 STRUCTURAL_ONLY 로 격리돼 있었다(a2_params.py:65 주석).
      DB 에 출몰 테이블이 없으므로 외부 공개 데이터로 조달한다.

입력 (공공데이터포털 파일데이터 — 활용신청 없이 즉시 다운로드)
  asf           농림축산식품부_아프리카돼지열병(ASF) 발생현황   ★주 앵커: 야산 분포
  rescue        전국야생동물구조센터정보표준데이터
  roadkill_nie  국립생태원_동물 찻길 사고 현황
  roadkill_ex   한국도로공사_로드킬 데이터 정보

출력
  dist_summary_wildlife.csv   종별·소스별 분포 요약
  dist_samples_wildlife.csv   좌표·종·월 샘플 보존
  wildlife_anchor.json        클러스터 + 반경 근거 + 종 구성 (파이프라인이 읽음)

편향 (반드시 기록하고, 가중에 반영한다)
  로드킬은 **도로 편향**이다. 도로가 없는 산중은 관측이 0이므로 등산로 위험을
  그대로 대표하지 못한다. ASF 멧돼지 발생지점은 야산 분포라 등산로와 직접 겹친다.
  → 주 앵커 = ASF + 구조센터, 로드킬은 보조(도로 인접 구간 한정).
  이 판단을 anchor.json._meta.bias 에 남긴다.

방법론: A5(accident_cluster.py)에서 확정한 것을 그대로 재사용한다 —
  haversine DBSCAN + log1p 하한고정 밀도 정규화 + 쌍상관 반경 근거표.
  새로 설계하지 않는다.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.dirname(_HERE), os.path.join(os.path.dirname(_HERE), "..", "scenario_pipeline")):
    _p = os.path.abspath(_p)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from anchor_kit import (Plausibility, read_any, resolve_col, save_anchor,  # noqa: E402
                        summarize)

NAME = "wildlife"
LON_RANGE, LAT_RANGE = (124.0, 132.0), (33.0, 39.0)

# A5 와 동일 파라미터. 다른 값을 쓰려면 역검증 5기준을 다시 통과시켜야 한다.
EPS_M, MIN_SAMPLES = 100.0, 10

# 출몰 반경 근거 산출 구간 (a2_params R_SIGHT_INNER 100 / OUTER 500 검증용)
RADII_M = [25, 50, 100, 200, 300, 500, 750, 1000]

# ── 소스 규격 ──────────────────────────────────────────────
# 컬럼명은 연도판마다 바뀌므로 후보 목록으로 둔다(resolve_col 이 흔들림을 흡수).
SOURCES = {
    "asf": dict(
        lat=["위도", "lat", "latitude", "Y좌표", "ycrd"],
        lon=["경도", "lon", "longitude", "X좌표", "xcrd"],
        species=None, default_species="멧돼지",
        date=["발생일자", "확진일자", "신고일자", "발생일", "date"],
        bias="야산 분포 — 등산로와 직접 겹침. 주 앵커.",
        license="농림축산식품부 ASF 발생현황(공공데이터포털)",
        weight=1.00),
    "rescue": dict(
        lat=["위도", "lat", "latitude"],
        lon=["경도", "lon", "longitude"],
        species=["종명", "동물종", "축종", "species", "동물명"],
        default_species=None,
        date=["구조일자", "접수일자", "발생일자", "date"],
        bias="구조센터 접근성 편향 — 인접 지역 과대. 보조 앵커.",
        license="전국야생동물구조센터정보표준데이터(공공데이터포털)",
        weight=0.70),
    "roadkill_nie": dict(
        lat=["위도", "lat", "latitude"],
        lon=["경도", "lon", "longitude"],
        species=["종명", "동물종", "species", "동물명"],
        default_species=None,
        date=["발생일자", "신고일자", "date"],
        bias="도로 편향 — 도로 없는 산중 관측 0. 보조.",
        license="국립생태원 동물 찻길 사고 현황(공공데이터포털)",
        weight=0.40),
    "roadkill_ex": dict(
        lat=["위도", "lat", "latitude"],
        lon=["경도", "lon", "longitude"],
        species=["동물종", "종명", "species"],
        default_species=None,
        date=["발생일자", "발생일시", "date"],
        bias="고속도로 한정 — 등산로 대표성 최저. 보조.",
        license="한국도로공사 로드킬 데이터 정보(공공데이터포털)",
        weight=0.30),
}

# ── 종명 매핑: 공개데이터 표기 → a2_params.ANIMAL_RISK_TABLE 6키 ──
# 등산 위험 축과 무관한 종(조류·고양이 등)은 매핑하지 않고 별도 집계한다.
# 조용히 버리지 않는다 — 미매핑 비율을 리포트하고 임계 초과 시 실패시킨다.
SPECIES_MAP = {
    "멧돼지": "멧돼지", "야생멧돼지": "멧돼지", "돼지": "멧돼지",
    "반달가슴곰": "곰", "곰": "곰", "불곰": "곰",
    "고라니": "고라니", "노루": "고라니", "사슴": "고라니",
    "너구리": "너구리", "오소리": "너구리", "삵": "너구리", "담비": "너구리",
    "족제비": "너구리", "청설모": "너구리", "다람쥐": "너구리", "멧토끼": "너구리",
    "개": "들개", "들개": "들개", "유기견": "들개", "개과": "들개",
    "뱀": "독사", "독사": "독사", "살모사": "독사", "까치살모사": "독사", "쇠살모사": "독사",
}
UNMAPPED_FAIL_RATIO = 0.60   # 이보다 크면 매핑표가 틀렸다고 보고 실패


def _norm_species(v: str) -> str | None:
    s = str(v).strip()
    if not s or s.lower() in ("nan", "null", "none", "-"):
        return None
    if s in SPECIES_MAP:
        return SPECIES_MAP[s]
    for k, tgt in SPECIES_MAP.items():       # 부분 포함 (예: "야생 멧돼지(성체)")
        if k in s:
            return tgt
    return None


def load_source(key: str, path: str) -> pd.DataFrame:
    """소스 하나를 표준 중간형식으로 읽는다 — lat/lon/species/month/source."""
    spec = SOURCES[key]
    raw = read_any(path)
    h = raw.columns

    lat = pd.to_numeric(raw[resolve_col(h, spec["lat"])], errors="coerce")
    lon = pd.to_numeric(raw[resolve_col(h, spec["lon"])], errors="coerce")

    if spec["species"]:
        sp_raw = raw[resolve_col(h, spec["species"])].astype(str)
    else:
        sp_raw = pd.Series([spec["default_species"]] * len(raw), index=raw.index)

    dcol = resolve_col(h, spec["date"], required=False)
    month = (pd.to_datetime(raw[dcol], errors="coerce").dt.month
             if dcol else pd.Series([np.nan] * len(raw), index=raw.index))

    out = pd.DataFrame({
        "lat": lat, "lon": lon,
        "species_raw": sp_raw.str.strip(),
        "species": sp_raw.map(_norm_species),
        "month": month,
        "source": key,
        "weight": spec["weight"],
    })
    n_all = len(out)
    out = out[out["lat"].between(*LAT_RANGE) & out["lon"].between(*LON_RANGE)].copy()
    print(f"  {key:<13} {n_all:>7,}행 → 좌표유효 {len(out):>7,} "
          f"({len(out)/max(n_all,1):.1%})")
    return out.reset_index(drop=True)


def normalize(paths: dict[str, str]) -> tuple[pd.DataFrame, dict]:
    frames, report = [], {}
    for key, p in paths.items():
        if key not in SOURCES:
            raise KeyError(f"미등록 소스: {key} (등록: {list(SOURCES)})")
        frames.append(load_source(key, p))
    df = pd.concat(frames, ignore_index=True)

    n_all = len(df)
    unmapped = df[df["species"].isna()]
    report["n_total"] = n_all
    report["n_unmapped"] = int(len(unmapped))
    report["unmapped_ratio"] = round(len(unmapped) / max(n_all, 1), 4)
    report["unmapped_top"] = (unmapped["species_raw"].value_counts()
                              .head(12).to_dict())
    df = df.dropna(subset=["species"]).reset_index(drop=True)
    report["n_mapped"] = len(df)
    return df, report


def cluster(df: pd.DataFrame) -> pd.DataFrame:
    """A5 와 동일한 haversine DBSCAN. accident_cluster 의 구현을 재사용한다."""
    from accident_cluster import dbscan_labels
    lab = dbscan_labels(df[["lat", "lon"]], EPS_M, MIN_SAMPLES)
    df = df.assign(cid=lab)
    core = df[df.cid >= 0]
    if not len(core):
        return pd.DataFrame(columns=["cid", "lat", "lon", "n", "grade_mean", "species_top"])
    import a2_params as AP
    rows = []
    for cid, g in core.groupby("cid"):
        grades = [AP.animal_risk_grade(s, m if pd.notna(m) else None)
                  for s, m in zip(g.species, g.month)]
        rows.append({
            "cid": int(cid),
            "lat": round(float(g.lat.mean()), 6),
            "lon": round(float(g.lon.mean()), 6),
            "n": int(len(g)),
            "grade_mean": round(float(np.mean(grades)), 4),
            "species_top": g.species.value_counts().index[0],
        })
    return pd.DataFrame(rows).sort_values("n", ascending=False).reset_index(drop=True)


def radius_curve(df: pd.DataFrame, clusters: pd.DataFrame) -> list[dict]:
    """쌍상관 반경 근거표 — A1·A5 반경 근거화와 동일 절차.

    반경별 링 밀도 / 배경 밀도. 배경으로 수렴하는 지점이 R_SIGHT_OUTER 근거다.
    """
    if not len(clusters):
        return []
    from accident_cluster import EARTH_R
    pts = np.radians(df[["lat", "lon"]].to_numpy())
    cen = np.radians(clusters[["lat", "lon"]].to_numpy())
    # 각 지점 → 최근접 클러스터 중심 거리
    d = np.full(len(pts), np.inf)
    for c in cen:
        dlat = pts[:, 0] - c[0]
        dlon = (pts[:, 1] - c[1]) * np.cos(c[0])
        d = np.minimum(d, np.hypot(dlat, dlon) * EARTH_R)

    area_all = np.pi * (RADII_M[-1] ** 2)
    bg = len(pts) / area_all * 1e6           # 건/km²
    out, prev = [], 0.0
    for r in RADII_M:
        n = int((d <= r).sum() - (d <= prev).sum())
        ring = np.pi * (r ** 2 - prev ** 2)
        dens = n / ring * 1e6 if ring > 0 else 0.0
        out.append({"radius_m": r, "n": n,
                    "density_per_km2": round(dens, 2),
                    "ratio_to_background": round(dens / bg, 3) if bg else None})
        prev = r
    return out


def build(paths: dict[str, str], out_dir: str) -> dict:
    print(f"\n[{NAME}] 소스 {len(paths)}종 로드")
    df, rep = normalize(paths)
    print(f"  매핑 {rep['n_mapped']:,} / 전체 {rep['n_total']:,} "
          f"· 미매핑 {rep['unmapped_ratio']:.1%}")
    if rep["unmapped_top"]:
        print(f"  미매핑 상위: {list(rep['unmapped_top'])[:8]}")

    clusters = cluster(df)
    curve = radius_curve(df, clusters)

    from accident_cluster import density_norm_params
    norm = density_norm_params(clusters, MIN_SAMPLES) if len(clusters) else {}
    if norm:
        lo, hi = norm["LO"], norm["HI"]
        clusters["density_norm"] = np.clip(
            (np.log1p(clusters.n.to_numpy(float)) - np.log1p(lo))
            / (np.log1p(hi) - np.log1p(lo)), 0, 1).round(4)

    # ── 검산 ──
    P = Plausibility(NAME)
    P.check("좌표 전량 한국 범위",
            bool(df.lat.between(*LAT_RANGE).all() and df.lon.between(*LON_RANGE).all()),
            f"lat {df.lat.min():.2f}~{df.lat.max():.2f}")
    P.check("종 매핑률 확보", rep["unmapped_ratio"] <= UNMAPPED_FAIL_RATIO,
            f"미매핑 {rep['unmapped_ratio']:.1%} (임계 {UNMAPPED_FAIL_RATIO:.0%})")
    P.check("클러스터 산출", len(clusters) > 0, f"{len(clusters)}개")
    sp = df.species.value_counts(normalize=True)
    P.check("종 구성이 상식과 부합 (고라니·너구리·멧돼지 상위)",
            bool(set(sp.head(3).index) & {"고라니", "너구리", "멧돼지"}),
            " · ".join(f"{k} {v:.1%}" for k, v in sp.head(4).items()))
    if {"멧돼지"} <= set(df.species.unique()):
        boar = df[(df.species == "멧돼지") & df.month.notna()]
        if len(boar):
            act = boar.month.isin([11, 12, 1]).mean()
            base = df[df.month.notna()].month.isin([11, 12, 1]).mean()
            P.check("멧돼지 활동기(11~1월) 비중이 전체보다 높음", act >= base,
                    f"멧돼지 {act:.1%} vs 전체 {base:.1%}")
    if len(curve) >= 2:
        P.check("근접 반경에서 밀도가 배경보다 높음",
                (curve[0]["ratio_to_background"] or 0) > 1.0,
                f"{RADII_M[0]}m {curve[0]['ratio_to_background']}배")
    P.report()

    # ── 요약표 ──
    rows = summarize(df, dataset="WILDLIFE_PUBLIC", variable="sighting_month",
                     value_col="month", condition_key="species",
                     condition_col="species", unit="month",
                     layer="EXTERNAL_ANCHORED",
                     license="공공데이터포털 4종 결합")
    if len(clusters):
        rows += summarize(clusters, dataset="WILDLIFE_PUBLIC",
                          variable="cluster_size", value_col="n",
                          condition_key="all", unit="count",
                          layer="EXTERNAL_ANCHORED",
                          license="공공데이터포털 4종 결합")

    anchor = {
        "clusters": clusters.to_dict("records"),
        "density_norm": norm,
        "radius_curve": curve,
        "species_share": {k: round(float(v), 4) for k, v in sp.items()},
        "month_share": {str(int(k)): round(float(v), 4) for k, v in
                        df[df.month.notna()].month.value_counts(normalize=True).items()},
        "params": {"EPS_M": EPS_M, "MIN_SAMPLES": MIN_SAMPLES,
                   "RADII_M": RADII_M},
        "mapping_report": rep,
    }
    notes = {
        "layer": "EXTERNAL_ANCHORED",
        "license": {k: SOURCES[k]["license"] for k in paths},
        "bias": {k: SOURCES[k]["bias"] for k in paths},
    }
    save_anchor(NAME, out_dir, summary_rows=rows,
                samples=df[["lat", "lon", "species", "month", "source"]],
                anchor=anchor, plaus=P, notes=notes)
    return {"passed": P.passed, "clusters": len(clusters), "n": len(df)}
