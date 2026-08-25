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

  ⚠️ 10차 갱신 — 위험 POI CATE_CD 재검증 완료 (7/10 회의 안건 2).
     원천은 저장소에 이미 있었다(`Input/F1/data_raw/poi_1961.shp`, 539행 청계산).
     회의록이 의심한 두 결함은 **둘 다 사실**이었다: CATE_CD 전량 공백 ·
     dbf XCRD/YCRD 필드명 뒤바뀜. 그래서 코드가 아니라 **이름**으로 뽑고 좌표는
     shp geometry 를 쓴다 → `build_hazard_poi.py` 가 위험 지점 43개를 산출한다.
     낙석·절벽·결빙은 이름 0건이라 **미정박으로 남긴다**(추락방지 시설을 낙석이라
     이름 붙이면 근거 조작이다). 등급은 MEASURED 가 아니라 OUTCOME_PROXY —
     관리주체가 추락 위험으로 판단해 시설을 설치한 지점이라는 대리지표다.
     hazard_poi.json 이 없으면 종전대로 PLACEHOLDER 폴백한다.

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

# ── 심박 baseline 정본 ─────────────────────────────────────
# hr_z_personal·hr_rest·hr_std 의 정본은 F1 파이프라인이 쓰는 그 표다.
# 합성이 자체 상수(rest = 62 + (age-45)*0.12, std = 8.0)를 들고 있으면
# 같은 컬럼 이름으로 다른 것을 재게 된다 — 9차 max_hr(Fox/Tanaka) 와 같은 부류.
_F1_DIR = os.path.abspath(os.path.join(_HERE, "..", "F1"))
if _F1_DIR not in sys.path:
    sys.path.insert(0, _F1_DIR)
from features.baseline_reference import get_baseline as _BASELINE  # noqa: E402

# ── 대체 정박점 (실측 파일 부재 시) ────────────────────────
# [10차 통합] 산별 파라미터를 mountain_registry 에서 가져온다. 종전에는 청계산
# 좌표가 이 파일 모듈 상수로 하드코딩돼 있어서 "어떤 산으로 학습셋을 만들었는지"
# 가 코드를 읽어야만 드러났다. 박사님 지시("1차적으로 북한산으로 전환")를 상수
# 교체가 아니라 **레지스트리 조회**로 처리해 대상 산이 메타에 남게 한다.
#   대상 산 지정:  SAFE_TARGET_MOUNTAIN=청계산 python scenario_synth.py ...
#
# ⚠️ 위험 POI 파일이 있는 산과 대상 산이 다르면 **혼합 프레임**이 된다
#    (예: 북한산 고도·경사에 청계산 POI 좌표). A5 에서 고친 것과 같은 부류의
#    불일치이므로, 검증 [13] 이 두 산이 다를 때 실패한다.
#    청계산 POI(poi_1961)만 저장소에 있는 동안은 SAFE_TARGET_MOUNTAIN=청계산 이
#    정합적이다. 북한산 POI(poi_1787)가 오면 기본값(북한산)이 그대로 맞다.
import mountain_registry as _MR

_MT = _MR.get_mountain()
TARGET_MOUNTAIN = _MT.name
REF_LAT, REF_LON = _MT.ref_lat, _MT.ref_lon
TRAIL_LEN_M = _MT.trail_len_m
TRAIL_STEP_M = 50.0
# 사고점이 지정로에서 이보다 멀면 '같은 산' 이라고 보지 않는다.
# 산 하나의 등산 구역이 대략 이 규모다(북한산 사고점 경계상자 약 16 x 9 km).
ACC_FRAME_MAX_M = 5000.0
ACC_FRAME_MIN_RATIO = 0.30   # 이 비율 미만이면 프레임이 어긋난 것으로 본다
BASE_ALT_M = _MT.base_alt_m
ALT_GRADE = _MT.alt_grade   # 능선 평균 종단경사 — 대체 프레임 전용(레지스트리 유래)
# 실좌표 정박 세션의 능선 기복 파장. [PROJECT_DERIVED] 국내 능선 봉우리 간격
# 500~1,000m 의 중앙값. 실측인 것은 **국소 경사 진폭**이고 파장은 구조 선택이다.
# 파장을 바꾸면 진폭이 비례해 바뀌지만 국소 경사(판정에 들어가는 값)는 불변이다.
# ══ [14차] 파장을 국내 일반론에서 고르지 않고 **그 산을 잰다** ══
#   재료가 이미 있었다 — trail_network.json 의 실측 GPX 고도(북한산 755점 100%).
#   build_relief_wave.py 가 재서 data_*/relief_wave.json 에 넣고, 여기서 읽는다.
#   파일이 없으면 종전 값으로 폴백하고 **폴백이라고 말한다.**
#   ⚠️ 값을 코드에 박지 않는다 — 산마다 다르고, 박으면 다른 산에서 거짓말이 된다.
RELIEF_WAVE_V0_PROJECT_DERIVED_M = 800.0   # 종전 값 — 국내 일반론. 폴백·롤백용
RELIEF_WAVE_M = RELIEF_WAVE_V0_PROJECT_DERIVED_M   # load_geo_context 가 갱신한다
# 기복 진폭 이득. 사인 기복의 **평균** 경사는 정점 경사의 2/π 배이고, 궤적이 능선을
# 사선으로 지나 종단 진행률이 1 미만이라 진폭을 실측 경사의 tan 으로 그냥 두면
# 실현 경사가 실측보다 완만해진다(중위 11.6° vs 실측 19.5°).
# → 실현 **중위**가 실측 중위(19.5°)에 맞도록 이득을 역산한다.
#
# [10차 검토 반영] 종전 1.72 는 **단일 (시드, 세션수) 에 맞춘 값**이었다.
#   2시드 × 3크기 격자로 다시 재서 평균을 1.0 에 맞췄다:
#     G=1.55  6점 평균 0.992 · 범위 0.914~1.151 · 800세션 0.999/1.000  ← 채택
#     G=1.60  6점 평균 1.022 · 범위 0.943~1.184
#     G=1.72  400세션 1.009~1.063 (종전 값 — 계통적으로 높다)
#   200세션에서 비가 1.15 까지 뜨는 것은 이득 문제가 아니라 **표본 변동**이다
#   (A5 세션 22개로 439 클러스터를 뽑으므로 덩어리진다). 아래 테스트는 세션 수를
#   함께 출력해 작은 표본에서의 이탈을 이득 오류로 오독하지 않게 한다.
#
# ⚠️ 이득은 **중위 하나만** 맞춘다. 실현 p95 는 38~44° 로 실측 p95(32.9°)보다 높다 —
#    사인은 실제 지형과 경사 분포의 **모양**이 다르다. 중위 일치를 분포 일치로
#    읽지 말 것. 모양까지 맞추려면 실측 DEM 이 필요하다.
RELIEF_SLOPE_GAIN = 1.55
# 설계 상한 2종 (10차 검토 반영 — 이득이 실측 봉투를 넘던 경로를 막는다)
#   ① 국소 경사 상한: 이득은 tan 에 곱해지므로 설계 정점이 atan(GAIN·tan(slope)) 다.
#      이득 1.72 에서 439 클러스터 중 12개가 실측 최대 50.5° 를 넘어 최대 64.4° 까지
#      갔다 — **재현하겠다고 한 분포보다 급한 지형을 만들고 있었다.**
#   ② 고도 하한: amp = tan(slope)·GAIN·L/2π 가 최대 265m 까지 커져서, 저고도
#      클러스터(설악산 elev 46m 등) 10개는 최저 고도가 음수(-34.6m)가 될 수 있었다.
RELIEF_SLOPE_MAX_DEG = 50.5   # 439 클러스터 실측 최대 경사
RELIEF_MIN_ALT_M = 10.0       # 능선 최저 고도 하한 (해수면 아래 방지)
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

