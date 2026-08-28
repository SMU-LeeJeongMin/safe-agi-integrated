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

import grade_labels as GL      # 라벨 문자열 정본

import hr_axis as HA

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
# ══ [14차 측정 · 미해결] 네 항 중 **둘이 사실상 죽어 있다** ══
#   실측 지정로(북한산 한 줄기 2.32 km) 21,443 분 · diag_a1_proximity.py
#
#     항          기여 평균     core 대비
#     proximity    0.1178        70.1%
#     density      0.0405        24.1%
#     off_trail    0.0050         3.0%   ← 죽어 있다
#     slope        0.0048         2.8%   ← 죽어 있다
#
#   · 이탈 0 인 분이 **95.0%** 다. A1 은 "지정로 이탈 후 위험 지점 접근" 인데
#     이탈 축이 라벨에 3% 밖에 기여하지 않는다.
#   · slope 는 SLOPE_LO=25° 인데 실측 경사가 대부분 그 아래라 0 이다.
#   · 즉 점수의 **94%가 '어디에 있는가'** 에서 나오고 '무엇을 하는가' 는 6% 다.
#
#   13차에 하드룰(level 4)에는 이탈 조건을 넣었지만 **연속 점수에는 넣지
#   않았다.** 그래서 위험은 억제됐는데 그 구간이 경고로 쌓였고, 북한산에서
#   등급 분포 단조감소가 깨졌다(경고 18,256 > 주의 12,976).
#
#   ⚠️ 대조군(청계산)은 R_INNER 안이 0.16% 인데 북한산은 **8.07%** 다(50배).
#      노선이 실제로 위험 표지 사이를 지난다 — 지형의 사실이기도 하다.
#
#   🟡 고칠 자리는 컷오프가 아니다. 컷오프(0.25/0.50/0.70)는 [CONFIRMED]
#      타임라인 5/5 재현 정박점이고, R_OUTER=300 은 [CONFIRMED:MEASURED]
#      Ripley 링밀도다. **분포를 맞추려고 정박점을 옮기면 정박이 아니라 맞춤이다.**
#      W_A1 은 `[PENDING] 팀 정의 상수` 이므로 조정 여지가 있는 유일한 축이지만,
#      가중 재배분은 A1 정의를 바꾸는 규격 사안이라 **측정만 남기고 미룬다.**

# ── a2 가중치 (생체·환경 보정) ────────────────────────────
# [PENDING] 생체 확신 가중 0.20 — 회사가 A1 정의에 '생체 반응' 명시 → 최소 반영.
W_A2 = {"a1": 0.70, "bio_confirm": 0.20, "env": 0.10}

# ── 생체 확신도 스케일 ────────────────────────────────────
# [PENDING] 회의록에 Z_max 수치 없음. F1 rule_ref 의 K_PERSONAL_STD(=8)와
#           같은 스케일로 두어 동일 hr_z_personal 이 F1/A1에서 다르게
#           해석되지 않게 한다. → hr_z_personal 단위 확인 필요.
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

# ── 환경 정규화 ───────────────────────────────────────────
# [CONFIRMED] F1 rule_ref 의 heat 정규화 재사용(동일 입력·동일 해석 원칙).
HEAT_BASE = 28.0
HEAT_RANGE = 10.0

# ── 연령 가중 반영 방식 ───────────────────────────────────
# [PENDING] "accident_density 에 곱하기(제안) vs 독립 항 추가" — 회의 안건.
#           multiply 는 가중치 합 재분배가 불필요하고 clip(0,1) 안에 갇힌다.
# 🔴 [12차 결정] "multiply" → "off". **연령 가중 축을 뺀다.**
#    ① 현 정의가 틀렸다 — geo_engine.age_risk_weight 는 "연령대별 사고 **비율**"
#      을 받는다. 그건 피해자 점유율이고 위험도가 아니다. 그 연령대가 산에 많이
#      가면 커진다. 필요한 것은 율(사고자 ÷ 그 연령대 등산인구)이다.
#      **데이터를 받아도 이 정의로는 틀린다.**
#    ② 분자를 못 만든다 — 서울시 소방재난본부 자료에 40·50·60대만 있고
#      20·30·70대+ 가 없다. 전 연령 율표를 만들 수 없다.
#    ③ 연령은 이미 개인축에 두 번 들어 있다 — max_hr(Tanaka)·안정심박(KNHANES).
#      A1 이 별도 가중을 곱하면 연령이 이중 계상된다.
#    → 축을 뺀다. 연령의 생리적 영향은 생체축에 남는다.
#    되살릴 조건: 연령대별 **사고율**(분모 포함)이 확보될 때. 그때는 정의도 바꾼다.
#
# ══ [14차 정정] ①과 ②는 해소됐다. ③ 때문에 축은 그대로 꺼 둔다. ══
#   ① 해소 — build_age_risk_table.py 가 **율**을 만든다.
#            사고율 ∝ 사고 점유율 ÷ 노출 점유율, 노출 = 인구 x 등산 참여율.
#   ② 해소 — "40·50·60대만 있다" 는 2005–07 보도 인용본을 보고 내린 판정이었다.
#            1차 발표본(서울시 소방재난본부 2020-09-09)에는 **6개 대역이 다 있다**
#            (20대 300 · 30대 214 · 40대 429 · 50대 835 · 60대 563 · 70대 256).
#   ③ 그대로 — 연령 이중 계상은 데이터로 풀리는 문제가 아니다. 축을 켜려면
#            생체축(Tanaka·KNHANES)과의 중복을 먼저 정리해야 하고 그건 규격 사안이다.
#
#   ⚠️ 그래도 표를 만든 이유: `age_risk_weight` 는 **학습셋 컬럼으로 나간다.**
#      우리 룰이 안 쓴다고 모델이 안 쓰는 것은 아니다. 근거 없는 값을 컬럼으로
#      내보내면 그 컬럼을 쓴 모델의 근거도 없어진다. 축을 끄는 것과 컬럼을 근거
#      위에 올리는 것은 별개다 — F3 지형차폐(13차)와 같은 자리다.
#      축을 켜는 순간 라벨이 바뀌므로, 켜는 것은 여기서 하지 않는다.
AGE_WEIGHT_MODE = "off"        # "multiply" | "independent" | "off"
W_A1_INDEPENDENT = {"proximity": 0.40, "off_trail": 0.22, "slope": 0.18,
                    "density": 0.10, "age": 0.10}

