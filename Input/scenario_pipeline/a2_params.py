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

import grade_labels as GL      # 라벨 문자열 정본

import hr_axis as HA
A2_PARAM_VERSION = "a2-v0-structural-20260804"
A2_ANCHOR_STATUS = (
    "MEASURED:pois.cate_cd=700930 야생동물 출몰 표지 (60점 · build_anchor_poi_db) "
    "+ MODELED:sighting_recency_h = 상시(표지판은 시각을 담지 않는다)")

# ── 최근성 — 표지판에는 시각이 없다 ────────────────────────
# `dist_to_sighting_m`·`animal_risk_grade` 는 POI 코드 700930 실측으로 정박했다
# (곰·멧돼지·유기견·뱀 60점). 남은 것은 `sighting_recency_h` 하나다.
#
# **POI 는 상시 출몰 구역 표지이지 시각이 찍힌 목격 이벤트가 아니다.**
# 그 자리에 표지판이 서 있다는 것은 '언제든 나올 수 있다' 는 뜻이고,
# '마지막 목격이 N시간 전' 이라는 뜻이 아니다. 시각을 지어낼 수 없다.
#
# 그래서 값을 추측하지 않고 **성격을 바꾼다** — 상시 구역은 최근성 축에서
# 최악측(=방금 목격)으로 둔다. 근거:
#
#   · 안전 시스템의 위음성 우선 원칙과 방향이 같다. 상시 구역을 '오래전'
#     으로 두면 표지판이 있는데도 경고가 죽는다.
#   · A2 는 이 축 하나로 등급이 오르지 않는다 — a2_1 은 근접·등급·야간과의
#     **곱·합**이고, 반경 밖이면 근접이 0 이라 recency 가 1 이어도 발동하지
#     않는다. 즉 최악측을 두어도 상시 경보가 되지 않는다.
#
# ⚠️ 이것은 **모델링 결정이지 측정이 아니다.** 시각이 찍힌 목격 데이터
#    (iNavi/공공)가 오면 그 값으로 교체하고 이 상수를 지운다.
#    그때 상시 구역과 이벤트 구역을 구분하는 축이 하나 더 필요할 수 있다.
SIGHTING_RECENCY_PERMANENT_H = 0.0   # 상시 표지 구역의 최근성 (최악측)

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
MOTION_ANOMALY_REF = 3.0   # [PENDING] 이상행동 z 스케일 — 가속도 실측 후 확정

# ── 등급 컷오프 ───────────────────────────────────────────
# [PENDING] A1과 동일한 이유로 F1 승계값 미사용(가중합 스케일 상이).
# [11차 재역산] 최근성을 근접에 **곱하도록** 고친 뒤 수용 시나리오 점수가
#   이동했다. 컷은 표를 재현하도록 따라간다(F2 와 같은 규칙 — 표가 설계
#   판단이고 컷이 역산값이다).
#
#     수용 시나리오 rep   원거리 0.0559 · 중거리 0.2400 · 근접 0.6350 · 진입 0.8838
#     CUT_CAUTION  (0.0559, 0.2400]  → 중점 0.148 → **0.15**
#     CUT_WARNING  (0.2400, 0.6350]  → 0.50 유지
#     CUT_DANGER   (0.6350, 0.8838]  → 0.70 유지
#
#   구값 0.25 는 가산 형태에서 역산한 것이다. 곱 형태에서는 '중거리·2일전'
#   이 주의에 못 닿아 표를 깬다.
CUT_CAUTION_V0_ADDITIVE = 0.25
CUT_CAUTION = 0.15
CUT_WARNING = 0.50
CUT_DANGER = 0.70
LEVEL_LABEL = GL.as_level_map(GL.RISK4)      # 정본: grade_labels.RISK4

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
