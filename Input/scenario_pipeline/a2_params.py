# -*- coding: utf-8 -*-
"""
a2_params.py — A2(야생동물 출몰 지역 진입) 상수 단일 출처
==========================================================
근거
  · 프론트 검증표: 입력 = GPS·출몰 위치·시간대·동물 위험등급,
    출력 = alerts[].location, 통과 기준 = "출몰 반경 진입 시 알림 발생"
  · input 작업물 인풋표(A2): activity_samples(motion_anomaly) /
    hiking_sessions(hour_of_day) / gps×mountains×pois(zone_id)
  · 데이터모델 대조: "판단로직 없음" — 규칙을 새로 세워야 하는 공백 축

⚠️⚠️ 정박점 경고 (가상 생성 공통규칙 1 위반 위험)
   "A2는 정박점 자체가 약함. 출몰 데이터 확보(iNavi/공공) 전엔 가상 생성 근거가
    부족 → 데이터 확인이 가상보다 선행" (input 작업물)
   동물 위험등급은 safe_db 에 없어 외부 확보가 필요하다.
   → A2_ANCHOR_STATUS 가 PENDING 인 동안 생성한 학습셋은 구조 검증용이며,
     모델 학습에 쓰기 전 출몰 데이터로 재생성해야 한다.

설계 판단 (Role A 제안 v0) — A1 구조를 그대로 계승
  a2_1 = 공간·시간 (출몰지 근접 + 최근성 + 동물 위험등급 + 야간)
  a2_2 = 0.70·a2_1 + 0.20·motion_anomaly + 0.10·bio_confirm
  rep  = max(a2_1, a2_2)
  하드 룰: 출몰 반경 진입 → 무조건 경고 이상 (프론트 통과 기준)
"""
A2_PARAM_VERSION = "a2-v0-structural-20260804"
A2_ANCHOR_STATUS = "PENDING:wildlife_sighting_data (iNavi/공공 확보 전)"

# ── 출몰지 근접 ───────────────────────────────────────────
# [PENDING] 출몰 반경 기준 미확보. A1 반경(300/25)과 달리 동물은 이동하므로
#           더 넓게 잡되, 확정 전까지는 제안값.
R_SIGHT_OUTER = 500.0   # m, 근접 정규화 분모
R_SIGHT_INNER = 100.0   # m, 진입 시 무조건 경고 이상(하드 룰)

# ── 출몰 최근성 ───────────────────────────────────────────
# [PENDING] 며칠 전 출몰까지 유효로 볼지 — 종별로 다름(외부 데이터 필요).
RECENCY_REF_H = 72.0    # h, 이 이상 지난 출몰은 가중 0

# ── 야간 가중 ─────────────────────────────────────────────
# [CONFIRMED] 야행성 활동 시간대. 일몰·박명 시각은 F3에서 천문연 값 사용 예정.
NIGHT_HOURS = (19, 20, 21, 22, 23, 0, 1, 2, 3, 4, 5)
DUSK_HOURS = (17, 18, 6)
NIGHT_W, DUSK_W = 1.0, 0.5

# ── a2 가중치 ─────────────────────────────────────────────
W_A2_1 = {"proximity": 0.45, "recency": 0.25, "grade": 0.20, "night": 0.10}
W_A2_2 = {"a2_1": 0.70, "motion": 0.20, "bio": 0.10}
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
MOTION_ANOMALY_REF = 3.0   # [PENDING] 이상행동 z 스케일 — 가속도 실측 후 확정

# ── 등급 컷오프 ───────────────────────────────────────────
# [PENDING] A1과 동일한 이유로 F1 승계값 미사용(가중합 스케일 상이).
CUT_CAUTION = 0.25
CUT_WARNING = 0.50
CUT_DANGER = 0.70
LEVEL_LABEL = {0: "정상", 1: "주의", 2: "경고", 3: "위험"}

HARD_RULE_SIGHT_RADIUS = True   # R_SIGHT_INNER 진입 → level ≥ 2(경고)


# ══════════════════════════════════════════════════════════════
#  동물 위험등급 표 — animal_risk_grade(0~1) 입력 정의
# ══════════════════════════════════════════════════════════════
# [TEAM_DEFINED] 외부 확보 대기가 풀려 Role A가 정의(A1/F4 팀정의 상수와 동일 취급).
#   _a2_scores 의 animal_risk_grade 입력을 이 표에서 유도한다(현재 그 입력의 출처가 없었음).
#   축: 종별 기본위험 × 공격성 × 개체수 × 계절가중.  ※ A2 는 여전히 STRUCTURAL_ONLY
#   (등급표만으로는 dist_to_sighting_m 공간신호를 못 만든다 — 목격 좌표 확보 후 y 생성).
BASE_RISK   = {"high": 1.00, "mid": 0.60, "low": 0.30}
AGGR_FACTOR = {"active": 1.00, "avoid": 0.70}   # 회피종 하향
HERD_FACTOR = {"solo": 1.00, "group": 1.20}     # 무리 상향(상한 클립)
SEASON_BOOST, SEASON_BASE = 1.25, 1.00          # 번식기·동면 전후·활동기 가중

ANIMAL_RISK_TABLE = {
    "곰":     dict(base="high", aggr="active", herd="solo",  active_months=[6, 7, 8, 10, 11], note="반달가슴곰. 새끼 동반 시 특히 위험."),
    "멧돼지": dict(base="high", aggr="active", herd="group", active_months=[11, 12, 1],       note="새끼 동반·무리 시 돌진."),
    "들개":   dict(base="mid",  aggr="active", herd="group", active_months=[],               note="유기견 무리. 규모에 비례."),
    "독사":   dict(base="mid",  aggr="avoid",  herd="solo",  active_months=[4, 5, 6, 7, 8, 9, 10], note="살모사 등. 접근 시 방어 교상."),
    "고라니": dict(base="low",  aggr="avoid",  herd="solo",  active_months=[],               note="대개 회피."),
    "너구리": dict(base="low",  aggr="avoid",  herd="solo",  active_months=[],               note="회피종. 질병 매개 참고."),
}
GRADE_BINS   = (0.50, 0.85)          # 저<0.50 / 중 / 고≥0.85
GRADE_LABELS = ("저", "중", "고")

def animal_risk_grade(species, month=None):
    """종·월 → animal_risk_grade [0,1] (_a2_scores 입력을 유도). [TEAM_DEFINED]"""
    sp = ANIMAL_RISK_TABLE[species]
    g = BASE_RISK[sp["base"]] * AGGR_FACTOR[sp["aggr"]] * HERD_FACTOR[sp["herd"]]
    g *= SEASON_BOOST if (month is not None and month in sp["active_months"]) else SEASON_BASE
    return min(1.0, g)

def animal_risk_label(species, month=None):
    g = animal_risk_grade(species, month)
    return GRADE_LABELS[2] if g >= GRADE_BINS[1] else (GRADE_LABELS[1] if g >= GRADE_BINS[0] else GRADE_LABELS[0])
