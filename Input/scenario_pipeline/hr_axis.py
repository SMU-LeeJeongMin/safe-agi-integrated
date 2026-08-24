# -*- coding: utf-8 -*-
"""
hr_axis.py — 생체축 정규화 기준점 (11차 신설)
================================================
`hr_z_personal` 을 0~1 위험 기여로 바꾸는 변환을 **한 곳**에 둔다.

## 왜 필요한가

정본 정의는 이렇다 (F1/features/build_features.py:77).

    hr_z_personal = (hr - hr_rest) / hr_std        ← 안정시 심박 대비

여기서 `hr_rest` 는 **안정시** 심박이다. 그래서 이 값은 산행 중이라는
사실만으로 이미 4 근처에 앉는다.

    실측 (safe_db 산행 9세션 · 2,467분) 분 단위 중위 124.6 bpm
    → hr_z = (124.6 - 59.6) / 14.4 = 4.51

종전 A1·A2·E1·F2 는 `bio = clip(z / Z_MAX)` 였다. 기준점이 0 이라 **'산행
중' 오프셋이 통째로 위험 기여로 들어갔다.** Z_MAX=3.0 에서는 정상 산행이
이미 포화(1.0)다. 그래서 11차에 합성을 정본에 맞추자 E1 정상이 89% → 17%
로 무너졌다 — 생성기가 아니라 **축 정의**가 원인이다.

스케일을 키워도 못 푼다. 종전 판정 기준 두 개가 동시에 성립하지 않는다.

    (i)  bio_p95 > 0.80  축이 상단까지 쓴다        → Z_MAX < p95/0.80 = 7.6
    (ii) bio_p50 < 0.40  중위에서 포화하지 않는다  → Z_MAX > p50/0.40 = 11.4

**필요한 것은 기준점이다.** F2 는 심박비율 축에서 이미 같은 처리를 하고
있었다 (`(ratio - HR_OVER_LO)/(HR_OVER_HI - HR_OVER_LO)`). 그 패턴을
`hr_z` 축으로 옮긴다.

## 두 끝점은 어디서 왔나

양쪽 다 이미 프로젝트에 있는 정박점이다. 새로 만든 값이 없다.

    하단 HIKE_HR_FLOOR = 117 bpm    [MEASURED]
        safe_db 산행 9세션(near-POI 500m 필터)의 세션별 중위심박 최솟값.
        부트스트랩 20,000회에서 p25 의 95%CI = [117.0, 138.2] 이므로
        PAMAP2 하단 110 은 기각된다. 실측 산행은 110 까지 내려오지 않는다.
        측정 스크립트: hrband2.py

    상단 HIKE_HR_CEILING = 165 bpm  [EXTERNAL_ANCHORED]
        F1/synth/sessions/hr_variability.PAMAP2_HR_HI 와 같은 값.
        "계단 p95(162) 근처 — 정상 강도 상한(위험은 상황축이 별도)".
        즉 **정상 산행 강도로 설명되는 최댓값**이고, 그 위는 상황축이 잡는다.

    분모/기준 REST_REF·STD_REF = 59.6 · 14.4  [EXTERNAL_ANCHORED]
        baseline_reference.FALLBACK[None] — KNHANES 2020-2024 성인 20+.
        실 DB 는 users.age_group 이 99.99% null 이라 이 폴백이 실제 경로다.

## 읽는 법

    bio = 0     정상 산행 강도 안 — 심박이 위험을 말하지 않는다
    bio = 1     정상 산행으로 설명되는 상한(165bpm) 도달

`hr_z` 자체는 손대지 않는다. 컬럼은 정본 정의 그대로 나가고, **해석만**
여기서 한다. F1(Model/f1_model.py · B 영역)은 이 모듈을 쓰지 않는다 —
같은 문제를 갖고 있으나 소관이 다르다. docs/F1컷오프_실측정렬_11차.md 참조.
"""
from __future__ import annotations

import numpy as np

