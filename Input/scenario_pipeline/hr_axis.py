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
