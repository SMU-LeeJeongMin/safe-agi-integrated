# -*- coding: utf-8 -*-
"""
users_coverage.py — `users` 테이블 채움률 실측 판정 (Phase 3B-5 확장)
=====================================================================
재계획 Phase 3B-5 는 `users.fitness_level` 스케일 확인을 지시하고,
`hiking_experience_years`·`preferred_difficulty`·`total_sessions` 도 F4
개인화 축 후보로 "가용성만 기록"하라고 했다.

실측 결과는 **개인화 축 확장 전면 보류**다. 컬럼이 존재하는 것과 쓸 수
있는 것은 다르다는 것이 이 판정의 요지다.

## 실측 (users 총 69,629행)

| 컬럼 | 채움 | 비율 | 판정 |
|---|---|---|---|
| `fitness_level` | 1,026 | 1.474% | 사용 불가 (엔트로피 0.1124 bit) |
| `hiking_experience_years` | 3 | 0.004% | 사용 불가 |
| `preferred_difficulty` | 15 | 0.022% | 사용 불가 |
| `total_sessions` | 5,525 | 7.935% | 유일한 후보이나 낮음 |
| `age_group` | 고유 2종 | — | **정밀도 8배 손실** |
| `gender` | 고유 4종 | — | 값 열거 필요 |

## age_group 2종이 왜 심각한가

F1 개인 기준선은 `baseline_reference` 의 KNHANES 조회를 쓴다. 이 표는
`10s`~`80s` **8개 연령대** × 2성별 = 16조합을 갖고 있다
(`RESTING_HR` 16키, `MAX_HR` 8키).

DB `age_group` 이 2종뿐이면 조회 입력이 2개 구간으로 붕괴한다. 8개 구간
해상도로 만든 정박점을 2개 구간으로 소비하는 셈이고, Tanaka 최대심박
(208 − 0.7·age)도 연령 해상도가 사라지면 의미가 줄어든다. 8차에서 Fox →
Tanaka 로 전환한 근거가 "고연령 오경보 억제"였는데, 연령대가 2종이면
그 효과를 측정할 수 없다.

## gender 4종

`M`/`F` 외 2종이 있다. 결측 표현(`''`, `null`, `UNKNOWN`)일 가능성이
높으나 값을 열거하지 않아 확정할 수 없다. `resolve_baseline` 이
`age_group`/`gender` null 을 PERSONA 상수로 폴백하도록 되어 있으므로
동작은 하지만, 폴백 비율이 얼마인지 모르는 상태다.

## 조치

개인화 축 확장을 이번 사이클에서 하지 않는다. 계획서가 "축을 늘리지는 않고
가용성만 기록"이라 한 판단이 결과적으로 옳았다 — 늘렸다면 0.004% 채움
컬럼을 축으로 삼았을 것이다.

`total_sessions`(7.94%)만 후보로 남기되, 이것도 8% 채움으로는 학습셋
피처가 되기 어렵다. 92%가 결측인 축은 결측 자체가 신호가 되어 버린다.
"""
from __future__ import annotations

USERS_TOTAL = 69_629

# 채움 행수 실측 (2026-08, env 구분 없음 — real/synthetic 분리 확인 필요)
COVERAGE = {
    "fitness_level": 1_026,              # 0 제외 유효 표본
    "hiking_experience_years": 3,
    "preferred_difficulty": 15,
    "total_sessions": 5_525,
}

DISTINCT = {
    "age_group": 2,
    "gender": 4,
}

# KNHANES 정박이 제공하는 해상도. baseline_reference 참조.
KNHANES_AGE_BANDS = 8
KNHANES_COMBINATIONS = 16

# 개인화 축으로 채택하기 위한 최소 채움률. 결측이 다수인 축은 결측 자체가
# 신호가 되어 규칙 오라클을 오염시키므로 보수적으로 잡는다. [TEAM_DEFINED]
MIN_COVERAGE_FOR_AXIS = 0.50


def coverage_ratio(column: str) -> float:
    """컬럼 채움률 [0,1]."""
    if column not in COVERAGE:
        raise KeyError(f"실측되지 않은 컬럼: {column}. 확인 후 COVERAGE 에 추가할 것.")
    return COVERAGE[column] / USERS_TOTAL


def usable_as_axis(column: str) -> bool:
    """개인화 축으로 쓸 수 있는지. 현재 전 컬럼 False."""
    return coverage_ratio(column) >= MIN_COVERAGE_FOR_AXIS


def age_resolution_loss() -> float:
    """연령 해상도 손실 배수. DB 연령대 종수 대비 KNHANES 구간 수."""
    return KNHANES_AGE_BANDS / DISTINCT["age_group"]


def report() -> str:
    lines = [f"users 채움률 실측 (총 {USERS_TOTAL:,}행)"]
    for c in COVERAGE:
        r = coverage_ratio(c)
        verdict = "축 채택 가능" if usable_as_axis(c) else "사용 불가"
        lines.append(f"  {c:<26} {COVERAGE[c]:6,d}  {r*100:7.3f}%  {verdict}")
    lines.append("")
    lines.append(f"  age_group 고유 {DISTINCT['age_group']}종 vs "
                 f"KNHANES {KNHANES_AGE_BANDS}구간 "
                 f"→ 연령 해상도 {age_resolution_loss():.0f}배 손실")
    lines.append(f"  gender 고유 {DISTINCT['gender']}종 — 값 열거 필요"
                 " (M/F 외 2종의 정체 미확인)")
    return "\n".join(lines)


if __name__ == "__main__":
    print(report())