# ── 정박점 ────────────────────────────────────────────────
REST_REF = 59.6            # KNHANES 성인 20+ 안정심박 평균 (bpm)
STD_REF = 14.4             # KNHANES 성인 20+ 안정심박 표준편차 (bpm)
HIKE_HR_FLOOR = 117.0      # MEASURED  safe_db 산행 9세션 세션중위 최솟값
HIKE_HR_CEILING = 165.0    # EXTERNAL_ANCHORED  PAMAP2 정상 강도 상한

# ── 유도값 ────────────────────────────────────────────────
Z_BASE = (HIKE_HR_FLOOR - REST_REF) / STD_REF     # 3.986 — 여기부터 위험 기여
Z_MAX = (HIKE_HR_CEILING - REST_REF) / STD_REF    # 7.319 — 여기서 포화
Z_SPAN = Z_MAX - Z_BASE                           # 3.333

# 심박비율 축 — 같은 대역을 %HRmax 로 표현한 것
# ⚠️ 실 DB 는 users.age_group 이 99.99% null 이라 전원이 성인 폴백 최대심박을
#    받는다(baseline_reference.FALLBACK_MAX_HR = MAX_HR["60s"] = 163).
#    합성은 개인 나이가 있어 최대심박이 다르므로, 아래 비율은 **실측 경로 기준**의
#    대표값이다. 연령대 프로필이 채워지면 이 상수는 다시 잰다.
MAXHR_REF = 163.0
RATIO_HIKE_FLOOR = HIKE_HR_FLOOR / MAXHR_REF      # 0.718 — 여기부터 부하
RATIO_CEILING = 1.0                               # 개인 최대심박 — 그 위는 없다

ANCHOR = (f"MEASURED:safe_db 산행 9세션 하단 {HIKE_HR_FLOOR:.0f}bpm "
          f"+ EXTERNAL_ANCHORED:PAMAP2 상한 {HIKE_HR_CEILING:.0f}bpm "
          f"/ KNHANES 성인 폴백 (rest {REST_REF} std {STD_REF}) "
          f"→ z {Z_BASE:.2f}~{Z_MAX:.2f}")


