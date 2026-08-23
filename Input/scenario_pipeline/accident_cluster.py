# -*- coding: utf-8 -*-
"""
accident_cluster.py — 33k 사고데이터 공간 클러스터링 (9차 Phase 4)
=====================================================================
목적
  · A5 정박점 산출 — dist_to_accident_cluster_m / accident_cluster_density /
    accident_severity 의 입력이 되는 클러스터 정의(중심 좌표 + 반경 + 지표)
  · A1 반경 근거표 산출 — R_OUTER / R_INNER 타당성 검토용 반경별 밀도 곡선

모집단 확정 (9차 Phase 4 §2-① 실측)
  파일 전체            33,380행   ← accident_prior(F1 소유) 분모. 건드리지 않는다
  월 유효(신고월 1~12)  33,053행   ← 계획서·분석문서 기재값. 계절 집계 기준
  좌표 한국범위         31,526행   ← 본 모듈의 모집단. 월 유효의 진부분집합
  좌표O·월X = 0건 이므로 두 기준은 모순이 아니다(포함관계).
  좌표 범위 필터가 CSV 컬럼 밀림 행(요일 비정상 409행 · _x000D_ 1,292행)을 전량 제거한다.

  [미결 · 팀 판단] 활동내역에 출동취소·오인지령·현장확인이 1,048행(3.32%) 있다.
    비사고를 밀도의 분자에 넣을지는 정의 문제이므로 Role A 가 임의로 제거하지 않았다.
    제거하면 31,526 → 30,478. 클러스터 순위에 미치는 영향은 미검증(전 산의 3% 수준으로
    고르게 분포하면 순위 불변, 특정 지점에 몰리면 상위 클러스터가 바뀔 수 있다).

  [미결 · 별건] 기상 컬럼의 -9.0 결측 센티널이 그대로 남아 있다
    (RN 28,883 · SD 30,886 · WC 28,259 · GST 29,128 · VS 4,403 · SS 2,144).
    본 모듈은 기상을 쓰지 않아 무영향. 다만 TA 는 -9.0 이 9건인데 음수가 1,775건이므로
    (실제 영하 기온) 음수 전량 제거하면 겨울 사고가 사라진다. -9.0 만 골라내야 한다.

slope 단위 (9차 Phase 4 §2-③ 실측 · 규명 완료)
  원 컬럼은 도(degree)가 아니라 0.1도(decidegree)다. 전 값이 5의 배수 정수(고유 91종).
  근거 — polygon 격자(약 400m×500m) 고도장에서 경사를 독립 계산하면
         기선 ±1셀 11.08° / ±2셀 9.19° / ±3셀 7.93° / ±4셀 6.43°
         (1 doubling 당 −2.25°). 셀 집계의 원본은 30m급 DEM 이므로 그 스케일로
         외삽하면 21.9°. 0.1도 가설(중위 19.5°)과 정합, 1000분율 가설(11.0°)은
         기선 800m 평활값이므로 셀 집계 통계일 수 없어 기각.
  ⇒ slope_deg = slope / 10.0,  1170(=117°, 물리 불가) 1건 제외.

[주의] 본 모듈은 상수를 수정하지 않는다. a5_params / a1_params 의 SLOPE_LO·R_OUTER 등은
  회의 승인 대상이므로 여기서는 '근거'만 산출한다(무단 변경 금지 원칙).

사용
  python accident_cluster.py                 # 확정 파라미터로 산출
  python accident_cluster.py --sweep         # eps/min_samples 스윕 + 역검증표
"""
from __future__ import annotations
import os, sys, json, math
import numpy as np
import pandas as pd

EARTH_R = 6371000.0
DEG_M = 111320.0

# ── 모집단 필터 ───────────────────────────────────────────
LON_RANGE = (124.0, 132.0)
LAT_RANGE = (33.0, 39.0)
SLOPE_DECIDEG_MAX = 900        # 90도 초과 = 물리 불가 → 제외 (실측 1건)

