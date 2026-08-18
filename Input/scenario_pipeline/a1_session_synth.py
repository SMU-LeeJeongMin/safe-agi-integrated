# -*- coding: utf-8 -*-
"""
a1_session_synth.py — A1 분단위 세션 합성 (공간 신호 생성)
===========================================================
엔진이 요구하는 A1 신호를 만드는 상류 단계. 회의록 7/10 데이터 3-tier를 따른다.

  ① 실측 : 위험 POI 좌표·유형, 사고 좌표, 연령대별 실족·추락 비율, DEM 고도
  ② 공식 : Haversine 거리 · bearing · 경사도 · 폴리라인 수직거리 (geo_engine)
  ③ 가상 : GPS 이동 시계열, 접근 시 생체 반응

정박점 원칙 (가상 생성 공통규칙 1)
  ①의 실측 파일이 data/ 에 있으면 그것을 쓰고, 없으면 문서화된 대체 정박점으로
  생성한 뒤 그 사실을 메타데이터(anchor_origin)에 기록한다. 정박점 없는 값을
  조용히 만들지 않는다.

  ⚠️ 현재 상태: 청계산 POI 의 절벽·낙석 코드(CATE_CD) 재검증이 끝나지 않아
     hazard_poi.json 이 없으면 PLACEHOLDER 로 생성된다. 이 학습셋은 POI 확정
     후 반드시 재생성해야 한다. anchor_origin 으로 추적 가능.

페르소나 비특정 원칙
  특정 인물(55세 남성 등)을 상정하지 않는다. 연령·성별은 스윕 대상이고,
  연령은 서사가 아니라 age_risk_weight 로 판정에 들어간다.

사용:
  python a1_session_synth.py --sessions 400 --out out/a1_sessions.csv
"""
from __future__ import annotations
import argparse, csv, json, os, sys
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
from geo_engine import (haversine_m, bearing_deg, slope_deg_from_track,
                        point_to_polyline_dist_m, nearest_hazard,
                        approaching_flag_from_dist, accident_density,
                        age_risk_weight)
import a1_params as AP

# ── 대체 정박점 (실측 파일 부재 시) ────────────────────────
# 청계산 매봉 능선 일대 개략 좌표. POI CATE_CD 재검증 전까지 PLACEHOLDER.
REF_LAT, REF_LON = 37.4448, 127.0533
TRAIL_LEN_M = 4200.0
TRAIL_STEP_M = 50.0
BASE_ALT_M = 380.0
ALT_GRADE = 0.10          # 능선 평균 종단경사 (10% ≈ 5.7°)
CLIFF_DROP_M = 60.0       # 절벽 부근 고도 급강하량
CLIFF_DECAY_M = 25.0      # 급강하 감쇠 스케일
# 위 두 값으로 접근 시 분당 경사가 8°→17°→28°→42°→50° 로 변한다.
# 회의록 타임라인의 15°(T0) → 41°(T3) 구간을 지형이 실제로 만들어낸다.
ACC_DENSITY_CAP = 18.0    # accident_density 정규화 상한(세션 간 스케일 고정)
ACC_RADIUS_M = 200.0

# 연령대별 실족·추락 비율 대체값.
# 근거: 사고데이터 "40~60대 남성 단독산행이 전형 패턴"(회의록) — 40~60대 최고.
# ⚠️ 실제 age_risk_table.json 로 교체 필요.
AGE_RISK_FALLBACK = {
    "20-29": 0.06, "30-39": 0.10, "40-49": 0.19, "50-59": 0.24,
    "60-69": 0.21, "70-79": 0.13,
}

ARCHETYPES = [
    # 이름,                 비율,  위험 POI 최근접 목표거리(m)
    #   on_trail 은 이탈하지 않으므로 목표거리 미사용(지형이 정하는 값).
    ("on_trail",           0.52, None),
    ("viewpoint_peek",     0.30, (34.0, 52.0)),   # 살짝 벗어나 전망 — 주의~경고
    ("off_trail_approach", 0.18, (14.0, 28.0)),   # 반경 진입 — 위험
]

