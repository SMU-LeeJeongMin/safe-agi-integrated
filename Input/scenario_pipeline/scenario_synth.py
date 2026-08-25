# -*- coding: utf-8 -*-
"""
scenario_synth.py — 5개 시나리오 통합 세션 합성
================================================
하나의 GPS 궤적 위에서 F1·A1·F4·A2·E1 신호를 **모두** 채운다.
아키타입이 어느 시나리오를 '발동'시킬지 정하고, 나머지 신호는 정상 baseline 을
유지한다. 덕분에 specs 를 어떻게 조합해도 같은 세션 CSV 를 쓸 수 있다.

⚠️ 불변식의 적용 범위 (9차 정정)
  '한 세션은 한 시나리오만 발동' 은 **공간 앵커에만** 성립한다. A2 출몰 지점은
  경로 밖 2~5km 에 두면 되지만, **해는 모든 세션이 공유한다**. 시각을 조작해
  격리하려 하면 일몰이 정오로 오는 비현실적 데이터가 나온다(9차에 실제로 발생).
  → F3 는 시각 기반 시나리오이므로, 늦은 시각에 입산한 세션은 아키타입과 무관하게
    정당하게 F3 하산 권고 대상이다. 이는 오염이 아니라 시나리오 간 정합이다.
    발생 건수는 meta.f3_risk_from_other_archetypes 에 감사 기록한다.

  build_windows_to_csv(sessions.csv, out.csv, specs=(F1, A1, F4, A2, E1))

공간 신호(A1)와 지형·고도는 a1_session_synth 를 그대로 재사용한다(중복 구현 금지).

정박점 상태
  A1 : PLACEHOLDER (청계산 POI CATE_CD 재검증 대기)
  F4 : slope=DEM 대체, fitness_level=PENDING(국민체력100 확인 대기)
  A2 : PENDING (야생동물 출몰 데이터 미확보) — 구조 검증용
  E1 : PENDING×2 (낙상 실측 없음 + 앱 응답 로그 없음) — 구조 검증용
모두 out/*_meta.json 의 anchor_origin 에 기록된다.

사용:
  python scenario_synth.py --sessions 400 --out out/all_sessions.csv
"""
from __future__ import annotations
import argparse, csv, json, os, sys
from datetime import date as _date

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
from geo_engine import (haversine_m, slope_deg_from_track, nearest_hazard,
                        point_to_polyline_dist_m, approaching_flag_from_dist,
                        accident_density, age_risk_weight)
import derive as D                      # 파생 신호 계산층 (합성·DB 공용)
import hr_axis as HA
import a1_session_synth as A1S
import dataset_manifest as _DM
import anchor_map as AM
import grade_labels as GL               # 라벨·등급 표시명 정본
import a1_params as AP
import f4_params as FP
import f1_params as F1P
import a2_params as AP2
import e1_params as EP
import f3_params as F3P
import f2_params as F2P
import a5_params as A5P
import e2_params as E2P
import kasi_sunset as KASI

# ── 아키타입: 어느 시나리오를 발동시키는가 ────────────────
ARCHETYPES = [
    # 이름,                비율,  발동 시나리오, A1 최근접 목표거리(m)
    ("on_trail",           0.18, None,  None),
    # F1 — 급성 과부하·저산소. **점수가 아니라 생리 상태를 목표로 잡는다.**
    #   F1 컷오프가 아직 확정 전(효준님 소관)이라 점수 역산이 불가능하다.
    #   f1_params.F1_CRITICAL_* 참조 — 세 컷오프 안 모두에서 위험에 닿는다.
    ("f1_critical",        0.06, "F1",  None),
    ("viewpoint_peek",     0.15, "A1",  (34.0, 52.0)),
    ("off_trail_approach", 0.10, "A1",  (14.0, 28.0)),
    ("overload_course",    0.17, "F4",  None),
    ("wildlife_zone",      0.15, "A2",  None),
    ("fall_unresponsive",  0.15, "E1",  None),
    # F3 — 세션 시작 margin 을 목표대로 역산해 배치(f3_params.MARGIN_TARGET_*)
    ("sunset_delayed",     0.12, "F3",  None),   # 지연 → 하산 준비 대역
    ("sunset_critical",    0.05, "F3",  None),   # 심각 → 지금/즉시 하산 대역
    # F2 — 목표 점수를 컷오프에서 역산해 부하 궤적을 만든다(f2_params.TARGET_SCORE_AT_CUT).
    #      생체는 부분 부하로 묶여 있으므로 F1 경고 대역에 들어가지 않는다.
    ("f2_moderate",        0.12, "F2",  None),   # 주의 대역 (복합 부하 경미)
    ("f2_combined",        0.08, "F2",  None),   # 경고~위험 대역 (복합 부하 누적)
    # A5 — 사고 클러스터 접근. 목표거리는 a5_params 반경에서 역산했다.
    #      R_CLUSTER_OUTER=300 → 근접 정규화 구간, R_CLUSTER_INNER=50 → 하드룰 발동.
    #      두 대역을 나눠 배치해야 하드룰과 연속 점수가 각각 검증된다(A1 2종 배치와 동일).
    ("cluster_edge",       0.10, "A5",  (120.0, 260.0)),  # 반경 내·핵심 밖
    ("cluster_core",       0.07, "A5",  (18.0, 42.0)),    # 핵심 반경 진입 → 하드룰
    # E2 — 기상 급변 + 사용자 이상. 곱 게이트(joint=sqrt(user·weather))라 한 축만
    #      올려도 발동하지 않는다 → 두 축을 함께 올린 대역을 2종으로 배치한다.
    #      목표는 e2_params 컷오프에서 역산했다(0.50 경고 / 0.70 위험).
    ("weather_deteriorating", 0.06, "E2", None),  # 경고 대역 (joint ≈ 0.50)
    ("weather_critical",      0.04, "E2", None),  # 위험 대역 (joint ≈ 0.71)
]

# 전 시나리오 신호 (엔진이 스펙 합집합으로 골라 쓴다)
DYN = ["hr_mean_bpm", "hr_ratio_maxhr", "hr_z_personal", "spo2_min_pct",
       "stress_index",
       "steps_1min", "speed_mean_mpm",
       "dist_to_hazard_m", "off_trail_dist_m", "slope_deg", "approaching_flag",
       "accident_density",
       "remaining_dist_m", "trail_difficulty",
       "dist_to_sighting_m", "motion_anomaly",
       "impact_g", "impact_peak_g", "impact_recency_min",
       "no_motion_dur_min", "no_response_dur_min",
       "min_to_sunset", "expected_descent_min", "descent_speed_mpm",
       "sunset_margin_min", "dist_to_accident_cluster_m",
       "weather_risk_score", "weather_deterioration_dur_min", "lightning_flag"]
CTX = ["cumulative_min", "heat_index", "accident_prior", "age_risk_weight",
       "fitness_level", "past_load",
       "sighting_recency_h", "animal_risk_grade", "hour_of_day",
       "accident_cluster_density", "accident_severity"]
META = ["session_id", "minute_idx", "persona_name", "age", "gender", "situation",
        "active_scenario", "user_lat", "user_lon", "altitude_m", "hazard_type",
        "label_origin", "param_versions",
        "clock_min", "sunset_clock_min", "twilight_end_clock_min",
        "descent_dist_m"]

def _merged_anchors(ctx):
    """정적 ANCHORS + 런타임 anchor_origin 병합.

    정적 표는 '의도한 정박 상태' 이고 런타임은 '이번 실행에서 실제로 붙은 것' 이다.
    둘이 다르면 **런타임이 진실**이므로 표시에 반영한다. 조용히 넘기면 "정박점 없는
    값을 조용히 만들지 않는다" 는 원칙이 meta 층에서 깨진다.
    """
    out = dict(ANCHORS)
    rt = dict(ctx.get("anchor_origin") or {})
    MAP = {"hazard_poi": "A1_hazard_poi", "accident": "A1_accident",
           "age_risk": "A1_age_risk", "trail": "A1_trail",
           "cluster": "A5_cluster_attr"}
    for rk, rv in rt.items():
        sk = MAP.get(rk, rk)
        if str(rv).startswith(("PLACEHOLDER", "PENDING")):
            base = out.get(sk, "")
            out[sk] = (f"⚠️ 이번 실행은 폴백: {rv}"
                       + (f" | 정적 선언: {base}" if base else ""))
        else:
            out.setdefault(sk, rv)
    return out