# ── 사고 유형 매핑 (§2-④) ─────────────────────────────────
# 현행 a5_params.SEVERITY_WEIGHT 키는 실측 라벨과 완전일치 0건 → 100% 기본값 낙하.
# 아래는 실측 20종 라벨을 6키로 정규화한 매핑이다. 값(가중)은 [TEAM_DEFINED].
LABEL_TO_SEVERITY = {
    "실족추락": "실족추락", "암벽등반": "실족추락", "낙석·낙빙": "실족추락",
    "일반조난": "조난", "조난·수색": "조난", "실종신고": "조난",
    "탈진·탈수": "환경성", "저체온증": "환경성", "고온환경질환": "환경성",
    "개인(급.만성)질환": "질환", "개인질환": "질환", "질환": "질환",
    "사고부상": "사고부상",
    "산악기타": "기타", "기타산악": "기타", "기타 산악": "기타",
    "자살기도(산악)": "기타", "신변확인(현장확인)": "기타",
    "기타 위치추적": "기타", "야생식물 섭취 중독": "기타",
}
# 실족/추락이 단일 라벨이라 분리 불가 → 상한 1.00 채택(위음성 우선 · window-max 원칙과 동일 방향).
#
# ⚠️ [단일 출처 통합] 가중값은 **a5_params.SEVERITY_WEIGHT 에서 가져온다.**
#    종전에는 이 파일이 4키 사전을 따로 들고 있어서 a5_params 의 6키 사전과
#    값이 갈렸다(a5_params 쪽은 참조 0건 사문화 상수였다). 상수는 *_params 가
#    단일 출처라는 프로젝트 규약에 맞춘다.
#    질환·사고부상은 박사님 지시("값을 지정하거나 잠정값으로 진행")에 따라
#    잠정값이 부여됐다 — 근거는 a5_params 주석의 유형별 발생 고도 실측 참조.
import a5_params as _A5P
SEVERITY_WEIGHT = dict(_A5P.SEVERITY_WEIGHT)
# 민감도 검사용 — 잠정값이 이 대역에서 움직일 때 클러스터 순위가 뒤집히는지 본다.
SEVERITY_PENDING = tuple(_A5P.SEVERITY_PROVISIONAL)
SEVERITY_PENDING_BOUNDS = tuple(_A5P.SEVERITY_PROVISIONAL_BOUNDS)

# ── 확정 파라미터 (--sweep 2차 기준 전 항목 통과 = 유일) ──
# 차선 eps=150/ms=10 은 ARI 0.684 로 ⑤만 미달(노이즈는 39.4% 로 더 낮음) → 롤백 경로로 보존.
EPS_ROLLBACK, MIN_SAMPLES_ROLLBACK = 150.0, 10
EPS_M = 100.0
MIN_SAMPLES = 10
# 밀도 정규화는 선형 cap 을 쓰지 않는다 — density_norm_params() 참조.


def _path():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, "..", "F1", "data_raw", "현황데이터_필수선택_정제.csv")


def load_accidents(path: str | None = None) -> pd.DataFrame:
    """모집단 31,526행 + slope_deg 환산 + severity_key 부착."""
    df = pd.read_csv(path or _path(), encoding="utf-8-sig", dtype=str,
                     keep_default_na=False, low_memory=False)
    n_all = len(df)
    s = lambda c: df[c].astype(str).str.strip()
    num = lambda c: pd.to_numeric(s(c), errors="coerce")
    out = pd.DataFrame({
        "mt": s("mountain_name"), "poly": s("polygon"),
        "lon": num("x_4326"), "lat": num("y_4326"),
        "elev": num("elevation"), "slope_raw": num("slope"),
        "month": num("신고월"), "hour": num("신고시"),
        "label": s("사고원인코드명_사고종별"),
    })
    n_month = int(out["month"].between(1, 12).sum())
    m = (out["lon"].between(*LON_RANGE) & out["lat"].between(*LAT_RANGE))
    out = out[m].copy()
    n_kr = len(out)
    # slope 단위 환산
    bad = out["slope_raw"] > SLOPE_DECIDEG_MAX
    out.loc[bad, "slope_raw"] = np.nan
    out["slope_deg"] = out["slope_raw"] / 10.0
    # 유형 매핑 — 미등록 라벨은 조용히 넘기지 않는다
    unknown = sorted(set(out["label"]) - set(LABEL_TO_SEVERITY))
    if unknown:
        raise KeyError(f"LABEL_TO_SEVERITY 미등록 라벨: {unknown}")
    out["sev_key"] = out["label"].map(LABEL_TO_SEVERITY)
    out.attrs["counts"] = {"file_all": n_all, "month_valid": n_month,
                           "kr_range": n_kr, "slope_dropped": int(bad.sum())}
    return out.reset_index(drop=True)


