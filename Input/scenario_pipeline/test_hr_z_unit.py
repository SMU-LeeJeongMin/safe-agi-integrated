# -*- coding: utf-8 -*-
"""
test_hr_z_unit.py — `hr_z_personal` 단위 판정 근거 고정
========================================================
확정 대기 항목 12.1-8번(`Z_MAX`)의 **사실 부분**을 코드에서 판정해 고정한다.

## 안건이 무엇이었나

`rule_ref.compute_e1_e2` 가 `hr_z_personal / K_PERSONAL_STD` 이고
`K_PERSONAL_STD = 8` 이다. 여기서 두 해석이 갈렸다.

  (a) `hr_z_personal` 이 **bpm 편차**  → 개인 표준편차 8bpm 으로 나누는 것이 맞음
  (b) `hr_z_personal` 이 **표준화 z-score** → 8 로 또 나누는 것은 이중 정규화

이 단위는 A1·A2·E1·E2·F2 가 전부 같은 스케일(`Z_MAX = 8.0`)을 공유하므로,
틀렸다면 5개 시나리오를 함께 고쳐야 한다. 그래서 미결로 남아 있었다.

## 판정 — (b) 표준화 z-score

코드 추적으로 확정된다. 추측이 아니라 정의를 따라간 결과임.

    build_features.py:77
        "hr_z_personal": (hr_v - hr_rest) / hr_std

    db_adapter.resolve_baseline()
        "hr_std": ref["resting_std"]

    baseline_reference.py:20
        연령대x성별: (resting_hr_mean, resting_hr_std, n)
        — KNHANES 2020-2024 HE_mPLS 실측 표준편차

즉 분모 `hr_std` 는 이미 bpm 단위의 **표준편차**다. 따라서
`(hr - hr_rest) / hr_std` 는 무차원 z-score이고, 이를 8 로 다시 나누는 것은
이중 정규화다.

## 이 파일이 하는 일

단위 판정은 위 추적으로 끝났다. 다만 누군가 `hr_std` 를 다른 값으로
바꾸거나 `hr_z_personal` 식을 손대면 판정 근거가 조용히 무너진다.
그 지점을 테스트로 못박는다.

**`Z_MAX` 값 자체는 바꾸지 않는다.** 값 변경은 F1(검증 완료 파이프라인)의
점수 분포를 이동시키고 A1·A2·E1·E2·F2 컷오프의 유도 근거를 무효화하므로
승인이 필요한 결정이다. 이 파일은 근거만 제공한다.
"""
from __future__ import annotations

import inspect
import os
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.join(_HERE, "..", "F1"))
sys.path.insert(0, os.path.join(_HERE, "..", "F1", "synth"))

from features import baseline_reference, build_features  # noqa: E402


def test_hr_z_personal_divides_by_a_standard_deviation():
    """`hr_z_personal` 의 분모가 표준편차임을 소스에서 확인한다.

    이 단정이 깨지면 12.1-8번 판정 근거가 무효가 되므로, 식을 바꿀 때
    반드시 이 테스트를 함께 갱신하고 팀에 알려야 한다.
    """
    src = inspect.getsource(build_features)
    assert "hr_z_personal" in src, "hr_z_personal 산출이 사라졌음"
    assert "(hr_v - hr_rest) / hr_std" in src, (
        "hr_z_personal 산출식이 변경됨. 분모가 여전히 표준편차인지 확인하고 "
        "12.1-8번(Z_MAX) 판정 근거를 재검토할 것."
    )


def test_hr_std_source_is_measured_standard_deviation():
    """분모 `hr_std` 가 KNHANES 실측 표준편차에서 온다."""
    ref = baseline_reference.get_baseline("40-49", "M")
    assert "resting_std" in ref, f"resting_std 키 없음: {ref.keys()}"
    std = ref["resting_std"]
    assert std is not None and std > 0, f"표준편차가 유효하지 않음: {std}"
    # 성인 안정시 심박 표준편차는 통상 8~18 bpm 범위. 이 범위를 벗어나면
    # 값의 의미가 바뀐 것이므로(예: 분산으로 교체) 판정을 다시 해야 한다.
    assert 5.0 <= std <= 25.0, (
        f"resting_std={std} 가 표준편차로 보기 어려운 값임. "
        "단위가 바뀌었는지 확인할 것."
    )