ANCHORS = {
    "A1_hazard_poi": ("OUTCOME_PROXY (청계산 POI 539행 → 위험 지점 43개: 명시 위험 표기 5 "
                      "+ 추락방지 시설 38. 지정로를 실측 지점으로 평행이동해 캘리브 66m "
                      "보존. 10차: CATE_CD 재검증 완료 — 전량 공백 확인, 이름으로 대체. "
                      "낙석은 미정박(이름 0건))"),
    "A1_accident": "PLACEHOLDER (사고데이터 33,053행 좌표 로딩 대기)",
    "A1_age_risk": "PLACEHOLDER (연령대별 실족·추락 비율 유도 대기)",
    # ⚠️ [12차 정정] 아래 세 항목은 **낡은 문장이었다.** 공식 GPX 고도와
    #    users.fitness_level 이 실측으로 붙은 뒤에도 이 표가 갱신되지 않아
    #    F4 가 9종 중 마지막 `PENDING` 시나리오로 남아 있었다 —
    #    데이터가 없어서가 아니라 표가 낡아서였다. E2 정점에서 잡은 것과
    #    같은 유형(낡은 단서가 새 정박점을 가린다)이고, 이번엔 세 건이다.
    #    앞의 둘은 런타임(`elevation`·`user_fitness`)이 정본이므로
    #    STATIC_SUPERSEDED_BY_RUNTIME 으로 넘겼다.
    "F4_slope": ("MEASURED:공식 GPX 고도 → 링크 경사 (101개 산 · 링크 148,451 · "
                 "2,009km). Copernicus DEM 은 검토했으나 채택 경로가 아니다 — "
                 "고도 없는 점의 경사는 0 이 아니라 None 이다"),
    "F4_fitness_level": ("MEASURED:users.fitness_level 4단계 0~3 · 널률 0% "
                         "(db_probe1 실측). 국민체력100 대조는 승급이 아니라 "
                         "분포 검증용 — 우선순위 낮음"),
    # 난이도는 실측 경사에 **규격 경계**를 씌워 1~4 로 나눈 값이다. 재료는
    # 실측이지만 등급 경계는 규격이므로 실측이라고 부르지 않는다.
    # 외부 난이도 API 를 받으면 그때 OFFICIAL_DERIVED 로 올라간다.
    "F4_trail_difficulty": ("PROJECT_DERIVED:공식 GPX 링크 경사 × 규격 경계 "
                            "(f4_params.SLOPE_LO 10° / SLOPE_HI 35°) → 1~4 "
                            "(build_trail_gpx.assign_difficulty). "
                            "🔴 [14차] 공개 난이도 등급을 **받아서 확인했고 못 쓴다** — "
                            "산림빅데이터거래소 PMNTN_DFFL 은 북한산 540구간 중 "
                            "쉬움 533/중간 7(98.7%), 국립공원공단 난이도는 등급이 "
                            "아니라 연속 지수이고 접합 식별자가 없다"
                            "(external_sources: forest_trail_std · nps_trail_gis). "
                            "재료인 경사는 실측이고 1~4 경계만 규격이다"),

    "A5_cluster_attr": "MEASURED (사고 31,526행 → 439 클러스터 density·severity 결합분포)",
    "A5_cluster_coord": ("MEASURED (439 클러스터 center_lat/lon 실좌표 — A5 세션 프레임을 "
                         "해당 좌표로 강체 평행이동. 10차: 좌표계 불일치 해소)"),
    "A5_cluster_radius": ("MEASURED (쌍상관 밀도표 — 핵심 50m=배경 19.8배, "
                          "최외곽 300m=2.03배. out/a1_radius_evidence.csv)"),
    "A5_terrain": ("MEASURED (클러스터 elev_mean 46~1,803m · slope_mean_deg 중위 19.2° "
                   "주입. 능선 기복 파장 800m 은 [PROJECT_DERIVED] — 실측인 것은 "
                   "국소 경사 진폭이고 파장은 구조 선택이다)"),
    # ⚠️ [11차] 종전에는 여기 옛 PENDING 문자열이 박혀 있었고, 같은 정박점의
    #    승급 결과는 각 params 모듈의 *_ANCHOR_STATUS 에만 반영돼 있었다.
    #    **장부가 두 벌**이었다는 뜻이고, 이 표를 보고 답한 사람은 이미 승급된
    #    정박점을 PENDING 이라고 말하게 된다. params 상수를 정본으로 삼는다.
    "A2_sighting_grade": AP2.A2_ANCHOR_STATUS,
    "E1_impact": EP.e1_anchor_status(),
    # 🔴 [12차 결정] `PLACEHOLDER` → `PROJECT_DERIVED`. **값은 바꾸지 않는다.**
    #
    #    T-3(5.0분)은 실측으로 확인됐다 — emergency_triggers 1,272건 · 95세션,
    #    trigger_value p25 = p50 = 정확히 300.000초. 가정값이 실측과 일치했다.
    #    T-1/T-2 는 회의 합의값이고, 참고 분포와 **어긋난다**:
    #        T-1 143건 p50 44.2초 · T-2 21건 p50 53.0초  vs  가정 T-2 120초
    #    T-3 에서 p50 이 임계와 정확히 같았으므로 같은 해석을 적용하면 실서비스
    #    T-2 임계는 53초대여야 한다.
    #
    #    🔴 **그런데 값을 바꾸지 않는다.** 이유:
    #      · n=21 이고 T-1/T-2 의 `trigger_value` 의미를 코드에서 확인하지 못했다
    #      · 바꾸면 보호자 문자 임계가 2분 → 1분(분 단위 해상도)으로 **2배 빨라진다**.
    #        틀렸을 때의 대가가 비대칭이다 — 보호자에게 잘못 문자가 간다
    #    → 값은 유지하고 **불일치를 등급 문자열에 적는다.** DB 조회 1회로 갈린다.
    #
    #    등급은 `PROJECT_DERIVED` 가 정확하다 — 실측 재료(T-3)에 우리 합의값(T-1/T-2)
    #    을 더한 것이다. `PLACEHOLDER`(아무 근거 없음)도 아니고 실측도 아니다.
    "E1_no_response": ("MEASURED:app_response_log emergency_triggers T-3 실측 "
                       "1,272건 · 95세션 · trigger_value p50 정확히 300초 "
                       "+ PROJECT_DERIVED:T-1/T-2 경계는 회의 합의값 "
                       "⚠️ 참고 분포(T-1 143건 p50 44.2초 · T-2 21건 p50 53.0초)와 "
                       "가정 T-2 120초가 어긋난다 — trigger_value 의미 확인 필요(DB 1회)"),
    "F1_fatigue": F1P.F1_ANCHOR_STATUS,
    "F3_sunset": KASI.ACTIVE_PROVIDER.anchor_origin,
    # ⚠️ [11차 정정] 이 표는 '일몰+30분 근사' 라고 적고 있었으나, SolarSunsetProvider
    #    는 태양 고도 −6도 시각을 **직접 계산**한다(근사가 아니다). 표가 코드보다
    #    낡아 있었다 — 실제보다 스스로를 낮게 말하는 것도 장부의 오류다.
    "F3_civil_twilight": ("OFFICIAL_DERIVED:태양 고도 −6도 직접 계산(NOAA) — "
                          "일몰+상수 근사가 아니다"),
    # ⚠️ 손으로 적지 않는다 — 값에서 만든다. 종전에는 "상수 −20분" 이라고
    #    적혀 있었고 12차에 값이 0 이 된 뒤에도 그대로였다.
    "F3_terrain_shade": F3P.terrain_shade_anchor_status(),
    "F3_descent_speed": F3P.descent_speed_anchor_status(),
    "F3_descent_dist": "PROJECT_DERIVED (등산로 폴리라인 호장 기준 들머리 잔여거리)",
    "F2_stress": F2P.F2_ANCHOR_STATUS,
    "E2_weather": E2P.e2_anchor_status(),
    "E2_lightning": E2P.LIGHTNING_ANCHOR_STATUS,
    "max_hr": ("OFFICIAL_DERIVED:Tanaka 208−0.7·age "
               "(정본 baseline_reference.MAX_HR_METHOD, Fox 롤백 가능)"),
}


# ⚠️ _rolling_mean · _causal_speed_estimate 는 derive.py 로 이관했다.
#    두 함수는 좌표·속도만 받는 순수 계산이라 DB 세션 소스도 그대로 쓴다.
#    여기 사본을 남기면 두 벌이 되고, 한쪽만 고치는 사고가 시작된다.
_rolling_mean = D.rolling_mean          # 구 이름 보존(내부 호출부 호환)


def _stress_index(rng_s, hr_ratio, psycho=None):
    """기기(Galaxy Watch/삼성헬스) 산출 스트레스 점수 0~100 를 모사해 방출한다.

    ⚠️ HRV 로 유도하지 않는다. 파이프라인에 RR/RMSSD 신호가 없고, 심박에서 유도하면
       f2_1 이 심박 단독함수로 붕괴해 F2 가 F1 과 구별되지 않는다(f2_params §정의 참조).
       따라서 '부분 결합 + 독립 성분' 2성분으로 방출한다.
         · 부하 결합분 : 기기 지표가 등산 부하에 혼입되는 실제 특성(계수 < 1)
         · 독립 성분   : 자율신경/심리 변동 — 심박과 무상관. F2 축의 존재 근거
    ⚠️ 인과성: 시점 t 는 t 이하 관측만 참조한다(후행창 평활). 세션 전체 통계 금지.

    rng_s  : **세션 전용 독립 스트림**. 공용 rng 를 쓰면 이후 추첨이 밀려 기존
             시나리오 신호가 전부 바뀐다(F1 세션 동치 파괴).
    psycho : 아키타입 고유 심리 부하 가산항(길이 n). None 이면 0.
    """
    n = len(hr_ratio)
    base = float(rng_s.uniform(*F2P.STRESS_BASE_RANGE))
    # 부하 결합: hr_ratio 를 F2 과부하 대역(LO~HI)으로 정규화한 값에 결합계수 적용
    exert = np.clip((np.asarray(hr_ratio, float) - F2P.HR_OVER_LO)
                    / (F2P.HR_OVER_HI - F2P.HR_OVER_LO), 0.0, 1.0)
    coupled = (F2P.STRESS_EXERTION_COUPLING
               * (F2P.STRESS_SCALE_MAX - base) * exert)
    auto = rng_s.normal(0.0, F2P.STRESS_AUTONOMIC_SD, n)
    raw = base + coupled + auto + (0.0 if psycho is None else np.asarray(psycho, float))
    # 아키타입이 목표 궤적을 지정한 경우, 2성분 모델을 버리지 않고 **잔차만** 주입한다.
    # (target 을 그대로 대입하면 부하 결합 특성이 사라져 실서비스 신호와 성격이 달라진다)
    sm = _rolling_mean(raw, F2P.STRESS_SMOOTH_WINDOW_MIN)   # 후행창 → 인과적
    return np.clip(sm, 0.0, F2P.STRESS_SCALE_MAX)


def f2_load_signals(u, fitness=None, accu_min=None, altitude=None):
    """복합 부하 계수 u∈[0,1] → F2 가 읽는 7신호 dict(길이 = len(u)).

    각 축은 `F2P.LOAD_AXES` 의 (기여0, 포화) 단점을 `F2P.AXIS_LOAD_SHARE` 비율만큼
    선형 이동한다. 생체 share < 1 인 이유는 F2 고유 영역 조건이다(f2_params 참조).
    """
    u = np.atleast_1d(np.asarray(u, float))
    n = len(u)
    out = {}
    for k, (lo, hi) in F2P.LOAD_AXES.items():
        out[k] = lo + F2P.AXIS_LOAD_SHARE[k] * u * (hi - lo)
    # ⚠️ 고도는 국내 저산에서 실현 불가(실측 상한 791m < ALT_BASE 800m)이므로 역산에서
    #    기여 0 으로 고정한다. 1500m 를 가정하면 세션이 목표 점수에 못 미친다.
    out["altitude_m"] = np.full(
        len(u), F2P.ALT_BASE if altitude is None else altitude, float)
    out["fitness_level"] = np.full(
        n, F2P.LOAD_FITNESS_REF if fitness is None else fitness, float)
    out["cumulative_min"] = np.full(
        n, F2P.LOAD_ACCU_REF_MIN if accu_min is None else accu_min, float)
    return out


def f2_rep_at_load(u, **kw):
    """점수 공식은 scenario_spec 단일 출처를 그대로 호출한다(공식 이중 정의 금지)."""
    from scenario_spec import _f2_scores, _f2_rep
    return _f2_rep(_f2_scores(f2_load_signals(u, **kw)))