def _severity_value(key: str, pending: float | None) -> float:
    """유형 키 → 심각도. pending 이 주어지면 잠정 키를 그 값으로 덮는다(민감도 스윕)."""
    if pending is not None and key in SEVERITY_PENDING:
        return pending
    return SEVERITY_WEIGHT[key]


def dbscan_labels(df: pd.DataFrame, eps_m: float, min_samples: int) -> np.ndarray:
    """haversine DBSCAN. 산이 서로 수십 km 이상 떨어져 있어 전국 일괄 실행으로도 분리된다."""
    from sklearn.cluster import DBSCAN
    rad = np.radians(df[["lat", "lon"]].to_numpy())
    db = DBSCAN(eps=eps_m / EARTH_R, min_samples=min_samples,
                metric="haversine", algorithm="ball_tree").fit(rad)
    return db.labels_


def sweep(df: pd.DataFrame) -> pd.DataFrame:
    """파라미터를 임의로 정하지 않고 지리적 타당성으로 역검증한다.

    [1차 기준 기각] 계획서 4-3 의 "클러스터 평균 고도 > 전체 평균" 은 판별력이 없다.
      모집단 자체가 사고 지점이므로 자기대조가 되고, 24조합이 전부 통과했다
      (고도 646 vs 625.7 · 경사 20.0 vs 19.5 — 차이가 파라미터에 거의 반응하지 않음).
      DEM 선례(급경사 302m vs 전체 114m)는 '급경사 픽셀 vs 전 지형'이라 분모가 달랐다.

    [2차 기준] 내부 대조 + 사용 목적 정합 + 안정성
      ① d_elev > 0 · d_slope > 0   군집 지점 vs 노이즈(비군집 사고) 대조 — 분모를 바꿈
      ② radius_p95 중위 ≤ R_CLUSTER_OUTER(300m)
         클러스터 외연이 A5 반경 스케일을 넘으면 하드룰 R_INNER 진입이 무의미해진다
      ③ 최대 클러스터 < 모집단 10%      chaining 방지
      ④ 노이즈 < 50%                   모집단 절반 이상을 버리지 않음
      ⑤ ARI(eps, 1.5·eps) ≥ 0.7        파라미터 교란에 대한 안정성
    """
    from sklearn.metrics import adjusted_rand_score
    rows, cache = [], {}
    def L(eps, ms):
        if (eps, ms) not in cache:
            cache[(eps, ms)] = dbscan_labels(df, eps, ms)
        return cache[(eps, ms)]
    for eps in (100, 150, 200, 300, 400, 600):
        for ms in (10, 20, 30):
            lab = L(eps, ms); inc = lab >= 0
            if not inc.any():
                continue
            sizes = np.bincount(lab[inc])
            d = df.assign(cid=lab)
            rad = []
            for _, g in d[d.cid >= 0].groupby("cid"):
                clat, clon = g.lat.mean(), g.lon.mean()
                rad.append(np.percentile(np.hypot(
                    (g.lon - clon) * DEG_M * np.cos(np.radians(clat)),
                    (g.lat - clat) * DEG_M), 95))
            r = dict(eps=eps, ms=ms, k=len(sizes),
                     noise=round(100 * (~inc).mean(), 1),
                     top=round(100 * sizes.max() / len(df), 1),
                     r95_med=round(float(np.median(rad)), 0),
                     d_elev=round(float(df.loc[inc, "elev"].mean() - df.loc[~inc, "elev"].mean()), 1),
                     d_slope=round(float(df.loc[inc, "slope_deg"].mean()
                                         - df.loc[~inc, "slope_deg"].mean()), 2),
                     ARI=round(adjusted_rand_score(lab, L(int(eps * 1.5), ms)), 3))
            r["pass_"] = bool(r["d_elev"] > 0 and r["d_slope"] > 0 and r["r95_med"] <= 300
                              and r["top"] < 10.0 and r["noise"] < 50.0 and r["ARI"] >= 0.7)
            rows.append(r)
    return pd.DataFrame(rows)