def test_z_max_divergence_is_intentional_and_documented():
    """Z_MAX 스케일 분기가 의도된 상태인지 확인.

    2026-08 판정 후 스케일이 둘로 갈라졌다.

      A1 / A2 / E1        Z_MAX = 3.0   z-score 상한 3σ (수정 적용)
      F1 rule_ref         K_PERSONAL_STD = 8.0   승인 컷오프 보유 → 동결
      F2                  Z_MAX = 8.0   역산 컷오프 + 수용 스위트 통과 → 동결

    F1 은 검증 완료·컷오프 승인 상태이고, F2 는 Phase 3 에서 컷오프를
    역산하고 수용 기준 스위트를 통과시킨 상태다. 두 곳을 함께 바꾸면
    승인 근거가 무효화되므로 의도적으로 8.0 에 남겼다.

    이 테스트는 '분기가 있다'는 사실 자체가 아니라 **분기가 예상된 값에
    머물러 있는지**를 확인한다. 누가 일부만 또 바꾸면 알린다.
    """
    import a1_params, a2_params, e1_params, f2_params  # noqa: E402
    import rule_ref  # noqa: E402

    corrected = {
        "a1_params.Z_MAX": a1_params.Z_MAX,
        "a2_params.Z_MAX": a2_params.Z_MAX,
        "e1_params.Z_MAX": e1_params.Z_MAX,
    }
    assert set(corrected.values()) == {3.0}, (
        f"수정 적용군 스케일이 어긋났음: {corrected}. A1·A2·E1 은 3.0 이어야 한다."
    )

    frozen = {
        "rule_ref.K_PERSONAL_STD": float(rule_ref.K_PERSONAL_STD),
        "f2_params.Z_MAX": float(f2_params.Z_MAX),
    }
    assert set(frozen.values()) == {8.0}, (
        f"동결군이 변경됐음: {frozen}. F1·F2 는 승인·역산 근거를 갖고 있어 "
        "8.0 에 고정한다. 변경하려면 컷오프 재유도와 승인이 선행되어야 한다."
    )


def test_bio_axis_range_at_corrected_scale():
    """수정된 스케일에서 생체축이 정의역을 실제로 사용하는지 기록.

    실측 분포(200세션 x 45분): hr_z_personal p50=0.588, p95=2.867,
    p99=4.557, max=5.455.

      Z_MAX=8.0 (종전)  생체축 p50 0.0735 / p95 0.3584 / max 0.6819 / 포화 0.000%
      Z_MAX=3.0 (현행)  생체축 p50 0.1961 / p95 0.9556 / max 1.0000 / 포화 4.622%

    포화가 생기는 것은 의도된 것이다. z>3σ 를 최대 위험으로 평가하는 것은
    window-max·위음성 우선 원칙과 방향이 같다.
    """
    import a1_params

    z_p50, z_p95 = 0.588, 2.867
    bio_p50 = z_p50 / a1_params.Z_MAX
    bio_p95 = min(z_p95 / a1_params.Z_MAX, 1.0)

    # 생체축이 정의역 상단까지 도달해야 위험 판정에 기여할 수 있다.
    assert bio_p95 > 0.80, (
        f"p95 에서 생체축이 {bio_p95:.4f} 에 그침. 스케일이 되돌려졌는지 확인할 것."
    )
    # 반대로 중위값까지 포화하면 축이 상시 최대가 되어 판별력을 잃는다.
    assert bio_p50 < 0.40, (
        f"중위값 생체축이 {bio_p50:.4f}. 스케일이 과도하게 작아져 축이 "
        "상시 포화에 가까워졌다."
    )
