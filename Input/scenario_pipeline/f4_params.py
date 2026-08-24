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

import grade_labels as GL      # 라벨 문자열 정본
F4_PARAM_VERSION = "f4-v1-cutoff-backderived-20260820"

# ── demand (잔여 코스가 요구하는 부하) ────────────────────
# [CONFIRMED] 경사 하한은 '일반 등산로 체감 시작' 구간. DEM 경사로 산출.
SLOPE_LO = 10.0    # deg, 이하 부하 0
SLOPE_HI = 35.0    # deg, 이상 부하 1
# [PENDING] 잔여거리 기준 — iNavi GPX 에 시간축이 없어(353개 전수 확인) 거리로 대체.
REMAIN_REF_M = 3000.0

# ── [12차] 합성 경로의 잔여거리 정박 ──────────────────────────
# 🔴 발견: 합성 경로가 코스 총연장을 **난수로 뽑고** 있었다.
#       total = rng.uniform(3200, 6500) * (1.25 if F4 else 1.0)
#    같은 등산로인데 세션마다 코스 길이가 다르다는 뜻이다. 그런데
#    anchor_map 은 remaining_dist_m 을 ("trail_route", "descent_ref") 에 기대는
#    신호로 선언하고 있다 — **선언은 정박점을 가리키고 실제로는 난수였다.**
#    DB 경로는 이미 GPX 링크 호장(session_source.link_arc_m)을 쓰고 있었으므로
#    두 경로가 같은 컬럼 이름으로 다른 것을 재고 있었다(유형 C).
#
# 켜면: 코스 총연장을 등산로 폴리라인의 실제 호장으로 잡는다.
#       정박 강도는 그 폴리라인의 등급을 따라간다 — 공식 GPX 면 실측,
#       생성 능선이면 PLACEHOLDER. **없는 근거를 만들지 않는다.**
#
# ⚠️ 라벨이 바뀌므로 기본값을 꺼 둔다. F4 분포 전/후를 재서 안건으로 올린다
#    (A1 하드룰에서 쓴 방식과 같다).
REMAIN_FROM_TRAIL_ARC = False
# 아키타입 배수 — 켰을 때도 F4(과부하 코스)는 더 긴 잔여를 봐야 한다.
# 코스 길이는 지형이므로 바꾸지 않고, **코스 상 위치를 앞쪽으로** 둔 것과 같은
# 효과를 배수로 표현한다. 끄면 종전 난수 경로가 그대로 쓰인다.
REMAIN_ARC_F4_MULT = 1.25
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

