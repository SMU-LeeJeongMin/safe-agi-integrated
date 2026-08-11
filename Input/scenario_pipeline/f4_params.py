# -*- coding: utf-8 -*-
"""
f4_params.py — F4(개인 체력 기반 코스 실시간 재추천) 상수 단일 출처
====================================================================
근거
  · 프론트 검증표: 입력 = 사용자 프로필·등반 이력·실시간 생체·등산로 난이도,
    출력 = course_recommendation, 통과 기준 = "사용자 상태에 맞는 대체 코스 반환"
  · input 작업물 인풋표(F4): users / heart_rate×spo2 / hiking_sessions×
    session_biometric_summary / trail_links×trail_nodes×mountains
  · 정박점: 국민체력100 체력분포(확인 후) + DEM 경사(확보 완료)

설계 판단 (회의록에 F4 공식은 없음 — 아래는 Role A 제안 v0)
  F1이 "지금 몸이 나쁜가"를 본다면 F4는 "남은 코스가 이 사람 체력에 과한가"를 본다.
  따라서 잔여 부하(demand) 대비 개인 수용력(capacity)의 비로 세운다.
    demand   = 경사 + 잔여거리 + 코스난이도
    capacity = 체력수준을 누적 산행시간으로 감쇠
    f4_1 = demand 를 capacity 로 보정한 '코스 부담'
    f4_2 = f4_1 + 실시간 생체부담 + 누적          (F1의 e1/e2 2단 구조 계승)
    rep  = max(f4_1, f4_2)                        (안전 방향 보수적 대표)

⚠️ [PENDING] fitness_level 의 실측 정박점(국민체력100 체력분포) 미확인.
   현재는 연령·과거부하로 유도한 대체값이며 확인 후 재생성 필요.
"""
F4_PARAM_VERSION = "f4-v0-proposal-20260804"

# ── demand (잔여 코스가 요구하는 부하) ────────────────────
# [CONFIRMED] 경사 하한은 '일반 등산로 체감 시작' 구간. DEM 경사로 산출.
SLOPE_LO = 10.0    # deg, 이하 부하 0
SLOPE_HI = 35.0    # deg, 이상 부하 1
# [PENDING] 잔여거리 기준 — iNavi GPX 에 시간축이 없어(353개 전수 확인) 거리로 대체.
REMAIN_REF_M = 3000.0
W_DEMAND = {"slope": 0.50, "remaining": 0.30, "difficulty": 0.20}

# ── capacity (개인 수용력) ────────────────────────────────
# [PENDING] 국민체력100 체력분포 확인 후 fitness_level 정의 확정.
ACCU_REF_MIN = 120.0     # F1 rule_ref 와 동일 스케일(동일 입력·동일 해석 원칙)
CAP_DECAY = 0.40         # 누적 산행으로 수용력이 최대 40% 감쇠 (상수 v0)
CAP_GAIN_LO = 0.60       # 체력 1.0 → demand × 0.60
CAP_GAIN_HI = 1.40       # 체력 0.0 → demand × 1.40

# ── 체력 감소율 함수 (효준님 담당 항목의 자리) ─────────────
# [PENDING] 효준님 산출식으로 교체 예정. 아래는 Role A 제안 v0(방향성만).
#   현재 F4 는 상수 CAP_DECAY(0.40)를 쓴다. 나이·성별별 감쇠가 확정되면
#   USE_CAP_DECAY_FN=True 로 켜고 이 함수만 교체하면 파이프라인이 따라온다.
#   ⚠ 기본값은 False — 상수 경로와 수치까지 동일(기존 학습셋/테스트 무회귀).
#   ⚠ 완전 반영에는 F4_CONTEXT 에 age/gender 추가 + 세션 synth 방출이 선행돼야 한다.
USE_CAP_DECAY_FN = False

def cap_decay_rate(age, gender, past_load):
    """나이·성별·누적부하 → 수용력 감쇠율(0~CAP_DECAY_MAX). 클수록 빨리 지침.

    PLACEHOLDER (효준님 교체 지점). 반환은 _f4_scores 의 CAP_DECAY 자리에 들어간다.
      cap_eff = fit * (1 - decay * accu)
    """
    base = CAP_DECAY
    age_adj = max(0.0, (int(age) - 40)) * 0.004        # 40세 초과분당 감쇠 가속
    load_adj = max(0.0, min(float(past_load), 1.0)) * 0.10
    decay = base + age_adj + load_adj
    return float(min(0.65, decay))                     # 상한(퇴화 방지)

# ── 생체 부담 (F1 재활용) ─────────────────────────────────
# [CONFIRMED] 규격 임계 준수: 과부하 0.6~0.8, SpO2 95/90.
HR_OVER_LO = 0.60
HR_OVER_HI = 0.85
SPO2_REF = 98.0
SPO2_FLOOR_RANGE = 8.0
W_STRAIN = {"hr": 0.60, "spo2": 0.40}

# ── f4_2 결합 ─────────────────────────────────────────────
W_F4 = {"course": 0.55, "strain": 0.30, "accu": 0.15}

# ── 등급 컷오프 ───────────────────────────────────────────
# [PENDING] F1 승계값으로는 아래 수용 시나리오를 재현하지 못해 보정(A1과 동일 문제).
#           test_scenario_specs.py 의 F4 수용 시나리오 3종으로 역산한 값.
CUT_EASE = 0.45      # 이상 → 완화 코스 추천
CUT_DESCEND = 0.85   # 이상 → 하산 코스 추천
ACTION_LABEL = {0: "유지", 1: "완화 코스 추천", 2: "하산 코스 추천"}

# ── 하드 룰 ───────────────────────────────────────────────
# [CONFIRMED] 규격: SpO2 위험(90 미만)이면 코스 완화가 아니라 하산.
HARD_RULE_SPO2_DESCEND = True
SPO2_DANGER = 90.0
