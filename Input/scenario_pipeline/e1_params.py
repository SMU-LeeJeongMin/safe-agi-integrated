# -*- coding: utf-8 -*-
"""
e1_params.py — E1(복합 생체·물리 이상 + 무응답 → 자동 구조) 상수 단일 출처
==========================================================================
근거
  · 프론트 검증표 통과 기준: "2개 이상 이상 신호 발생 시 긴급 단계 진입"
  · S.A.F.E E-Call 에스컬레이션: 워치 진동 → 앱 팝업 → 보호자 문자 → 구조 요청
  · DB: emergency_triggers.trigger_type = T-1 | T-2 | T-3
  · input 작업물 인풋표(E1): impact_flag·acc_spike / hr_anomaly·hr_z_personal /
    no_motion_dur / response_flag

⚠️⚠️ 정박점 경고 — 두 겹
   (1) 낙상 실측 없음: 공개 낙상 3종(MobiAct·UP-Fall·UniMiB) 전부 상업 라이선스
       제약으로 제외. "연출 낙상을 산악 낙상 정답으로 직접 쓰지 않음"
   (2) 무응답 근거 없음: "공개 IMU 로 얻는 건 motion_state 까지이며,
       response_state 는 응답 로그 없이 붙이면 안 됨" → iNavi 응답 로그 선행
   → E1_ANCHOR_STATUS 가 PENDING 인 동안은 구조 검증용이다.

이름 충돌 주의 (중요)
   DTO-5 의 e1_biometric 은 **F1의 생체 단독 점수**이고 E1 은 시나리오 ID다.
   따라서 E1 점수 컬럼은 y_e1 이 아니라 **y_er1 / y_er2** 를 쓴다.
   y_e1 을 쓰면 F1 컬럼을 조용히 덮어쓴다.

설계 판단 (Role A 제안 v0)
   에스컬레이션은 원래 시간 상태기계지만, '지속시간'을 규칙이 아니라 **신호**로
   상류에서 계산해 넣으면 분단위 오라클 구조 안에서 그대로 표현된다.
     no_motion_dur_min, no_response_dur_min 을 입력 신호로 받는다.
   이상신호 개수(2개 이상 기준)는 점수 컬럼 y_er_nsig 로 내보내
   윈도우 max 를 거친 뒤 하드 룰에서 사용한다.
"""

import grade_labels as GL      # 라벨 문자열 정본

import hr_axis as HA
E1_PARAM_VERSION = "e1-v0-structural-20260804"
E1_ANCHOR_STATUS = ("OUTCOME_PROXY:충격 임계 = 실측 정상 활동 p999 x 1.25 "
                    "(activity_samples 20만 표본 — 낙상 라벨은 없다) + "
                    "MEASURED:app_response_log(emergency_triggers T-3 실측 1,272건)")

# ── 단위 계약 (2026-08-23 DB 조사) ─────────────────────────
# 🔴 **safe_db 의 가속도는 g 가 아니라 m/s² 다.**
#
# activity_samples.acc_x/y/z 20만 표본의 크기 √(x²+y²+z²) 분위수:
#     p50 9.823 · p95 12.672 · p99 16.715 · p999 19.706 · max 32.650
# p50 이 9.823 = 중력가속도. 즉 정지·보행 상태가 1g 로 찍히는 m/s² 스케일이다.
#
# 아래 임계는 **g 단위**다. 환산 없이 원시 acc 를 넣으면 정지 상태(9.823)가
# 임계 2.5 를 넘어 **전 구간 100% 가 낙상으로 판정된다.** E1 하드룰 상시 발동.
#
# 이 프로젝트가 반복해서 겪은 '단위 미규명' 유형이다 — slope decidegree ·
# E2 의 VS/WC/GST · poi_1961.dbf 의 XCRD 가 위도였던 건.
# 어댑터가 DB 를 읽는 지점에서 반드시 acc_magnitude_to_g() 를 통과시킬 것.
G_MS2 = 9.80665               # 표준중력가속도 (m/s²/g)
ACC_UNIT_DB = "m/s2"          # safe_db activity_samples 의 단위 (실측 확인)
# 정상 활동 배경 분포 (환산 후 g). 낙상 임계 검산의 대조군.
ACC_NORMAL_G = {"p50": 1.002, "p95": 1.292, "p99": 1.705,
                "p999": 2.010, "max": 3.330, "n": 200_000,
                "source": "activity_samples 20만 표본 (2026-08-23 db_probe2)"}