def build_clusters(df: pd.DataFrame, eps_m=EPS_M, min_samples=MIN_SAMPLES,
                   pending=None) -> pd.DataFrame:
    """클러스터별 중심·반경·밀도·심각도·계절/시간 분포."""
    if pending is None:
        # 종전 기본값은 SEVERITY_WEIGHT["기타"](0.40) 였다 — 질환·사고부상
        # 5,953행(18.9%)이 전부 '기타' 취급되던 경로다. 이제 a5_params 의
        # 잠정값이 있으므로 그것을 쓰고, pending 인자는 민감도 스윕 전용이 된다.
        pending = None      # _severity_value 가 SEVERITY_WEIGHT 를 직접 쓴다
    lab = dbscan_labels(df, eps_m, min_samples)
    d = df.assign(cid=lab)
    d = d[d.cid >= 0]
    recs = []
    for cid, g in d.groupby("cid"):
        clat, clon = g.lat.mean(), g.lon.mean()
        r = np.hypot((g.lon - clon) * DEG_M * np.cos(np.radians(clat)),
                     (g.lat - clat) * DEG_M)
        sev = g.sev_key.map(lambda k: _severity_value(k, pending))
        mon = g.month.dropna()
        season = mon.map(lambda v: "겨울" if v in (12, 1, 2) else "봄" if v in (3, 4, 5)
                         else "여름" if v in (6, 7, 8) else "가을")
        hr = g.hour.dropna()
        X = np.c_[(g.lon - clon) * DEG_M * np.cos(np.radians(clat)),
                  (g.lat - clat) * DEG_M]
        if len(g) >= 3:
            ev = np.sort(np.linalg.eigvalsh(np.cov(X.T)))[::-1]
            aspect = float(np.sqrt(ev[0] / max(ev[1], 1e-9)))
        else:
            aspect = float("nan")
        recs.append(dict(
            cid=int(cid), mountain=g.mt.mode().iat[0], n=len(g),
            center_lat=round(float(clat), 6), center_lon=round(float(clon), 6),
            radius_p95_m=round(float(np.percentile(r, 95)), 1),
            radius_max_m=round(float(r.max()), 1),
            aspect_ratio=round(aspect, 2),
            elev_mean=round(float(g.elev.mean()), 1),
            slope_mean_deg=round(float(g.slope_deg.mean()), 2),
            severity_mean=round(float(sev.mean()), 4),
            severity_max=round(float(sev.max()), 4),
            top_type=g.sev_key.mode().iat[0],
            fall_ratio=round(float((g.sev_key == "실족추락").mean()), 4),
            peak_season=(season.mode().iat[0] if len(season) else None),
            night_ratio=round(float(((hr < 6) | (hr >= 19)).mean()), 4) if len(hr) else None,
        ))
    c = pd.DataFrame(recs).sort_values("n", ascending=False).reset_index(drop=True)
    return c