# ── 등급 컷오프 [제안 · 10차 역산] ────────────────────────
# 종전 0.45 / 0.85 는 F1 승계값이 수용 시나리오를 재현하지 못해 **수용 시나리오에
# 맞춰 보정한** 값이었다. 즉 컷이 점수로만 존재하고 물리량으로 읽히지 않았다.
# F4 는 9종 중 마지막으로 남은 미역산 시나리오였다.
#
# 10차에 실측 경사 분포(사고 31,526행 → 439 클러스터, accident_cluster.py)가
# 확보되어 역산했다. 경사만 움직이고 나머지는 고정한다(한 축만 물리량으로 해석되게
# 하는 것이 목적 — F3 가 '분', A5 가 '미터' 로 읽히는 것과 같은 처리).
#
# 기준 조건 (재현에 필요한 **5개 전부** — 10차 검토에서 2개 누락이 지적됐다)
#   remaining_dist_m = REMAIN_REF_M (3,000)   trail_difficulty  = 0.5
#   fitness_level    = 0.50                   past_load         = 0.30
#   cumulative_min   = 60.0                   hr_ratio_maxhr    = 0.50
#   spo2_min_pct     = 98.0
#   ⚠️ past_load·hr_ratio 를 빼면 0.4320 / 0.8476 이 나와 아래 값과 다르다.
#      종전 주석은 4개만 적어 두어 **문서만으로 재현이 불가능**했다.
#
# ⚠️ 기준값은 '실현 중위' 가 아니다. 세션 실현 분포는
#      fitness_level 중위 0.687 (0.50 은 p25) · past_load 중위 0.347 ·
#      trail_difficulty 중위 0.407 · cumulative_min 중위 22
#    이므로 기준 조건은 **중위보다 부담이 큰 쪽으로 잡힌 고정 기준선**이다.
#    실현 중위(체력 0.687 · 과거부하 0.347)로 읽으면 같은 컷이 경사 12.1° / 33.4°
#    에 대응한다. 즉 "10° / 29.2°" 는 **이 기준 조건에서의** 해석이다.
#
#   경사 정박점                              rep
#   SLOPE_LO 10° (부하 시작점)              0.4416   ★ CUT_EASE 정렬점
#   실측 클러스터 중위 19.18°                0.6443
#   실측 p75 24.98°                        0.7724
#   실측 p90 29.24°                        0.8664   ★ CUT_DESCEND 정렬점
#   SLOPE_HI 35° (부하 포화)                0.9936
#
# 결과: 컷이 **경사 단위(도)로 해석된다.**
#   하산 코스 추천 ↔ 실측 사고지점 상위 10% 경사(29.24°) — 여기가 진짜 경사 정박점이다.
#   완화 코스 추천 ↔ **경사 기여가 0 인 지점**(SLOPE_LO 10° 이하 전부 동일).
#
# ⚠️ CUT_EASE 의 성격을 정확히 적는다 (10차 검토 지적). 경사항은
#    clip((slope − 10)/25) 이라 10° 이하가 전부 0 이므로 rep(0°) == rep(10°) == 0.4416
#    이다. 따라서 CUT_EASE 는 경사를 재는 컷이 **아니고**, 실제로는
#    "경사 기여 없이 잔여 3km · 난이도 0.5 · 체력 0.50 · 누적 60분만으로 이만큼이면
#     완화" 를 뜻한다. 경사 단위로 읽히는 것은 CUT_DESCEND 하나다.
#    이 구분을 흐리면 '두 컷 모두 경사로 해석된다' 는 과대주장이 된다.
#
# 종전값(0.45 / 0.85)과 0.008 / 0.017 밖에 차이나지 않는다 — 수용 시나리오 보정이
# 우연히 물리 정박점 근처에 떨어져 있었다. **바꾼 것은 값이 아니라 근거다.**
#
# ⚠️ 기각안: CUT_DESCEND 를 실측 p75(0.7724)에 두는 안. '하산 코스 추천' 은 코스를
#    포기하는 최상위 행동이므로 상위 25% 경사로는 너무 흔해진다(단조감소 위험).
#    A5 에서 위험컷을 cluster_core 대역(18~42m)에 두었다가 등급이 역전된 것과 같은 유형.
#
# 📌 관찰: SLOPE_HI 35° 는 실측 최대 50.5° 보다 낮아 위쪽 15°가 압축된다.
#    A5(25/50)와 달리 F4 는 '일반 등산로 체감'이 기준이라 [CONFIRMED] 로 유지한다.
#    다만 실측 상한을 넘는 포화점이라는 사실은 기록해 둔다.
CUT_V0_ACCEPTANCE_TUNED = {"ease": 0.45, "descend": 0.85}   # 되돌림용 구값
CUT_EASE = 0.4416    # 이상 → 완화 코스 추천 (경사 기여 0 · 기준 조건)
CUT_DESCEND = 0.8664 # 이상 → 하산 코스 추천 (실측 p90 29.24° · 기준 조건)
# 역산 기준 조건 — 문서·테스트가 같은 값을 쓰게 한 곳에 둔다(재현 불가 재발 방지).
CUT_REFERENCE = {"remaining_dist_m": REMAIN_REF_M, "trail_difficulty": 0.5,
                 "fitness_level": 0.50, "past_load": 0.30,
                 "cumulative_min": 60.0, "hr_ratio_maxhr": 0.50,
                 "spo2_min_pct": 98.0}
ACTION_LABEL = GL.as_level_map(GL.F4_ACTION)

# ── 하드 룰 ───────────────────────────────────────────────
# [CONFIRMED] 규격: SpO2 위험(90 미만)이면 코스 완화가 아니라 하산.
HARD_RULE_SPO2_DESCEND = True
SPO2_DANGER = 90.0
