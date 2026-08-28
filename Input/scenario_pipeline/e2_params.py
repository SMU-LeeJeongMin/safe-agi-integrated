# -*- coding: utf-8 -*-
"""
e2_params.py — E2(기상 급변 + 사용자 이상 동시 → E-Call) 상수 단일 출처
==========================================================================
근거 (프론트 검증표 E2 행 — 회의록에 공식이 없어 검증표를 앵커로 신설)
  · 입력   = 기상 데이터 · 심박수 · 움직임 · GPS · 위험 점수
  · 백엔드 = 기상 악화와 사용자 이상 상태 **동시** 판단
  · 출력 DTO-5 = alerts[] + risk + descent_warning(reason="기상급변")
  · 통과 기준 = "기상 급변 + 이상 상태 발생 시 E-Call 조건 발동"

────────────────────────────────────────────────────────────────────────
설계 판단 4건 (Role A 제안 v0) — 계획서 원안과 어긋나는 지점을 명시한다
────────────────────────────────────────────────────────────────────────
【판단 1】 E2 를 "E1 활성 AND 기상 위험" 으로 정의하지 않는다.
  계획서 6-2 원안은 `발동 조건 = E1 활성(level 3 이상 + risk 0.75) AND 기상 위험` 이었다.
  그러나 검증표의 E2 입력에는 **충격(가속도)과 응답 여부가 없다**(심박·움직임·GPS·기상).
  E1 입력에만 있다. 원안대로 두면
    (a) E2 가 E1 의 **하위 조건부**가 되어 별도 시나리오 근거가 사라진다(계획서 §주의 우려),
    (b) E1 의 미확보 정박점 2겹(낙상 실측 · 앱 응답 로그)을 E2 가 그대로 상속해
        기상 정박점을 확보해도 E2 가 영구 격리된다.
  ⇒ E2 의 '사용자 이상' 축은 **심박 이상 + 무동작 2종**으로 정의한다. 충격·응답은 쓰지 않는다.
     E2 의 격리 사유가 기상 정박점 1건으로 줄어든다(E1 과 독립적으로 해제 가능).
  ⇒ E1 과의 구별: E1 = 낙상·무응답(물리 사고), E2 = 기상 급변과의 동시성(환경 사고).
     발동 조건이 겹치지 않으므로 alerts[] 중복 문제도 발생하지 않는다.

【판단 2】 '위험 점수'를 입력 신호로 쓰지 않는다 — 순환참조.
  검증표 인풋표는 위험점수 피드백(`inference_results.risk_representative`)을 E2 입력으로
  적었다. 그러나 이것은 **규칙이 산출한 값**이다. 라벨 생성 규칙에 규칙 산출값을 넣으면
  순환참조가 되고, 파이프라인 5원칙 중 '순환참조 금지'를 정면으로 위반한다.
  ⇒ '위험 점수'는 DTO-5 **출력** 필드(risk)로 해석한다. E2 점수가 risk 를 채우는 쪽이고
     입력이 아니다. F1 의 `y_e1` 컬럼도 읽지 않는다 — 필요한 생체 항은 원신호에서
     다시 계산한다(Phase 2·3 에서 F2 가 rule_ref 를 재사용한 것과 같은 방식).

【판단 3】 가중합이 아니라 **곱(기하평균) 게이트**로 동시성을 표현한다.
  통과 기준이 "기상 급변 **+** 이상 상태"이므로 어느 한 축 단독으로 상위 등급이 나오면
  규격 위반이다. 가중합은 축 하나가 포화되면 발동하므로 구조적으로 이 요건을 못 만족한다
  (Phase 2·3 결함 ⑩ — F2 에서 `hr` 가중 0.50 이 경고컷 0.38 을 넘어 '복합' 요건이 깨진 회귀).
  ⇒ joint = sqrt(user · weather). 한쪽이 0 이면 0 이므로 **단일 축 단독 발동이 산술적으로
     불가능**하다. 곱 게이트는 A1 의 `a1 = approaching_flag × (…)` 선례를 계승한다.

【판단 4】 낙뢰는 연속 점수에 넣지 않고 하드룰 전용으로 둔다.
  낙뢰는 생체 상태와 무관하게 능선 체류 자체가 치명적이므로 동시성 게이트를 우회해야 한다
  (A1 의 `R_INNER` 진입 → 생체 무관 위험 경보와 같은 성격).
  연속 점수에도 넣으면 같은 사실이 두 번 계산된다 — Phase 2·3 에서 `accu` 이중계상으로
  드러난 8차 설계 결함과 같은 유형이므로 한쪽에만 둔다.

────────────────────────────────────────────────────────────────────────
정박점 경고
  기상 급변 실측(ERA5/AWS 과거 극한기상 사례)이 없다. 세션 synth 도 기상 3종 신호를
  방출하지 않는다. → STRUCTURAL_ONLY. 격리는 물리적으로 성립한다(세션별 정상 baseline
  을 둘 수 있다 — Phase 1 의 F3 는 시각이 공유축이라 격리가 불가능했던 반례).

이름 충돌 (필수)
  `y_e2` 는 **F1 소유**다(F1 의 `e2` = 복합 위험 점수). E1 이 `y_er1/y_er2` 를 쓴 것과
  같은 원칙으로 E2 는 `y_ee1/y_ee2/y_ee_joint/y_ee_gate` 를 쓴다.
  8차 `e1_params.py` 에 남겨둔 경고("F2·E2를 채울 때도 같은 문제") 대응분이다.
"""