# ── 프레임 정박 상수 (10차 — 실측 위험 POI) ────────────────
# 합성 프레임의 캘리브레이션은 "지정로가 위험 POI 로부터 66m 옆을 지난다" 였다.
# 회의록 T3(지정로 이탈 40m + 잔여 25m ≈ 65m)에서 나온 값이고, A1 프로필이
# [CONFIRMED] 로 승인된 근거의 일부다. 실측 POI 로 바꿀 때 **이 거리를 보존**해야
# 승인 근거가 유지된다 → 좌표를 덮어쓰지 않고 지정로를 실측 지점으로 평행이동한다.
CAL_TRAIL_FRAC = 0.38     # 캘리브 위험 POI 가 놓였던 지정로 위치(진행률)
CAL_OFFSET_M = 66.0       # 지정로 ↔ 위험 POI 측면 거리
# 정박 수용 대역. 하한이 결정적이다 — build_track 은 이탈량을
#   g = (d_trail_min − target) / d_trail_min
# 로 역산하므로 d_trail_min 이 목표거리보다 커야 한다. A1 목표 상한은
# viewpoint_peek 의 52m(scenario_synth.ARCHETYPES)이므로 55m 를 하한으로 둔다.
# 상한 90m 는 캘리브 66m 에서 크게 벗어나지 않게 묶는 것이다.
ANCHOR_BAND_M = (55.0, 90.0)
# A1 세션 창 안에서 위험점이 놓이는 위치비율 대역. 접근(t1 = t_close − 5~10분) →
# 체류 → 복귀(t3 = t_close + 5~12분) 가 창 안에 들어가야 하므로 양끝을 비운다.
# 고정값(0.55)이면 A1 접근 분이 한 대역에 몰려 minute_idx 가 라벨을 예측한다.
HZ_PLACE_FRAC = (0.25, 0.80)


def _apply_mountain(spec):
    """모듈 산 파라미터를 레지스트리 항목으로 교체한다.

    지정로·고도장이 이 상수들을 읽으므로, 대상 산이 바뀌면 좌표뿐 아니라
    길이·기저고도·종단경사가 함께 따라와야 프레임이 한 산으로 일관된다.
    """
    global TARGET_MOUNTAIN, REF_LAT, REF_LON, TRAIL_LEN_M, BASE_ALT_M, ALT_GRADE
    TARGET_MOUNTAIN = spec.name
    REF_LAT, REF_LON = spec.ref_lat, spec.ref_lon
    TRAIL_LEN_M = spec.trail_len_m
    BASE_ALT_M = spec.base_alt_m
    ALT_GRADE = spec.alt_grade


def _resolve_mountain_from_hazard(data_dir):
    """위험 POI 가 **어느 산 것인지 먼저 읽고** 모듈 산 파라미터를 맞춘다.

    🔴 이 함수는 지정로 생성보다 **먼저** 불려야 한다.

    종전에는 대체 지정로를 레지스트리 기본 산(북한산) 좌표로 만든 뒤,
    아래에서 위험 POI 산(청계산)으로 갈아탔다. 그래서 **첫 호출만**
    '북한산 지정로 + 청계산 POI' 라는 혼합 프레임이 나왔다 — 2회째부터는
    전역이 이미 바뀌어 정상이 된다. CLI 는 항상 1회 호출이므로 지금까지의
    학습셋 전량이 그 혼합 프레임 경로에서 나왔다.

    실측 영향 (400세션, seed 20260804):
      accident_density 가 0 인 분   53.07% → 26.62%
      descent_dist_m 중위          2,972m → 1,960m
      expected_descent_min 중위     62.6분 → 41.8분  (F3 는 READY)
      altitude_m 중위               658m  →   569m

    혼합 프레임을 막으려고 넣은 코드가 순서 때문에 혼합 프레임을 만든 것이다.
    10차에 잡은 'A5 궤적만 옮기고 지정로는 안 옮김' 과 같은 유형.

    판정 기준은 **레지스트리 기본값**이다. 현재 전역 TARGET_MOUNTAIN 을 보면
    이 함수 자신이 바꾼 값을 다시 읽어 2회째부터 전환 기록이 사라진다.

    반환: 전환 기록 dict / 미등록 산이면 {"mismatch": [...]} / 전환 없으면 None
    """
    p = os.path.join(data_dir, "hazard_poi.json")
    if not os.path.exists(p):
        return None
    try:
        hp = json.load(open(p, encoding="utf-8"))
    except Exception:
        return None
    names = sorted({str(h.get("mountain", "")) for h in hp if h.get("mountain")})
    base = _MR.get_mountain().name          # 레지스트리 기본 (전역 아님)
    if not names or base in names:
        return None
    for cand in names:
        try:
            spec = _MR.get_mountain(cand)
        except Exception:
            continue
        _apply_mountain(spec)
        return {"from": base, "to": spec.name,
                "reason": "위험 POI 가 있는 산으로 전환(혼합 프레임 방지)"}
    return {"mismatch": names}


def canonical_cluster_order(clusters):
    """사고 클러스터를 **파일 순서와 무관한 정규 순서**로 세운다.

    `sample_cluster_attrs` 가 cl_joint 를 **인덱스로** 뽑는다. 그래서 joint 439개의
    순서가 그대로 학습셋의 A5 속성이 된다 — 11차에 joint 만 셔플했더니
    all_sessions.csv md5 가 갈렸다(내용은 한 글자도 안 바뀌었는데).

    cl_geo 는 cl_joint 와 **같은 인덱스**를 유지해야 속성-위치 결합이 보존되므로
    두 목록은 반드시 이 함수가 세운 하나의 순서에서 함께 만들어야 한다.
    """
    def key(c):
        return (round(float(c.get("center_lat", 0.0) or 0.0), 7),
                round(float(c.get("center_lon", 0.0) or 0.0), 7),
                round(float(c.get("density", 0.0) or 0.0), 6),
                round(float(c.get("severity", 0.0) or 0.0), 6),
                str(c.get("mountain", "")))
    return sorted(clusters, key=key)


def canonical_poi_order(points):
    """위험 POI 를 **파일 순서와 무관한 정규 순서**로 세운다.

    왜 필요한가 (11차 실측)
      두 환경의 hazard_poi.json 이 내용 지문(위경도 7자리·순서 무시)까지 같은데
      학습셋이 갈렸다 — 컨테이너 21,443행 / 작업 PC 21,415행.
      결함 주입으로 원인을 좁혔다.

        POI 순서만 역순      → all_sessions.csv md5 **바뀜**
        표기만 재직렬화       → 안 바뀜
        좌표 7자리 반올림     → 안 바뀜

      순서를 타는 자리는 사고점 폴백이다.

        near_lat = np.repeat(hz_lat, 18) + rng.normal(0, ..., 18 * nh)

      난수열을 한 번 뽑아 POI 에 **위치로** 짝지운다. 순서가 바뀌면 각 POI 가
      다른 흔들림을 받고, 사고점 구름이 통째로 달라지고, accident_density 가
      전 세션에서 흔들린다. 두 환경 모두 anchor_fallback 에 'accident' 가 있어
      둘 다 이 경로를 탄다.

    왜 난수 짝짓기를 고치지 않고 순서를 고정하는가
      난수 소비 순서를 건드리면 그 뒤의 모든 draw 가 밀려 A1 세션의 생체·일몰
      실현값까지 바뀐다(9차 A5 사고와 같은 유형). 그리고 애초에 **모델이 JSON
      줄 순서에 의존할 이유가 없다.** 근거 없는 의존을 없애는 쪽이 맞다.

    정렬 키는 좌표를 1cm(7자리)로 끊어 잡는다 — 부동소수점 끝자리가 순서를
    흔들면 정규화한 의미가 없다. 좌표가 같은 점은 종류·증거·이름으로 가른다.
    """
    def key(h):
        return (round(float(h.get("lat", 0.0)), 7),
                round(float(h.get("lon", 0.0)), 7),
                str(h.get("hazard_type", "")),
                str(h.get("evidence", "")),
                str(h.get("poi_name", "")))
    return sorted(points, key=key)


