# -*- coding: utf-8 -*-
"""
f3_params.py — F3(일몰 시간 임박 시 하산 권고) 상수 단일 출처
================================================================
근거(프론트 검증표)
  · 입력 = 현재 위치·일몰 시각·예상 하산 시간·이동 속도
  · 백엔드 = 남은 하산 시간과 일몰 시간 비교
  · 출력 DTO-5 = descent_warning
  · 통과 기준 = "일몰 전 하산이 어렵다고 판단되면 경고"

설계 판단 (Role A 제안 v0.2)
  핵심 신호는 '여유(margin) = min_to_sunset − expected_descent_min'.
  margin 이 작아질수록(음수로 갈수록) 위험. 안전버퍼를 두고 정규화한다.
  ※ 지속·경과 계산은 상류에서 신호로 올린다(E1 원칙 계승).

min_to_sunset 의 정의 (중요 — 이름과 정의가 다르다)
  단순 '일몰까지 남은 분'이 아니라 **실효 잔여 주광 시간**이다.
      min_to_sunset = (시민박명 종료 − 지형차폐보정) − 현재시각
  일몰 직후 바로 암흑이 아니므로 일몰 시각만 쓰면 과도하게 보수적으로 기울고,
  반대로 서쪽 사면·계곡은 천문학적 일몰보다 일찍 어두워지므로 차폐 보정을 뺀다.
  · 신호명은 feature_dictionary·인계 목록에 이미 등록돼 있어 유지한다.
  · [안건] 정의와 이름의 불일치 → min_to_dark 로의 개명 여부는 회의 확정 사항.
  · 원 시각(일몰·시민박명종료)은 세션 CSV 의 META 컬럼으로 함께 보관한다.

정박점
  일몰·시민박명 종료 = KASI(천문연) 출몰시각 API — 조사 완료, **미연결**.
  현재는 대표값 범위로 대체(PLACEHOLDER). expected_descent_min 은 등산로
  호장(arc length) 기반 들머리 잔여거리 ÷ 개인 속도.

v0 → v0.2 변경 (8차 스펙의 실측 결함 2건 수정)
  ① min_to_sunset·expected_descent_min 을 context → **dynamic** 으로 재분류.
     엔진은 context 를 __last 로만 집계하는데 하드룰이 __min/__max 를 참조해
     **하드룰이 한 번도 발동하지 않는 구조**였다(조용한 무동작).
  ② 컷오프가 등급 의미와 어긋나 '하산 준비'가 margin ≤ −7.5분에서야 나왔다.
     하드룰(margin ≤ 0 → level ≥ 2)이 먼저 걸려 level 1 이 사실상 도달 불가.
     → 수식에서 역산한 [제안] 값으로 교체, v0 값은 롤백용으로 보존.
"""

import grade_labels as GL      # 라벨 문자열 정본
F3_PARAM_VERSION = "f3-v0.2-proposal-20260811"

# ══════════════════════════════════════════════════════════
#  오라클(정답) 상수
# ══════════════════════════════════════════════════════════
# ── 여유(margin) 정규화 ───────────────────────────────────
SAFETY_BUFFER_MIN = 30.0   # min, 일몰 전 이 여유는 확보돼야 안전
MARGIN_SPAN = 60.0         # min, margin 이 (버퍼−SPAN)일 때 위험도 포화
#   m_risk = clip((SAFETY_BUFFER_MIN − margin) / MARGIN_SPAN, 0, 1)
#   margin  30 → 0.000 / 15 → 0.250 / 0 → 0.500 / −20 → 0.833 / −30 → 1.000

# ── 이동 속도 보조 항 ─────────────────────────────────────
# 느리면 예상 소요가 커져 expected_descent_min 에 이미 반영되지만,
# 급감속(주저앉음)을 조기 포착하기 위한 보조 가중.
DESCENT_SLOW_REF_MPM = 30.0   # 이 이하 속도는 지연 신호로 가중
W_F3 = {"margin": 0.80, "slow": 0.20}