DYN = ["dist_to_hazard_m", "off_trail_dist_m", "slope_deg", "approaching_flag",
       "accident_density", "hr_mean_bpm", "hr_z_personal"]
CTX = ["heat_index", "age_risk_weight"]
# F1 신호도 함께 채워 joint 학습셋(specs=(F1, A1))이 가능하게 한다.
# ⚠️ F1 정답 품질의 기준은 기존 합성 세션 파이프라인이며, 여기 값은 A1 맥락용.
F1_EXTRA = ["hr_ratio_maxhr", "spo2_min_pct", "steps_1min", "speed_mean_mpm",
            "cumulative_min", "accident_prior"]

META = ["session_id", "minute_idx", "persona_name", "age", "gender", "situation",
        "user_lat", "user_lon", "altitude_m", "hazard_type",
        "label_origin", "a1_param_version"]


# ══════════════════════════════════════════════════════════
#  ① 실측 tier 로딩 (없으면 대체 정박점)
# ══════════════════════════════════════════════════════════
# ── A5 사고 클러스터 ─────────────────────────────────────
# cluster_core 는 '사고 다발 지역 핵심부' 이므로 밀도 상위 분위에서 조건부 추출한다.
#   임계를 점수에서 역산하지 않는다 — 실측 분포의 상위 10% 라는 정의만 쓴다.
CLUSTER_CORE_PCTL = 90.0
# A5 미발동 세션의 클러스터 거리 — R_CLUSTER_OUTER(300m) 밖으로 보내 A5 가 침묵하게 한다.
#   ⚠️ 이 처리가 없으면 F1·F2·F3 세션의 38% 분에서 A5 가 발동해 원인 분리가 깨진다.
CLUSTER_FAR_RANGE_M = (420.0, 900.0)