def _hazard_trail_indices(trail_lat, trail_lon, hz_lat, hz_lon, max_m=250.0):
    """지정로에서 max_m 안에 위험점이 있는 지정로 인덱스 목록(중복 제거·정렬)."""
    out = set()
    for m in range(len(hz_lat)):
        d = haversine_m(np.full(len(trail_lat), hz_lat[m]),
                        np.full(len(trail_lon), hz_lon[m]), trail_lat, trail_lon)
        if float(d.min()) <= max_m:
            out.add(int(np.argmin(d)))
    return sorted(out)


def anchor_trail_to_hazard(trail_lat, trail_lon, hz_lat, hz_lon, hz_evidence=None):
    """지정로를 **실측 위험 POI** 기준으로 평행이동한다 (10차 신설).

    왜 좌표를 덮어쓰지 않는가
      실측 43점을 그냥 넣으면 합성 지정로가 그 위험 지점들과 아무 관계 없는 곳에
      놓인다. 실제로 앵커 후보 43개 중 29개는 다른 실측 위험점이 지정로 1~10m 옆에
      붙어 `d_trail_min < target` 이 되고, 그러면 build_track 이 이탈을 만들지 못해
      **A1 아키타입이 조용히 침묵한다**(build_track docstring 의 g_peak<=0 경로).
      7월에 viewpoint_peek 32세션 전량이 목표 이탈에 실패한 것과 같은 사고다.

    무엇을 고르는가 (결정적 — rng 없음)
      ① 캘리브 위치(진행률 0.38 · 측면 66m)를 실측 점 k 로 옮기는 평행이동을 만들고
      ② 그때 **모든** 실측 위험점 ↔ 지정로 최소거리가 ANCHOR_BAND_M 안인지 본다
         (= 옮긴 그 점이 여전히 최근접이라는 뜻. 캘리브 기하가 보존된다)
      ③ **명시 위험 표기(EXPLICIT)를 먼저** 택하고, 그 안에서 250m 안 위험점이
         가장 많은 것, 동수면 좌표 순으로 확정한다.

    ⚠️ [10차 검토 반영] 종전 키는 `(250m 내 개수, 좌표)` 뿐이어서 docstring 이
       약속한 EXPLICIT 우선이 **구현되어 있지 않았다.** 그 결과 밀도가 가장 높은
       `펜스` 가 뽑히고, 명시 위험 표기 5점(`위험지`·`위험지역`)이 전부 420m 밖으로
       밀려나 **A1 라벨 전량이 PROXY 시설로만 생성됐다.** 증거 등급이 앵커 주장의
       핵심이므로 EXPLICIT 를 1순위로 올린다(그 대가로 근처 위험점 수는 줄어든다 —
       시간적 다양성은 build_track 의 배치 지점 분산으로 따로 확보한다).

    반환: (이동된 trail_lat, trail_lon, 선정 정보 dict)
    """
    i0 = int(len(trail_lat) * CAL_TRAIL_FRAC)
    cal_lat = trail_lat[i0] - CAL_OFFSET_M / 111_320.0
    cal_lon = trail_lon[i0]
    lo_b, hi_b = ANCHOR_BAND_M
    best = None
    for k in range(len(hz_lat)):
        t_lat = trail_lat + (hz_lat[k] - cal_lat)
        t_lon = trail_lon + (hz_lon[k] - cal_lon)
        d = np.array([point_to_polyline_dist_m(np.array([hz_lat[m]]),
                                               np.array([hz_lon[m]]),
                                               t_lat, t_lon)[0]
                      for m in range(len(hz_lat))])
        # ⚠️ d.min() 만 보면 안 된다. docstring 이 주장하는 것은 "**옮긴 그 점 k** 가
        #    여전히 최근접" 인데, 다른 POI 가 60m 에 있고 k 가 200m 에 있어도
        #    d.min() 은 대역 안이라 통과한다 → 캘리브 66m 주장이 조용히 깨진다
        #    (10차 검토 지적). k 가 최근접인지와 그 거리가 대역 안인지를 함께 본다.
        if int(np.argmin(d)) != k:
            continue
        if not (lo_b <= d[k] <= hi_b):
            continue
        explicit = 1 if (hz_evidence and str(hz_evidence[k]) == "EXPLICIT") else 0
        key = (explicit, int((d <= 250.0).sum()),
               -float(hz_lat[k]), -float(hz_lon[k]))
        if best is None or key > best[0]:
            best = (key, k, t_lat, t_lon, d)
    if best is None:
        return trail_lat, trail_lon, None       # 호출부가 캘리브 프레임을 유지한다
    _, k, t_lat, t_lon, d = best
    return t_lat, t_lon, {
        "anchor_idx": int(k),
        "anchor_evidence": (str(hz_evidence[k]) if hz_evidence else "UNKNOWN"),
        "anchor_lat": round(float(hz_lat[k]), 6),
        "anchor_lon": round(float(hz_lon[k]), 6),
        "d_trail_min_m": round(float(d.min()), 1),
        "n_within_250m": int((d <= 250.0).sum()),
        "n_total": int(len(hz_lat)),
        "nearest_m": [round(float(x), 1) for x in np.sort(d)[:8]],
    }