import grade_labels as GL      # 라벨 문자열 정본
import e1_params as EP

E2_PARAM_VERSION = "e2-v0-structural-20260812"
# ⚠️ 등급 어휘(MEASURED·PENDING·PLACEHOLDER…)는 **지금 이 신호가 무엇에 기대고
#    있는가**만 적는다. 앞으로 할 일은 여기 쓰지 않는다 — 로드맵의 'PENDING' 이
#    현재 근거의 등급으로 읽혀 멀쩡한 정박점이 미정으로 보고된다(11차 실측).
#    할 일은 E2_ROADMAP 에 따로 적는다.
E2_ANCHOR_STATUS = (
    "OFFICIAL_DERIVED:기상청 특보 발령 기준 (강풍 14/21 · 호우 20/30mm·h · "
    "한파 -12/-15 · 폭염 33/35) — 주의보=0.5 · 경보=1.0 "
    "+ MEASURED:정상 기상 대역 (소방청 사고 31,526건 동반 관측) "
    # ⚠️ 이 단서를 빼면 안 된다. 특보 기준은 '어디가 위험인가' 를 공식으로 정해
    #    주지만, **이 데이터에 그 대역의 실례가 없다**(WS p99 6.6 m/s).
    #    즉 정점 쪽은 검증된 적이 없다. 11차에 상수를 통일하면서 이 문장을
    #    한 번 떨어뜨렸고, 생성 문서가 더 빈약해진 것으로 드러나 되돌린다.
    )


def e2_anchor_status():
    """E2 정박 문자열. **정점 부분은 관측 적재 여부에 따라 달라진다.**

    ⚠️ 종전에는 "정점 대역 실례 부재" 를 상수에 박아 두었다. ASOS 를 적재해
       정점이 실측으로 올라간 뒤에도 그 문장이 남아 등급이 PLACEHOLDER 로
       고정된다 — **낡은 단서가 새 정박점을 가린다.** 오늘 여러 번 잡은
       '장부가 코드보다 낡는' 형태와 같다. 그래서 계산해서 말한다.
    """
    _, _, peak_origin = weather_peak_from_extremes()
    return E2_ANCHOR_STATUS + " | 정점: " + peak_origin
E2_ROADMAP = "iNavi 실시간 기상 연계 경로 미연결 (실시간 값은 아직 안 들어온다)"

