# -*- coding: utf-8 -*-
"""
a1_params.py — A1 판정 상수 (단일 출처)
=========================================
A1 상수를 전부 이 파일에 모은다. 튜닝·회의 확정 시 여기만 고친다.

상태 표기
  [CONFIRMED] 회의록(7/10)에 값이 명시되고 F1 선례가 있어 v0로 그대로 쓴다.
  [PENDING]   회의 확정 대기. 아래 값은 '제안 v0'이며 근거 메모를 함께 남긴다.

────────────────────────────────────────────────────────────────
⚠️ 검산에서 발견된 설계 충돌 (회의 안건 필수)
────────────────────────────────────────────────────────────────
회의록 §5 공식 + §1 타임라인(T0~T4)을 함께 검산하면 두 지점에서 모순이 난다.

 (1) R_OUTER=150m 이면 T0(300m)와 T1(150m)이 수치상 완전히 동일하다.
     proximity = clip(1 − dist/R_OUTER) 이므로 dist=R_OUTER 인 T1 은 proximity=0.
     둘 다 a1=0.0400 → T1 의 '주의(사전 안내)'를 만들 수 없다.
     → 사전 안내를 하려는 거리(150m)가 정규화 분모와 같아선 안 된다.

 (2) F1 컷오프(0.50/0.65/0.85)는 a1 스케일에서 도달 불가에 가깝다.
     proximity 가중이 0.45 이므로, 지정로 위(off=0)·경사 25° 미만인 사람은
     아무리 절벽에 가까워도 a1 ≤ 0.45 < 0.50 → 영원히 '정상'.
     F1 컷오프는 hr_ratio_maxhr 단독이 0.7~0.9 인 분포에 맞춰 정해진 값이라
     가중합 구조가 다른 a1 에 그대로 옮기면 등급이 전부 아래로 눌린다.

해결: 아래 A1_PROFILE 로 두 안을 모두 재현 가능하게 두었다.
  · "meeting_verbatim"     회의록 값 그대로. 타임라인 T1·T2·T3 재현 실패.
  · "timeline_calibrated"  R_OUTER=300m + A1 전용 컷오프. T0~T4 5/5 재현. (기본)

DTO-5 호환 논거: 대시보드·규격이 소비하는 것은 level/label 이고 raw 점수는
선택 노출이다. 따라서 점수→level 매핑을 시나리오별로 보정해도 인터페이스
호환은 level 단계에서 유지된다.
"""

A1_PARAM_VERSION = "a1-v1.0-timeline-calibrated-CONFIRMED-20260810"

# ══════════════════════════════════════════════════════════════
#  프로필 선택
# ══════════════════════════════════════════════════════════════
# [CONFIRMED] 교수님 승인(2026-08-10): timeline_calibrated 를 기본 확정.
#   근거: 07/10 회의록 §1 타임라인 T0~T4 를 5/5 재현(meeting_verbatim 은 T1·T2·T3 재현 실패).
#   meeting_verbatim 은 비교·검산 근거로 계속 보존(use_profile 로 전환 가능).
A1_PROFILE = "timeline_calibrated"   # "timeline_calibrated"(확정) | "meeting_verbatim"(비교용)

_PROFILES = {
    # 회의록 값 그대로 (근거: 07/10 회의록 §5)
    "meeting_verbatim": dict(
        R_OUTER=150.0,
        CUT_CAUTION=0.50, CUT_WARNING=0.65, CUT_DANGER=0.85,
    ),
    # 타임라인 재현 보정안 (근거: 07/10 회의록 §1 타임라인을 수용 기준으로 삼음)
    "timeline_calibrated": dict(
        R_OUTER=300.0,
        CUT_CAUTION=0.25, CUT_WARNING=0.50, CUT_DANGER=0.70,
    ),
}

# ── 반경 임계 ─────────────────────────────────────────────
# [CONFIRMED:MEASURED] 9차 Phase 4-5 에서 근거화 완료 — 값 변경 없음(점수·컷오프 무영향).
#   사고 31,526행(좌표 한국범위) 쌍상관(Ripley) 링밀도, 배경 = 56.0건/km²(≥500m 링):
#     25m 101.2배 · 50m 19.8배 · 100m 4.8배 · 150m 3.2배 · 300m 2.03배 · 750m 0.98배(배경)
#   R_INNER=25 — 25→50m 에서 5배 급락. 곡선의 최대 꺾임이 25m 에 있다.
#   R_OUTER=300 — 초과 밀도가 배경 수준으로 내려오는 지점. 750m 에서 배경 수렴.
#   부수 확인: 8차 T0/T1 붕괴는 R_OUTER=150 에서만 발생하므로 300 선택이 독립 근거를 얻었다.
#   산출: accident_cluster.py --> out/a1_radius_evidence.csv
R_OUTER = _PROFILES[A1_PROFILE]["R_OUTER"]   # m, proximity 정규화 분모
R_INNER = 25.0                               # m, 진입 시 무조건 위험(level 4)
# [CONFIRMED] R_INNER 는 하드 룰 트리거이므로 프로필과 무관하게 고정.