def acc_magnitude_to_g(mag_ms2):
    """가속도 크기 m/s² → g. DB 읽기 지점의 **유일한** 환산 통로."""
    return mag_ms2 / G_MS2


def acc_xyz_to_g(x, y, z):
    """3축 가속도(m/s²) → 크기(g)."""
    return ((x * x + y * y + z * z) ** 0.5) / G_MS2


# ── 이상신호 개별 임계 ────────────────────────────────────
# 충격 임계 — **실측 정상 분포에서 유도한다.**
#
# 종전에는 2.5 라는 상수였다. 문헌 낙상 충격(2~6g)에서 고른 값인데, 어느
# 데이터의 어느 지점인지가 코드에 없었다. 이 프로젝트가 반복해 겪은
# '근거 없는 상수' 유형이다 — 합성 hr_z 의 분모 8.0 과 같다.
#
# 규칙: **정상 활동 p999 의 1.25배.** 즉 '정상이라 부를 수 있는 상위 0.1%
# 를 25% 넘어서면 충격' 이다. ACC_NORMAL_G 는 activity_samples 20만 표본
# 실측이므로, 표본이 갱신되면 임계가 자동으로 따라간다.
#
#     p999 2.010g x 1.25 = 2.51g
#     대조: 정상 max 3.330g · 문헌 낙상 2~6g
#
# ⚠️ 등급은 `OUTCOME_PROXY` 다. **낙상 실측이 아니다** — 이 DB 표본에 낙상
#    라벨이 0건이라 '이 값에서 낙상이 잡힌다' 는 검증이 없다. 정상 분포의
#    상단에서 유도한 값이고, 낙상 라벨 데이터(SisFall·UMAFall 등)가 오면
#    교체한다. 그때 이 배수 1.25 가 맞는지 재검토할 것.
IMPACT_G_NORMAL_MULT = 1.25
IMPACT_G_THRESHOLD = round(ACC_NORMAL_G["p999"] * IMPACT_G_NORMAL_MULT, 2)  # 2.51 g
IMPACT_G_THRESHOLD_V0 = 2.5   # 종전 상수 (되돌림용)
IMPACT_G_REF = 6.0            # g, 정규화 상한
# [CONFIRMED] 충격 판정 유효창(래치).
#   충격은 1분만 존재하는 순간 신호라, 그대로 쓰면 '이상신호 2개' 조건이
#   다음 분에 풀려 에스컬레이션이 되돌아간다(실측 검증에서 발견).
#   낙상은 '없던 일'이 되지 않으므로 발생 후 이 시간 동안 이상신호로 유지한다.
#   지속시간을 규칙이 아니라 신호로 올리는 설계 원칙과 동일한 처리.
IMPACT_LATCH_MIN = 15.0       # min
# [CONFIRMED] 무움직임 지속 — 규격 에스컬레이션 시간축과 정합 필요.
NO_MOTION_MIN_THRESHOLD = 3.0   # min
NO_MOTION_REF_MIN = 10.0
# 개인 심박 이상 — '이상신호 2개 이상' 하드룰의 한 축.
# [11차 재정박] 종전 3.0 은 정본 hr_z 에서 **정상 산행보다 낮다**(산행 하단 3.99).
#   그대로 두면 산행 중 전 분에서 이 축이 켜져 '이상신호' 개수를 상시 +1 한다.
#   정상 산행 대역 상단(합성 밴드 상단 130bpm)에 정박한다 — 그 위여야 이상이다.
#     (130 - 59.6) / 14.4 = 4.89
HR_Z_THRESHOLD_V0 = 3.0
HR_Z_THRESHOLD = round((130.0 - HA.REST_REF) / HA.STD_REF, 2)   # 4.89
# ── 생체축 정규화 — hr_axis 로 이관 (11차) ────────────────
# 종전: Z_MAX = 3.0 · bio = clip(z / Z_MAX)
#
# 그 값은 **정본이 아닌 식**으로 만들어진 합성 분포(p50 0.59 · p95 2.87)에서
# 유도했다. 11차에 합성 hr_z 를 정본 `(hr - hr_rest)/hr_std` 로 맞추자 분포가
# p50 4.80 · p95 6.92 로 이동했고, Z_MAX=3.0 에서는 **정상 산행이 이미 포화**
# (bio=1.0)한다. 스케일을 키워도 못 푼다 — 종전 판정 기준 두 개가 동시에
# 성립하지 않는다(hr_axis 문서 · test_hr_z_unit 참조).
#
# 원인은 기준점이다. 정본 hr_z 는 '안정시 대비' 라서 산행 중이라는 사실만으로
# 4 근처에 앉는다. 그 오프셋이 통째로 위험 기여로 들어가고 있었다.
# hr_axis 가 정상 산행 대역(117~165bpm)을 기준점·상한으로 잡아 준다.
#
# 구값은 되돌림용으로 보존한다.
Z_MAX_V0_ZSCORE_3SIGMA = 3.0
Z_BASE = HA.Z_BASE          # 3.99 — 정상 산행 하단(safe_db 실측 117bpm)
Z_MAX = HA.Z_MAX            # 7.32 — 정상 강도 상한(PAMAP2 165bpm)