# ── 사용자 이상 축 — E1 상수 재사용 (중복 정의 금지) ──────
# W_ER1(impact 0.40 / no_motion 0.30 / hr 0.30) 에서 impact 항을 제거하고 재정규화 →
# no_motion 0.50 / hr 0.50. 임의 배분이 아니라 E1 가중의 유도값이다.
W_E2_USER = {"hr": 0.50, "no_motion": 0.50}
# 정규화 상한·임계는 e1_params 를 직접 참조한다.
#   Z_MAX·HR_Z_THRESHOLD·NO_MOTION_REF_MIN·NO_MOTION_MIN_THRESHOLD
#   → 상시-1 안건(Z_MAX 단위: z-score vs bpm 편차)이 확정되면 한 곳만 고쳐도 전파된다.

# ── 기상 축 ───────────────────────────────────────────────
# W_ER2(er1 0.75 / no_response 0.25) 의 구조 계승 — '지속시간' 항에 0.25.
W_E2_WEATHER = {"risk": 0.75, "duration": 0.25}
# weather_risk_score 는 기온 급강하율·강수·풍속을 상류에서 [0,1] 로 결합한 값이다.
# **결합식 자체는 여전히 미확정** — ERA5/AWS 극한기상 분포 확보 후 확정한다(규칙 공식은
# 협의 대상이라 Role A 가 임의로 정하지 않는다).
#
# [10차 · 부분 정박] 하단(정상 기상 대역)은 실측으로 바뀌었다.
#   출처: 소방청 산악사고 31,526건에 **사고 시점 기상 관측이 함께 붙어 있다**
#         (Input/anchors/adapters/weather.py · dist_summary_weather.csv)
#   풍속 WS   p25 1.2 · p50 2.1 · p75 3.1 · p95 4.9 · p99 6.6 · max 14.3 m/s
#   기온 TA   p05 -0.6 · p50 19.4 · p95 30.8 ℃   (실제 영하 1,765건 — 센티널과 구분됨)
#   습도 HM   p50 55 · p95 93 %
#   → 정상 대역 = WS 사분위 / 강풍주의보 기준 14 m/s = 0.086 ~ 0.221
#     scenario_synth.WX_BASE_RANGE 가 이 값을 쓴다(종전 발명값 0.05~0.20 과
#     거의 겹쳤다 — 발명값이 우연히 맞았던 것이고, 이제는 근거가 있다).
#
# 🔴 [음성 결과 · 반복 금지] **이 데이터로 극한기상은 정박할 수 없다.**
#   WS p95 4.9 m/s 로 강풍주의보 기준 14 m/s 에 p99(6.6)도 못 미친다.
#   사고종별 대조도 평평했다(TA p50 18.7~21.2 · WS p50 1.9~2.2) — case-only 표본
#   안에서 위험 기울기를 뽑으려는 시도는 실패했다.
#   ⇒ 산악사고는 평범한 날씨에 일어난다. 정점(peak)과 아래 WX_RISK_THRESHOLD 는
#     여전히 ERA5/AWS 극한기상 사례가 필요하다.
# ══════════════════════════════════════════════════════════
#  weather_risk_score 결합식 — 기상청 특보 발령 기준 [OFFICIAL_DERIVED]
# ══════════════════════════════════════════════════════════
# 종전에는 "결합식 미확정 · 협의 대상" 이었다. 그 판단의 전제는 **정박점이
# 데이터에서만 나온다** 는 것이었는데, 이 축에는 **공인 기준이 이미 있다.**
#
# 기상청 특보 발령 기준(육상)은 공개된 공식 임계다. 그것을 쓰면 결합식이
# 임의값이 아니라 유도값이 되고, 무엇보다 **컷오프가 점수가 아니라 특보
# 단위로 읽힌다** — `WX_RISK_THRESHOLD = 0.50` 이 곧 '주의보 발령 수준' 이다.
#
#   요소       주의보(→0.5)         경보(→1.0)
#   풍속       14 m/s              21 m/s
#   강수(1h)   20 mm               30 mm      (호우주의보 3h 60 / 경보 3h 90 환산)
#   저온       -12 ℃               -15 ℃      (한파주의보/경보)
#   고온       33 ℃                35 ℃       (폭염주의보/경보 · 체감)
#
# 요소별 위험 = 주의보 미만 0 · 주의보 0.5 · 경보 이상 1.0 · 사이는 선형.
# 결합 = **최댓값**. 합이 아니다 — 특보는 요소 하나만 넘어도 발령된다.
#
# ⚠️ 이것은 '위험하다' 의 공식 정의이지 '산악사고가 난다' 의 실측이 아니다.
#    아래 음성 결과가 그대로 유효하다 — 산악사고는 평범한 날씨에 일어난다.
#    이 축은 **기상 자체의 위험도**를 재고, 사고 상관은 별개 문제다.
KMA_THRESHOLDS = {
    # 요소: (주의보, 경보, 방향)   방향 +1 = 클수록 위험, -1 = 작을수록 위험
    "wind_ms":   (14.0, 21.0, +1),
    # ⚠️ [11차] 강풍 특보는 **OR 조건**이다 — 종전에는 풍속만 옮겨 절반만 반영했다.
    #    주의보: 육상 풍속 14 m/s 이상 **또는 순간풍속 20 m/s 이상**
    #    경보  : 육상 풍속 21 m/s 이상 **또는 순간풍속 26 m/s 이상**
    #    ASOS 서울 3년 실측에서 최대 풍속은 9.3 m/s(특보 0일)인데 최대 순간풍속은
    #    21.5 m/s 로 주의보 기준을 넘는다. 순간풍속을 빼면 "서울에는 강풍이 없다"
    #    는 잘못된 결론이 나온다.
    "wind_inst_ms": (20.0, 26.0, +1),
    "rain_mm_h": (20.0, 30.0, +1),
    "temp_low_c":  (-12.0, -15.0, -1),
    "temp_high_c": (33.0, 35.0, +1),
}