# ══════════════════════════════════════════════════════════
#  개인화 — 축의 기준점을 사람마다 다시 잡는다
# ══════════════════════════════════════════════════════════
# 연구원 피드백(2026-08-24): *"F1 117상수를 가지고 위험 여부를 판단하는 것은
# 아닌것 같음. 각 사람에 대한 Variation 을 결정하는 방안을 적용"*
#
# ## 절반은 오해, 절반은 정확하다
#
# 117 은 위험 임계가 아니라 **축의 0점**이다. 위험 판정은 컷오프(0.50/0.65/0.85)가
# 하고 그건 회의 확정값이다. 그러나 지적의 나머지 절반은 정확하다 —
#
#     합성 신호는 **이미 완전히 개인화돼 있다**
#         rest·std ← KNHANES 연령대x성별 16셀
#         maxhr    ← Tanaka(개인 나이)
#         hr_z     = (hr − rest) / std          ← 개인 기준선 대비
#         hr_ratio = hr / maxhr                 ← 개인 최대심박 대비
#
#     그런데 **축의 기준점은 전원 공통이다**
#         Z_BASE = (117 − 59.6) / 14.4 = 3.986  ← 기준인 한 사람의 값
#
# 신호는 개인값인데 그것을 위험 기여로 바꾸는 자리에서 다시 한 사람 기준으로
# 눌린다. 그 대가를 재면 이렇다 (diag_hr_personal.py 로 재현).
#
#     정상 산행 시작 강도에서 이미 위험 기여를 받는 셀   8/14   최악 30대남 0.594
#     최대심박에 닿아도 축이 포화하지 않는 셀            6/14   최악 80대여 0.064
#
# 80대 여성은 **최대심박까지 올라가도 위험 기여가 0.06** 이다 — 심박축으로
# 위험을 표현할 수 없다. 20~50대 남성은 반대로 정상 산행이 상시 기여를 받는다.
#
# ## 어떻게 개인화하나 — 두 방식이 기준인에서 일치한다
#
#     %HRmax  floor = 0.7178 x maxhr                  → 60대 163 x 0.7178 = 117.0
#     %HRR    floor = rest + 0.5551 x (maxhr − rest)   → 60대 58.4 + 0.5551x104.6 = 116.5
#
# **두 독립 방식이 기준인에서 117 을 재현하고**, 연령대별로도 3~5bpm 안에서
# 일치한다. A1(공식↔타임라인)·E1(정상분포↔낙상셋)에서 쓴 상호 검산과 같은 형태다.
#
# **정본은 %HRR 이다.** %HRmax 는 개인 안정심박을 무시하는데, 연구원이 말한
# "개인적으로 혈압이 높고 낮음" 이 바로 안정심박 쪽 개인차다. %HRR 은 rest 와
# maxhr **양 끝을 모두** 개인값으로 받는다. %HRmax 는 검산용으로 남긴다.
#
# ## 🔴 혈압으로는 보정하지 않는다 — 근거가 없다
#
# 혈압은 이미 페르소나에 있다(persona_sampler 가 KNHANES HE_sbp/HE_dbp/HE_HP 에서
# 샘플). 그러나 **그것으로 심박 기준선을 보정할 근거가 우리 정박점에 없다.**
#
#     KNHANES 요약표 16셀 · 10대 제외(n=14) 셀 수준 상관
#         안정심박 ~ 고혈압 유병률   r = +0.052     ← 사실상 무관
#         안정심박 ~ 수축기혈압      r = −0.068     ← 사실상 무관
#         안정심박 ~ 이완기혈압      r = −0.696     ← BMI(−0.668)와 교란
#
# 게다가 (a) 요약표에는 혈압 **층별** 안정심박이 없어 개인 수준 추론이 불가하고,
# (b) 셀 수준 상관은 생태학적이라 개인에게 적용하면 생태학적 오류이고,
# (c) **실 DB 에 혈압 컬럼 자체가 없다** — 실서비스에서 개인 혈압을 받을 경로가 없다.
#
# → 혈압 축은 만들지 않는다. **개인화의 실제 레버는 안정심박과 최대심박이고
#   그 둘은 열린다**(session_biometric_summary.hr_rest · Tanaka 역산).
#
# ## 🔴 상단 정박점 불일치도 여기서 닫는다
#
#     hr_z 축   HIKE_HR_CEILING = 165 bpm 에서 포화
#     ratio 축  RATIO_CEILING = 1.0 → MAXHR_REF 163 bpm 에서 포화
#     165 bpm = 101.2 %HRmax   ← 개인 최대심박을 넘는 지점을 '정상 상한' 으로 쓴다
#
# 출처가 다른 두 값(PAMAP2 정상강도 상한 165 · 60대 Tanaka 최대심박 163)을 같은
# 축의 같은 끝에 놓았다. 개인화 경로에서는 **상단을 개인 최대심박으로 통일**한다 —
# 축의 상단이 도달 불가한 지점이면 그 대역이 죽는다(위 표의 6/14 가 그 상태다).

# 산행 하단을 상대강도로 표현한 것. **새 값이 아니라 기존 정박점의 환산이다.**
HRR_HIKE_FLOOR = ((HIKE_HR_FLOOR - REST_REF) / (MAXHR_REF - REST_REF))   # 0.5551
RATIO_HIKE_FLOOR_XCHECK = HIKE_HR_FLOOR / MAXHR_REF                      # 0.7178
# 두 방식의 **기준인**(60대) 산출이 이만큼 안에서 일치해야 한다.
XCHECK_TOL_BPM = 1.0
# 전 셀에 걸친 허용 불일치. 안정심박이 특이한 셀에서 벌어진다 —
# 실측 최대는 80대여(rest 69.6)의 6.7bpm 이고, 그 이상 벌어지면 어느 한쪽의
# 전제가 깨진 것이므로 테스트가 잡는다. **적어 둔 값이 아니라 상한이다.**
XCHECK_TOL_BPM_ALL_CELLS = 8.0

# ⚠️ 기본값 off. 켜면 라벨이 바뀌므로 수치를 붙여 안건으로 올린다
#    (A1 하드룰·F4 잔여거리와 같은 절차).
PERSONALIZE = False

