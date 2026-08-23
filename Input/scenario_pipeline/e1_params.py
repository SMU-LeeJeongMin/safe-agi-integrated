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
E1_PARAM_VERSION = "e1-v0-structural-20260804"
E1_ANCHOR_STATUS = ("PENDING:fall_impact_measured + PENDING:app_response_log "
                    "(iNavi 필수)")

# ── 이상신호 개별 임계 ────────────────────────────────────
# [PENDING] 충격 임계 — 낙상 실측 확보 후 확정. 문헌 낙상 충격이 대략 2~6g.
IMPACT_G_THRESHOLD = 2.5      # g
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
# [CONFIRMED] 개인 심박 이상 — F1 hr_z 스케일 계승.
HR_Z_THRESHOLD = 3.0
# [변경 2026-08] Z_MAX 8.0 -> 3.0.
# hr_z_personal = (hr - hr_rest) / hr_std 이고 hr_std 는 KNHANES 실측
# 안정시심박 표준편차(bpm)다. 즉 hr_z_personal 은 이미 무차원 z-score 이므로
# 8 로 다시 나누는 것은 이중 정규화였다. 실측 분포는 p50=0.59 / p99=4.56 /
# max=5.46 이고, Z_MAX=8 에서는 생체축 최대가 0.68 에 그쳐 정의역 [0,1] 의
# 아래쪽 2/3 만 쓰였다. z=2(안정시 대비 2σ, 임상적으로 유의한 상승)가
# 0.25 로 눌렸다.
#
# 3.0 채택 근거: z-score 상한을 3σ 로 잡는 통상 관행. 실측 p99=4.56 이
# 포화되지만, 안전 시스템에서 상위 1%가 최대 위험으로 평가되는 것은
# window-max·위음성 우선 원칙과 방향이 같다.
#
# [파급 실측 200세션] E1 level 1(워치 진동) 0.14% -> 6.09%.
# 문서 §13.2 에서 "4단 에스컬레이션 UI 를 만들면 1단계가 거의 안 뜬다"고
# 인계한 사문화 등급이 이 변경으로 정상 동작한다. A1 경고 2.21% -> 4.47%.
#
# [F1 무영향] F1 은 rule_ref.K_PERSONAL_STD(=8.0)를 쓰고 Z_MAX 를 쓰지 않는다.
# 실측에서 y_risk_level·y_fatigue_state 분포가 완전히 동일했다. F1 은 승인된
# 컷오프를 가진 검증 완료 파이프라인이므로 의도적으로 8.0 에 고정해 둔다.
# 따라서 Z_MAX(3.0) != K_PERSONAL_STD(8.0) 은 의도된 분기다.
Z_MAX = 3.0

# ── 연속 위험 점수 ────────────────────────────────────────
W_ER1 = {"impact": 0.40, "no_motion": 0.30, "hr": 0.30}
W_ER2 = {"er1": 0.75, "no_response": 0.25}

# ── 에스컬레이션 (T-1 / T-2 / T-3) ────────────────────────
# [PENDING] 무응답 지속 시간 임계 — iNavi 응답 로그로 실제 분포 확인 후 확정.
T2_NO_RESPONSE_MIN = 2.0    # 이상 → 보호자 문자 단계
T3_NO_RESPONSE_MIN = 5.0    # 이상 → 구조 요청 단계
MIN_ABNORMAL_FOR_EMERGENCY = 2   # [CONFIRMED] 프론트 통과 기준 "2개 이상"

# level 0 정상 / 1 워치 진동 / 2 앱 팝업 / 3 보호자 문자 / 4 구조 요청
ESCALATION_LABEL = {0: "정상", 1: "워치 진동", 2: "앱 팝업",
                    3: "보호자 문자", 4: "구조 요청"}
TRIGGER_TYPE = {0: "", 1: "", 2: "T-1", 3: "T-2", 4: "T-3"}

# ── 점수 기반 컷오프 (하드 룰 이전 기본 등급) ─────────────
CUT_L1 = 0.30
CUT_L2 = 0.55
CUT_L3 = 0.75

HARD_RULE_TWO_SIGNALS = True     # 이상신호 2개 이상 → level ≥ 2
HARD_RULE_NO_RESPONSE = True     # 무응답 지속 → T-2 / T-3 승격