def load_geo_context(data_dir="data"):
    ctx = {"anchor_origin": {}}

    # 등산로 폴리라인
    p = os.path.join(data_dir, "trail_network.json")
    if os.path.exists(p):
        tn = json.load(open(p, encoding="utf-8"))
        ctx["trail_lat"] = np.array(tn["lat"], float)
        ctx["trail_lon"] = np.array(tn["lon"], float)
        ctx["anchor_origin"]["trail"] = "MEASURED:trail_network.json"
    else:
        n = int(TRAIL_LEN_M / TRAIL_STEP_M) + 1
        s = np.arange(n) * TRAIL_STEP_M
        # 완만한 사행(S자) 능선 — 직선 폴리라인이면 수직거리가 비현실적으로 단조
        lat = REF_LAT + (60.0 * np.sin(s / 420.0)) / 111_320.0
        lon = REF_LON + s / (111_320.0 * np.cos(np.radians(REF_LAT)))
        ctx["trail_lat"], ctx["trail_lon"] = lat, lon
        ctx["anchor_origin"]["trail"] = "PLACEHOLDER:generated_ridge_polyline"

    # 위험 POI
    p = os.path.join(data_dir, "hazard_poi.json")
    if os.path.exists(p):
        hp = json.load(open(p, encoding="utf-8"))
        ctx["hz_lat"] = np.array([h["lat"] for h in hp], float)
        ctx["hz_lon"] = np.array([h["lon"] for h in hp], float)
        ctx["hz_type"] = [h.get("hazard_type", "cliff") for h in hp]
        ctx["anchor_origin"]["hazard_poi"] = "MEASURED:hazard_poi.json"
    else:
        tl, tn_ = ctx["trail_lat"], ctx["trail_lon"]
        picks = [int(len(tl) * f) for f in (0.38, 0.74)]
        types = ["cliff", "rockfall"]
        # 능선에서 62~72m 측면 — 회의록 T3(이탈 40m + 잔여 25m ≈ 65m)와 정합
        offs = [-66.0, 70.0]
        ctx["hz_lat"] = np.array([tl[i] + o / 111_320.0 for i, o in zip(picks, offs)])
        ctx["hz_lon"] = np.array([tn_[i] for i in picks])
        ctx["hz_type"] = types
        ctx["anchor_origin"]["hazard_poi"] = \
            "PLACEHOLDER:offset_from_trail (청계산 POI CATE_CD 재검증 대기)"

    # 사고 좌표 (accident_density 산출용)
    p = os.path.join(data_dir, "accident_points.json")
    if os.path.exists(p):
        ap_ = json.load(open(p, encoding="utf-8"))
        ctx["acc_lat"] = np.array([a["lat"] for a in ap_], float)
        ctx["acc_lon"] = np.array([a["lon"] for a in ap_], float)
        ctx["anchor_origin"]["accident"] = "MEASURED:accident_points.json"
    else:
        rng = np.random.default_rng(20260804)
        # 위험 POI 주변 집중 + 능선 전반 산포 (실족·추락 상시 다발)
        nh = len(ctx["hz_lat"])
        near_lat = np.repeat(ctx["hz_lat"], 18) + rng.normal(0, 55 / 111_320.0, 18 * nh)
        near_lon = np.repeat(ctx["hz_lon"], 18) + rng.normal(0, 55 / 111_320.0, 18 * nh)
        k = 30
        j = rng.integers(0, len(ctx["trail_lat"]), k)
        far_lat = ctx["trail_lat"][j] + rng.normal(0, 260 / 111_320.0, k)
        far_lon = ctx["trail_lon"][j] + rng.normal(0, 260 / 111_320.0, k)
        ctx["acc_lat"] = np.concatenate([near_lat, far_lat])
        ctx["acc_lon"] = np.concatenate([near_lon, far_lon])
        ctx["anchor_origin"]["accident"] = \
            "PLACEHOLDER:hazard_clustered (사고데이터 33,053행 좌표 로딩 대기)"

    # 사고 클러스터 (A5) — 실측 439 클러스터의 (density, severity) 결합 분포만 보관한다.
    #   좌표는 여기서 고정하지 않고 **세션마다** 궤적 기준으로 배치한다(place_session_cluster).
    #   ⚠️ 실좌표를 쓰지 않는 이유: 사고데이터는 전국 고산 좌표계이고 세션은 청계산
    #      좌표계다. 실좌표 매핑은 별건 결정 사항이다.
    p = os.path.join(data_dir, "accident_cluster_anchor.json")
    if os.path.exists(p):
        anc = json.load(open(p, encoding="utf-8"))
        ctx["cl_joint"] = [(float(j["density"]), float(j["severity"])) for j in anc["joint"]]
        # '다발 지역' 정의용 임계 — 실측 밀도 상위 10%. 점수·컷오프에서 역산한 값이 아니다.
        ctx["cl_density_p90"] = float(np.percentile(
            [d for d, _ in ctx["cl_joint"]], CLUSTER_CORE_PCTL))
        ctx["anchor_origin"]["accident_cluster"] = anc["anchor_origin"]
    else:
        ctx["cl_joint"] = None
        ctx["cl_density_p90"] = None
        ctx["anchor_origin"]["accident_cluster"] = (
            "PLACEHOLDER:missing accident_cluster_anchor.json "
            "(accident_cluster.py 선행 실행 필요)")

    # 연령 위험표
    p = os.path.join(data_dir, "age_risk_table.json")
    if os.path.exists(p):
        ctx["age_risk_table"] = json.load(open(p, encoding="utf-8"))
        ctx["anchor_origin"]["age_risk"] = "MEASURED:age_risk_table.json"
    else:
        ctx["age_risk_table"] = dict(AGE_RISK_FALLBACK)
        ctx["anchor_origin"]["age_risk"] = \
            "PLACEHOLDER:shape_from_meeting_note (사고데이터 연령대 비율 유도 대기)"
    return ctx



