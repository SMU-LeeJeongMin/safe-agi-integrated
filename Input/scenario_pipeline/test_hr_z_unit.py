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
점수 분포를 이동시키고 A1·A2·E1·E2·F2 컷오프의 유도 근거를 무효화한다.
이 파일은 근거만 제공한다.

## 11차 갱신 — 분포를 적지 않고 잰다

종전에는 합성 hr_z 분포를 상수로 적어 뒀다(p50=0.588, p95=2.867). 그래서
**생성기가 틀린 것을 재고 있어도 이 파일은 통과했다.** 실제로 11차에 합성
hr_z 가 정본과 다른 것(걷는 중 대비)을 재고 있었음이 드러났는데, 이 파일은
4항 전부 PASS 였다. 이제 매 실행마다 생성해서 잰다.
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

    ⚠️ 11차 주석 — 이 분기의 근거가 무너졌다.
       A1·A2·E1 의 3.0 은 종전 합성 분포(p50 0.588 · p95 2.867)에서 유도했다.
       그 분포는 **정본이 아닌 식**으로 만들어진 것이었다. 정본 정렬 후 분포는
       p50 4.56 · p95 6.09 이므로 3.0 에서는 중위부터 포화한다(bio=1.0).
       다만 3.0 → 8.0 통일도 요건 (ii) 를 만족하지 못한다
       (test_bio_axis_cannot_satisfy_both_old_criteria 참조).
       스케일 조정이 아니라 기준점 도입이 필요하고, 그것은 F1 공식(B 영역)과
       함께 결정할 사항이다. 값은 그대로 두고 근거만 갱신한다.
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


def test_synth_hr_z_matches_canonical_definition():
    """합성 hr_z 가 **정본 식으로 계산됐는지** 소스에서 확인한다.

    11차 이전 합성은 `(hr - walk) / 8.0` 이었다 — 기준점이 안정시가 아니라
    '이미 걷고 있는 상태' 였고, 분모 8.0 은 근거 없는 상수였다. 그 결과
    합성 hr_z 중위가 0.77 이었는데 실측은 4.56 이 나온다. **같은 컬럼 이름으로
    다른 것을 재고 있었다.**
    """
    import inspect
    import a1_session_synth as A1S

    src = inspect.getsource(A1S.build_biometrics)
    assert "(hr_clean - rest) / std" in src, (
        "합성 hr_z 산출식이 정본((hr - hr_rest)/hr_std)에서 벗어났다. "
        "build_features.py:77 과 같은 것을 재고 있는지 확인할 것."
    )
    assert "walk) / personal_std" not in src and "hr_z = (hr_clean - walk)" not in src, (
        "기준점이 다시 '걷는 중(walk)' 으로 돌아갔다. 정본 기준점은 안정시 심박이다."
    )