def load_geo_context(data_dir="data"):
    ctx = {"anchor_origin": {}}

    # ── 대상 산 선결정 — 지정로 생성보다 먼저 (사유는 헬퍼 docstring) ──
    _mt_switch = _resolve_mountain_from_hazard(data_dir)

    # 등산로 폴리라인
    p = os.path.join(data_dir, "trail_network.json")
    if os.path.exists(p):
        tn = json.load(open(p, encoding="utf-8"))
        ctx["trail_lat"] = np.array(tn["lat"], float)
        ctx["trail_lon"] = np.array(tn["lon"], float)
        ctx["anchor_origin"]["trail"] = (
            str(tn.get("anchor_origin")) if tn.get("anchor_origin")
            else "MEASURED:trail_network.json")
        # 하산거리 기준점 — 실측 들머리까지의 거리 배열(있으면).
        # ⚠️ 없으면 싣지 않는다. 그래야 상류가 '가정 경로' 임을 알고 등급을 낮춘다.
        if tn.get("exit_dist_m"):
            ctx["trail_exit_dist"] = np.array(tn["exit_dist_m"], float)
            ctx["anchor_origin"]["descent_ref"] = str(
                tn.get("exit_dist_origin") or "MEASURED:exit_dist_m")
        else:
            ctx["anchor_origin"]["descent_ref"] = (
                "PLACEHOLDER:폴리라인 index 0 을 들머리로 가정 "
                "(trail_network.json 에 exit_dist_m 이 없다)")
    else:
        n = int(TRAIL_LEN_M / TRAIL_STEP_M) + 1
        s = np.arange(n) * TRAIL_STEP_M
        # 완만한 사행(S자) 능선 — 직선 폴리라인이면 수직거리가 비현실적으로 단조
        lat = REF_LAT + (60.0 * np.sin(s / 420.0)) / 111_320.0
        lon = REF_LON + s / (111_320.0 * np.cos(np.radians(REF_LAT)))
        ctx["trail_lat"], ctx["trail_lon"] = lat, lon
        ctx["anchor_origin"]["trail"] = "PLACEHOLDER:generated_ridge_polyline"
        ctx["anchor_origin"]["descent_ref"] = (
            "PLACEHOLDER:생성 능선 index 0 을 들머리로 가정")

    # ── 폴리라인의 실제 점 간격 ─────────────────────────────
    # ⚠️ [11차] build_track 은 speed(m/분) ÷ TRAIL_STEP_M 으로 '분당 인덱스'를
    #    구한다. 상수 50m 는 **합성 능선을 그 간격으로 만들었기 때문에** 맞았다.
    #    실측 trail_network.json 을 넣으면 간격이 다르다(공식 GPX 실측 12m).
    #    상수를 그대로 쓰면 45분 세션이 4배 짧게 걷고, 거리·속도·잔여거리
    #    신호가 전부 그만큼 틀어진다 — 정박점을 실측으로 올릴수록 더 틀리는
    #    상태였다. **적혀 있는 값을 쓰지 말고 폴리라인에서 잰다.**
    _tl, _tn = ctx["trail_lat"], ctx["trail_lon"]
    if len(_tl) > 1:
        _d = haversine_m(_tl[:-1], _tn[:-1], _tl[1:], _tn[1:])
        _d = _d[np.isfinite(_d) & (_d > 0)]
        ctx["trail_step_m"] = float(np.median(_d)) if len(_d) else TRAIL_STEP_M
    else:
        ctx["trail_step_m"] = TRAIL_STEP_M

    # 위험 POI
    p = os.path.join(data_dir, "hazard_poi.json")
    if os.path.exists(p):
        hp = json.load(open(p, encoding="utf-8"))
        hp = canonical_poi_order(hp)
        ctx["hz_lat"] = np.array([h["lat"] for h in hp], float)
        ctx["hz_lon"] = np.array([h["lon"] for h in hp], float)
        ctx["hz_type"] = [h.get("hazard_type", "cliff") for h in hp]
        ctx["hz_evidence"] = [str(h.get("evidence", "PROXY")) for h in hp]
        # POI 가 어느 산 것인지 기록 — 대상 산과 다르면 혼합 프레임이다.
        _hm = {str(h.get("mountain", "")) for h in hp if h.get("mountain")}
        ctx["hz_mountain"] = sorted(_hm)
        ctx["target_mountain"] = TARGET_MOUNTAIN
        # **데이터가 이긴다.** 대상 산의 POI 가 없는데 다른 산 POI 로 좌표를
        # 정박하면 '북한산 고도에 청계산 좌표' 라는 혼합 프레임이 된다.
        # 전환 자체는 위 _resolve_mountain_from_hazard 가 **지정로 생성 전에**
        # 끝냈다(여기서 하면 지정로가 이미 옛 산 좌표로 만들어진 뒤다).
        # 여기서는 그 결과를 메타에 기록만 한다.
        if _mt_switch and "to" in _mt_switch:
            ctx["target_mountain"] = _mt_switch["to"]
            ctx["mountain_override"] = dict(_mt_switch)
            ctx["anchor_origin"]["mountain"] = (
                f"MEASURED:위험 POI 유래 대상 산 {_mt_switch['to']} "
                f"(레지스트리 기본 {_mt_switch['from']} 를 데이터가 재정의)")
        elif _mt_switch and "mismatch" in _mt_switch:
            ctx["anchor_origin"]["mountain_mismatch"] = (
                f"PLACEHOLDER:대상 산 {TARGET_MOUNTAIN} ≠ 위험 POI 산 "
                f"{_mt_switch['mismatch']} 이고 POI 산이 레지스트리에 없다 — 혼합 프레임")
        # ⚠️ 종전에는 파일이 있기만 하면 무조건 "MEASURED" 라고 적었다. 그런데
        #    hazard_poi.json 의 생산자가 둘이다 —
        #      build_hazard_poi.py      : 청계산 shapefile · CATE_CD 공백 → 이름 대리
        #                                 (EXPLICIT 5 + PROXY 23 + WEAK_PROXY 15)
        #      build_anchor_poi_db.py   : safe_db pois.cate_cd 실측 코드 (전량 EXPLICIT)
        #    대리 43점을 싣고도 meta 가 MEASURED 라고 말하면, 10차에 잡은
        #    '앵커 파일이 없어도 meta 가 MEASURED 라고 말한다' 와 같은 거짓말이다.
        #    **파일 안의 evidence 분포에서 등급을 유도한다.**
        _ev = [str(e).upper() for e in ctx["hz_evidence"]]
        _n_proxy = sum(1 for e in _ev if "PROXY" in e)
        if _ev and _n_proxy == 0:
            ctx["anchor_origin"]["hazard_poi"] = (
                f"MEASURED:hazard_poi.json ({len(_ev)}점 전량 EXPLICIT — "
                f"cate_cd 실측 코드)")
        else:
            ctx["anchor_origin"]["hazard_poi"] = (
                f"OUTCOME_PROXY:hazard_poi.json ({len(_ev)}점 중 대리 {_n_proxy}점 — "
                f"이름 기반 추정 포함)")
        # 지정로가 합성(대체)일 때만 옮긴다. 실측 trail_network.json 이 있으면
        # 그건 실제 등산로이므로 움직이면 안 된다 — 둘 다 실측이면 관계도 실측이다.
        if str(ctx["anchor_origin"]["trail"]).startswith("PLACEHOLDER"):
            t_lat, t_lon, pick = anchor_trail_to_hazard(
                ctx["trail_lat"], ctx["trail_lon"], ctx["hz_lat"], ctx["hz_lon"],
                hz_evidence=ctx["hz_evidence"])
            if pick is not None:
                ctx["trail_lat"], ctx["trail_lon"] = t_lat, t_lon
                ctx["hazard_anchor"] = pick
                # A1 아키타입 세션을 **위험 구간에** 놓기 위한 지정로 인덱스.
                # 실측 POI 는 한 구간에 뭉쳐 있어서(43점 중 250m 내 7점) 세션 시작을
                # 균등 추첨하면 위험점이 2km 밖인 세션이 나오고, build_track 의 이탈
                # 역산이 g=0.95 에 걸려 **568m 이탈**이라는 비현실 궤적을 만든다.
                # (캘리브 프레임은 위험점 2개가 지정로 전 구간에 퍼져 있어 최대 54m)
                # F3 가 목표 margin 에서 입산시각을 역산하고 A5 가 세션을 클러스터에
                # 배치한 것과 같은 처리 — '그 시나리오가 성립하는 자리'에 놓는다.
                ctx["anchor_origin"]["trail"] = (
                    "PLACEHOLDER:generated_ridge_polyline + 실측 위험 POI 정박 "
                    f"({pick['anchor_lat']},{pick['anchor_lon']} 로부터 "
                    f"{pick['d_trail_min_m']}m — 캘리브 {CAL_OFFSET_M:.0f}m 보존)")
            else:
                # 수용 대역을 만족하는 앵커가 없다 → 조용히 넘기지 않고 알린다.
                ctx["anchor_origin"]["hazard_poi"] += (
                    f" ⚠️ 정박 실패(수용 대역 {ANCHOR_BAND_M} 밖) — 캘리브 프레임 유지")

        # ── A1 세션을 위험 구간에 놓기 위한 지정로 인덱스 ──────────
        # ⚠️ [11차] 종전에는 이 계산이 **PLACEHOLDER 분기 안에만** 있었다.
        #    실측 trail_network.json 을 넣는 순간 hz_trail_idx 가 None 이 되고,
        #    build_track 이 A1 세션을 균등 추첨으로 놓는다 → 위험점이 2km 밖인
        #    세션이 생기고 이탈 역산이 g=0.95 에 걸려 **A1 아키타입이 조용히
        #    침묵한다**(anchor_trail_to_hazard docstring 이 경고하는 그 사고).
        #    즉 '정박점을 실측으로 올리면 시나리오가 죽는' 상태였다.
        #    지정로가 합성이든 실측이든 이 인덱스는 필요하다 — 밖으로 뺀다.
        ctx["hz_trail_idx"] = _hazard_trail_indices(
            ctx["trail_lat"], ctx["trail_lon"],
            ctx["hz_lat"], ctx["hz_lon"], max_m=250.0)
        if not ctx["hz_trail_idx"]:
            # 위험점이 지정로 250m 안에 하나도 없다 → A1 은 성립하지 않는다.
            # **조용히 넘기지 않는다.** 이 문구가 앵커 게이트에 걸려 A1 이
            # ready 에서 내려간다(신호는 나오지만 근거가 없는 상태를 숨기지 않는다).
            ctx["anchor_origin"]["hazard_poi"] = (
                "PLACEHOLDER:위험 POI 가 지정로 250m 안에 0점 — A1 접근 구간이 "
                "없다(대상 산과 등산로 노선이 어긋났을 수 있다). 종전 등급: "
                + str(ctx["anchor_origin"].get("hazard_poi")))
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
        # ── 프레임 일치 검사 ────────────────────────────────
        # ⚠️ [11차] 파일이 있다는 것과 **그 산의** 사고라는 것은 다르다.
        #    다른 산의 사고점을 실으면 지정로에서 수십 km 떨어지고
        #    accident_density 가 전 구간 0 이 된다 — 그런데 종전에는 등급을
        #    그대로 MEASURED 라고 말했다(북한산 사고점 + 청계산 지정로 실측:
        #    최근접 중위 29km · 밀도 상한 붕괴).
        #    "모른다" 를 "실측" 이라고 말하는 상태다. 재서 말한다.
        _n_near = 0
        if len(ctx["acc_lat"]):
            _tl, _tn = ctx["trail_lat"], ctx["trail_lon"]
            _step = max(1, len(ctx["acc_lat"]) // 400)      # 표본으로 충분하다
            for _i in range(0, len(ctx["acc_lat"]), _step):
                _d = haversine_m(np.full(len(_tl), ctx["acc_lat"][_i]),
                                 np.full(len(_tn), ctx["acc_lon"][_i]), _tl, _tn)
                if float(np.min(_d)) <= ACC_FRAME_MAX_M:
                    _n_near += 1
            _n_chk = len(range(0, len(ctx["acc_lat"]), _step))
            _ratio = _n_near / max(_n_chk, 1)
            ctx["accident_frame_near_ratio"] = round(_ratio, 4)
            if _ratio < ACC_FRAME_MIN_RATIO:
                ctx["anchor_origin"]["accident"] = (
                    f"PLACEHOLDER:프레임 불일치 — 사고점의 {100*_ratio:.1f}% 만 "
                    f"지정로 {ACC_FRAME_MAX_M/1000:.0f}km 안에 있다 "
                    f"(다른 산의 사고점일 수 있다). accident_density 가 전 구간 "
                    f"0 에 가까워진다.")
    else:
        rng = np.random.default_rng(20260804)
        # 위험 POI 주변 집중 + 능선 전반 산포 (실족·추락 상시 다발)
        nh = len(ctx["hz_lat"])
        # ⚠️ 경도 성분은 cos(lat) 보정이 필요하다. 종전에는 두 성분 모두 111_320 으로
        #    나눠서 **동서 방향 σ 가 20.6% 압축**됐다(37.4°에서 55m → 43.7m,
        #    260m → 206m). 점군이 원이 아니라 축비 0.794 타원이 되고, 그러면
        #    accident_density(반경 200m 원형 계수)가 **접근 방향에 따라 달라진다** —
        #    동서로 접근하면 점이 더 촘촘해 밀도가 높게 나온다.
        #    감사가 "111_320 이 위도축에 그대로" 로 지적한 결함 부류의 마지막 잔여분이다.
        _cl = float(np.cos(np.radians(float(np.mean(ctx["trail_lat"])))))
        _dlon = 111_320.0 * max(_cl, 1e-6)
        near_lat = np.repeat(ctx["hz_lat"], 18) + rng.normal(0, 55 / 111_320.0, 18 * nh)
        near_lon = np.repeat(ctx["hz_lon"], 18) + rng.normal(0, 55 / _dlon, 18 * nh)
        k = 30
        j = rng.integers(0, len(ctx["trail_lat"]), k)
        far_lat = ctx["trail_lat"][j] + rng.normal(0, 260 / 111_320.0, k)
        far_lon = ctx["trail_lon"][j] + rng.normal(0, 260 / _dlon, k)
        ctx["acc_lat"] = np.concatenate([near_lat, far_lat])
        ctx["acc_lon"] = np.concatenate([near_lon, far_lon])
        ctx["anchor_origin"]["accident"] = \
            "PLACEHOLDER:hazard_clustered (사고데이터 33,053행 좌표 로딩 대기)"

    # ── accident_density 정규화 상한 유도 (10차 검토 반영) ──
    # 상수(18.0)는 위험 POI 2개 시절 값이다. POI 가 43개로 늘면 사고점이 66 → 804 로
    # 늘어 원시 밀도 p99 가 89 까지 올라가고, 상수를 두면 17% 의 분이 1.0 에 포화해
    # 축이 구별력을 잃는다. 지정로 위에서 실제 원시 밀도를 재 p99 를 상한으로 쓴다.
    #   p99 를 쓰는 이유: 최대값은 단일 지점에 끌려가고, p95 는 상위 대역을 뭉갠다.
    #   accident_cluster.density_norm_params 가 log1p 상한을 p99 로 잡은 것과 같은 규약.
    _al, _ao = ctx["acc_lat"], ctx["acc_lon"]
    if len(_al):
        _cnt = np.array([
            int((haversine_m(np.full(len(_al), float(la)), np.full(len(_ao), float(lo)),
                             _al, _ao) <= ACC_RADIUS_M).sum())
            for la, lo in zip(ctx["trail_lat"], ctx["trail_lon"])], float)
        ctx["acc_density_cap"] = float(max(np.percentile(_cnt, 99), 1.0))
    else:
        ctx["acc_density_cap"] = float(ACC_DENSITY_CAP)

    # 사고 클러스터 (A5) — 실측 439 클러스터의 (density, severity) 결합 분포만 보관한다.
    #   좌표는 여기서 고정하지 않고 **세션마다** 궤적 기준으로 배치한다(place_session_cluster).
    #   ⚠️ 실좌표를 쓰지 않는 이유: 사고데이터는 전국 고산 좌표계이고 세션은 청계산
    #      좌표계다. 실좌표 매핑은 별건 결정 사항이다.
    p = os.path.join(data_dir, "accident_cluster_anchor.json")
    if os.path.exists(p):
        anc = json.load(open(p, encoding="utf-8"))
        # ⚠️ 파일 순서와 무관한 정규 순서로 세운다 — 아래 sample_cluster_attrs 가
        #    인덱스로 뽑기 때문에 joint 439개의 순서가 곧 학습셋을 바꾼다.
        #    (11차 실측: joint 만 셔플해도 all_sessions.csv md5 가 갈린다)
        _joint = canonical_cluster_order(anc["joint"])
        ctx["cl_joint"] = [(float(j["density"]), float(j["severity"])) for j in _joint]
        # 10차: 실좌표 매핑용. cl_joint 와 **같은 인덱스**를 유지해 속성-위치 결합을 보존한다.
        ctx["cl_geo"] = [(float(j.get("center_lat", float("nan"))),
                          float(j.get("center_lon", float("nan"))),
                          float(j.get("elev_mean", float("nan"))),
                          float(j.get("slope_mean_deg", float("nan"))),
                          str(j.get("mountain", ""))) for j in _joint]
        # '다발 지역' 정의용 임계 — 실측 밀도 상위 10%. 점수·컷오프에서 역산한 값이 아니다.
        ctx["cl_density_p90"] = float(np.percentile(
            [d for d, _ in ctx["cl_joint"]], CLUSTER_CORE_PCTL))
        ctx["anchor_origin"]["accident_cluster"] = anc["anchor_origin"]
    else:
        ctx["cl_joint"] = None
        ctx["cl_geo"] = None
        ctx["cl_density_p90"] = None
        ctx["anchor_origin"]["accident_cluster"] = (
            "PLACEHOLDER:missing accident_cluster_anchor.json "
            "(accident_cluster.py 선행 실행 필요)")

    # 능선 기복 파장 — 그 산의 고도 프로파일에서 잰 값
    p = os.path.join(data_dir, "relief_wave.json")
    if os.path.exists(p):
        try:
            _rw = json.load(open(p, encoding="utf-8"))
            _w = float(_rw["relief_wave_m"])
            if _w <= 0:
                raise ValueError(f"파장이 0 이하다: {_w}")
            ctx["relief_wave_m"] = _w
            ctx["anchor_origin"]["relief_wave"] = str(_rw.get("anchor_origin") or "")
        except (KeyError, ValueError, TypeError) as e:
            raise ValueError(f"relief_wave.json 을 읽을 수 없다: {p} ({e})")
    else:
        ctx["relief_wave_m"] = RELIEF_WAVE_V0_PROJECT_DERIVED_M
        ctx["anchor_origin"]["relief_wave"] = (
            "PROJECT_DERIVED:능선 기복 파장 800m — 국내 능선 봉우리 간격 "
            "500~1,000m 의 중앙값. build_relief_wave.py 로 그 산을 재면 "
            "MEASURED 로 바뀐다")

    # 하산 속도비 — 세트별로 싣는다
    # ⚠️ [14차] 처음에는 f3_params 가 모듈 상대 `data/` 를 직접 읽었다. 그러면
    #    **세트 지문이 이 값을 못 본다** — F3 라벨을 바꾸는 값인데 매니페스트가
    #    침묵한다. `test_synth_anchor_list_matches_source` 가 잡았다.
    p = os.path.join(data_dir, "descent_ratio.json")
    if os.path.exists(p):
        try:
            _dr = json.load(open(p, encoding="utf-8"))
            _f = float(_dr["descent_speed_factor"])
            if _f <= 0:
                raise ValueError(f"속도비가 0 이하다: {_f}")
            ctx["descent_speed_factor"] = _f
            ctx["anchor_origin"]["descent_ratio"] = str(_dr.get("anchor_origin") or "")
        except (KeyError, ValueError, TypeError) as e:
            raise ValueError(f"descent_ratio.json 을 읽을 수 없다: {p} ({e})")
    else:
        import f3_params as _F3P
        ctx["descent_speed_factor"] = _F3P.DESCENT_SPEED_FACTOR_V0_UNSOURCED
        ctx["anchor_origin"]["descent_ratio"] = (
            "PROJECT_DERIVED:하산 속도 배수 미적용(1.0) — 근거 없이 배수를 쓰지 "
            "않는다는 결정이다. build_descent_ratio.py 로 실측 정박 가능")

    # 연령 위험표
    # ⚠️ [14차] 종전에는 **파일이 있으면 MEASURED** 라고 말했다. 파일의 존재는
    #    등급이 아니다 — 무엇으로 만들었는지가 등급이다. age_risk 는 우리가
    #    관측한 값이 하나도 없고 공표 통계 셋을 결합한 값이라 EXTERNAL_ANCHORED
    #    이며, 그 사실을 파일이 스스로 들고 온다(build_age_risk_table.py).
    #    등급을 선언하지 않는 낡은 파일은 선언 없음으로 취급해 강등한다.
    p = os.path.join(data_dir, "age_risk_table.json")
    if os.path.exists(p):
        _raw = json.load(open(p, encoding="utf-8"))
        if isinstance(_raw, dict) and isinstance(_raw.get("table"), dict):
            ctx["age_risk_table"] = dict(_raw["table"])
            ctx["anchor_origin"]["age_risk"] = str(_raw.get("anchor_origin") or "")
        else:
            # 등급 선언이 없는 낡은 형식 — 값은 쓰되 근거는 모른다고 말한다.
            ctx["age_risk_table"] = dict(_raw)
            ctx["anchor_origin"]["age_risk"] = (
                "PLACEHOLDER:age_risk_table.json 이 근거를 선언하지 않는다 "
                "(build_age_risk_table.py 로 다시 만들 것)")
        if not ctx["age_risk_table"]:
            raise ValueError(f"age_risk_table 이 비어 있다: {p}")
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



def sample_cluster_full(rng, ctx, high_density=False):
    """실측 클러스터 1건을 속성 + **실좌표**까지 함께 뽑는다 (10차 신설).

    sample_cluster_attrs 와 달리 center_lat/lon/elev/mountain 을 함께 반환하므로
    호출부가 궤적을 그 클러스터 부근으로 옮겨 **실좌표 기반 거리**를 쓸 수 있다.
    속성과 위치를 같은 행에서 뽑는 것이 핵심 — 독립 추출하면 결합 구조가 사라진다.

    반환: (density, severity, lat, lon, elev, slope, mountain) · 앵커 부재 시 None
    """
    if not ctx.get("cl_joint") or not ctx.get("cl_geo"):
        return None
    j, g = ctx["cl_joint"], ctx["cl_geo"]
    idx = list(range(len(j)))
    if high_density and ctx.get("cl_density_p90") is not None:
        pool = [i for i in idx if j[i][0] >= ctx["cl_density_p90"]] or idx
    else:
        pool = idx
    i = pool[int(rng.integers(0, len(pool)))]
    d, sv = j[i]
    la, lo, el, sl, mt = g[i]
    if not (np.isfinite(la) and np.isfinite(lo) and np.isfinite(el) and np.isfinite(sl)):
        return None                     # 구 앵커(좌표 없음) → 호출부가 합성 배치로 폴백
    return float(d), float(sv), float(la), float(lo), float(el), float(sl), mt


def shift_track_to(lat, lon, tgt_lat, tgt_lon, target_m, rng):
    """궤적 전체를 목표 좌표 부근으로 **평행이동**한다 (10차 신설).

    A5 를 실좌표로 옮기는 방법으로 '궤적 재생성'이 아니라 평행이동을 택한 이유:
      · 평행이동은 궤적 내부의 상대 기하(진행방향·이탈거리·호장)를 그대로 보존한다.
        재생성하면 off_trail_dist_m 등 A1 축의 실현값이 바뀌어 타 시나리오에 파급된다.
      · 9차에 '궤적을 건드리지 않는다'로 정한 판단(place_session_cluster docstring)을
        유지한다 — 궤적의 **모양**은 그대로고 **위치**만 실측 지점으로 옮긴다.

    세션 중반 시점이 클러스터로부터 target_m 떨어지도록 배치한다.

    ⚠️ 방향은 **진행방향 수직**이어야 한다(무작위 방위 금지). 10차에 무작위 방위로
       두었더니 목표 시점 t 만 target_m 이고 나머지 1.6~2.7km 궤적이 임의로 더
       가까이 지나가서, cluster_edge(목표 120~260m)의 23%가 핵심반경 50m 안으로
       들어가 **하드룰로 경고 판정**됐다. 두 아키타입을 나눈 목적(하드룰과 연속
       점수를 각각 검증)이 무너진다. place_session_cluster 가 수직 배치를 쓴 것도
       같은 이유다 — 그때 t 가 최근접임이 보장된다.
    """
    n = len(lat)
    t = int(rng.integers(max(n // 3, 1), max(2 * n // 3, 2)))
    # 진행방향 수직 단위벡터 (place_session_cluster 와 동일 규약). draw 수 보존:
    # 종전 uniform(0,2π) 1개 → uniform(0,1) 1개로 대체(부호 결정에만 쓴다).
    t0, t1 = max(t - 1, 0), min(t + 1, n - 1)
    _cl = float(np.cos(np.radians(float(lat[t]))))
    dx = (float(lon[t1]) - float(lon[t0])) * 111_320.0 * _cl
    dy = (float(lat[t1]) - float(lat[t0])) * 111_320.0
    _nrm = float(np.hypot(dx, dy))
    ux, uy = (1.0, 0.0) if _nrm < 1e-6 else (-dy / _nrm, dx / _nrm)
    side = 1.0 if float(rng.uniform(0.0, 1.0)) < 0.5 else -1.0
    # 도→미터 환산은 이 파일의 기존 관례(111_320.0 · lon 은 cos 보정)를 그대로 쓴다.
    # 별도 헬퍼를 새로 만들지 않는 이유: 같은 환산이 place_session_cluster /
    # altitude_field 등에 리터럴로 흩어져 있어서, 여기만 다른 식을 쓰면 궤적 내부
    # 거리와 이동량의 기준이 어긋난다. WGS84 정밀화는 파일 전체를 한 번에 바꿀 일이다.
    coslat = float(np.cos(np.radians(tgt_lat)))
    dlat = (side * uy * target_m) / 111_320.0
    dlon = (side * ux * target_m) / (111_320.0 * coslat)
    return (lat + (tgt_lat + dlat - float(lat[t])),
            lon + (tgt_lon + dlon - float(lon[t])))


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


def altitude_field(lat, lon, hz_lat, hz_lon, trail_lon0,
                   base_alt_m=None, grade=None, relief_wave_m=None):
    """
    DEM 대체 고도장. 능선 종단경사 + 위험 POI 근방 급강하.
    → 절벽에 다가갈수록 slope_deg 가 커지는 지형을 만든다.
    실제 Copernicus DEM 이 붙으면 이 함수만 교체하면 된다.

    base_alt_m / grade (10차 신설)
      실좌표로 정박한 세션은 그 지점의 **실측 고도·경사**를 주입한다. 좌표만 옮기고
      고도장을 대체값(380m·10%)에 두면 '북한산 좌표에 청계산 고도' 라는 내부 모순이
      남는다 — 좌표계 불일치를 고친 것과 같은 이유로 같이 옮겨야 한다.
      grade 는 **국소** 경사 tan 값(무차원). None 이면 모듈 대체값(선형)을 쓴다.

      ⚠️ grade 를 선형 종단경사로 쓰면 안 된다. 클러스터 slope_mean_deg 는 DEM 셀
         단위 국소 경사(중위 19.2°·최대 50.5°)이고 4.2km 트레일의 평균 종단경사가
         아니다. 처음에 uniform grade 로 넣었더니 tan(50.5°)=1.21 × 4200m 로 고도가
         3,170m 까지 올라갔다 — 한라산(1,947m)보다 높은 비물리 값이다.
         능선은 실제로 **기복**한다. 그래서 파장 RELIEF_WAVE_M 의 사인 기복으로 넣어
         국소 경사는 실측치에 맞추고 고도는 기준 고도 근방에 머물게 한다:
             진폭 A = tan(slope) · L / 2π  →  최대 국소 경사 = tan(slope)
    """
    b = BASE_ALT_M if base_alt_m is None else float(base_alt_m)
    # ⚠️ cos 은 **이 궤적의 실제 위도**로 계산한다. 모듈 상수 REF_LAT(37.44, 청계산)을
    #    쓰면 A5 실좌표 정박 세션(위도 33.3~38.2)에서 도→미터 환산이 최대 5% 틀리고,
    #    along_m 이 사인 기복의 위상에 들어가므로 분 단위 경사가 최대 39° 어긋난다
    #    (10차 검토 지적 — 종전 주석의 "0.4% 미만" 은 북한산 하나만 보고 쓴 값이다).
    _lat0 = float(np.mean(np.asarray(lat, float)))
    along_m = (np.asarray(lon) - trail_lon0) * 111_320.0 * np.cos(np.radians(_lat0))
    if grade is None:
        alt = b + ALT_GRADE * along_m
    else:
        # ① 국소 경사 설계 상한 — 실측 최대를 넘지 않게 이득 적용분을 자른다
        g_eff = min(float(grade) * RELIEF_SLOPE_GAIN,
                    float(np.tan(np.radians(RELIEF_SLOPE_MAX_DEG))))
        # ⚠️ 파장은 **인자로 받는다.** 모듈 전역이나 ctx 를 함수 안에서 찾으면
        #    호출부마다 다른 값이 새어 들고, 애초에 ctx 는 여기 없다
        #    (14차에 내가 그렇게 넣었다가 NameError 로 죽었다 — clone 환경은
        #     정박점이 없어 grade=None 경로만 타서 이 분기를 지나가지 않았다).
        _wave = float(RELIEF_WAVE_V0_PROJECT_DERIVED_M
                      if relief_wave_m is None else relief_wave_m)
        if _wave <= 0:
            raise ValueError(f"능선 기복 파장이 0 이하다: {_wave}")
        amp = g_eff * _wave / (2.0 * np.pi)
        # ② 고도 하한 — 기복 최저점 + 절벽 급강하가 RELIEF_MIN_ALT_M 아래로 못 가게
        amp = min(amp, max(b - CLIFF_DROP_M - RELIEF_MIN_ALT_M, 0.0))
        alt = b + amp * np.sin(2.0 * np.pi * along_m / _wave)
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
    name, active, target_rng = archetype
    poi_lat, poi_lon = ctx["hz_lat"], ctx["hz_lon"]
    speed = rng.uniform(35.0, 60.0)                  # m/min
    # 상수가 아니라 **이 폴리라인의 실측 간격**으로 나눈다(위 주석 참조).
    step_idx = speed / float(ctx.get("trail_step_m") or TRAIL_STEP_M)
    span = n_min * step_idx
    hz_idx = ctx.get("hz_trail_idx")
    if active == "A1" and hz_idx:
        # 위험점 인접 구간 하나를 골라 세션 창 안에 넣는다. 위험점이 창의 55%
        # 지점에 오게 두어 접근(t1) → 최근접(t_close) → 복귀(t3) 가 창 안에 들어간다.
        # ⚠️ 추첨은 **uniform 1개**로 끝낸다. draw 를 추가하면 그 뒤의 모든 신호가
        #    밀려서 A1 세션의 생체·일몰 실현값이 바뀐다(9차 A5 사고와 같은 유형).
        # ⚠️ [10차 검토 반영] 종전에는 위치비율을 0.55 로 **고정**했다. 그래서 위험점
        #    접근이 항상 세션의 53~64% 지점에서 일어나고, A1 접근 분이 22~33분에만
        #    존재했다 — `cumulative_min` 하나로 A1 라벨을 맞힐 수 있는 누출이다.
        #    draw 를 늘리지 않고 고치려면 uniform 하나를 **두 몫으로 쪼개면** 된다:
        #    정수부는 위험점 선택, 소수부는 창 안 위치비율.
        u = float(rng.uniform(0.0, 1.0)) * len(hz_idx)
        j = hz_idx[min(int(u), len(hz_idx) - 1)]
        frac = HZ_PLACE_FRAC[0] + (u - int(u)) * (HZ_PLACE_FRAC[1] - HZ_PLACE_FRAC[0])
        start = float(np.clip(j - span * frac, 0.0, max(len(tl) - span - 2, 1)))
    else:
        start = rng.uniform(0, max(len(tl) - span - 2, 1))
    s_idx = np.clip(start + np.arange(n_min) * step_idx, 0, len(tl) - 1)
    base_lat = np.interp(s_idx, np.arange(len(tl)), tl)
    base_lon = np.interp(s_idx, np.arange(len(tn_)), tn_)
    # GPS 지터 1.8m. 경도 성분은 cos(lat) 보정이 필요하다 — 종전에는 두 성분 모두
    # 111_320 으로 나눠 동서 지터가 37.4°에서 1.43m 로 줄었고, A5 실좌표 정박 후에는
    # 위도에 따라 값이 흔들렸다(10차 검토 지적). 크기는 작지만 방향이 있는 편향이다.
    _jc = float(np.cos(np.radians(float(np.mean(tl)))))
    jit = rng.normal(0, 1.8, (n_min, 2)) / 111_320.0
    jit[:, 1] = jit[:, 1] / max(_jc, 1e-6)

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

    # ── 이탈량 1차 목표 모드로 갈아탈지 판정한다 ─────────────────────
    # ⚠️ 판정 기준은 g_peak 이 **아니다.** d_trail_min 은 50m 간격으로 뽑은
    #    base 점에서 잰 값이라 '노선 방향 거리' 가 섞여 있다. 실측 북한산에서
    #    위험 표지가 길에서 1.2m 옆인데도 d_trail_min 이 23m 로 나왔고, 그래서
    #    g_peak 는 0 이 아니라 작은 양수가 되어 이탈이 3m 대에 그쳤다
    #    (첫 구현이 g_peak<=0 으로 판정해 이 함정을 놓쳤다).
    #    옳은 기준은 **위험점의 지정로 수직거리** 다. 이 값이 목표 이탈량보다
    #    작으면 역산으로는 의도한 이탈을 만들 수 없다.
    d_perp = float(np.asarray(point_to_polyline_dist_m(
        float(hlat), float(hlon), tl, tn_)).ravel()[0])
    offtrail_primary = bool(getattr(AP, "A1_OFFTRAIL_PRIMARY", False)
                            and d_perp <= target)
    if g_peak <= 0.0 and not offtrail_primary:
        # 지정로가 이미 목표보다 가까움 → 이탈 없이 통과 (종전 동작)
        return base_lat + jit[:, 0], base_lon + jit[:, 1]

    t1 = max(t_close - int(rng.integers(5, 10)), 1)          # 이탈 시작
    dwell = int(rng.integers(1, 4))                          # 체류(촬영)
    t3 = min(t_close + dwell + int(rng.integers(4, 9)), n_min - 1)   # 복귀 완료

    # 이탈 1차 목표 모드의 **도착점**. 지정로 수직 최근접점(발)에서 위험점
    # 방향으로 target 미터 나간 자리다. 위험점이 길에 붙어 있으면 그 점을
    # 지나쳐 선다 — 이탈량은 target, 위험점 최근접은 |target − d_perp| 가 된다.
    # ⚠️ 방향은 '지금 위치 → 위험점' 이 아니라 '발 → 위험점' 이다. 앞쪽에서
    #    위험점을 보면 그 벡터가 대부분 진행방향 성분이라 옆으로 안 나간다.
    p_lat = p_lon = None
    if offtrail_primary:
        foot = int(np.argmin(np.asarray(
            haversine_m(tl, tn_, float(hlat), float(hlon)), float)))
        sc = target / max(d_perp, 1e-6)
        p_lat = tl[foot] + sc * (hlat - tl[foot])
        p_lon = tn_[foot] + sc * (hlon - tn_[foot])

    lat, lon = base_lat.copy(), base_lon.copy()
    for t in range(t1, t3 + 1):
        if t <= t_close:
            f = (t - t1) / max(t_close - t1, 1)
        elif t <= t_close + dwell:
            f = 1.0
        else:
            f = max(0.0, 1.0 - (t - t_close - dwell) / max(t3 - t_close - dwell, 1))
        f = float(np.clip(f, 0.0, 1.0))
        if offtrail_primary:
            # 목표점을 향해 f 만큼 다가간다. 목표점은 아래에서 한 번만 잡는다.
            lat[t] = base_lat[t] + f * (p_lat - base_lat[t])
            lon[t] = base_lon[t] + f * (p_lon - base_lon[t])
            continue
        g = g_peak * f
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


# ══════════════════════════════════════════════════════════
#  산행 강도 심박 정박점  (PAMAP2)
# ══════════════════════════════════════════════════════════
# 출발점: ANCHOR_LEDGER "PAMAP2 — 6활동 (등산 근사 110~130bpm)".
#   추출 경로 F1/research/extract_pamap2_hr.py (walking · nordic_walking ·
#   ascending/descending_stairs). 노르딕워킹이 등산 근사 최상.
#   종전 합성은 walk = rest + U(28,42) = 90~104bpm 으로 정박점이 없었다.
#
# ── 하단 정정 (11차 · safe_db 실측) ─────────────────────────────
# hrband2 측정: near-POI 500m 산행 필터 통과 **9세션 · 2,467분**의
# 세션별 중위심박 (부트스트랩 20,000회).
#
#     p25  118.2  95%CI [117.0, 138.2]
#     p50  128.0  95%CI [118.0, 142.1]
#     p75  141.9  95%CI [121.2, 161.2]
#     전체 분 단위 p50 = 124.6
#
#   · **하단 110 은 기각된다** — p25 의 95%CI 밖이고, 9세션 중 세션 중위의
#     최솟값이 117.0(광교산 76분)이다. 실측 산행은 110 까지 내려오지 않는다.
#   · **상단은 판정하지 않는다** — p75 의 CI 가 [121, 161] 이라 9세션으로는
#     어떤 값도 배제할 수 없다. 측정값 141.9 를 그대로 쓰면 표본 잡음을
#     정박점으로 승격시키는 것이다. PAMAP2 130 을 유지한다.
#
# 결과 밴드 중점 123.5 vs 실측 분 단위 중위 124.6 — 정합.
# 표본이 늘면(산행 세션 30건 이상) 상단을 다시 잰다: hrband2.py.
HIKE_HR_LO, HIKE_HR_HI = 117.0, 130.0
HIKE_HR_ANCHOR = ("MEASURED:safe_db 산행 9세션 하단 117 "
                  "+ EXTERNAL_ANCHORED:PAMAP2 상단 130 (표본 부족 · 미판정)")


def age_band_of(age):
    """나이 → KNHANES 연령대 라벨. 정본: F1/research/extract_baseline_knhanes.age_band."""
    a = int(age)
    if a < 20:
        return "10s"
    if a >= 80:
        return "80s"
    return f"{a // 10 * 10}s"


def build_biometrics(rng, age, gender, dist_m, off_m, n_min):
    """
    접근 시 생체 반응 (확신도 보조). 위험 접근·이탈에 비례해 심박 상승.
    hr_z_personal 은 노이즈 주입 전 값으로 계산 (기존 F1 파이프라인 원칙 계승).

    ══ hr_z_personal 정의 — 정본을 따른다 ══════════════════════════════
    정본은 F1/features/build_features.py:77 이다.

        hr_z_personal = (hr - hr_rest) / hr_std        ← **안정시 심박 대비**

    분모 hr_std 는 KNHANES 2020-2024 연령대x성별 안정심박 표준편차이고,
    분자 기준점 hr_rest 는 같은 표의 평균이다 (baseline_reference.get_baseline).
    실측 DB 경로(db_adapter.resolve_baseline)가 쓰는 값이 바로 이것이다.

    종전 합성은 이렇게 계산했다.

        walk = rest + U(28,42)
        hr_z = (hr - walk) / 8.0                       ← **걷는 중 대비** ❌

    기준점이 '안정시' 가 아니라 '이미 걷고 있는 상태' 였다. 그래서 정상 산행
    구간의 hr_z 가 0 근처로 눌렸다. 실측은 같은 구간에서 (120-58.4)/13.5 ≈ 4.6
    이 나온다. 분모 8.0 도 근거 없는 상수였다 — KNHANES std 는 연령대x성별로
    11.2~23.9 로 갈린다.

    합성과 실측이 **같은 컬럼 이름으로 다른 것을 재고 있었다.** 두 소스를 섞은
    학습셋에서 이 축은 소스 판별자가 되고, 합성으로 학습한 컷오프는 실측에서
    전부 상단 포화한다. 정의를 정본에 맞춘다.

    ⚠️ 이 변경은 학습셋 라벨 분포를 이동시킨다. 재학습이 필요하다.
    """
    band = age_band_of(age)
    b = _BASELINE(band, gender)
    rest = float(b["resting_hr"])          # KNHANES 연령대x성별 안정심박 평균
    std = float(b["resting_std"])          # KNHANES 연령대x성별 안정심박 std
    maxhr = max_hr_from_age(age)
    # 산행 강도 심박 — PAMAP2 정박 (개인 최대심박이 허용하는 범위로 제한)
    walk = float(rng.uniform(HIKE_HR_LO, HIKE_HR_HI))
    walk = min(walk, maxhr * 0.80)
    # 접근 자극: 반경 밖에서 0, R_INNER 부근에서 최대
    arouse = np.clip(1.0 - dist_m / 200.0, 0.0, 1.0) ** 1.6
    arouse += np.clip(off_m / 40.0, 0.0, 1.0) * 0.5
    # 심박 드리프트 — **평균 0 으로 중심화**한다. 종전처럼 0 에서 시작해 올리면
    # 세션 평균이 walk 보다 드리프트 절반만큼 높아져 PAMAP2 밴드 위로 밀린다
    # (측정: on_trail 중위 125.2 — 밴드 상단 130 에 붙는다).
    # PAMAP2 는 활동 **중** 심박이므로 세션 평균이 밴드에 앉아야 정박이 맞다.
    drift = (np.arange(n_min) - (n_min - 1) / 2.0) * rng.uniform(0.08, 0.25)
    hr_clean = walk + drift + 26.0 * arouse
    hr_clean = np.minimum(hr_clean, maxhr * 0.97)
    hr_z = (hr_clean - rest) / std                   # 정본 식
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

            hr, hr_z, maxhr = build_biometrics(rng, age, gender, dist, off, n_min)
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