def sample_cluster_attrs(rng, ctx, high_density=False):
    """세션 1건의 클러스터 속성을 실측 결합 분포에서 뽑는다.

    density 와 severity 를 독립 샘플링하지 않는다 — 실측에는 '큰 클러스터가
    기타 유형 비중이 높다' 같은 상관이 있고, 독립 추출하면 그 구조가 사라진다.
    high_density=True 이면 밀도 상위 10%(CLUSTER_CORE_PCTL) 로 조건부 추출한다.
    반환: (density, severity)  — 세션 1건이 마주치는 클러스터 1개의 속성
    """
    if not ctx.get("cl_joint"):
        return float("nan"), float("nan")
    j = ctx["cl_joint"]
    if high_density and ctx.get("cl_density_p90") is not None:
        pool = [t for t in j if t[0] >= ctx["cl_density_p90"]] or j
    else:
        pool = j
    d, sv = pool[int(rng.integers(0, len(pool)))]
    return float(d), float(sv)



def place_session_cluster(rng, lat, lon, target_m):
    """세션 궤적을 기준으로 사고 클러스터 대표점 1개를 배치한다.

    ⚠️ 설계 변경 (9차) — 처음에는 A1 처럼 '지정로 측면에 클러스터를 고정 배치하고
       궤적이 이탈해 접근' 하는 구조로 만들었는데, 두 가지가 어긋났다.
         (1) 지정로가 이미 클러스터 52~64m 옆을 지나가서 목표거리 120~260m 대역이
             이탈 역산으로 도달 불가였다(cluster_edge 32세션 전부 목표 이탈).
         (2) 더 근본적으로 **A5 는 이탈 시나리오가 아니다.** A1 은 낭떠러지 접근이므로
             지정로 이탈이 전제지만, A5 는 '지정로 자체가 사고 다발 구간을 지난다' 다.
             이탈로 구현하면 off_trail_dist_m 이 불필요하게 커져 A1 축을 오염시킨다.
       그래서 궤적은 건드리지 않고 **클러스터를 궤적 기준으로 배치**한다.
       F3 가 목표 margin 에서 입산시각을 역산한 것과 같은 방향의 처리다.

    배치: 세션 중반 구간의 한 시점에서 진행방향 수직으로 target_m 만큼 떨어진 점.
          해당 시점이 최근접이 되고 전후로 거리가 멀어진다.
    """
    n = len(lat)
    t = int(rng.integers(max(n // 3, 1), max(2 * n // 3, 2)))
    t0, t1 = max(t - 1, 0), min(t + 1, n - 1)
    coslat = np.cos(np.radians(float(lat[t])))
    dx = (lon[t1] - lon[t0]) * 111_320.0 * coslat
    dy = (lat[t1] - lat[t0]) * 111_320.0
    norm = float(np.hypot(dx, dy))
    if norm < 1e-6:
        ux, uy = 1.0, 0.0
    else:
        ux, uy = -dy / norm, dx / norm        # 진행방향 수직 단위벡터
    side = 1.0 if rng.random() < 0.5 else -1.0
    return (float(lat[t]) + side * uy * target_m / 111_320.0,
            float(lon[t]) + side * ux * target_m / (111_320.0 * coslat))


def altitude_field(lat, lon, hz_lat, hz_lon, trail_lon0):
    """
    DEM 대체 고도장. 능선 종단경사 + 위험 POI 근방 급강하.
    → 절벽에 다가갈수록 slope_deg 가 커지는 지형을 만든다.
    실제 Copernicus DEM 이 붙으면 이 함수만 교체하면 된다.
    """
    along_m = (np.asarray(lon) - trail_lon0) * 111_320.0 * np.cos(np.radians(REF_LAT))
    alt = BASE_ALT_M + ALT_GRADE * along_m
    d, _, _ = nearest_hazard(lat, lon, hz_lat, hz_lon)
    alt = alt - CLIFF_DROP_M * np.exp(-d / CLIFF_DECAY_M)
    return alt


# ══════════════════════════════════════════════════════════
#  ③ 가상 tier: GPS 궤적
# ══════════════════════════════════════════════════════════
def build_track(rng, ctx, archetype, n_min):
    """
    아키타입별 궤적. 지정로 진행 → (이탈·접근) → 체류 → 복귀 → 진행.

    이탈량은 '위험 POI 최근접 목표거리'로부터 역산한다.
      g = (d_trail_min − target) / d_trail_min      (지정로→POI 직선상 이동 비율)
    지정로 자체가 POI 에서 d_trail_min 만큼 떨어져 있으므로, 목표거리가
    d_trail_min 보다 크면 이탈이 필요 없다(g=0) — 조용히 어긋나지 않게 명시.

    반환: lat, lon (길이 n_min)
    """
    tl, tn_ = ctx["trail_lat"], ctx["trail_lon"]
    name, _, target_rng = archetype
    poi_lat, poi_lon = ctx["hz_lat"], ctx["hz_lon"]
    speed = rng.uniform(35.0, 60.0)                  # m/min
    step_idx = speed / TRAIL_STEP_M
    start = rng.uniform(0, max(len(tl) - n_min * step_idx - 2, 1))
    s_idx = np.clip(start + np.arange(n_min) * step_idx, 0, len(tl) - 1)
    base_lat = np.interp(s_idx, np.arange(len(tl)), tl)
    base_lon = np.interp(s_idx, np.arange(len(tn_)), tn_)
    jit = rng.normal(0, 1.8, (n_min, 2)) / 111_320.0

    if name == "on_trail" or target_rng is None:
        return base_lat + jit[:, 0], base_lon + jit[:, 1]

    # 지정로 주행 중 가장 가까워지는 목표 POI
    d0, j0, _ = nearest_hazard(base_lat, base_lon, poi_lat, poi_lon)
    t_close = int(np.argmin(d0))
    hz = int(j0[t_close])
    hlat, hlon = poi_lat[hz], poi_lon[hz]
    d_trail_min = float(d0[t_close])

    target = float(rng.uniform(*target_rng))
    g_peak = float(np.clip((d_trail_min - target) / max(d_trail_min, 1e-6), 0.0, 0.95))
    if g_peak <= 0.0:
        # 지정로가 이미 목표보다 가까움 → 이탈 없이 통과
        return base_lat + jit[:, 0], base_lon + jit[:, 1]

    t1 = max(t_close - int(rng.integers(5, 10)), 1)          # 이탈 시작
    dwell = int(rng.integers(1, 4))                          # 체류(촬영)
    t3 = min(t_close + dwell + int(rng.integers(4, 9)), n_min - 1)   # 복귀 완료

    lat, lon = base_lat.copy(), base_lon.copy()
    for t in range(t1, t3 + 1):
        if t <= t_close:
            f = (t - t1) / max(t_close - t1, 1)
        elif t <= t_close + dwell:
            f = 1.0
        else:
            f = max(0.0, 1.0 - (t - t_close - dwell) / max(t3 - t_close - dwell, 1))
        g = g_peak * float(np.clip(f, 0.0, 1.0))
        lat[t] = base_lat[t] + g * (hlat - base_lat[t])
        lon[t] = base_lon[t] + g * (hlon - base_lon[t])
    return lat + jit[:, 0], lon + jit[:, 1]


# ══════════════════════════════════════════════════════════
#  최대심박 공식
# ══════════════════════════════════════════════════════════
# 정본: Input/F1/features/baseline_reference.py 의 MAX_HR_METHOD.
#   거기서는 연령대 대표나이 기반 테이블(MAX_HR_TANAKA)을 쓰고, 세션 synth 는
#   개인 나이가 있으므로 같은 **공식**을 개별 적용한다. 플래그 이름을 일치시켜
#   두 곳이 어긋나면 눈에 띄게 한다.
# 근거: Fox(220−age)는 고연령에서 max_hr 을 과추정 → hr_ratio_maxhr 상향 →
#   고연령 상시 오경보. 8차에서 F1 기준값을 Tanaka 로 전환했으나 **세션 synth
#   분모는 Fox 로 남아 있었다**(9차 발견). 전환 전 측정: on_trail 세션 F1 오경보율
#   20-39세 0.00% / 40-59세 0.41% / 60-79세 9.84%.
MAX_HR_METHOD = "tanaka"        # "tanaka"(active) | "fox"(비교/롤백)


def max_hr_from_age(age, method=None):
    """개인 나이 → 최대심박. method 미지정 시 MAX_HR_METHOD 를 따른다."""
    m = method or MAX_HR_METHOD
    if m == "tanaka":
        return 208.0 - 0.7 * float(age)      # Tanaka et al. 2001
    if m == "fox":
        return 220.0 - float(age)            # Fox 1971
    raise ValueError(f"알 수 없는 MAX_HR_METHOD: {m}")


def build_biometrics(rng, age, dist_m, off_m, n_min):
    """
    접근 시 생체 반응 (확신도 보조). 위험 접근·이탈에 비례해 심박 상승.
    hr_z_personal 은 노이즈 주입 전 값으로 계산 (기존 F1 파이프라인 원칙 계승).
    """
    rest = 62 + (age - 45) * 0.12
    maxhr = max_hr_from_age(age)
    walk = rest + rng.uniform(28, 42)
    # 접근 자극: 반경 밖에서 0, R_INNER 부근에서 최대
    arouse = np.clip(1.0 - dist_m / 200.0, 0.0, 1.0) ** 1.6
    arouse += np.clip(off_m / 40.0, 0.0, 1.0) * 0.5
    hr_clean = walk + np.arange(n_min) * rng.uniform(0.08, 0.25) + 26.0 * arouse
    hr_clean = np.minimum(hr_clean, maxhr * 0.97)
    # KNHANES 연령대 std 규모(8bpm)로 개인 z 산출 — 노이즈 주입 전 값 기준
    personal_std = 8.0
    hr_z = (hr_clean - walk) / personal_std
    hr = hr_clean + rng.normal(0, 2.2, n_min)        # 측정 노이즈
    return hr, hr_z, maxhr


# ══════════════════════════════════════════════════════════
#  메인
# ══════════════════════════════════════════════════════════
def build_sessions(n_sessions=400, n_min=45, out_csv="out/a1_sessions.csv",
                   data_dir="data", seed=20260804, meta_json=None):
    rng = np.random.default_rng(seed)
    ctx = load_geo_context(data_dir)
    trail_lon0 = float(ctx["trail_lon"][0])

    probs = np.array([a[1] for a in ARCHETYPES], float); probs = probs / probs.sum()
    cols = META + DYN + CTX + F1_EXTRA
    os.makedirs(os.path.dirname(out_csv) or ".", exist_ok=True)

    counts = {a[0]: 0 for a in ARCHETYPES}
    with open(out_csv, "w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=cols); w.writeheader()
        for sid in range(n_sessions):
            arch = ARCHETYPES[int(rng.choice(len(ARCHETYPES), p=probs))]
            counts[arch[0]] += 1
            age = int(rng.integers(20, 80))          # 페르소나 비특정 스윕
            gender = "M" if rng.random() < 0.62 else "F"   # 사고데이터 남성 우위

            lat, lon = build_track(rng, ctx, arch, n_min)
            alt = altitude_field(lat, lon, ctx["hz_lat"], ctx["hz_lon"], trail_lon0)

            # ② 공식 tier — 공간 신호 유도
            dist, hzj, hztype = nearest_hazard(lat, lon, ctx["hz_lat"], ctx["hz_lon"],
                                               ctx["hz_type"])
            off = point_to_polyline_dist_m(lat, lon, ctx["trail_lat"], ctx["trail_lon"])
            slope = slope_deg_from_track(lat, lon, alt)
            appr = approaching_flag_from_dist(dist)
            dens = accident_density(lat, lon, ctx["acc_lat"], ctx["acc_lon"],
                                   radius_m=ACC_RADIUS_M, cap=ACC_DENSITY_CAP)
            agew = float(age_risk_weight(age, ctx["age_risk_table"])[0])

            hr, hr_z, maxhr = build_biometrics(rng, age, dist, off, n_min)
            heat = float(rng.uniform(18, 34))
            spo2 = np.clip(98.0 - 2.4 * np.clip(hr_z / 6.0, 0, 1)
                           + rng.normal(0, 0.6, n_min), 86, 100)
            speed = np.concatenate([[0.0], haversine_m(lat[:-1], lon[:-1],
                                                       lat[1:], lon[1:])])
            steps = np.clip(speed * rng.uniform(1.5, 1.9) + rng.normal(0, 6, n_min),
                            0, None)
            acc_prior = float(np.clip(dens.mean() * 1.2, 0, 1))

            situation = arch[0]
            for t in range(n_min):
                w.writerow({
                    "session_id": sid, "minute_idx": t,
                    "persona_name": f"a1_{sid:04d}", "age": age, "gender": gender,
                    "situation": situation,
                    "user_lat": round(float(lat[t]), 7),
                    "user_lon": round(float(lon[t]), 7),
                    "altitude_m": round(float(alt[t]), 2),
                    "hazard_type": (hztype[t] if hztype is not None else ""),
                    "label_origin": "SCENARIO_VIRTUAL",
                    "a1_param_version": AP.A1_PARAM_VERSION,
                    "dist_to_hazard_m": round(float(dist[t]), 2),
                    "off_trail_dist_m": round(float(off[t]), 2),
                    "slope_deg": round(float(slope[t]), 3),
                    "approaching_flag": float(appr[t]),
                    "accident_density": round(float(dens[t]), 4),
                    "hr_mean_bpm": round(float(hr[t]), 2),
                    "hr_z_personal": round(float(hr_z[t]), 4),
                    "heat_index": round(heat, 2),
                    "age_risk_weight": round(agew, 4),
                    "hr_ratio_maxhr": round(float(min(hr[t] / maxhr, 1.2)), 4),
                    "spo2_min_pct": round(float(spo2[t]), 2),
                    "steps_1min": round(float(steps[t]), 1),
                    "speed_mean_mpm": round(float(speed[t]), 2),
                    "cumulative_min": t,
                    "accident_prior": round(acc_prior, 4),
                })

    meta = {"n_sessions": n_sessions, "n_min": n_min, "seed": seed,
            "archetype_counts": counts,
            "a1_param_version": AP.A1_PARAM_VERSION,
            "a1_profile": AP.A1_PROFILE,
            "anchor_origin": ctx["anchor_origin"],
            "label_origin": "SCENARIO_VIRTUAL",
            "hazard_poi_count": int(len(ctx["hz_lat"])),
            "accident_point_count": int(len(ctx["acc_lat"])),
            "accident_density_cap": ACC_DENSITY_CAP}
    meta_json = meta_json or (os.path.splitext(out_csv)[0] + "_meta.json")
    json.dump(meta, open(meta_json, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    return out_csv, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", type=int, default=400)
    ap.add_argument("--minutes", type=int, default=45)
    ap.add_argument("--out", default="out/a1_sessions.csv")
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--seed", type=int, default=20260804)
    a = ap.parse_args()
    path, meta = build_sessions(a.sessions, a.minutes, a.out, a.data_dir, a.seed)
    print(f"wrote {path}")
    for k, v in meta["anchor_origin"].items():
        mark = "OK " if v.startswith("MEASURED") else "!! "
        print(f"  {mark}{k}: {v}")
    print(f"  archetypes: {meta['archetype_counts']}")


if __name__ == "__main__":
    main()