def radius_density_curve(df: pd.DataFrame, clusters: pd.DataFrame,
                         radii=(25, 50, 100, 150, 200, 250, 300, 400, 500)) -> pd.DataFrame:
    """A1 반경 근거표 — 클러스터 중심에서 반경별 누적 사고 건수/밀도."""
    lat = df.lat.to_numpy(); lon = df.lon.to_numpy()
    rows = []
    prev_n = np.zeros(len(clusters))
    prev_r = 0.0
    for R in radii:
        cnt = []
        for c in clusters.itertuples():
            dm = np.hypot((lon - c.center_lon) * DEG_M * np.cos(np.radians(c.center_lat)),
                          (lat - c.center_lat) * DEG_M)
            cnt.append(int((dm <= R).sum()))
        cnt = np.asarray(cnt, dtype=float)
        ring_area = math.pi * (R ** 2 - prev_r ** 2) / 1e6      # km²
        rows.append(dict(
            radius_m=R,
            cum_mean=round(float(cnt.mean()), 2),
            cum_median=float(np.median(cnt)),
            ring_mean=round(float((cnt - prev_n).mean()), 2),
            ring_density_per_km2=round(float((cnt - prev_n).mean() / ring_area), 1),
            cum_share_of_500=None,
        ))
        prev_n, prev_r = cnt, float(R)
    out = pd.DataFrame(rows)
    out["cum_share_of_500"] = (out.cum_mean / out.cum_mean.iloc[-1]).round(4)
    return out


def density_norm_params(clusters: pd.DataFrame, min_samples=MIN_SAMPLES) -> dict:
    """밀도 정규화 방식 결정.

    [선형 cap 기각] A1 은 ACC_DENSITY_CAP 을 12→34→24→18 로 3회 조정했고 그래도
      여기 분포에서는 포화 84.8% 다. 원인은 값 선택이 아니라 **분포가 두꺼운 꼬리**라는
      구조다(클러스터 크기 min 8 · p50 18 · p99 350 · max 708 = 중위의 39배).
      선형 cap 으로는 어떤 값을 골라도 포화율과 중위값을 동시에 맞출 수 없다
      (cap 250 → 포화 18.3% / 중위 0.248, cap 115 → 포화 37.0% / 중위 0.539).

    [채택] log 하한고정 정규화
        norm = clip( (log1p(n) − log1p(LO)) / (log1p(HI) − log1p(LO)) , 0, 1)
        LO = min_samples   DBSCAN 정의상 클러스터가 이보다 작을 수 없다
        HI = 클러스터 크기 p99
      둘 다 데이터·파라미터에서 유도되므로 매직넘버가 없다.
      실측: 포화 16.3% · 0값 3.1% · 중위 0.504 · std 0.333 (사고건수 가중 분모)

    [분모 주의] 클러스터 균일 분포(p50 18)와 사고건수 가중 분포(p50 62)가 다르다.
      런타임에서 사용자는 큰 클러스터 근처에 있을 확률이 높으므로 **사고건수 가중**이
      맞는 분모다. 균일 분포로 검사하면 축이 과소평가된다.
    """
    n = clusters.n.to_numpy(float)
    lo, hi = float(min_samples), float(np.percentile(n, 99))
    w = np.repeat(n, n.astype(int))          # 사고건수 가중
    norm = np.clip((np.log1p(w) - np.log1p(lo)) / (np.log1p(hi) - np.log1p(lo)), 0, 1)
    return {"mode": "log_lower_bounded", "LO": lo, "HI": round(hi, 1),
            "sat_ratio": round(float((norm >= 1).mean()), 4),
            "zero_ratio": round(float((norm <= 0).mean()), 4),
            "median": round(float(np.median(norm)), 4),
            "std": round(float(norm.std()), 4)}