# ── 등급 컷오프 ───────────────────────────────────────────
# [제안] 회의 승인 대기. 수식에서 역산했으므로 각 컷오프가 물리적 의미를 갖는다.
#   CUT_CAUTION 0.25 ↔ margin ≤ 11분   (안전여유 30분의 2/3 소진)
#     ※ 0.20 이 아닌 이유: slow 항 최대 기여가 정확히 0.20 이라, 0.20 으로 두면
#       **여유가 10시간 남아도 정지 상태만으로 '하산 준비'가 발동**한다(E1 낙상
#       세션 21.9%가 여기 걸렸음). 이동 지연은 보조 가중이므로 단독 발동 불가여야
#       한다 → CUT_CAUTION > W_F3["slow"] 를 불변식으로 둔다.
#   CUT_WARNING 0.40 ↔ margin ≤  0분   (하드룰과 **일치** — 규칙 충돌 제거)
#   CUT_DANGER  0.65 ↔ margin ≤ −19분  (박명 종료 후 하산 확정권)
# 검산: y = 0.80·m_risk (+ 0.20·slow) → 컷/0.80 = 필요 m_risk → margin 역산
CUT_CAUTION = 0.25   # 하산 준비
CUT_WARNING = 0.40   # 지금 하산
CUT_DANGER = 0.65    # 즉시 하산
# ⚠️ E2 의 DESCENT_LABEL 과 **같은 튜플을 참조**한다. DTO-5 descent_warning 이
#    단일 필드이므로 둘이 갈리면 화면과 모델이 다른 단계를 말한다.
LEVEL_LABEL = GL.as_level_map(GL.DESCENT4)

# 롤백 경로 보존 — 8차 v0 잠정값(수용 시나리오 역산 전)
CUT_V0_PROVISIONAL = {"caution": 0.50, "warning": 0.65, "danger": 0.85}

# ── 하드 룰 ───────────────────────────────────────────────
# [CONFIRMED] 검증표: 일몰 전 하산 불가 판단이면 경고 이상.
#   margin ≤ 0 (예상 소요가 실효 잔여 주광을 이미 초과) → level ≥ 2.
HARD_RULE_PAST_SUNSET = True

# ══════════════════════════════════════════════════════════
#  상류 신호 생성용 상수 (세션 synth 전용 — 오라클은 사용하지 않음)
# ══════════════════════════════════════════════════════════
F3_ANCHOR_STATUS = ("PLACEHOLDER (KASI 출몰시각 API 조사 완료·미연결, "
                    "지형 차폐 보정 상수 근거 없음)")

# 시민박명 종료 − 일몰. 중위도 한반도 대략치.
# ⚠️ PLACEHOLDER: KASI API 연결 시 좌표·날짜별 실값으로 교체(이 상수 삭제).
CIVIL_TWILIGHT_MIN = 30.0

# ── 지형 차폐 보정 ────────────────────────────────────────
# KASI 는 천문학적 출몰시각이라 서쪽 사면·계곡의 체감 일몰보다 늦다.
# ⚠️ 상수 20.0 은 **근거 없는 가정값**이다. 회의에서 가장 먼저 지적받을 지점.
#   USE_TERRAIN_SHADE_FN=True 로 켜고 이 함수만 교체하면 파이프라인이 따라온다.
#   ⚠ 기본값은 False — 상수 경로와 수치까지 동일(기존 학습셋/테스트 무회귀).
#   ⚠ 완전 반영에는 DEM 래스터 + 일몰 방위각이 선행돼야 한다(별건 과제).
# 🔴 [12차 결정] 20.0 → 0.0. **근거 없는 상수를 뺀다.**
#    실측: 이 상수가 F3 '즉시 하산' 라벨의 42%를 만들고 있었다(595 → 345).
#    근거 없는 값이 최고 등급의 42%를 만드는 상태로 "라벨이 근거 위에 있다" 고
#    말할 수 없다. 줄어드는 것은 라벨 수이고 늘어나는 것은 주장의 정확성이다.
#    되살릴 조건: DEM 래스터로 방위각 방향 지평선 고도각을 계산할 때.
#    ⚠️ GPX 고도는 **선형 표본**이라 이 계산의 재료가 못 된다(부록 A 권고 정정).
TERRAIN_SHADE_ADJ_MIN = 0.0
TERRAIN_SHADE_V0_UNSOURCED = 20.0   # 종전 값 — 근거 없음. 비교·롤백용으로만 보존
USE_TERRAIN_SHADE_FN = False