def f2_load_for_score(target, tol=1e-4, **kw):
    """목표 점수 → 부하 계수 u 역산(이분탐색). 도달 불가면 None 을 돌려준다.

    ⚠️ 목표는 `F2P.TARGET_SCORE_AT_CUT` 처럼 **컷오프에서 유도된 값**을 넣는다.
       점수를 직접 하드코딩하면 Phase 3 컷오프 역산 때 세션 설계가 무효가 된다.
    """
    if float(f2_rep_at_load(1.0, **kw)[0]) < target:
        return None                     # 축을 다 밀어도 목표 미달 — 상수/컷오프 문제
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if float(f2_rep_at_load(mid, **kw)[0]) < target:
            lo = mid
        else:
            hi = mid
        if hi - lo < tol:
            break
    return (lo + hi) / 2


def f1_critical_ramp(rng, n):
    """F1 급성 과부하 궤적 — 0(정상 산행) → 1(정점). 회복 없음.

    F2 는 '복합 위험 → 회복 산행' 서사라 정점 뒤 하강 구간을 남긴다. F1 위험은
    **'즉시 중단'** 이므로 회복을 넣지 않는다. 등급이 내려가면 '즉시 중단' 이
    저절로 풀린 것처럼 읽힌다.

    형상은 고정하고 정점 도달 시점만 추첨한다(F2 와 같은 규약).
    """
    t = np.arange(n, dtype=float)
    t_on = float(rng.uniform(0.25, 0.45)) * (n - 1)     # 악화 시작
    span = max((n - 1) - t_on, 1.0)
    return np.clip((t - t_on) / span, 0.0, 1.0) ** 0.85


def f2_load_profile(rng_s, n, u_peak, recover_ratio=0.45, plateau=0.30):
    """F2 부하 궤적 — 0 → 정점(u_peak) → 회복. F2 서사가 '복합 위험 → 회복 산행'이므로
    정점 이후 강도를 낮춘 구간을 반드시 남긴다(등급 하강은 정당한 완화 — F3 [9c] 판정과
    같은 성격이다). 정점 위치만 추첨하고 형상은 고정한다.
    """
    t = np.arange(n, dtype=float)
    hold = plateau * (n - 1)                       # 목표 대역 체류 구간
    p0 = float(rng_s.uniform(0.40, 0.55)) * (n - 1)
    p1 = min(p0 + hold, n - 1.0)
    up = np.clip(t / max(p0, 1.0), 0.0, 1.0)
    down = np.clip((t - p1) / max(n - 1 - p1, 1.0), 0.0, 1.0)
    u = u_peak * np.minimum(up, 1.0) * (1.0 - (1.0 - recover_ratio) * down)
    return np.clip(u, 0.0, 1.0)


def _trail_arc_length(tlat, tlon):
    """등산로 폴리라인의 누적 호장(m). index 0 = 들머리로 간주.
    ⚠️ 실측 trail_network.json 연결 시 노드 순서가 들머리→정상 방향인지 확인 필요."""
    seg = haversine_m(tlat[:-1], tlon[:-1], tlat[1:], tlon[1:])
    return np.concatenate([[0.0], np.cumsum(seg)])


# 비발동 세션 입산 시각 가중 — 오전 집중.
# ⚠️ PLACEHOLDER: 6~19시 균등은 '21%가 실효 일몰 이후 입산'이라는 비현실적 분포가
#    되므로 교체. 실효 암전(≈19:30) 이후 입산은 1% 미만으로 둔다 — 드물지만 실재하는
#    경우이며, 학습 표본으로는 --focus F3 보강셋에서 확보한다.
#    국립공원 입산 시각 통계 확보 시 실분포로 대체(별건 과제).
# ⚠️ 상한 18시 → 17시 (9차 Phase 5). 18·19시 입산은 가중 0.7% 인데도 F3 '즉시 하산'
#    라벨의 최대 공급원이었다(타 아키타입 즉시 하산 280분 중 266분). 일반 등산 세션의
#    입산 시각으로 18시 이후는 야간 산행이며 별도 시나리오다. F3 자기 아키타입은
#    입산시각을 목표 margin 에서 역산하므로 이 분포를 쓰지 않아 영향받지 않는다.
_START_HOURS = np.arange(6, 18)
_START_W = np.array([3, 8, 12, 14, 13, 10, 8, 6, 5, 4, 2, 1], float)
_START_W = _START_W / _START_W.sum()
# A2 박명 시간대 — 새벽(5·6시) 4 : 해질녘(17시) 1
#   ⚠️ 저녁 18시 제외 (9차 Phase 5). 18시 입산은 45분 뒤 18:45 이고 하산 소요를 더하면
#      박명 종료를 넘어간다 — 이는 A2(야생동물 출몰)가 아니라 F3(야간 산행) 사건이다.
#      A2 는 '박명 대역에 산에 있는' 상태만 필요하므로 17시 입산으로 충족된다.
#      실측 근거: F3 '즉시 하산' 우발 공급의 78~98%(시드별)가 wildlife_zone 이었고,
#      이 때문에 F3 단조감소가 시드 4개 중 2개에서 깨졌다.
_A2_TWILIGHT_HOURS = [5, 5, 5, 5, 6, 6, 6, 6, 17, 17]


