# -*- coding: utf-8 -*-
"""
test_acc_unit.py — 가속도 단위 계약 회귀 검사
===============================================
**safe_db 의 가속도는 g 가 아니라 m/s² 다.** 이 검사는 그 사실과, 환산을
빼먹었을 때 무슨 일이 일어나는지를 불변식으로 고정한다.

## 왜 이 검사가 필요한가

`e1_params.IMPACT_G_THRESHOLD = 2.5` 는 **g 단위**다. 그런데
`activity_samples.acc_x/y/z` 는 m/s² 이고, 정지 상태의 크기가 9.823 이다.

환산을 빼먹으면 **가만히 서 있는 사람이 임계 2.5 를 넘는다.** 전 구간 100% 가
낙상으로 판정되고 E1 하드룰이 상시 발동한다. 값이 조금 틀리는 게 아니라
시나리오가 통째로 무의미해지는 종류의 결함이다.

이 프로젝트가 반복해서 겪은 유형이다:
  slope decidegree · E2 의 VS 시정 / WC 체감 / GST 돌풍 ·
  poi_1961.dbf 의 XCRD 가 위도였던 건.

## 결함 주입으로 민감도를 확인한다

`VALIDATION.md` §3-⑧ 의 원칙 — "이 테스트가 실패하는 조건이 무엇인가" 에 답이
안 나오면 그건 문서다. [3] 이 **환산을 일부러 빼고** 100% 오발동을 실측한다.

실측 배경 (activity_samples 20만 표본 · 2026-08-23 db_probe2):
  p50 9.823 · p95 12.672 · p99 16.715 · p999 19.706 · max 32.650  (m/s²)
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import e1_params as EP  # noqa: E402

# DB 실측 분위수 (m/s²) — db_probe2 [4]
DB_ACC_MS2 = {"p50": 9.823, "p95": 12.672, "p99": 16.715,
              "p999": 19.706, "max": 32.650}

_fails = []


def check(cond, label, detail=""):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    if not cond:
        _fails.append(label)


def main():
    print("\n[1] 단위 계약 상수")
    check(abs(EP.G_MS2 - 9.80665) < 1e-9, "표준중력 상수", f"{EP.G_MS2}")
    check(EP.ACC_UNIT_DB == "m/s2", "DB 단위 선언", EP.ACC_UNIT_DB)
    check(hasattr(EP, "acc_magnitude_to_g") and hasattr(EP, "acc_xyz_to_g"),
          "환산 통로 존재 (acc_magnitude_to_g · acc_xyz_to_g)")

    print("\n[2] 환산이 맞다 — 정지 상태가 1g 로 떨어진다")
    g50 = EP.acc_magnitude_to_g(DB_ACC_MS2["p50"])
    check(abs(g50 - 1.0) < 0.01, "실측 p50 이 1g", f"{g50:.4f} g")
    gx = EP.acc_xyz_to_g(0.0, 0.0, DB_ACC_MS2["p50"])
    check(abs(gx - g50) < 1e-9, "3축 환산이 크기 환산과 일치", f"{gx:.4f} g")

    print("\n[3] 결함 주입 — 환산을 빼면 100% 오발동한다  ← 이 검사의 핵심")
    raw_over = [k for k, v in DB_ACC_MS2.items() if v >= EP.IMPACT_G_THRESHOLD]
    check(len(raw_over) == len(DB_ACC_MS2),
          "환산 누락 시 전 분위수가 임계 초과 (= 상시 낙상)",
          f"{len(raw_over)}/{len(DB_ACC_MS2)} 초과 · p50 {DB_ACC_MS2['p50']} ≥ {EP.IMPACT_G_THRESHOLD}")

    print("\n[4] 환산 후 — 정상 활동은 임계 아래에 머문다")
    g999 = EP.acc_magnitude_to_g(DB_ACC_MS2["p999"])
    gmax = EP.acc_magnitude_to_g(DB_ACC_MS2["max"])
    check(g999 < EP.IMPACT_G_THRESHOLD,
          "정상 p999 가 임계 미만", f"{g999:.3f} g < {EP.IMPACT_G_THRESHOLD} g")
    check(gmax > EP.IMPACT_G_THRESHOLD,
          "정상 max 는 임계 초과 (임계가 닿을 수 있는 값)",
          f"{gmax:.3f} g > {EP.IMPACT_G_THRESHOLD} g")
    check(g999 < EP.IMPACT_G_THRESHOLD < gmax,
          "임계가 p999 와 max 사이 — 죽은 임계도 상시 임계도 아니다",
          f"{g999:.3f} < {EP.IMPACT_G_THRESHOLD} < {gmax:.3f}")
    check(EP.IMPACT_G_THRESHOLD < EP.IMPACT_G_REF,
          "임계 < 정규화 상한", f"{EP.IMPACT_G_THRESHOLD} < {EP.IMPACT_G_REF}")

    print("\n[5] 기록된 배경 분포가 DB 실측과 일치")
    for k in ("p50", "p95", "p99", "p999", "max"):
        want = round(EP.acc_magnitude_to_g(DB_ACC_MS2[k]), 3)
        got = EP.ACC_NORMAL_G[k]
        check(abs(got - want) < 0.002, f"ACC_NORMAL_G[{k}]", f"{got} vs 환산값 {want}")

    print("\n[6] E1 무응답 임계가 실서버 발화와 일치")
    # emergency_triggers T-3 · 1,272건 · trigger_value(초) p25 = p50 = 300.000
    check(abs(EP.T3_NO_RESPONSE_MIN * 60.0 - 300.0) < 1e-9,
          "T3_NO_RESPONSE_MIN 이 실측 발화 300초와 일치",
          f"{EP.T3_NO_RESPONSE_MIN}분 = {EP.T3_NO_RESPONSE_MIN * 60:.0f}초")
    check("MEASURED:app_response_log" in EP.E1_ANCHOR_STATUS,
          "무응답 축이 MEASURED 로 표기됨")
    # [11차] PENDING → OUTCOME_PROXY  ·  [14차] → EXTERNAL_ANCHORED
    #   14차에 낙상 쪽 앵커가 왔다 — 손목 착용 문헌 임계 밴드 [2.14, 3.09]g
    #   (Gjoreski 2016 · Khojasteh 2018, 둘 다 CC BY)와 Bourke 2007 분리기준법.
    #   ⚠️ **우리 데이터에 낙상 라벨이 생긴 게 아니다.** 등급이 오른 것은
    #      외부 문헌 덕이고, 그래서 MEASURED 가 아니라 EXTERNAL_ANCHORED 다.
    #      그 구별이 사라지면 이 검사가 잡는다.
    _st = EP.e1_anchor_status()
    check("EXTERNAL_ANCHORED" in _st,
          "낙상 축은 EXTERNAL_ANCHORED (외부 문헌 밴드 + 실측 ADL 분포)")
    check("MEASURED:충격" not in _st,
          "🔴 '낙상 실측' 으로 표기되지 않는다 — 우리 데이터에 낙상 라벨은 0건")
    _ok, _why = EP.impact_threshold_check()
    check(_ok, "임계가 실측 ADL 위 · 손목 문헌 밴드 안", _why)
    check(EP.impact_threshold_check(1.5)[0] is False,
          "🔴 결함 주입: 밴드 밖 임계는 통과하지 못한다")
    check(EP.impact_threshold_check(9.0)[0] is False,
          "🔴 결함 주입: 밴드 위쪽 밖도 통과하지 못한다")
    check("실낙상은 시뮬레이션보다 약하다" in _st,
          "🔴 틀리는 방향이 문장에 남아 있다 (실낙상 최저 peak 1.6g)")
    want = round(EP.ACC_NORMAL_G["p999"] * EP.IMPACT_G_NORMAL_MULT, 2)
    check(abs(EP.IMPACT_G_THRESHOLD - want) < 1e-9,
          "임계가 상수가 아니라 실측 분포의 유도값",
          f"p999 {EP.ACC_NORMAL_G['p999']} x {EP.IMPACT_G_NORMAL_MULT} = "
          f"{EP.IMPACT_G_THRESHOLD}g (종전 상수 {EP.IMPACT_G_THRESHOLD_V0})")
    check(EP.ACC_NORMAL_G["p999"] < EP.IMPACT_G_THRESHOLD < EP.ACC_NORMAL_G["max"],
          "임계가 정상 상위 0.1% 와 최대 사이에 놓인다",
          f"{EP.ACC_NORMAL_G['p999']} < {EP.IMPACT_G_THRESHOLD} < {EP.ACC_NORMAL_G['max']}")

    print("\n" + "=" * 58)
    print(f" 결과: {'전항 PASS' if not _fails else f'{len(_fails)}건 실패 — {_fails}'}")
    print("=" * 58)
    return 1 if _fails else 0


if __name__ == "__main__":
    sys.exit(main())