def terrain_shade_min(lat, lon, sunset_azimuth_deg=None, dem=None):
    """지형 차폐로 체감 일몰이 앞당겨지는 분. 클수록 일찍 어두워진다.

    PLACEHOLDER (DEM 음영 계산 교체 지점). 반환은 다음 자리에 들어간다.
      dark_eff = 시민박명종료 − terrain_shade_min(...)

    구현 시 필요한 것 (별건 과제)
      ① Copernicus DEM GLO-30 래스터 (수도권 보유분 재사용)
      ② 일몰 방위각 — KASI 응답에 없으면 태양 위치식으로 유도
      ③ 방위각 방향 지평선 고도각 h → 차폐 분 = h / 태양 고도 하강률(약 0.2°/분)
    ⚠️ 0.2°/분은 위도·계절 의존이므로 상수로 박지 말 것.
    """
    if not USE_TERRAIN_SHADE_FN or dem is None or sunset_azimuth_deg is None:
        return TERRAIN_SHADE_ADJ_MIN
    raise NotImplementedError(
        "DEM 음영 기반 지형 차폐 계산 미구현 — USE_TERRAIN_SHADE_FN 을 켜기 전에 "
        "horizon_angle_deg(dem, lat, lon, azimuth) 를 먼저 구현하십시오.")


def terrain_shade_anchor_status():
    """정박점 문장을 **값에서 만든다.** 손으로 적으면 값과 어긋난다.

    ⚠️ 이 함수가 있는 이유: 12차에 상수를 20.0 → 0.0 으로 내렸는데
       scenario_synth 의 정박점 표는 여전히 "상수 −20분, 근거 없음" 이라고
       적고 있었다. 그래서 **라벨에 들어가지 않는 값 때문에 F3 전체 등급이
       PLACEHOLDER 로 끌려내려갔다.** F4 가 마지막까지 PENDING 이었던 것과
       같은 형태의 사고다(표가 코드보다 낡음).

    등급 판정
      보정이 실제로 적용되면(0 이 아니거나 함수 경로가 켜짐) → PLACEHOLDER.
        근거 없는 숫자가 라벨에 들어가고 있으므로 그대로 말한다.
      보정이 적용되지 않으면(0분 · 함수 경로 꺼짐) → PROJECT_DERIVED.
        '보정하지 않는다' 는 근거 없는 추정이 아니라 우리가 내린 결정이다.
        DEM 음영 미구현 사실은 문장에 남긴다 — 숨기지 않는다.
    """
    if USE_TERRAIN_SHADE_FN or float(TERRAIN_SHADE_ADJ_MIN) != 0.0:
        return (f"PLACEHOLDER:지형 차폐 보정 상수 −{float(TERRAIN_SHADE_ADJ_MIN):.0f}분, "
                "근거 없음 (DEM 음영 계산 미구현 · f3_params.terrain_shade_min 스텁)")
    return ("PROJECT_DERIVED:지형 차폐 보정 미적용(0분) — 근거 없는 상수 "
            f"{float(TERRAIN_SHADE_V0_UNSOURCED):.0f}분을 뺐다(2026-08-24 확정). "
            "이 항은 라벨에 들어가지 않는다. DEM 음영 계산은 별건 미구현이며, "
            "되살리려면 USE_TERRAIN_SHADE_FN 과 horizon_angle_deg 구현이 필요하다. "
            "⚠️ GPX 고도는 선형 표본이라 이 계산의 재료가 못 된다")

# 일몰 시각(자정 기준 분) 대표 범위. 수도권 하절기~초가을.
# ⚠️ PLACEHOLDER: 계절 테이블이 아니라 범위 대체값. KASI 연결 시 교체.
SUNSET_CLOCK_MIN_RANGE = (18 * 60 + 30, 19 * 60 + 50)