def _session_sighting(rng, lat, lon, active):
    """
    A2 출몰 지점을 '이 세션 경로가 출몰 구역을 지나는가'로 모델링한다.
    출몰 데이터는 지점 정보이므로, 경로가 구역을 통과할 때만 근접 신호가 뜬다.
      · A2 발동  : 주행 구간 안쪽 한 지점 근처에 배치 → 통과 시 등급 상승 프로파일
      · 그 외    : R_SIGHT_OUTER 밖에 배치 → 세션 전체 prox = 0
    ⚠️ 출몰 데이터 확보 전 대체 정박점.
    """
    if active == "A2":
        t = int(rng.integers(len(lat) // 4, len(lat) * 3 // 4))
        # 경로에서 얼마나 떨어진 구역인지 스윕 → 주의/경고/위험이 골고루 나온다
        off_m = float(rng.uniform(15.0, 430.0))
        ang = rng.uniform(0, 2 * np.pi)
        slat = lat[t] + off_m * np.cos(ang) / 111_320.0
        slon = lon[t] + off_m * np.sin(ang) / (111_320.0 * np.cos(np.radians(lat[t])))
    else:
        # 경로에서 확실히 먼 곳(2~5km) — 출몰 구역 미통과
        d = float(rng.uniform(2000.0, 5000.0))
        ang = rng.uniform(0, 2 * np.pi)
        slat = lat[0] + d * np.cos(ang) / 111_320.0
        slon = lon[0] + d * np.sin(ang) / (111_320.0 * np.cos(np.radians(lat[0])))
    return np.array([slat]), np.array([slon])


# 정상 기상 대역 [OUTCOME_PROXY · 10차 정박]
# 소방청 산악사고 31,526건의 **사고 시점 기상 관측** 에서 풍속 사분위를 기상청
# 강풍주의보 기준(14 m/s)으로 나눈 값. WS p25 1.2 / p75 3.1 → 0.086 / 0.221.
# 종전 발명값 (0.05, 0.20) 과 거의 겹쳤다 — 우연히 맞았던 것이고 이제 근거가 있다.
# ⚠️ 정점(peak 0.78/0.92)은 여전히 PLACEHOLDER — 이 데이터에 극한기상이 없다
#    (WS p99 6.6 m/s < 강풍주의보 14). e2_params 기상 축 주석의 음성 결과 참조.
WX_BASE_RANGE = (0.086, 0.221)
WX_BASE_ANCHOR = "OUTCOME_PROXY:accident_weather WS p25~p75 / 강풍주의보 14m/s"


def _session_weather(rng_w, n_min, active, name):
    """
    E2 기상 신호 3종 방출. 하단은 실측 정박(WX_BASE_RANGE) · 정점은 PLACEHOLDER.

      weather_risk_score              기온급강하율·강수·풍속의 상류 결합값 [0,1]
      weather_deterioration_dur_min   risk ≥ WX_RISK_THRESHOLD 연속 지속(분)
      lightning_flag                  WMO 95·96·99 → 1.0 (하드룰 전용)

    지속시간을 상태기계가 아니라 **신호로 올린다** — E1 에서 확립하고 F3 가 계승한
    원칙. 분단위 오라클이 상태 없이 그대로 표현한다.

    lightning_flag 는 하드룰이 __max 를 참조하므로 dynamic 이어야 한다(E2 는 처음부터
    required_dynamic 에 두었다 — 8차 F3 의 context 오분류 사고를 반복하지 않는다).

    래치 규약: 임계 미달 분에서 지속을 0 으로 리셋한다. 누적만 하면 일시 악화가
    영구히 남아 후반 전 구간이 위험으로 읽힌다.
    """
    base = np.clip(rng_w.uniform(*WX_BASE_RANGE) + rng_w.normal(0, 0.02, n_min),
                   0.0, 1.0)
    if active != "E2":
        return base, np.zeros(n_min), np.zeros(n_min)

    # 악화 개시 시점 — 세션 중반. 초반은 정상 대역이어야 등급 분포가 단조감소한다.
    t0 = int(rng_w.integers(int(n_min * 0.35), int(n_min * 0.60)))
    # ⚠️ 종전 0.92/0.78 은 발명값이었다. ASOS 관측 극한이 있으면 거기서 유도한다
    #    (e2_params.weather_peak_from_extremes — 없으면 종전 값 + PLACEHOLDER).
    import e2_params as _E2P
    _pk_c, _pk_d, _ = _E2P.weather_peak_from_extremes()
    peak = _pk_c if name == "weather_critical" else _pk_d
    ramp = np.linspace(0.0, 1.0, max(n_min - t0, 1)) ** 0.7
    risk = base.copy()
    risk[t0:] = np.clip(base[t0:] + (peak - base[t0:]) * ramp, 0.0, 1.0)

    # 지속 래치
    over = risk >= _E2P.WX_RISK_THRESHOLD
    dur, run = np.zeros(n_min), 0.0
    for i in range(n_min):
        run = run + 1.0 if over[i] else 0.0
        dur[i] = run

    # 낙뢰는 위험 대역 세션의 후반 일부에만. 하드룰(level ≥ 2) 단독 검증용이라
    # 연속 점수에는 넣지 않는다(이중 계산 방지).
    lit = np.zeros(n_min)
    # ⚠️ 종전 0.5 는 근거 없는 값이었다. 기상청 낙뢰연보에서 정박한다
    #    (e2_params.LIGHTNING_P_IN_CRITICAL — 뇌우 대역이면 낙뢰는 동반 현상).
    if name == "weather_critical" and rng_w.random() < _E2P.LIGHTNING_P_IN_CRITICAL:
        ls = int(rng_w.integers(max(n_min - 6, t0), n_min - 1))
        lit[ls:ls + int(rng_w.integers(1, 4))] = 1.0
    return risk, dur, lit


def _fitness_level(rng, age, past_load):
    """
    ⚠️ PENDING 대체 유도: 국민체력100 체력분포 확인 전까지 연령 감쇠 + 개인차.
    확인 후 이 함수만 교체하면 된다(정박점 교체 지점 1곳으로 고정).
    """
    age_term = np.clip(1.05 - (age - 20) * 0.0085, 0.30, 1.0)
    return float(np.clip(age_term + rng.normal(0, 0.12) - 0.10 * past_load, 0.05, 1.0))


def build_sessions(n_sessions=400, n_min=45, out_csv="out/all_sessions.csv",
                   data_dir="data", seed=20260804, focus=None, focus_boost=4.0,
                   sink=None, session_date=None):
    """focus: 발동 시나리오 id 목록(예: ["F3"]). 해당 아키타입 비율을 focus_boost 배로
    올려 **시나리오별 보강 학습셋**을 만든다. 상위 등급 표본이 얇은 문제(F3 즉시 하산
    0.66%)를 클래스 밸런싱으로 풀기 위한 것 — 균형 세션셋과 별도로 생성해 쓴다.
    ⚠️ 보강셋은 등급 분포 단조감소 요건 대상이 아니다(의도적 편향). meta 에 기록된다.

    sink: 행 단위 소비자 callable(dict). 주면 CSV 를 쓰지 않고 sink 로 흘린다.
      SessionSource 가 행 스트림을 받기 위한 이음매다. None 이면 종전과 동일하게
      out_csv 에 쓴다 — 기본 경로의 바이트 출력은 변하지 않는다."""
    rng = np.random.default_rng(seed)
    # 일몰은 날짜의 함수다 — 고정하지 않으면 학습셋이 생성한 날에 매인다.
    session_date = session_date or F3P.SESSION_DATE
    ctx = A1S.load_geo_context(data_dir)
    # 활성 일몰 공급자의 등급을 **런타임** 정박점에 심는다.
    # 정적 ANCHORS 표에만 두면 앵커 게이트가 못 본다(11차에 F3 가 그대로 뚫렸다).
    ctx.setdefault("anchor_origin", {})["sunset"] = str(
        KASI.ACTIVE_PROVIDER.anchor_origin)
    trail_lon0 = float(ctx["trail_lon"][0])
    tlat, tlon = ctx["trail_lat"], ctx["trail_lon"]
    # ⚠️ [11차] 종전에는 **호장(index 0 = 들머리 가정)** 만 썼다. 북한산 실측에서
    #    최장 코스의 양 끝이 들머리에서 618m·1,035m 떨어져 있는 것이 드러났다 —
    #    이 트랙은 들머리에서 시작하지 않는다. 기준점이 틀리면 '남은 하산거리' 가
    #    최대 10km 로 잡히고 일몰 전 하산 불가가 쏟아진다(F3 즉시 하산 34.8%).
    #    실측 들머리까지의 거리 배열이 있으면 **그것을 쓴다**.
    trail_arc = (ctx["trail_exit_dist"] if ctx.get("trail_exit_dist") is not None
                 else _trail_arc_length(tlat, tlon))
    # [12차] F4 잔여거리 정박용 — **노선 총연장**. trail_arc 는 들머리까지의 거리
    # 배열일 수 있어서(실측 trail_exit_dist) 총연장으로 쓸 수 없다. 호장을 따로 잰다.
    _course_arc = _trail_arc_length(tlat, tlon)
    course_total_m = float(_course_arc[-1]) if _course_arc.size else 0.0
    # accident_density 정규화 상한 — **사고점 분포에서 유도한다.**
    # 종전 상수 A1S.ACC_DENSITY_CAP(18.0)은 위험 POI 2개(사고점 66)에 맞춘 값인데,
    # 10차에 실측 POI 43개(사고점 804)로 늘면서 원시 밀도 p99 가 89 까지 올라갔다.
    # 상수를 그대로 두면 **전 분의 17%가 1.0 으로 포화**해 축이 구별력을 잃는다.
    # 앵커가 바뀌면 자동으로 따라오게 로더가 유도한 값을 쓴다.
    acc_cap = float(ctx.get("acc_density_cap") or A1S.ACC_DENSITY_CAP)
    focus = [f.upper() for f in (focus or [])]
    probs = np.array([a[1] for a in ARCHETYPES], float)
    if focus:
        # ⚠️ 오타·미구현 시나리오를 조용히 통과시키면 균형셋과 동일한 데이터가
        #    '분포 요건 면제 보강셋'으로 잘못 표기된다(9차 Phase 2 발견).
        known = {a[2] for a in ARCHETYPES if a[2]}
        unknown = [f for f in focus if f not in known]
        if unknown:
            raise ValueError(
                f"--focus 대상 아키타입이 없습니다: {unknown}\n"
                f"  발동 시나리오를 가진 아키타입: {sorted(known)}\n"
                f"  → 해당 시나리오의 아키타입을 ARCHETYPES 에 먼저 추가하세요.")
        for i, a in enumerate(ARCHETYPES):
            if a[2] in focus:
                probs[i] *= focus_boost
    probs = probs / probs.sum()

    # ── 아키타입 배정: 확률 추첨 → 정원 배정 ─────────────────
    # ⚠️ 9차 Phase 3: 확률 추첨의 표본 편차가 분포 요건을 흔든다. F2 아키타입 2종을
    #    추가하자 sunset_delayed:critical 이 51:22(가중비 1.5 → 실현 2.32)로 치우쳐
    #    F3 등급 단조감소가 깨졌다(지금 하산 1.43% < 즉시 하산 1.57%).
    #    정원 배정은 가중치를 그대로 실현하므로 분포가 세션 수·시드에 흔들리지 않는다.
    quota = np.floor(probs * n_sessions).astype(int)
    rem = n_sessions - int(quota.sum())
    if rem > 0:                        # 잔여는 소수부가 큰 순서로 배분(결정적)
        frac = probs * n_sessions - np.floor(probs * n_sessions)
        # ⚠️ kind="stable" 필수. 가중치가 같은 아키타입은 소수부도 같아지고(예: A1
        #    off_trail_approach 0.10 == A5 cluster_edge 0.10 → frac 0.428571 동일),
        #    기본 정렬(introsort)은 불안정하므로 numpy 버전·플랫폼에 따라 잔여 1건이
        #    다른 아키타입으로 간다. 실제로 두 환경에서 31/32 가 뒤바뀌어 학습셋이
        #    바이트 단위로 재현되지 않았다. stable 이면 ARCHETYPES 선언 순서로 고정된다.
        for i in np.argsort(-frac, kind="stable")[:rem]:
            quota[i] += 1
    plan = np.repeat(np.arange(len(ARCHETYPES)), quota)
    plan = plan[rng.permutation(len(plan))]      # 순서만 추첨(세션 순서 편향 방지)

    cols = META + DYN + CTX
    os.makedirs(os.path.dirname(out_csv) or ".", exist_ok=True)
    counts = {a[0]: 0 for a in ARCHETYPES}
    clamped = 0   # F3 입산시각 역산이 허용 범위에서 잘린 건수(목표 margin 미달성)
    # [결함 수정] 모듈 docstring 이 meta.f3_risk_from_other_archetypes 에 감사 기록한다고
    #   적어 두었으나 구현이 없었다. 이 누락 때문에 F3 '즉시 하산' 의 대부분이 타
    #   아키타입의 우발적 늦은 입산에서 나온다는 사실이 드러나지 않았고, 아키타입을
    #   추가할 때마다 단조감소 요건이 흔들렸다(시드 4개 중 2개 실패). 이제 기록한다.
    #   판정 경계는 F3 하드룰과 동일하게 margin ≤ 0(일몰 전 하산 불가)을 쓴다.
    f3_incidental = {}
    pv = (f"{AP.A1_PARAM_VERSION}|{FP.F4_PARAM_VERSION}|"
          f"{AP2.A2_PARAM_VERSION}|{EP.E1_PARAM_VERSION}|"
          f"{F3P.F3_PARAM_VERSION}|{F2P.F2_PARAM_VERSION}|"
          f"{A5P.A5_PARAM_VERSION}")

    # sink 가 있으면 파일을 열지 않는다. emit 한 곳만 갈아끼우므로 아래 생성 루프는
    # 두 경로에서 완전히 동일하게 돈다 — 합성/DB 가 같은 행 규격을 내는 근거.
    _fp = open(out_csv, "w", newline="", encoding="utf-8") if sink is None else None
    try:
        if _fp is not None:
            _w = csv.DictWriter(_fp, fieldnames=cols); _w.writeheader()
            emit = _w.writerow
        else:
            emit = sink
        for sid in range(n_sessions):
            arch = ARCHETYPES[int(plan[sid])]
            name, _, active, target_rng = arch
            counts[name] += 1
            age = int(rng.integers(20, 80))
            gender = "M" if rng.random() < 0.62 else "F"
            # A2 출몰 시간대 = 박명. 20~21시는 박명이 아니라 야간이므로 제외하고,
            # 박명 중에서도 새벽을 4:1 로 가중한다(새벽 입산은 흔하고 저녁 입산은
            # 드문 실제 등산 행태). ⚠️ A2 설계 변경 — 분포 재검증 완료(9차).
            hour = (int(rng.choice(_A2_TWILIGHT_HOURS)) if active == "A2"
                    else int(rng.choice(_START_HOURS, p=_START_W)))

            # ── 궤적 (A1 아키타입만 이탈) ──
            # A5 는 이탈 시나리오가 아니므로 궤적 이탈을 걸지 않는다. target_rng 는
            # 클러스터 배치 목표거리로만 쓴다(A1 의 POI 접근 목표거리와 의미가 다르다).
            trk_target = None if active == "A5" else target_rng
            lat, lon = A1S.build_track(rng, ctx, (name, active, trk_target), n_min)

            # ── A5 실좌표 정박 (10차) ──
            # A5 아키타입 세션은 **세션 로컬 프레임 전체**(궤적·지정로·위험 POI·사고점)를
            # 실측 사고 클러스터 중심으로 강체 평행이동한다. 궤적만 옮기면 지정로·POI 가
            # 청계산 대체 프레임에 남아 off_trail_dist_m·dist_to_hazard_m 가 수십 km 로
            # 튄다. 반대로 클러스터만 실좌표로 두면 emit 되는 user_lat/user_lon 과
            # dist_to_accident_cluster_m 이 서로 모순되는 값이 된다(프레임 불일치).
            # 강체 이동이면 내부 상대 기하가 전부 보존되므로 A1 축의 실현값이 유지된다.
            # 잔차: 위도 0.24° 이동(청계산 37.44° → 북한산 37.69°)으로 cos(lat) 이
            #       0.4% 변해 동서 방향 거리에 0.4% 미만 오차가 남는다. 등급 컷 대비
            #       무시 가능하며, 아래 회귀 테스트로 확인한다.
            rng_a5 = np.random.default_rng((int(seed) * 1_000_003 + sid) ^ 0xA5A5)
            f_hz_lat, f_hz_lon = ctx["hz_lat"], ctx["hz_lon"]
            f_tr_lat, f_tr_lon = ctx["trail_lat"], ctx["trail_lon"]
            f_ac_lat, f_ac_lon = ctx["acc_lat"], ctx["acc_lon"]
            f_lon0 = trail_lon0
            cl_real = (A1S.sample_cluster_full(rng_a5, ctx,
                                               high_density=(name == "cluster_core"))
                       if active == "A5" else None)
            if cl_real is not None:
                cl_d_attr, cl_s_attr, r_lat, r_lon, r_elev, r_slope, r_mtn = cl_real
                cl_target = float(rng_a5.uniform(*target_rng))
                lat_pre, lon_pre = lat, lon
                lat, lon = A1S.shift_track_to(lat, lon, r_lat, r_lon, cl_target, rng_a5)
                # 실제 적용된 이동량 = 평행이동이므로 어느 인덱스로 재도 같다.
                shift_lat = float(lat[0]) - float(lat_pre[0])
                shift_lon = float(lon[0]) - float(lon_pre[0])
                f_hz_lat, f_hz_lon = f_hz_lat + shift_lat, f_hz_lon + shift_lon
                f_tr_lat, f_tr_lon = f_tr_lat + shift_lat, f_tr_lon + shift_lon
                f_ac_lat, f_ac_lon = f_ac_lat + shift_lat, f_ac_lon + shift_lon
                f_lon0 = f_lon0 + shift_lon
                cl_lat, cl_lon = r_lat, r_lon
                # 실측 고도·경사 주입. 종단경사는 클러스터 slope_mean_deg 의 tan.
                # 439 클러스터 실측 분포: 중위 19.2° · p75 25.0° · p90 29.2° · 최대 50.5°
                # → a5_params SLOPE_LO=25(p75) / SLOPE_HI=50(관측 상한) 과 정합.
                #   종전 대체값 ALT_GRADE=0.10(5.7°) 은 이 대역에 못 닿아 A5 경사축이
                #   영구 미발동이었다(F2 altitude_m XFAIL 과 같은 유형의 사각).
                f_base_alt, f_grade = r_elev, float(np.tan(np.radians(r_slope)))
            else:
                f_base_alt, f_grade = None, None

            alt = A1S.altitude_field(lat, lon, f_hz_lat, f_hz_lon, f_lon0,
                                     base_alt_m=f_base_alt, grade=f_grade,
                                     relief_wave_m=ctx.get("relief_wave_m"))

            # ── A1 공간 신호 ──
            _a1 = D.a1_spatial(
                lat, lon, alt,
                hz_lat=f_hz_lat, hz_lon=f_hz_lon, hz_type=ctx["hz_type"],
                trail_lat=f_tr_lat, trail_lon=f_tr_lon,
                acc_lat=f_ac_lat, acc_lon=f_ac_lon,
                age=age, age_risk_table=ctx["age_risk_table"],
                acc_radius_m=A1S.ACC_RADIUS_M, acc_density_cap=acc_cap)
            dist, hztype = _a1["dist_to_hazard_m"], _a1["hazard_type"]
            off, slope = _a1["off_trail_dist_m"], _a1["slope_deg"]
            appr, dens = _a1["approaching_flag"], _a1["accident_density"]
            agew = _a1["age_risk_weight"]

            # ── A5 공간 신호 ──
            # 클러스터를 궤적 기준으로 배치한다(이탈 없음 — A5 는 지정로가 다발 구간을
            # 지나는 시나리오다). A5 아키타입이 아니면 R_CLUSTER_OUTER 밖으로 보내
            # A5 가 침묵하게 한다 — 없으면 타 시나리오 세션에서 A5 가 함께 발동한다.
            # ⚠️ 공유 rng 를 쓰면 안 된다. A5 추첨을 공유 스트림에 끼우면 그 뒤의 모든
            #    신호(생체·일몰·부하)가 밀려서 **타 시나리오의 등급 분포가 바뀐다.**
            #    실제로 F3 단조감소가 깨졌다(지금 하산 1.08% < 즉시 하산 1.22%).
            #    세션별 독립 스트림을 파생해 기존 시나리오의 실현값을 보존한다.
            # rng_a5 는 위 실좌표 정박 블록에서 이미 파생했다(세션별 독립 스트림).
            # cl_real 이 없는 경로(비-A5 세션 · 좌표 없는 구 앵커)는 9차 동작을 그대로
            # 유지한다 — 합성 배치 + 속성 독립 추출. 추첨 순서를 보존해 기존 세션의
            # 실현값이 바뀌지 않게 분기 안에 가둔다.
            if cl_real is None:
                cl_target = (float(rng_a5.uniform(*target_rng)) if active == "A5"
                             else float(rng_a5.uniform(*A1S.CLUSTER_FAR_RANGE_M)))
                cl_lat, cl_lon = A1S.place_session_cluster(rng_a5, lat, lon, cl_target)
                cl_d_attr, cl_s_attr = A1S.sample_cluster_attrs(
                    rng_a5, ctx, high_density=(name == "cluster_core"))
            # 반경 밖 속성 0 게이팅은 derive.a5_cluster 안에 있다(사유 동봉).
            _a5 = D.a5_cluster(lat, lon, cl_lat, cl_lon, cl_d_attr, cl_s_attr,
                               r_outer=A5P.R_CLUSTER_OUTER)
            cl_dist = _a5["dist_to_accident_cluster_m"]
            cl_dens = _a5["accident_cluster_density"]
            cl_sev = _a5["accident_severity"]

            # ── F4 신호 ──
            past_load = float(np.clip(rng.beta(2, 4) + (0.25 if active == "F4" else 0), 0, 1))
            fitness = _fitness_level(rng, age, past_load)
            if active == "F4":
                fitness = float(np.clip(fitness * rng.uniform(0.35, 0.60), 0.05, 1.0))
            # 잔여거리: 코스 총연장에서 진행분을 뺀다
            # ⚠️ 종전에는 총연장이 **난수**였다 — 같은 등산로인데 세션마다 코스
            #    길이가 달랐고, anchor_map 이 이 신호를 trail_route·descent_ref 에
            #    기대는 것으로 선언하고 있는데 실제로는 아무 정박점도 안 썼다.
            #    DB 경로는 이미 GPX 링크 호장을 쓰고 있었다(유형 C — 조용한 불일치).
            #    플래그를 켜면 등산로 폴리라인의 실제 호장을 쓴다. 정박 강도는
            #    그 폴리라인의 등급을 따라간다(f4_params.REMAIN_FROM_TRAIL_ARC).
            # 🔴 추첨은 **플래그와 무관하게 항상** 한다. 켤 때 rng.uniform 을
            #    건너뛰면 이후 추첨이 한 칸씩 밀려 F4 와 무관한 시나리오 신호가
            #    전부 바뀐다 — 그러면 전/후 비교가 F4 의 효과를 재지 못한다.
            #    (같은 사고를 f2 stress 전용 스트림에서 이미 한 번 막아 뒀다.)
            _rand_total = float(rng.uniform(3200, 6500))
            if FP.REMAIN_FROM_TRAIL_ARC and course_total_m > 0.0:
                total = course_total_m * (FP.REMAIN_ARC_F4_MULT
                                          if active == "F4" else 1.0)
            else:
                total = _rand_total * (1.25 if active == "F4" else 1.0)
            prog, remaining = D.track_progress(lat, lon, total)
            base_diff = rng.uniform(0.20, 0.55)
            if active == "F4":
                base_diff = rng.uniform(0.65, 0.95)
            trail_diff = np.clip(base_diff + 0.25 * np.clip(
                (slope - FP.SLOPE_LO) / (FP.SLOPE_HI - FP.SLOPE_LO), 0, 1), 0, 1)

            # ── A2 신호 ──
            sight_lat, sight_lon = _session_sighting(rng, lat, lon, active)
            d_sight, _, _ = nearest_hazard(lat, lon, sight_lat, sight_lon)
            if active == "A2":
                recency = float(rng.uniform(1.0, 60.0))
                grade = float(rng.uniform(0.35, 1.0))
            else:
                recency = float(rng.uniform(40.0, 200.0))
                grade = float(rng.uniform(0.05, 0.45))
            motion_anom = np.abs(rng.normal(0, 0.45, n_min))
            if active == "A2":
                # 출몰 반경 근처에서 이상행동(급정지·회피) 발생
                near = np.clip(1.0 - d_sight / AP2.R_SIGHT_OUTER, 0, 1) ** 2
                motion_anom += near * rng.uniform(1.8, 3.4)

            # ── E1 신호 ──
            impact = np.zeros(n_min)
            no_motion = np.zeros(n_min)
            no_resp = np.zeros(n_min)
            n_eff = n_min          # E1 은 구조 요청 발동 직후 세션이 끝난다
            if active == "E1":
                t_fall = int(rng.integers(20, max(n_min - 8, 21)))
                impact[t_fall] = float(rng.uniform(2.8, 5.5))
                k = n_min - t_fall
                no_motion[t_fall:] = np.minimum(np.arange(k), 14.0)
                lag = int(rng.integers(1, 4))
                if t_fall + lag < n_min:
                    no_resp[t_fall + lag:] = np.minimum(
                        np.arange(n_min - t_fall - lag), 12.0)
                # E-Call(구조 요청)이 나가면 세션 종료 → 종단 상태가 데이터를 잠식하지 않음
                n_eff = min(n_min, t_fall + lag + int(EP.T3_NO_RESPONSE_MIN) + 2)
            else:
                impact += np.abs(rng.normal(0, 0.18, n_min))
                # 정상 휴식으로 인한 짧은 무움직임
                if rng.random() < 0.45:
                    t0 = int(rng.integers(5, n_min - 4))
                    no_motion[t0:t0 + int(rng.integers(1, 3))] = rng.uniform(1, 2.5)

            # 충격 래치 — 순간 g 를 유효창 동안 유지 (규칙이 아니라 신호로 지속성 표현)
            impact_peak, impact_recency = D.impact_latch(
                impact, threshold_g=EP.IMPACT_G_THRESHOLD,
                latch_min=EP.IMPACT_LATCH_MIN)

            # ── 생체 (접근·부하·낙상 반응 통합) ──
            hr, hr_z, maxhr = A1S.build_biometrics(rng, age, gender, dist, off, n_min)
            if active == "F4":
                hr = np.minimum(hr + 14.0 * np.clip(trail_diff, 0, 1), maxhr * 0.98)
                hr_z = hr_z + 1.4 * np.clip(trail_diff, 0, 1)
            if active == "A2":
                hr = np.minimum(hr + 12.0 * np.clip(motion_anom / 3.0, 0, 1), maxhr * 0.98)
                hr_z = hr_z + 1.6 * np.clip(motion_anom / 3.0, 0, 1)
            if active == "E1":
                hr_z = hr_z + 3.2 * (no_motion > 0)
                hr = np.minimum(hr + 18.0 * (no_motion > 0), maxhr * 0.99)
            f1_crit = None
            if active == "F1":
                # 급성 과부하 — 정상 산행에서 시작해 정점까지 단조 상승.
                # hr_z 는 **정본 식으로 심박에서 유도**한다(따로 주입하지 않는다).
                # 종전 risk_synth 위험 프로파일의 hr_z_peak=14 는 정본 정의로
                # 환산하면 261bpm 이라 쓸 수 없다 — 그 값도 옛 프레임이었다.
                u = f1_critical_ramp(rng, n_min)
                hr = np.minimum(
                    maxhr * (F1P.F1_RATIO_BASE
                             + u * (F1P.F1_RATIO_PEAK - F1P.F1_RATIO_BASE))
                    + rng.normal(0, 1.6, n_min), maxhr * 0.995)
                hr_z = (hr - HA.REST_REF) / HA.STD_REF   # 정본 — 따로 주입하지 않는다
                f1_crit = u

            # ── F2 신호: 기기 산출 스트레스 점수(0~100) ──
            # 공용 rng 를 쓰지 않는다. 추첨 순서가 밀리면 기존 8아키타입의 모든 신호가
            # 바뀌어 F1 세션 동치가 깨진다 → 세션 전용 독립 스트림.
            rng_stress = np.random.default_rng([int(seed), 0xF2, sid])
            f2_psycho = None
            if active == "F2":
                # 목표 점수는 **컷오프에서 유도**한다(하드코딩 금지). 컷오프가 Phase 3
                # 역산으로 바뀌면 이 궤적이 자동 추종한다.
                u_peak = f2_load_for_score(F2P.TARGET_SCORE_AT_CUT[name])
                if u_peak is None:
                    raise ValueError(
                        f"[{name}] 목표 {F2P.TARGET_SCORE_AT_CUT[name]:.3f} 도달 불가 — "
                        f"축을 다 밀어도 최대 {float(f2_rep_at_load(1.0)[0]):.4f}. "
                        f"컷오프 또는 축 상수를 먼저 조정하세요.")
                u_t = f2_load_profile(rng_stress, n_min, u_peak)
                ax = f2_load_signals(u_t)
                # 생체를 목표 궤적으로 덮어쓴다(부분 부하이므로 F1 경고 대역 밖)
                hr = np.minimum(ax["hr_ratio_maxhr"] * maxhr
                                + rng_stress.normal(0, 1.8, n_min), maxhr * 0.98)
                hr_z = np.clip(ax["hr_z_personal"]
                               + rng_stress.normal(0, 0.18, n_min), 0.0, None)
                f2_spo2 = np.clip(ax["spo2_min_pct"]
                                  + rng_stress.normal(0, 0.35, n_min), 86, 100)
                # 스트레스는 2성분 모델을 유지하고 잔차만 주입
                base_mid = float(np.mean(F2P.STRESS_BASE_RANGE))
                exert_est = np.clip((ax["hr_ratio_maxhr"] - F2P.HR_OVER_LO)
                                    / (F2P.HR_OVER_HI - F2P.HR_OVER_LO), 0, 1)
                f2_psycho = ax["stress_index"] - (
                    base_mid + F2P.STRESS_EXERTION_COUPLING
                    * (F2P.STRESS_SCALE_MAX - base_mid) * exert_est)
                # 체력은 역산 기준값 근방으로 둔다(목표 점수가 이 값을 전제로 계산됨)
                fitness = float(np.clip(
                    F2P.LOAD_FITNESS_REF + rng_stress.normal(0, 0.06), 0.05, 1.0))
            hr_ratio_v = np.minimum(hr / maxhr, 1.2)
            stress = _stress_index(rng_stress, hr_ratio_v, psycho=f2_psycho)

            heat = float(rng.uniform(18, 34))
            if active == "F2":
                # 기상은 세션 상수이므로 정점 u 에 해당하는 값으로 고정한다.
                # heat 단독으로는 등급이 오르지 않는다(불변식 [2b-F2] 로 검사).
                lo_h, hi_h = F2P.LOAD_AXES["heat_index"]
                heat = float(np.clip(lo_h + u_peak * (hi_h - lo_h), 18.0, 34.0))
            spo2 = np.clip(98.0 - 2.4 * np.clip(hr_z / 6.0, 0, 1)
                           + rng.normal(0, 0.6, n_min), 86, 100)
            if active == "F4":
                spo2 = np.clip(spo2 - rng.uniform(1.5, 4.5), 84, 100)
            if active == "F2":
                spo2 = f2_spo2          # 피로도 축 목표 궤적(검증표 '피로도')
            if f1_crit is not None:
                # 저산소는 규격 F1 3요소의 하나다. 심박만 올리면 e1 이 위험에
                # 못 닿는다 — 실측 대역에서 spo2_drop 이 0.3 가중을 다 쓴다.
                spo2 = np.clip(
                    F1P.F1_SPO2_BASE
                    - f1_crit * (F1P.F1_SPO2_BASE - F1P.F1_SPO2_PEAK)
                    + rng.normal(0, 0.4, n_min), 80.0, 100.0)
            speed = D.minute_speed_m(lat, lon)
            speed = np.where(no_motion > 0, 0.0, speed)
            steps = np.clip(speed * rng.uniform(1.5, 1.9) + rng.normal(0, 6, n_min), 0, None)
            acc_prior = float(np.clip(dens.mean() * 1.2, 0, 1))

            # ── F3 신호 (일몰 → 하산 권고) ──
            # ① 들머리까지 잔여거리: 최근접 등산로 노드의 호장 + 복귀(이탈) 거리
            # ⚠️ **반드시 f_tr_* (이동된 지정로)** 를 써야 한다. 10차에 A5 세션 프레임을
            #    실좌표로 평행이동하면서 궤적(lat/lon)만 옮기고 여기서 tlat/tlon(미이동)
            #    을 그대로 참조해 **F3 잔여거리가 전 세션 상수로 붕괴했다.**
            #    설악산으로 옮긴 세션은 청계산 지정로 전 노드가 125km 등거리라
            #    argmin 이 끝점에 고정되고, descent_dist 가 trail_arc[-1]=4,218m 로
            #    박혀 expected_descent_min 이 2배로 부풀었다(42.6 → 81.5분).
            #    F3 는 READY 이므로 오염된 피처가 학습에 그대로 들어갔다.
            #    trail_arc 는 호장이므로 평행이동에 불변 — 인덱스만 바로잡으면 된다.
            descent_dist = D.descent_distance(lat, lon, f_tr_lat, f_tr_lon,
                                              trail_arc, off)
            # ② 관측 하산 속도(최근 N분 평활) — 급감속 조기 포착용 보조 신호
            #    speed[0] 은 차분 구조상 무조건 0 이다(관측 없음 ≠ 정지) → 인공물 제거.
            #    no_motion 으로 인한 진짜 0 은 그대로 남긴다.
            desc_speed, sp_obs = D.observed_descent_speed(
                speed, window_min=F3P.DESCENT_SPEED_WINDOW_MIN)
            if active == "F3" and name == "sunset_critical":
                # 심각 아키타입: 후반 지연(주저앉음) — expected_descent 를 밀어올린다
                t_slow = int(rng.integers(n_min // 3, max(n_min - 6, n_min // 3 + 1)))
                desc_speed[t_slow:] *= rng.uniform(0.35, 0.70)
            # ③ 개인 하산 속도 추정 — **인과적**(시점 t 까지만 본다).
            #    × DESCENT_SPEED_FACTOR. ⚠️ 값을 여기 적지 않는다 —
            #    14차에 1.0(근거없음) → 실측 정박으로 바뀌었고, 종전
            #    주석은 '(=1.0)' 이라고 적혀 있었다. 값은 f3_params 가 안다.
            expected_descent, pers_speed = D.expected_descent_min(
                descent_dist, sp_obs,
                min_samples=F3P.DESCENT_SPEED_MIN_SAMPLES,
                factor=float(ctx.get("descent_speed_factor")
                             or F3P.DESCENT_SPEED_FACTOR),
                floor_mpm=F3P.DESCENT_SPEED_FLOOR_MPM,
                no_obs_fallback_mpm=F3P.GIS_FLINK_WALK_SPEED_MPM)
            # ④ 일몰 정박점 — 공급자 경유(KASI 연결 시 ACTIVE_PROVIDER 만 교체).
            #    아키타입과 무관하게 **현실 범위에서** 뽑는다. 시각은 공유축이므로
            #    여기를 조작해 격리하면 일몰이 정오로 오는 비현실 데이터가 된다.
            # ⚠️ 날짜를 **명시**한다. 생략하면 공급자가 date.today() 로 떨어져
            #    학습셋이 생성한 날에 매인다(11차 실측: 두 환경의 첫 어긋난 칸이
            #    sunset_clock_min 이었다 — 좌표는 같고 날짜만 달랐다).
            dark_eff_clock = KASI.ACTIVE_PROVIDER.dark_eff_clock_min(
                rng, float(lat[0]), float(lon[0]), session_date)
            twilight_end_clock = dark_eff_clock + F3P.terrain_shade_min(
                float(lat[0]), float(lon[0]))
            sunset_clock = twilight_end_clock - F3P.CIVIL_TWILIGHT_MIN
            # ⑤ F3 아키타입은 목표 margin 에서 **입산 시각**을 역산한다.
            #    최악 분 margin = dark_eff − start_clock − K,  K = max(t + expected[t])
            #    (초기 구현은 expected[0] 을 K 로 잘못 써서 대역이 흘러갔다)
            if active == "F3":
                K = float(np.max(np.arange(n_min, dtype=float) + expected_descent))
                tgt = float(rng.uniform(*(F3P.MARGIN_TARGET_DELAYED
                                          if name == "sunset_delayed"
                                          else F3P.MARGIN_TARGET_CRITICAL)))
                sc = dark_eff_clock - K - tgt
                lo, hi = F3P.START_CLOCK_RANGE
                start_clock = float(np.clip(sc, lo, hi))
                if abs(start_clock - sc) > 1e-9:
                    clamped += 1        # 목표 margin 미달성 — 감사 기록
                hour = int(np.clip(start_clock // 60, 0, 23))
            else:
                start_clock = hour * 60.0 + float(rng.integers(0, 60))
            clock = start_clock + np.arange(n_min, dtype=float)
            # 정본 margin 정의는 derive.sunset_signals 안에 있다(상류 1회 정의).
            min_to_sunset, sunset_margin = D.sunset_signals(
                clock, dark_eff_clock, expected_descent)
            # 감사 기록 — 선언만 되어 있고 **쓰는 곳이 없었다**(10차 검토 지적).
            # F3 하드룰과 같은 경계(margin ≤ 0 = 일몰 전 하산 불가)로, F3 가 아닌
            # 아키타입에서 우발적으로 위험 대역에 든 건수를 센다. 이 값이 비어 있어서
            # 'F3 즉시 하산의 대부분이 타 아키타입에서 나온다' 는 사실이 안 보였고,
            # 실제로 A5 실좌표 정박 때 F3 잔여거리 붕괴를 놓치는 데 기여했다.
            if active != "F3" and bool(np.any(sunset_margin <= 0.0)):
                f3_incidental[name] = f3_incidental.get(name, 0) + 1


            # ── E2 신호: 기상 급변 + 사용자 이상 ──
            # 세션 전용 독립 스트림. 공용 rng 를 쓰면 기존 10 아키타입의 추첨이 밀린다
            # (9차에 A5 추첨이 F3 분포를 깨뜨린 그 사고).
            rng_e2 = np.random.default_rng([int(seed), 0xE2, sid])
            wx_risk, wx_dur, lightning = _session_weather(rng_e2, n_min, active, name)
            if active == "E2":
                # 목표 joint 를 컷오프에서 역산해 생체 축을 배정한다(하드코딩 금지).
                #   하산 권고 ← 기상 급변 O · 사용자 이상은 **임계 미달**(gate 1)
                #              hr_z 2.5 < HR_Z_THRESHOLD 3.0, no_motion 2 < 3.0
                #              → 하드룰 미발동, 컷오프로만 판정 = level 2 대역 확보
                #   E-Call    ← 2축 동시(gate 2) → 하드룰 level ≥ 3
                # ⚠️ 종전 hz_t=3.0 은 임계와 정확히 같아 deteriorating 이 전부 gate 2 로
                #    올라갔고 level 2 가 통째로 비었다(E-Call 2.12% > 하산권고 0.00%).
                crit = (name == "weather_critical")
                hz_t, nm_t = (4.5, 5.0) if crit else (2.5, 2.0)
                # 생체 이상은 기상 악화와 동시에 시작하지 않는다. 악화가 심해진 뒤
                # 따라온다 — critical 은 악화 구간 후반 40% 에서만 2축 동시(gate 2)가
                # 성립하게 두어 E-Call 공급을 줄인다. 종전에는 악화 전 구간이 gate 2 로
                # 올라가 E-Call(1.01%)이 하산권고(0.19%)를 역전했다.
                on = wx_dur > 0
                if crit:
                    thr = np.max(wx_dur) * 0.60
                    on = wx_dur >= max(thr, 1.0)
                # ⚠️ 잡음·상한을 **악화 구간에만** 건다. 전 구간에 걸면 E2 세션이
                #    다른 아키타입과 구별되는 지문이 생긴다(10차 검토 지적).
                #    종전 np.maximum(hr_z, where(on,hz_t,hr_z)+noise) 는 비악화 분에도
                #    max(0, N(0,0.15)) ≈ +0.06 의 **양수 전용** 편향을 넣었고,
                #    np.minimum(..., maxhr*0.58) 은 비악화 분까지 0.58 로 잘라
                #    hr_ratio_maxhr ≤ 0.58 하나로 E2 세션이 100% 식별됐다.
                _nz = rng_e2.normal(0, 0.15, n_min)          # draw 수 보존
                hr_z = np.where(on, np.maximum(hr_z, hz_t + _nz), hr_z)
                no_motion = np.maximum(no_motion, np.where(on, nm_t, 0.0))
                # hr 은 과부하존(ratio 0.6) 아래로 유지 — F1 경고 대역에 들어가지 않게.
                # 상한은 부스트가 걸린 분에만 적용한다(비악화 분은 정상 산행 심박).
                hr = np.where(on, np.minimum(hr + 6.0, maxhr * 0.58), hr)

            for t in range(n_eff):
                emit({
                    "session_id": sid, "minute_idx": t,
                    "persona_name": f"s_{sid:04d}", "age": age, "gender": gender,
                    "situation": name, "active_scenario": (active or "none"),
                    "user_lat": round(float(lat[t]), 7),
                    "user_lon": round(float(lon[t]), 7),
                    "altitude_m": round(float(alt[t]), 2),
                    "hazard_type": (hztype[t] if hztype is not None else ""),
                    "label_origin": "SCENARIO_VIRTUAL", "param_versions": pv,
                    "clock_min": round(float(clock[t]), 1),
                    "sunset_clock_min": round(sunset_clock, 1),
                    "twilight_end_clock_min": round(twilight_end_clock, 1),
                    "descent_dist_m": round(float(descent_dist[t]), 1),
                    "hr_mean_bpm": round(float(hr[t]), 2),
                    "hr_ratio_maxhr": round(float(min(hr[t] / maxhr, 1.2)), 4),
                    "hr_z_personal": round(float(hr_z[t]), 4),
                    "spo2_min_pct": round(float(spo2[t]), 2),
                    "stress_index": round(float(stress[t]), 2),
                    "steps_1min": round(float(steps[t]), 1),
                    "speed_mean_mpm": round(float(speed[t]), 2),
                    "dist_to_hazard_m": round(float(dist[t]), 2),
                    "off_trail_dist_m": round(float(off[t]), 2),
                    "slope_deg": round(float(slope[t]), 3),
                    "approaching_flag": float(appr[t]),
                    "accident_density": round(float(dens[t]), 4),
                    "dist_to_accident_cluster_m": round(float(cl_dist[t]), 2),
                    "accident_cluster_density": round(float(cl_dens[t]), 4),
                    "accident_severity": round(float(cl_sev[t]), 4),
                    "remaining_dist_m": round(float(remaining[t]), 1),
                    "trail_difficulty": round(float(trail_diff[t]), 4),
                    "dist_to_sighting_m": round(float(d_sight[t]), 2),
                    "motion_anomaly": round(float(motion_anom[t]), 4),
                    "impact_g": round(float(impact[t]), 4),
                    "impact_peak_g": round(float(impact_peak[t]), 4),
                    "impact_recency_min": round(float(impact_recency[t]), 2),
                    "no_motion_dur_min": round(float(no_motion[t]), 2),
                    "no_response_dur_min": round(float(no_resp[t]), 2),
                    "min_to_sunset": round(float(min_to_sunset[t]), 2),
                    "expected_descent_min": round(float(expected_descent[t]), 2),
                    "descent_speed_mpm": round(float(desc_speed[t]), 2),
                    "sunset_margin_min": round(float(sunset_margin[t]), 2),
                    "weather_risk_score": round(float(wx_risk[t]), 4),
                    "weather_deterioration_dur_min": round(float(wx_dur[t]), 1),
                    "lightning_flag": float(lightning[t]),
                    "cumulative_min": t,
                    "heat_index": round(heat, 2),
                    "accident_prior": round(acc_prior, 4),
                    "age_risk_weight": round(agew, 4),
                    "fitness_level": round(fitness, 4),
                    "past_load": round(past_load, 4),
                    "sighting_recency_h": round(recency, 2),
                    "animal_risk_grade": round(grade, 4),
                    "hour_of_day": hour,
                })
    finally:
        if _fp is not None:
            _fp.close()

    meta = {"n_sessions": n_sessions, "n_min": n_min, "seed": seed,
            "session_date": session_date.isoformat(),
            "max_hr_method": A1S.MAX_HR_METHOD,
            "archetype_counts": counts, "param_versions": pv,
            "f3_start_clock_clamped": clamped,
            "f3_risk_from_other_archetypes": dict(
                sorted(f3_incidental.items(), key=lambda kv: -kv[1])),
            "focus": focus or None,
            "focus_boost": (focus_boost if focus else None),
            "distribution_requirement": ("면제(보강셋 — 의도적 편향)" if focus
                                        else "등급 분포 단조감소 적용"),
            "a1_profile": AP.A1_PROFILE,
            "label_origin": "SCENARIO_VIRTUAL",
            # ⚠️ 정적 ANCHORS 만 실으면 **앵커 파일이 없어도 meta 가 MEASURED 라고
            #    말한다.** hazard_poi.json / accident_cluster_anchor.json 을 지우고
            #    돌리면 A5 등급이 99.21/0/0.79/0 로 붕괴하는데 meta 는 그대로였다
            #    (10차 검토 지적). 로더 런타임 상태를 병합해 폴백을 드러낸다.
            "anchor_origin": _merged_anchors(ctx),
            "anchor_runtime": dict(ctx.get("anchor_origin") or {}),
            "anchor_fallback": sorted(
                k for k, v in (ctx.get("anchor_origin") or {}).items()
                if str(v).startswith(("PLACEHOLDER", "PENDING"))),
            # 🔴 [14차] **이 산출물이 어느 정박점 위에서 만들어졌는가.**
            #    없으면 나중에 '지금의 정박점' 과 '그때의 meta' 가 어긋나도
            #    아무도 모른다 — age_risk 정박 직후 실제로 그렇게 어긋났다.
            "anchor_synth_md5": _DM.anchor_synth_md5(data_dir),
            **_scenario_status(cols, ctx)}
    json.dump(meta, open(os.path.splitext(out_csv)[0] + "_meta.json", "w",
                         encoding="utf-8"), ensure_ascii=False, indent=2)
    return out_csv, meta


# 시나리오 → 그 시나리오의 판정을 좌우하는 런타임 앵커 키.
# 이 앵커가 폴백이면 라벨의 근거가 사라지므로 READY 에서 내린다.
# ── 앵커 게이트 ────────────────────────────────────────────
# ⚠️ [11차] 종전에는 {"A5": ("accident_cluster",), "A1": ("hazard_poi",)} 로
#    **손으로 적힌 3개**였다. 앵커는 20개인데 3개만 봤다는 뜻이고, 나머지 6종은
#    정박점이 폴백해도 검사조차 되지 않은 채 '학습 가능' 으로 나갔다.
#    (실제로 작업 PC 에서 일몰이 추첨인 상태로 F3 가 통과했다.)
#    이제 **시나리오가 쓰는 신호에서 유도한다** — 손으로 적는 목록은 늘 뒤처진다.
_ANCHOR_GATE_CACHE = {}
ANCHOR_GATE = _ANCHOR_GATE_CACHE      # 종전 이름 유지(외부 참조 보존)


def anchor_gate():
    """시나리오 → 그 시나리오가 기대는 정박점 키들.

    scenario_spec 을 import 해야 하는데 그쪽이 이 모듈을 참조하므로(순환)
    최초 호출 때 채운다."""
    if not _ANCHOR_GATE_CACHE:
        import scenario_spec as SS
        for sid, spec in SS.REGISTRY.items():
            dyn, ctx_sig = spec.signals()
            keys = AM.anchors_for_signals(list(dyn) + list(ctx_sig))
            if keys:
                _ANCHOR_GATE_CACHE[sid] = tuple(keys)
    return _ANCHOR_GATE_CACHE


def label_evidence(scenario_ids=None, runtime=None):
    """시나리오별 **근거 등급 장부**.

    두 축을 구별해 적는다 — 섞으면 둘 다 못 읽는다.
      정적(static)  : 그 정박점이 애초에 무엇인가 (ANCHORS 표)
      런타임(runtime): 이번 실행에서 실제로 무엇이 붙었는가 (파일이 없으면 폴백)

    시나리오의 등급은 **가장 약한 정박점**이 정한다. 강한 것 하나로 약한 것을
    가릴 수 없다 — 'A5 는 MEASURED 4종' 이라고 말하면서 terrain 이
    PROJECT_DERIVED 인 것을 빼놓으면 그게 과장이다.
    """
    import scenario_spec as SS
    rt = dict(runtime or {})
    out = {}
    for sid in (scenario_ids or list(SS.REGISTRY)):
        rkeys = anchor_gate().get(sid, ())
        run = {k: AM.grade_of(rt[k]) for k in rkeys if k in rt}
        # ⚠️ 같은 정박점을 정적 표와 런타임이 둘 다 말하면 **런타임이 정본**이다.
        #    정적 표는 '무엇을 기대하는가' 이고 런타임은 '이번에 실제로 붙은 것' 이다.
        #    실제로 사고 좌표 6,664점을 적재한 뒤에도 정적 표의
        #    "A1_accident: PLACEHOLDER (좌표 로딩 대기)" 가 남아 A1 을 계속
        #    근거없음이라고 말했다(북한산 이설 직후 실측).
        superseded = {}
        static = {}
        for k, v in ANCHORS.items():
            if k.split("_")[0] != sid:
                continue
            rk = AM.STATIC_SUPERSEDED_BY_RUNTIME.get(k)
            if rk and rk in run:
                superseded[k] = rk
                continue
            static[k] = AM.grade_of(v)
        allg = list(static.values()) + list(run.values())
        worst = (max(allg, key=lambda g: AM.GRADE_RANK[g]) if allg else "STRUCTURAL")
        ungrounded = ([f"{k}(정적)" for k, g in static.items() if g in AM.UNGROUNDED]
                      + [f"{k}(런타임)" for k, g in run.items() if g in AM.UNGROUNDED])
        out[sid] = {"grade": worst, "static": static, "runtime": run,
                    "superseded": superseded, "ungrounded": sorted(ungrounded)}
    return out


def _scenario_status(emitted_cols, geo_ctx=None):
    """시나리오 상태를 scenario_spec 에서 유도한다.

    [결함 수정] 이 목록은 8차부터 문자열 리터럴로 박혀 있었다. 그래서 A5 를 추가했을 때
      structural_only 에 반영되지 않아 meta 가 A5 를 조용히 누락한 상태였다.
      '정의만 되고 참조 0건'(RECOVERY_ADVISE_LEVEL) · '조용한 기본값 낙하'(SEVERITY_WEIGHT)
      와 같은 부류이므로 유도값으로 바꾼다.
    또 신호가 방출되지 않은 시나리오를 structural_only 에 섞지 않고 **별 항목으로 분리**한다.
      두 상태는 의미가 다르다 — 전자는 '스펙은 검증 가능하나 정박점 미확보',
      후자는 '세션 CSV 에 입력 신호 자체가 없어 학습셋 생성이 불가'.
    """
    import scenario_spec as SS
    have = set(emitted_cols)
    ready, structural, missing = [], [], {}
    for sid, spec in SS.REGISTRY.items():
        dyn, ctx = spec.signals()
        need = [k for k in list(dyn) + list(ctx) if k not in have]
        if need:
            missing[sid] = need
        elif sid in SS.READY:
            ready.append(sid)
        else:
            structural.append(sid)
    # ── 앵커 게이트 (10차 검토 지적) ──
    # 종전에는 READY 를 **방출된 컬럼**만 보고 정했다. 그래서 앵커 파일이 없어
    # PLACEHOLDER 로 폴백한 실행에서도 A5 가 ready_for_training 에 남았고,
    # 등급 분포가 99.21/0/0.79/0 로 붕괴한 학습셋이 '투입 가능' 으로 표시됐다.
    # 컬럼이 나온다는 것과 근거가 있다는 것은 다르다 — 후자를 여기서 본다.
    # ⚠️ 파라미터명이 geo_ctx 인 이유: 위 루프의 `dyn, ctx = spec.signals()` 가
    #    같은 이름을 가려서, ctx 로 받으면 여기서 **신호 목록**을 읽는다(조용히 무동작).
    rt = dict((geo_ctx or {}).get("anchor_origin") or {})
    gated = {}
    for sid, keys in anchor_gate().items():
        if sid not in ready:
            continue
        # ⚠️ 런타임 게이트는 '이번 실행에서 **폴백했는가**' 만 본다.
        #    정박점이 애초에 대리 등급인 것(예: hazard_poi = OUTCOME_PROXY)은
        #    폴백이 아니다 — 그건 아래 label_evidence 가 등급으로 말한다.
        #    둘을 한 판정에 섞으면 '파일이 없다' 와 '근거가 약하다' 가 구별되지 않는다.
        bad = [k for k in keys if k in rt and not AM.is_grounded(rt[k])]
        if bad:
            gated[sid] = [f"{k}={rt.get(k)}" for k in bad]
    for sid in gated:
        ready.remove(sid)
        structural.append(sid)
    order = list(SS.REGISTRY)
    key = lambda v: order.index(v)

    # ── 근거 장부 ────────────────────────────────────────────
    # **'학습셋을 만들 수 있다' 와 '라벨에 근거가 있다' 는 다른 말이다.**
    # 종전에는 앞의 것만 ready_for_training 으로 내보냈고, 그래서 "9종 전량
    # 학습 가능" 이 "9종 전량 근거 확보" 로 읽혔다. 두 축을 나란히 내보낸다.
    ev = label_evidence(list(SS.REGISTRY), runtime=rt)
    grounded = [sid for sid in ready if not ev[sid]["ungrounded"]]
    caveated = [sid for sid in ready if ev[sid]["ungrounded"]]
    return {"ready_for_training": sorted(ready, key=key),
            "structural_only": sorted(structural, key=key),
            "anchor_gated": {k: gated[k] for k in sorted(gated, key=key)},
            "signals_not_emitted": {k: missing[k] for k in sorted(missing, key=key)},
            "label_evidence": {k: ev[k] for k in sorted(ev, key=key)},
            "evidence_grounded": sorted(grounded, key=key),
            "evidence_caveated": sorted(caveated, key=key)}



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", type=int, default=400)
    ap.add_argument("--minutes", type=int, default=45)
    ap.add_argument("--out", default="out/all_sessions.csv")
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--seed", type=int, default=20260804)
    ap.add_argument("--focus", default="",
                    help="발동 아키타입을 가중할 시나리오(쉼표구분, 예: F3). "
                         "시나리오별 보강 학습셋용.")
    ap.add_argument("--focus-boost", type=float, default=4.0)
    ap.add_argument("--date", default=None,
                    help=f"세션 기준 날짜 YYYY-MM-DD (기본 {F3P.SESSION_DATE}). "
                         "일몰이 이 날짜의 함수라 바꾸면 학습셋 전체가 바뀝니다.")
    a = ap.parse_args()
    foc = [x.strip() for x in a.focus.split(",") if x.strip()]
    sdate = _date.fromisoformat(a.date) if a.date else None
    path, meta = build_sessions(a.sessions, a.minutes, a.out, a.data_dir,
                                a.seed, focus=foc, focus_boost=a.focus_boost,
                                session_date=sdate)
    print(f"wrote {path}")
    print(f"  세션 기준 날짜: {meta['session_date']} (일몰 정박)")
    print(f"  archetypes: {meta['archetype_counts']}")
    print(f"  학습셋 생성 가능: {meta['ready_for_training']} "
          f"/ 구조 검증만: {meta['structural_only']}")
    # ⚠️ '생성 가능' 과 '근거 있음' 은 다른 말이다. 나란히 찍는다.
    ev = meta.get("label_evidence") or {}
    if ev:
        print("  근거 등급 (가장 약한 정박점이 정한다):")
        for sid, e in ev.items():
            mark = "" if not e["ungrounded"] else f"  ← 근거없음 {e['ungrounded']}"
            # 리터럴과 한글을 **함께** 찍는다. 리터럴만 찍으면 비전공자가 못 읽고,
            # 한글만 찍으면 코드·검증과 대조할 수 없다.
            ko = GL.anchor_grade_ko(e["grade"])
            print(f"    {sid:<3} {e['grade']:<17} {ko:<14}{mark}")
        if meta.get("evidence_caveated"):
            print(f"  ⚠️ 학습은 되지만 **근거가 없는 정박점을 포함**: "
                  f"{meta['evidence_caveated']}")
            print("     이 시나리오의 라벨을 '실측 근거' 라고 말하지 마십시오.")
    if meta.get("signals_not_emitted"):
        for sid, need in meta["signals_not_emitted"].items():
            print(f"  · 신호 미방출: {sid} — {', '.join(need)}")
    if meta.get("focus"):
        print(f"  ⚠️ 보강셋(focus={meta['focus']}, x{meta['focus_boost']}) — "
              f"분포 요건 {meta['distribution_requirement']}")


if __name__ == "__main__":
    main()