def test_synth_hr_z_lands_on_the_measured_band():
    """합성 hr_z 분포가 **PAMAP2 x KNHANES 로 계산되는 대역**에 앉는지 실측한다.

    종전 이 파일은 분포를 상수로 적어 뒀다(p50=0.588 등). 그러면 생성기가
    바뀌어도 테스트는 통과한다 — 실제로 11차에 그렇게 통과했다. 값을 적지 않고
    **매번 생성해서 잰다.**

    정박 계산 (독립적으로 재현 가능):

        KNHANES 60대 남 안정시 mean 58.4 · std 13.5
        PAMAP2 등산 근사 110~130 bpm
        → hr_z = (110-58.4)/13.5 = 3.82  ~  (130-58.4)/13.5 = 5.30   중위 4.56
    """
    import numpy as np
    import a1_session_synth as A1S
    from features.baseline_reference import get_baseline

    b = get_baseline("60s", "M")
    lo = (A1S.HIKE_HR_LO - b["resting_hr"]) / b["resting_std"]
    hi = (A1S.HIKE_HR_HI - b["resting_hr"]) / b["resting_std"]
    mid = (lo + hi) / 2.0

    rng = np.random.default_rng(20260823)
    zs = []
    for _ in range(200):
        age = int(rng.integers(20, 80))
        gender = "M" if rng.random() < 0.62 else "F"
        n = 45
        # 위험 접근 자극 없음 = 정상 산행 구간만 본다 (dist 충분히 멀게)
        _hr, hr_z, _mx = A1S.build_biometrics(
            rng, age, gender, np.full(n, 5000.0), np.zeros(n), n)
        zs.append(hr_z)
    z = np.concatenate(zs)
    p50 = float(np.percentile(z, 50))

    assert lo - 1.0 <= p50 <= hi + 1.0, (
        f"정상 산행 구간 hr_z 중위 {p50:.3f} 가 정박 대역 [{lo:.2f}, {hi:.2f}] 밖이다. "
        f"HIKE_HR 밴드나 baseline 표가 바뀌었는지 확인할 것."
    )
    # 종전 값(0.77 부근)으로 되돌아가면 즉시 잡는다
    assert p50 > 2.0, (
        f"hr_z 중위가 {p50:.3f} — 11차 이전의 '걷는 중 기준' 으로 되돌아간 형태다."
    )
    print(f"\n  정박 대역 [{lo:.2f}, {hi:.2f}] 중위 {mid:.2f} · 합성 실측 중위 {p50:.3f}")


def test_bio_axis_cannot_satisfy_both_old_criteria():
    """🔴 11차 발견 — 스케일 하나로는 두 요건을 동시에 만족할 수 없다.

    종전 이 파일의 판정 기준은 두 가지였다.

        (i)  bio_p95 > 0.80   축이 정의역 상단까지 쓴다 (판별력)
        (ii) bio_p50 < 0.40   중위에서 포화하지 않는다 (상시 최대 방지)

    정본 정의에서 hr_z 는 **'산행 중이라는 사실' 이 만드는 오프셋 ~4.5 를
    포함한다.** 그 오프셋 위에서 두 요건을 함께 만족하는 Z_MAX 는 없다.

        (i)  → Z_MAX < p95/0.80
        (ii) → Z_MAX > p50/0.40

    이 테스트는 그 모순을 **수치로 고정**한다. 해소하려면 스케일이 아니라
    기준점이 필요하다 — bio = (z - Z_BASE)/(Z_MAX - Z_BASE) 형태.
    그 변경은 F1 공식(Model/f1_model.py · B 영역)과 A1·A2·E1·F2 를 함께 건드리므로
    여기서 하지 않는다. 근거만 남긴다.
    """
    import numpy as np
    import a1_session_synth as A1S

    rng = np.random.default_rng(20260823)
    zs = []
    for _ in range(200):
        age = int(rng.integers(20, 80))
        gender = "M" if rng.random() < 0.62 else "F"
        n = 45
        d = rng.uniform(0.0, 5000.0, n)
        _hr, hr_z, _mx = A1S.build_biometrics(rng, age, gender, d, np.zeros(n), n)
        zs.append(hr_z)
    z = np.concatenate(zs)
    p50, p95 = float(np.percentile(z, 50)), float(np.percentile(z, 95))

    z_upper = p95 / 0.80        # (i) 을 만족하는 상한
    z_lower = p50 / 0.40        # (ii) 를 만족하는 하한
    assert z_lower > z_upper, (
        f"모순이 사라졌다 — p50={p50:.3f} p95={p95:.3f} 로 "
        f"Z_MAX in ({z_lower:.2f}, {z_upper:.2f}) 가 성립한다. "
        "분포가 바뀌었으니 11차 판단을 다시 검토할 것."
    )
    print(f"\n  p50={p50:.3f} p95={p95:.3f} → (i) Z<{z_upper:.2f} · (ii) Z>{z_lower:.2f} "
          f"— 교집합 공집합. 스케일이 아니라 기준점 문제다.")