# 하산 속도 ÷ 산행 평균 속도.
#
# ══ [14차] 근거가 왔다. 주석이 적어 둔 "방향별 소요시간" 이 이것이다. ══
#   산림빅데이터거래소 등산로 표준데이터에 **같은 구간의 상행·하행 소요시간**이
#   나란히 있다(PMNTN_UPPL / PMNTN_GODN, 분). 거리가 같으므로 시간의 비가
#   속도의 역비다 — 길이 결측 구간도 쓸 수 있다.
#
#     DESCENT_SPEED_FACTOR = median(상행분 ÷ 하행분)
#
#   `build_descent_ratio.py` 가 계산해 data/descent_ratio.json 에 넣는다.
#   파일이 없으면 종전 1.0 으로 폴백하고 **폴백이라고 말한다.**
#   ⚠️ 상수를 여기 박지 않는다. 환경마다 원본 보유가 다르고, 박아 두면
#      원본 없는 환경에서 '실측' 이라고 거짓말하게 된다.
DESCENT_SPEED_FACTOR_V0_UNSOURCED = 1.0   # 종전 값 — 근거 없음. 폴백·롤백용


def _load_descent_ratio():
    """data/descent_ratio.json 을 읽는다. 없으면 (1.0, 폴백 문장)."""
    import json as _json, os as _os
    p = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                      "data", "descent_ratio.json")
    if _os.path.exists(p):
        try:
            j = _json.load(open(p, encoding="utf-8"))
            f = float(j["descent_speed_factor"])
            if f > 0:
                return f, str(j.get("anchor_origin") or "")
        except Exception:
            pass
    return (DESCENT_SPEED_FACTOR_V0_UNSOURCED,
            "PROJECT_DERIVED:하산 속도 배수 미적용(1.0) — 근거 없이 배수를 쓰지 "
            "않는다는 결정이다. build_descent_ratio.py 로 실측 정박 가능 "
            "(산림빅데이터거래소 등산로 상행·하행 소요시간)")


DESCENT_SPEED_FACTOR, DESCENT_SPEED_ORIGIN = _load_descent_ratio()


def descent_speed_anchor_status():
    """정박점 문장을 **값에서 만든다.** 손으로 적으면 값과 어긋난다.

    F3 지형차폐(13차)와 같은 자리다 — 상수를 바꿔 놓고 표를 안 고치면
    라벨에 실제로 들어가는 값과 장부가 어긋난다.
    """
    return DESCENT_SPEED_ORIGIN
DESCENT_SPEED_FLOOR_MPM = 8.0   # 0 나눗셈 방지 하한
DESCENT_SPEED_WINDOW_MIN = 3    # descent_speed_mpm 관측 평활 창


# expected_descent_min 의 개인 속도 추정기.
# ⚠️ 9차 수정: 이전 구현은 **세션 전체 관측 속도의 중위값**을 썼다. 3분째 피처가
#   40분째 속도를 아는 비인과적 추정이라 실서비스에서 재현 불가하고 학습에 미래
#   정보가 샌다(train/serve skew). → 시점 t 까지만 보는 확장 중위로 교체.
#   같은 파일의 descent_speed_mpm 은 후행 평활이라 이미 인과적이었다 —
#   두 신호의 인과성이 서로 달랐던 것이 문제의 실체다.
DESCENT_SPEED_ESTIMATOR = "expanding_median_causal"
DESCENT_SPEED_MIN_SAMPLES = 3   # 이 미만이면 관측 평균으로 대체(워밍업)
# 이동 관측이 전혀 없는 워밍업 구간의 대체값.
# 정박점: GIS FLINK 등산로 실측 보행속도 — 이 파일에서 유일한 MEASURED 상수.
GIS_FLINK_WALK_SPEED_MPM = 45.9

# 입산 시각 허용 범위(자정 기준 분). F3 아키타입은 목표 margin 에서 입산 시각을
# 역산하는데, 극단값이 비현실적 시각을 만들 수 있어 여기서 자른다(clamp 건수 기록).
START_CLOCK_RANGE = (5 * 60, 20 * 60)