def kma_element_risk(value, advisory, warning, direction=1):
    """요소 하나의 위험 0~1. 주의보=0.5 · 경보=1.0 · 사이 선형.

    주의보 미만은 0 이다 — '평범한 날씨' 를 위험으로 올리지 않는다.
    값이 None 이면 None 을 돌려준다(0 으로 채우지 않는다 — 미측정과 안전은 다르다).
    """
    if value is None:
        return None
    v = float(value) * direction
    a, w = advisory * direction, warning * direction
    if v < a:
        return 0.0
    if v >= w:
        return 1.0
    return 0.5 + 0.5 * (v - a) / (w - a)


def weather_risk_score(*, wind_ms=None, rain_mm_h=None, temp_c=None,
                       wind_inst_ms=None):
    """기상 요소 → 0~1 위험. **최댓값 결합** (특보는 하나만 넘어도 발령).

    반환 None = 잰 요소가 하나도 없음. 0.0 과 구분한다.
    """
    vals = []
    for key, val in (("wind_ms", wind_ms), ("wind_inst_ms", wind_inst_ms),
                     ("rain_mm_h", rain_mm_h)):
        a, w, d = KMA_THRESHOLDS[key]
        r = kma_element_risk(val, a, w, d)
        if r is not None:
            vals.append(r)
    if temp_c is not None:
        for key in ("temp_low_c", "temp_high_c"):
            a, w, d = KMA_THRESHOLDS[key]
            r = kma_element_risk(temp_c, a, w, d)
            if r is not None:
                vals.append(r)
    return max(vals) if vals else None


# 0.50 = **기상청 주의보 발령 수준**. 종전 [PENDING] 임의값이 아니다.
WX_RISK_THRESHOLD = 0.50      # 이상 → '기상 급변' 으로 판정
# [PENDING] 악화 지속 포화 — 극한기상 사례의 지속시간 분포로 교체할 것.
WX_DETERIOR_REF_MIN = 60.0
# [CONFIRMED] WMO weather_code 95·96·99 = 뇌우. weather.py 에 lightning_detected 구현 완료.
WMO_THUNDER_CODES = (95, 96, 99)