def pair_correlation(df: pd.DataFrame,
                     radii=(25, 50, 75, 100, 125, 150, 175, 200, 250, 300,
                            400, 500, 750, 1000)) -> pd.DataFrame:
    """A1 반경 근거표 — 사고 지점 쌍상관(Ripley 방식).

    클러스터 중심 기준 곡선은 클러스터 형상(장단축비 중위 2.41 · p90 11.7 — 등산로를 따라
    길게 늘어짐)에 오염된다. 각 사고 지점을 중심으로 링별 이웃 밀도를 세면 클러스터
    정의와 무관한 통계가 되므로 이쪽을 정본으로 쓴다.
    배경 밀도는 ≥500m 링 평균으로 정의한다.
    """
    from sklearn.neighbors import BallTree
    rad = np.radians(df[["lat", "lon"]].to_numpy())
    tree = BallTree(rad, metric="haversine")
    prev_n, prev_r, rows = np.zeros(len(rad)), 0.0, []
    for r in radii:
        n = tree.query_radius(rad, r / EARTH_R, count_only=True).astype(float) - 1
        area = math.pi * (r ** 2 - prev_r ** 2) / 1e6
        rows.append(dict(radius_m=r, cum_neighbors=round(float(n.mean()), 2),
                         ring_density_per_km2=round(float((n - prev_n).mean() / area), 1)))
        prev_n, prev_r = n, float(r)
    out = pd.DataFrame(rows)
    bg = out.loc[out.radius_m >= 500, "ring_density_per_km2"].mean()
    out["vs_background"] = (out.ring_density_per_km2 / bg).round(2)
    out.attrs["background_per_km2"] = round(float(bg), 1)
    return out