# ── 세션 기준 날짜 ────────────────────────────────────────
# ⚠️ **일몰은 날짜의 함수다.** 이 값을 고정하지 않으면 학습셋이 "언제 돌렸는가"에
#    매인다. 11차에 두 환경의 세션 CSV 가 갈렸고, 첫 어긋난 칸이
#    sunset_clock_min 이었다(앞 14개 컬럼 · 좌표까지 전부 동일).
#    date.today() 가 데이터로 새어 들어가고 있었다.
#
#    이 값이 바뀌면 학습셋 전체가 바뀐다(일몰 → F3 margin → 입산시각 역산 →
#    clock 축 → 전 시나리오). 그러니 **바꿀 때는 의도적으로** 바꾸고,
#    meta·매니페스트에 각인된 값을 확인하십시오.
#
#    왜 하필 이 날인가: 11차 정박점을 확정한 날. 임의의 날이지만 **고정된** 날이고,
#    산행 계절(늦여름) 안에 있어 일몰 시각이 대표성을 잃지 않는다.
#    실제 산행일 분포로 학습셋을 넓히려면 여기가 아니라 세션별 날짜 축을
#    신설해야 한다(별건 과제 — 지금은 단일 날짜다).
from datetime import date as _date
SESSION_DATE = _date(2026, 8, 23)

# 세션 아키타입별 margin 목표(분) — **세션 최악 분(worst minute) 기준**.
# margin 은 세션 중 약 2분/분 속도로 감소한다(주광 1분 소모 + 복귀 1분 추가).
# 따라서 '시작 시점'을 기준으로 잡으면 대역이 45분 뒤 −90분으로 흘러간다.
# 9차: 일몰을 미는 대신 **입산 시각**을 역산한다(일몰 조작 시 정오 일몰 발생).
# 컷오프에서 유도한 등급 경계 margin — 아키타입 설계를 컷오프에 종속시켜,
# Phase 3 에서 컷오프가 바뀌면 세션 설계가 자동으로 따라오게 한다.
MARGIN_AT_CUT_CAUTION = SAFETY_BUFFER_MIN - (CUT_CAUTION / W_F3["margin"]) * MARGIN_SPAN
MARGIN_AT_CUT_WARNING = SAFETY_BUFFER_MIN - (CUT_WARNING / W_F3["margin"]) * MARGIN_SPAN
MARGIN_AT_CUT_DANGER = SAFETY_BUFFER_MIN - (CUT_DANGER / W_F3["margin"]) * MARGIN_SPAN

MARGIN_TARGET_DELAYED = (1.0, MARGIN_AT_CUT_CAUTION - 0.5)
# 하한을 −26 → −16 으로 얕게. 이유: '즉시 하산' 대역은 **하한이 없어** 세션이 깊게
# 음수로 가면 체류 시간이 다른 대역을 압도한다(margin 은 분당 2분 감소, 준비 대역폭
# 11.25분 → 5.6분 체류 / 지금 18.75분 → 9.4분 / 즉시 무한). 세션 수 비율과 윈도우 수
# 비율이 등급별로 최대 8배 벌어져 단조감소가 구조적으로 불가해진다.
# → 균형셋은 대역을 제한해 현실 분포를 맞추고, 깊은 음수(야간 입산·심각 지연)는
#   --focus F3 보강셋에서 표현한다.
MARGIN_TARGET_CRITICAL = (MARGIN_AT_CUT_DANGER - 16.0, -1.0)

# ⚠️ MARGIN_SAFE_MIN (비발동 세션 격리) 은 9차에서 **폐기**했다.
#   당초 A2 의 출몰 지점을 2~5km 밖에 두는 것과 같은 격리 패턴으로, 비발동 세션의
#   일몰 앵커를 뒤로 밀어 margin ≥ 50분을 보장했다. 그 결과 일몰이 21:40~24:21 로,
#   F3 세션은 반대로 07:50~12:10 로 나오는 **물리적으로 불가능한 시각**이 생겼다.
#   → F3 는 격리가 불가능한 축이다. A1·A2 는 위험 지점을 멀리 치울 수 있지만
#     '시각'은 모든 세션이 반드시 갖는다. 늦은 오후 입산 + 먼 하산거리는 실제로
#     F3 위험이므로, 격리하는 대신 **현실적인 시각 분포**로 정직하게 둔다.
#   비발동 세션이 대부분 정상인 것은 입산 시각이 오전에 집중되기 때문이고,
#   A2 박명 세션이 F3 위험으로 잡히는 것은 규격 정합으로 인정한다(야간 산행).