# ── 낙뢰 기후값 (기상청 낙뢰연보 2023·2024·2025) ────────────
# 종전: "PLACEHOLDER (WMO 95·96·99 규약만 확정 — 낙뢰 관측자료 대기)"
#       합성은 `weather_critical` 아키타입의 **50%** 에 낙뢰를 넣었다 — 근거 없는 값.
#
# 대상 산(북한산)이 걸친 행정구역 4곳의 **단위면적당(㎢) 연간 낙뢰 횟수**.
# 연보가 시·군·구별 월별로 싣고 있어 그대로 옮긴다(가공하지 않는다).
LIGHTNING_PER_KM2_YEAR = {           # 회/㎢/년
    "2023": {"종로구": 0.46, "강북구": 1.06, "도봉구": 2.08, "은평구": 1.14},
    "2024": {"종로구": 1.63, "강북구": 1.48, "도봉구": 1.45, "은평구": 3.39},
    "2025": {"종로구": 1.47, "강북구": 1.18, "도봉구": 1.21, "은평구": 1.15},
}
LIGHTNING_AUG_PER_KM2 = {            # 8월분 회/㎢ — 산행 성수기 확인용
    "2023": {"종로구": 0.04, "강북구": 0.04, "도봉구": 0.10, "은평구": 0.00},
    "2024": {"종로구": 1.08, "강북구": 1.19, "도봉구": 0.34, "은평구": 3.12},
    "2025": {"종로구": 0.38, "강북구": 0.08, "도봉구": 0.00, "은평구": 0.17},
}
LIGHTNING_SOURCE = "기상청 낙뢰연보 2023·2024·2025 시·군·구별 월별 누적/단위면적당"

# 위험 반경 — **30-30 규칙**에서 유도한다.
#   번개 후 천둥까지 30초 이내면 대피(기상청·WMO 낙뢰 안전 수칙).
#   음속 340 m/s × 30 s = 10.2 km. 임의로 고른 반경이 아니다.
LIGHTNING_SAFE_RULE_SEC = 30.0
SPEED_OF_SOUND_MPS = 340.0
LIGHTNING_RISK_RADIUS_M = LIGHTNING_SAFE_RULE_SEC * SPEED_OF_SOUND_MPS   # 10,200 m


def lightning_session_base_rate(minutes=45.0, per_km2_year=None):
    """45분 산행 창에서 위험 반경 안 낙뢰를 만날 **기저 확률**.

        기대 낙뢰 = 밀도(회/㎢/년) × π r² × (창 시간 / 연간 시간)

    ⚠️ 이 값은 '언제든 무작위로 걷는 45분' 의 확률이다. 낙뢰는 뇌우 셀에
       시간적으로 뭉쳐 있으므로, 실제로는 **뇌우가 있는 세션에 몰린다.**
       그래서 이 값을 그대로 세션에 뿌리지 않고, 합성이 실제로 내는 비율이
       이 기저율과 얼마나 벌어지는지 **재는 데** 쓴다.
    """
    import math
    if per_km2_year is None:
        vals = [v for yr in LIGHTNING_PER_KM2_YEAR.values() for v in yr.values()]
        per_km2_year = sum(vals) / len(vals)
    area_km2 = math.pi * (LIGHTNING_RISK_RADIUS_M / 1000.0) ** 2
    return float(per_km2_year * area_km2 * (minutes / 60.0) / 8760.0)


# 극한기상 세션에 낙뢰가 동반될 확률.
# ⚠️ 종전 0.5 는 근거가 없었다. 물리적으로 뇌우 대역이면 낙뢰는 예외가 아니라
#    동반 현상이므로 1.0 으로 둔다 — 그리고 **그래도 기저율에 못 미친다**는
#    사실을 아래 상수로 각인한다. 낮춰 잡는 쪽으로 틀리게 둔다.
LIGHTNING_P_IN_CRITICAL = 1.0
# ── 정점(peak) 정박 — ASOS 관측 극한 ────────────────────────
# ⚠️ 종전 peak(0.92 / 0.78)은 **발명값**이었다. 우리가 가진 데이터에 극한기상이
#    없어서(소방청 사고 동반 관측 WS p99 6.6 m/s) 정박할 근거가 없었다.
#    기상청 ASOS 일자료가 있으면 **관측 극한을 특보 기준 함수에 넣어** 유도한다.
#    파일이 없으면 종전 상수를 그대로 쓰되 등급은 PLACEHOLDER 로 남는다.
WX_PEAK_CRITICAL_V0 = 0.92        # 되돌림용 — 근거 없는 종전 값
WX_PEAK_DETERIORATING_V0 = 0.78
WX_PEAK_DETERIORATING_FRAC = 0.85  # 급변 대비 악화 아키타입의 비율(구조 선택)