# ── 연속 위험 점수 ────────────────────────────────────────
W_ER1 = {"impact": 0.40, "no_motion": 0.30, "hr": 0.30}
W_ER2 = {"er1": 0.75, "no_response": 0.25}

# ── 에스컬레이션 (T-1 / T-2 / T-3) ────────────────────────
# [PENDING] 무응답 지속 시간 임계 — iNavi 응답 로그로 실제 분포 확인 후 확정.
T2_NO_RESPONSE_MIN = 2.0    # 이상 → 보호자 문자 단계
T3_NO_RESPONSE_MIN = 5.0    # 이상 → 구조 요청 단계
# [MEASURED 2026-08-23] 실서버 발화 emergency_triggers 로 확인됨.
#   T-3 1,272건 · 95세션 · trigger_value(초) p25 = p50 = 정확히 300.000
#   = 300초 = 5분 → 위 상수와 일치. 가정값이 실측으로 확인됐다.
#   ⚠️ 이는 **임계값의 확인**이지 무응답 지속시간의 자연 분포가 아니다
#      (대부분 임계 직후 발화하므로 p50 이 임계와 같다). max 26,326초.
#   참고 분포: T-1 143건 p50 44.2 · T-2 21건 p50 53.0
MIN_ABNORMAL_FOR_EMERGENCY = 2   # [CONFIRMED] 프론트 통과 기준 "2개 이상"

# level 0 정상 / 1 워치 진동 / 2 앱 팝업 / 3 보호자 문자 / 4 구조 요청
ESCALATION_LABEL = GL.as_level_map(GL.E1_ESCALATION)
# ⚠️ 발동 사유 표기다 — 등급이 아니므로 순서를 매기면 안 된다.
TRIGGER_TYPE = GL.as_level_map(GL.E1_TRIGGER)

# ── 점수 기반 컷오프 (하드 룰 이전 기본 등급) ─────────────
CUT_L1 = 0.30
CUT_L2 = 0.55
CUT_L3 = 0.75

HARD_RULE_TWO_SIGNALS = True     # 이상신호 2개 이상 → level ≥ 2
HARD_RULE_NO_RESPONSE = True     # 무응답 지속 → T-2 / T-3 승격