PERSONAL_ANCHOR = (
    f"MEASURED:safe_db 산행 9세션 하단 {HIKE_HR_FLOOR:.0f}bpm 를 상대강도로 환산 "
    f"({HRR_HIKE_FLOOR:.4f} HRR = {RATIO_HIKE_FLOOR_XCHECK:.4f} %HRmax) + "
    "EXTERNAL_ANCHORED:KNHANES 연령대x성별 안정심박 · OFFICIAL_DERIVED:Tanaka 최대심박")


def personal_floor_bpm(rest, maxhr, method="hrr"):
    """그 사람의 **정상 산행 시작 심박**(bpm). 기준인에서 117 을 재현한다."""
    rest = np.asarray(rest, float)
    maxhr = np.asarray(maxhr, float)
    if method == "hrr":
        return rest + HRR_HIKE_FLOOR * (maxhr - rest)
    if method == "hrmax":
        return RATIO_HIKE_FLOOR_XCHECK * maxhr
    raise ValueError(f"method 는 'hrr' 또는 'hrmax' 입니다: {method!r}")


def personal_z_endpoints(rest, std, maxhr, method="hrr"):
    """개인 (z_base, z_max). 상단은 **개인 최대심박** 이다 — 165 를 쓰지 않는다."""
    rest = np.asarray(rest, float)
    std = np.asarray(std, float)
    maxhr = np.asarray(maxhr, float)
    floor = personal_floor_bpm(rest, maxhr, method)
    return (floor - rest) / std, (maxhr - rest) / std


def bio_axis_personal(z, rest, std, maxhr, method="hrr"):
    """개인 기준점으로 `hr_z_personal` → 0~1 위험 기여.

    NaN 은 NaN 으로 통과시킨다(미측정 보존) — 공통 축과 같은 규약이다.
    """
    a = np.asarray(z, dtype=float)
    zb, zm = personal_z_endpoints(rest, std, maxhr, method)
    span = np.where((zm - zb) > 1e-9, zm - zb, np.nan)
    out = np.clip((a - zb) / span, 0.0, 1.0)
    out = np.where(np.isnan(a), np.nan, out)
    return out if out.ndim else float(out)


def bio_axis_from_hrr(hrr):
    """상대강도(%HRR 0~1)를 바로 받는 경로 — 축이 **순수 함수**로 남는다.

    개인 파라미터를 축에 넘기지 않고 상류에서 상대강도를 계산해 올리는 쪽이
    이 프로젝트의 규약(지속시간·누적을 신호로 올리는 것)과 같다.
    """
    a = np.asarray(hrr, dtype=float)
    out = np.clip((a - HRR_HIKE_FLOOR) / (1.0 - HRR_HIKE_FLOOR), 0.0, 1.0)
    out = np.where(np.isnan(a), np.nan, out)
    return out if out.ndim else float(out)


def hrr_of(bpm, rest, maxhr):
    """심박 → 상대강도(%HRR). Karvonen."""
    bpm = np.asarray(bpm, float)
    rest = np.asarray(rest, float)
    maxhr = np.asarray(maxhr, float)
    span = np.where((maxhr - rest) > 1e-9, maxhr - rest, np.nan)
    return (bpm - rest) / span


def bio_axis(z):
    """`hr_z_personal` → 0~1 위험 기여. 정상 산행 대역은 0 이다.

    스칼라·배열 모두 받는다. NaN 은 NaN 으로 통과시킨다 (미측정 보존).
    """
    a = np.asarray(z, dtype=float)
    out = np.clip((a - Z_BASE) / Z_SPAN, 0.0, 1.0)
    out = np.where(np.isnan(a), np.nan, out)
    return out if out.ndim else float(out)


def bpm_to_bio(bpm):
    """진단·문서용 — 심박(bpm) → 생체축. 정박점을 눈으로 확인할 때 쓴다."""
    return bio_axis((np.asarray(bpm, float) - REST_REF) / STD_REF)


if __name__ == "__main__":
    print(ANCHOR)
    print()
    for b in (100, 110, 117, 124.6, 130, 140, 150, 165, 175):
        z = (b - REST_REF) / STD_REF
        print(f"  {b:6.1f} bpm  →  hr_z {z:5.2f}  →  bio {float(bpm_to_bio(b)):5.3f}")