# ── 등급 컷오프 ───────────────────────────────────────────
CUT_CAUTION = _PROFILES[A1_PROFILE]["CUT_CAUTION"]
CUT_WARNING = _PROFILES[A1_PROFILE]["CUT_WARNING"]
CUT_DANGER  = _PROFILES[A1_PROFILE]["CUT_DANGER"]

# ── off-trail ─────────────────────────────────────────────
# [PENDING] 지정 등산로 버퍼 폭. 몇 m부터 '이탈'로 볼지 미확정.
D_MAX = 50.0             # m, off_trail 정규화 분모
OFF_TRAIL_BUFFER = 5.0   # m, 이 이하는 이탈 아님(GPS 오차 흡수)

# ── 경사 ──────────────────────────────────────────────────
# [CONFIRMED] 회의록 공식에 25°~50° 구간 명시.
SLOPE_LO = 25.0
SLOPE_HI = 50.0

# ── a1 가중치 ─────────────────────────────────────────────
# [PENDING] "e1/e2처럼 팀 정의 상수로 시작할지" — 회의 안건.
W_A1 = {"proximity": 0.45, "off_trail": 0.25, "slope": 0.20, "density": 0.10}

# ── a2 가중치 (생체·환경 보정) ────────────────────────────
# [PENDING] 생체 확신 가중 0.20 — 회사가 A1 정의에 '생체 반응' 명시 → 최소 반영.
W_A2 = {"a1": 0.70, "bio_confirm": 0.20, "env": 0.10}

# ── 생체 확신도 스케일 ────────────────────────────────────
# [PENDING] 회의록에 Z_max 수치 없음. F1 rule_ref 의 K_PERSONAL_STD(=8)와
#           같은 스케일로 두어 동일 hr_z_personal 이 F1/A1에서 다르게
#           해석되지 않게 한다. → hr_z_personal 단위 확인 필요.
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

# ── 환경 정규화 ───────────────────────────────────────────
# [CONFIRMED] F1 rule_ref 의 heat 정규화 재사용(동일 입력·동일 해석 원칙).
HEAT_BASE = 28.0
HEAT_RANGE = 10.0

# ── 연령 가중 반영 방식 ───────────────────────────────────
# [PENDING] "accident_density 에 곱하기(제안) vs 독립 항 추가" — 회의 안건.
#           multiply 는 가중치 합 재분배가 불필요하고 clip(0,1) 안에 갇힌다.
AGE_WEIGHT_MODE = "multiply"   # "multiply" | "independent"
W_A1_INDEPENDENT = {"proximity": 0.40, "off_trail": 0.22, "slope": 0.18,
                    "density": 0.10, "age": 0.10}

# ── 하드 룰 스위치 ────────────────────────────────────────
# [CONFIRMED] 회의록 judge_approach 규격 판정.
HARD_RULE_INNER_RADIUS = True     # R_INNER 진입 → level 4
HARD_RULE_AWAY_DOWNGRADE = True   # approaching_flag=false → 1단 하향

LEVEL_LABEL = {0: "정상", 1: "주의", 2: "경고", 3: "위험", 4: "위험"}


def use_profile(name):
    """런타임 프로필 전환 (두 안 비교 학습셋 생성용)."""
    global A1_PROFILE, R_OUTER, CUT_CAUTION, CUT_WARNING, CUT_DANGER
    if name not in _PROFILES:
        raise ValueError(f"unknown profile: {name} (choose {list(_PROFILES)})")
    A1_PROFILE = name
    p = _PROFILES[name]
    R_OUTER = p["R_OUTER"]
    CUT_CAUTION = p["CUT_CAUTION"]
    CUT_WARNING = p["CUT_WARNING"]
    CUT_DANGER = p["CUT_DANGER"]


def pending_summary():
    """확정 대기 항목 — 회의자료·보고서용."""
    return [
        ("A1_PROFILE", A1_PROFILE,
         "[확정 2026-08-10 교수님 승인] timeline_calibrated. meeting_verbatim 비교용 보존"),
        ("R_OUTER / R_INNER", f"{R_OUTER:.0f}m / {R_INNER:.0f}m",
         "사고 좌표 반경 분포 분석으로 근거화"),
        ("컷오프", f"{CUT_CAUTION}/{CUT_WARNING}/{CUT_DANGER}",
         "F1 승계 vs A1 전용 보정"),
        ("D_MAX / OFF_TRAIL_BUFFER", f"{D_MAX:.0f}m / {OFF_TRAIL_BUFFER:.0f}m",
         "지정 등산로 버퍼 폭 기준 미확정"),
        ("W_A1", str(W_A1), "팀 정의 v0 상수로 시작할지"),
        ("W_A2.bio_confirm", str(W_A2["bio_confirm"]), "A1 생체 반영 비중"),
        ("Z_MAX", str(Z_MAX), "hr_z_personal 단위(bpm 편차 vs 표준화 z) 확인"),
        ("AGE_WEIGHT_MODE", AGE_WEIGHT_MODE, "곱 방식 vs 독립 항"),
    ]