_PEAK_CACHE = {}


def _weather_peak_uncached(path=None):
    """관측 극한에서 정점을 유도한다. 반환: (critical, deteriorating, origin)

    ⚠️ 유도에 쓰는 것은 **각 요소의 관측 극값이 특보 기준 함수에서 내는 위험도**
       중 최댓값이다. weather_risk_score 가 요소별 max 결합이므로 같은 축이다.
    """
    import json as _json
    import os as _os
    p = path or _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                              "data", "weather_extremes.json")
    if not _os.path.exists(p):
        return (WX_PEAK_CRITICAL_V0, WX_PEAK_DETERIORATING_V0,
                "PLACEHOLDER:정점 대역 실례 부재 — 관측 극한 미확보 "
                "(build_weather_extremes.py 로 ASOS 적재)")
    try:
        obj = _json.load(open(p, encoding="utf-8"))
        els = obj.get("elements") or {}
    except Exception:
        return (WX_PEAK_CRITICAL_V0, WX_PEAK_DETERIORATING_V0,
                "PLACEHOLDER:weather_extremes.json 을 읽지 못했다")
    risks = [float(v["risk_at_observed_edge"]) for v in els.values()
             if isinstance(v, dict) and "risk_at_observed_edge" in v]
    _ = None
    if not risks:
        return (WX_PEAK_CRITICAL_V0, WX_PEAK_DETERIORATING_V0,
                "PLACEHOLDER:weather_extremes.json 에 특보 대응 요소가 없다")
    crit = max(risks)
    # anchor_origin 이 이미 "MEASURED:" 로 시작한다 — 접두사를 겹치지 않는다.
    src = str(obj.get("anchor_origin") or "MEASURED:ASOS 관측")
    if not src.startswith(("MEASURED", "OFFICIAL_DERIVED")):
        src = "MEASURED:" + src
    return (round(float(crit), 4),
            round(float(crit * WX_PEAK_DETERIORATING_FRAC), 4),
            f"{src} — 관측 극값의 특보 위험도 최대 {crit:.3f} "
            f"(10년 최악의 날을 극한 아키타입의 정점으로 삼는다)")


LIGHTNING_ANCHOR_STATUS = (
    "OFFICIAL_DERIVED:기상청 낙뢰연보 2023-2025 북한산 인접 4개 구 단위면적당 "
    "낙뢰 밀도 + 30-30 규칙 위험반경 10.2km "
    "+ PROJECT_DERIVED:극한기상 세션 동반 모델(뇌우 대역이면 동반)")