def write_synth_anchor(clusters: pd.DataFrame, norm: dict, path: str | None = None):
    """세션 synth 가 읽을 앵커 파일을 data/ 에 저장한다.

    synth 가 out/ 산출물에 의존하면 실행 순서에 따라 조용히 PLACEHOLDER 로 떨어진다.
    (density, severity) 를 **결합 분포로** 저장한다 — 독립 샘플링하면 실측의
    '큰 클러스터가 기타 유형 비중이 높다' 같은 상관이 사라진다.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    path = path or os.path.join(here, "data", "accident_cluster_anchor.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lo, hi = norm["LO"], norm["HI"]
    dens = np.clip((np.log1p(clusters.n.to_numpy(float)) - np.log1p(lo))
                   / (np.log1p(hi) - np.log1p(lo)), 0, 1)
    payload = {
        "anchor_origin": ("MEASURED:소방청 산악사고 31,526행 → DBSCAN 439 클러스터 "
                          "(density·severity·center_lat/lon·elev·slope 결합)"),
        "n_clusters": int(len(clusters)),
        "density_norm": norm,
        # 결합 분포 — synth 가 이 행을 통째로 뽑는다.
        # 10차: center_lat/lon/elev/mountain 을 함께 실어 **실좌표 매핑**을 가능하게 했다.
        #   종전에는 속성만 실측이고 좌표는 궤적 기준 합성이라 A5_cluster_coord 가
        #   PLACEHOLDER 였다. 좌표를 같은 행에 두면 속성-위치 결합이 보존된다
        #   (독립 추출하면 '북한산 708건 = 고밀도 + 특정 고도' 같은 상관이 사라진다).
        "joint": [
            {"density": round(float(d), 4),
             "severity": round(float(sv), 4),
             "fall_ratio": round(float(f), 4),
             "radius_p95_m": round(float(r), 1),
             "center_lat": round(float(la), 6),
             "center_lon": round(float(ln), 6),
             "elev_mean": round(float(el), 1),
             "slope_mean_deg": round(float(sl), 2),
             "mountain": str(mt)}
            # ⚠️ 순회변수를 ln 으로 둔 이유: 바깥 스코프에 밀도 정규화 하한 lo 가 있다.
            #    컴프리헨션 스코프라 실제로 덮이지는 않지만 같은 이름이 두 뜻을 갖는다.
            for d, sv, f, r, la, ln, el, sl, mt in zip(
                dens, clusters.severity_mean, clusters.fall_ratio,
                clusters.radius_p95_m, clusters.center_lat, clusters.center_lon,
                clusters.elev_mean, clusters.slope_mean_deg, clusters.mountain)
        ],
        "severity_pending": list(SEVERITY_PENDING),
        "note": ("severity 는 질환·사고부상 가중 [PENDING] 이 확정되면 절대값이 이동한다. "
                 "순위상관 0.863 이므로 구조는 보존되나 컷오프 역산 전 확정 필요."),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path



def run(sweep_only=False):
    df = load_accidents()
    c0 = df.attrs["counts"]
    print("=== 모집단 ===")
    print(f"  파일 전체 {c0['file_all']:,} / 월 유효 {c0['month_valid']:,} / "
          f"좌표 한국범위 {c0['kr_range']:,}  (slope 이상치 제외 {c0['slope_dropped']}건)")
    print(f"  전체 평균 고도 {df.elev.mean():.1f}m · 경사 중위 {df.slope_deg.median():.2f}° "
          f"(p95 {df.slope_deg.quantile(.95):.1f}°)")
    print("  유형 분포:", df.sev_key.value_counts().to_dict())

    if sweep_only:
        sw = sweep(df)
        print("\n=== eps/min_samples 역검증 스윕 ===")
        print("  기준: d_elev>0 · d_slope>0 · r95_med≤300m · top<10% · noise<50% · ARI≥0.7")
        print(sw.to_string(index=False))
        return

    cl = build_clusters(df)
    dn = density_norm_params(cl)
    print(f"\n=== 클러스터 {len(cl)}개 (eps={EPS_M:.0f}m, min_samples={MIN_SAMPLES}) ===")
    print(cl.head(12).to_string(index=False))
    big = cl[cl.n >= 100]
    print(f"\n형상: 장단축비 중위 {cl.aspect_ratio.median():.2f} · p90 {cl.aspect_ratio.quantile(.9):.2f}"
          f"   r95>R_CLUSTER_OUTER(300m) 클러스터 {(cl.radius_p95_m>300).sum()}개"
          f"({(cl.radius_p95_m>300).mean()*100:.1f}%)가 사고 {int(cl.loc[cl.radius_p95_m>300,'n'].sum())}건"
          f"({cl.loc[cl.radius_p95_m>300,'n'].sum()/cl.n.sum()*100:.1f}%) 보유")
    print("  → 중심점+반경(계획서 4-2 권고 ③)은 큰 클러스터를 오표현. Phase 5 의")
    print("    dist_to_accident_cluster_m 은 중심 거리가 아니라 geo_engine.nearest_hazard 로")
    print("    '군집 소속 사고 지점 중 최근접' 거리를 쓰는 것이 정합적이다.")
    print(f"\n밀도 정규화: {dn}")

    rc = pair_correlation(df)
    print(f"\n=== A1 반경 근거표 (쌍상관 · 배경 {rc.attrs['background_per_km2']}건/km²) ===")
    print(rc.to_string(index=False))

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
    os.makedirs(out, exist_ok=True)
    cl.to_csv(os.path.join(out, "accident_clusters.csv"), index=False, encoding="utf-8-sig")
    rc.to_csv(os.path.join(out, "a1_radius_evidence.csv"), index=False, encoding="utf-8-sig")
    anchor_path = write_synth_anchor(cl, dn)
    print(f"wrote {anchor_path}  (세션 synth A5 앵커)")
    meta = {
        "population": c0, "eps_m": EPS_M, "min_samples": MIN_SAMPLES,
        "param_basis": "2차 역검증 6기준 전항목 통과 = 유일. 차선 150/10 은 ARI 0.684 로 미달(롤백 경로)",
        "slope_unit": "decidegree → /10.0 (Phase 4 §2-③ 규명)",
        "severity_weight": SEVERITY_WEIGHT,
        "severity_pending": list(SEVERITY_PENDING),
        "density_norm": dn,
        "radius_background_per_km2": rc.attrs["background_per_km2"],
        "note": "밀도는 상대값. 탐방객 수(분모) 부재로 사고 발생 확률로 표기하지 않는다.",
        "anchor_origin": "MEASURED:소방청 산악사고 31,526행 (EPSG:4326)",
    }
    with open(os.path.join(out, "accident_clusters_meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(f"\nwrote out/accident_clusters.csv · a1_radius_evidence.csv · accident_clusters_meta.json")


if __name__ == "__main__":
    run(sweep_only="--sweep" in sys.argv)