# ── 하드 룰 스위치 ────────────────────────────────────────
# [CONFIRMED] 회의록 judge_approach 규격 판정.
HARD_RULE_INNER_RADIUS = True     # R_INNER 진입 → level 4

# ── [승인 대기] 하드룰에 '지정로 이탈' 조건을 붙일 것인가 ──────────
# ⚠️ 기본값 False — **승인 전까지 동작이 변하지 않는다.**
#
# 왜 제안하는가 (11차 실측)
#   R_INNER=25m 진입 → 무조건 level 4 는 "위험 지점에 접근했다" 를 뜻하려 한
#   룰이다. 그런데 실측 절벽·급경사 표지(safe_db pois.cate_cd)는 **등산로 옆에**
#   세워져 있다. 북한산 11km 노선에 55점이면 200m 마다 하나다.
#   픽스처 실측: 25m 안에 든 분(分)의 **99.7% 가 지정로 이탈 5m 이내**
#   (off_trail 중위 1.1m), 아키타입 최다는 `on_trail`.
#   즉 **등산로를 얌전히 걷는 것이 위험으로 판정**된다.
#   y_a1_level 에 3 이 0 건인 것도 같은 이유다 — 25m 안은 즉시 4, 밖은
#   근접도가 낮아 2 이하라 중간 대역이 사라진다.
#
#   A1 의 정의는 "**지정로 이탈 후** 위험 지점 접근" 이다. 그 신호
#   (off_trail_dist_m)는 이미 있다. F1 이 축 기준점으로 푼 것과 같은 문제 —
#   룰이 '정상 상태' 를 기준점으로 삼지 않아 정상 행동이 위험으로 나온다.
#
# 이탈 기준을 몇 m 로 볼 것인가
#   등산로 격자 셀 10m(build_trail_grid) + GPS 지터 1.8m. 격자 밖이면 이탈로
#   본 것과 같은 기준을 쓴다. 임의로 고른 값이 아니다.
# ── [단독 확정 2026-08-24] 켠다. 근거와 측정 ──────────────────
#   대상 산이 북한산으로 확정되어 이 조건 없이는 A1 라벨을 쓸 수 없다.
#     북한산 세트 현행: 정상 64,448 · 주의 16,553 · 경고 2,034 · 위험 10,982
#                       → 단조감소 **깨짐** (위험 > 경고)
#     북한산 세트 제안: 정상 64,513 · 주의 20,808 · 경고 8,666 · 위험 30 → 성립
#   청계산 세트는 **한 건도 바뀌지 않는다**(이 환경 실측 2026-08-24:
#   R_INNER 안 35분이 전부 이탈 10m 초과 · 이탈 중위 46.1m · 전량
#   off_trail_approach). 즉 청계산에서는 하드룰이 이미 의도대로 동작했다.
#   ⚠️ 이것만 켜면 A1 위험 표본이 30건이 된다 — 아래 A1_OFFTRAIL_PRIMARY 와
#      **함께** 켜야 한다. 원인은 하드룰이 아니라 별개의 결함이다.
HARD_RULE_INNER_REQUIRES_OFFTRAIL = True
OFFTRAIL_MIN_M = 10.0             # 등산로 격자 셀 크기 — 이 밖이면 이탈
HARD_RULE_AWAY_DOWNGRADE = True   # approaching_flag=false → 1단 하향

# ── [단독 확정 2026-08-24] 실측 지정로에서 이탈을 만든다 ──────────
# 두 번째 결함: `build_track` 은 이탈량을 '위험 POI 최근접 목표거리' 에서
#   g = (d_trail_min − target) / d_trail_min
# 로 역산한다. 그래서 **위험점이 이미 목표보다 가까우면 g=0 이 되어 이탈이
# 아예 생기지 않는다.** 합성 프레임에서는 anchor_trail_to_hazard 가 지정로를
# 평행이동해 d_trail_min ≈ 66m 를 보장했지만, 그 보정은 지정로가 PLACEHOLDER
# 일 때만 돈다 — 실측 trail_network.json 을 넣으면 건너뛴다.
# 북한산 픽스처 실측: off_trail_approach 이탈 p50 1.3m · max 5.6m 로
# on_trail(p50 1.2m · max 7.2m)과 구별되지 않았다 — 이탈 아키타입이 침묵했다.
#
# A1 의 정의가 "**지정로 이탈 후** 위험 지점 접근" 이므로 이탈량이 1차 목표여야
# 한다. 켜면 g=0 이 되는 경우에만 갈아타 target 을 '최근접거리' 대신
# '이탈량' 으로 읽는다. g>0 인 경우(청계산 전량)는 종전 경로 그대로다.
A1_OFFTRAIL_PRIMARY = True

# ⚠️ 라벨 문자열은 grade_labels 가 정본이다 — 종전에는 이 튜플이 저장소에 5벌 있었다.
#    level 4(하드룰)는 3 과 같은 라벨을 쓴다(의도. test_grade_reachability 참조).
LEVEL_LABEL = GL.as_level_map(GL.RISK4, collapse_tail_to=3)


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