# ── 등급 컷오프 ───────────────────────────────────────────
# [PENDING] 세션 synth 가 기상 3종을 방출하지 않아 점수 분포가 없다 → 역산 불가.
#   E1 컷오프(0.30/0.55/0.75) 를 그대로 이식하지 않는다 — 컷오프 이식은 스케일 불일치로
#   실패한 이력이 두 번 있다(F1→A1 에서 경고컷 도달 불가, F1→F2 에서 위험컷 도달 불가).
#   아래는 **구조 검증 전용 잠정값**이고, 신호 방출 후 수용 시나리오 역산으로 확정한다.
# ── 컷오프 [제안 · 10차 역산] ────────────────────────────────
# 종전 0.30/0.50/0.70 은 신호 미방출 상태의 구조 검증 전용값이었다. 방출을 붙이고
# 수용 시나리오에서 역산했다. 곱 게이트(joint=sqrt(user·weather))라 도달 범위가
# 가중합보다 낮으므로 F1 승계값을 그대로 쓰면 상위 등급이 도달 불가가 된다.
#
# 정렬 기준 — F3 가 CUT_WARNING 을 margin=0(일몰 전 하산 불가 시점)에 맞춘 것과
# 같은 방식으로, **CUT_L2 를 기상 급변이 성립하는 순간에 정렬**한다.
# 그러면 컷오프가 점수가 아니라 기상 조건 단위로 해석된다.
#
#   기준 user = 0.2562   (hr_z 2.5 · no_motion 2분 — 사용자 이상 임계 미달)
#     wxr 0.30  악화 조짐(급변 임계의 60%)     → joint 0.2401   → CUT_L1
#     wxr 0.50  기상 급변 성립(WX_RISK_THRESHOLD) → joint 0.3100   → CUT_L2  ★정렬점
#     wxr 0.78  악화 정점                      → joint 0.3872
#   critical user = 0.5312 · 정점 weather 0.938 → joint 0.7059   → CUT_L3 도달 가능
#
# 요건 4(위험 도달 가능): 0.7059 ≥ CUT_L3 0.62 ✓
# 요건 3(단일 축 단독 < 상위컷): user=0 이면 joint=0 — 구조가 막는다(테스트 감시 불필요)
CUT_L1 = 0.24      # 기상 주의      — 악화 조짐
CUT_L2 = 0.31      # 하산 권고      — 기상 급변 성립 순간에 정렬 (descent_warning 발동)
CUT_L3 = 0.62      # E-Call 조건    — 2축 동시(하드룰)와 점수 도달을 함께 만족
CUT_V0_STRUCTURAL = {"L1": 0.30, "L2": 0.50, "L3": 0.70}   # 구조 검증 전용 구값(롤백)

# level 0 정상 / 1 기상 주의 / 2 하산 권고 / 3 E-Call 발동
ESCALATION_LABEL = GL.as_level_map(GL.E2_ESCALATION)
# DTO-5 descent_warning 은 단일 필드이므로 F3 와 스케일을 맞춘다(계획서 6-3 권고).
#   F3 라벨 체계: 정상 / 하산 준비 / 지금 하산 / 즉시 하산
# ⚠️ f3_params.LEVEL_LABEL 과 **같은 튜플**(GL.DESCENT4)이다. 종전에는 사본이라
#    F3 를 고치면 DTO-5 가 조용히 어긋날 수 있었다.
DESCENT_LABEL = GL.as_level_map(GL.DESCENT4)
DESCENT_REASON = GL.E2_DESCENT_REASON
# reason 중재 규칙 (정민님 인계 사항)
#   E2 level ≥ 2 → reason="기상급변" 우선. 그 외에는 F3 의 일몰 사유를 유지한다.
#   근거 — (a) E계열(긴급)이 F계열(가이드)보다 상위, (b) 검증표가 reason 을 E2 에만 명시,
#          (c) 일몰 여유는 되돌아서면 회복되지만 기상 급변은 사용자 행동으로 회복되지 않는다.
DESCENT_REASON_PRIORITY_LEVEL = 2

# ── 하드 룰 ───────────────────────────────────────────────
HARD_RULE_LIGHTNING = True        # 낙뢰 감지 → level ≥ 2 (생체 무관 하산 권고)
HARD_RULE_SIMULTANEOUS = True     # 기상 급변 AND 사용자 이상 → level ≥ 3 (E-Call 조건)
MIN_AXES_FOR_ECALL = 2            # [CONFIRMED] 검증표 "기상 급변 + 이상 상태" = 2축 동시


def sanity():
    """단일 축 단독 발동 불가 불변식 — 곱 게이트라 산술로 자명하지만 회귀 방지용."""
    import math
    for u, w in ((1.0, 0.0), (0.0, 1.0)):
        assert math.sqrt(u * w) < CUT_L1, "단일 축 단독으로 등급 발동 가능 — 게이트 붕괴"
    assert CUT_L1 < CUT_L2 < CUT_L3, "컷오프 순서 위반"
    return True


def weather_peak_from_extremes(path=None):
    """정점 유도값. **세션마다 파일을 다시 읽지 않는다**(484회 호출된다)."""
    if path not in _PEAK_CACHE:
        _PEAK_CACHE[path] = _weather_peak_uncached(path)
    return _PEAK_CACHE[path]
