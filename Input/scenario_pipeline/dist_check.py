# -*- coding: utf-8 -*-
"""
dist_check.py — **등급 분포 단조감소를 실제로 검사한다**
=========================================================
🔴 [14차 발견] 이 저장소는 '등급 분포 단조감소' 를 요건이라고 여러 곳에 적어
   왔다(scenario_synth 에만 7군데). meta 에도 `distribution_requirement:
   "등급 분포 단조감소 적용"` 이라고 실린다.

   **그런데 실제 산출물의 분포를 검사하는 장치가 없었다.**

   14차에 지정로가 실측 한 줄기(2.32 km)로 바뀌면서 북한산 A1 이 깨졌는데
   (경고 18,256 > 주의 12,976), pytest 도 build_anchor_sets 도 아무 말이
   없었다. 사람이 눈으로 발견했다. **요건이라면 재야 한다.**

## 무엇을 검사하나

    정상 ≥ 주의 ≥ 경고 ≥ 위험     (등급이 올라갈수록 수가 줄어야 한다)

⚠️ **깨졌다고 곧바로 결함은 아니다.** 두 가지가 구별돼야 한다.

    ① 규칙 결함 — 정상 행동이 상위 등급으로 새고 있다
    ② 지형 사실 — 그 노선이 실제로 위험 표지 사이를 지난다

이 모듈은 **판정하지 않는다.** 깨진 자리와 크기를 말하고, 어느 쪽인지는
`diag_a1_proximity.py` 로 항별 기여를 재서 사람이 정한다.
숫자를 숨기지 않는 것이 목적이지, 자동으로 고치는 것이 아니다.

## 보강셋은 대상이 아니다

`focus` 를 준 보강셋은 **의도적으로 편향**시킨 것이라 요건에서 면제된다
(scenario_synth 가 meta 에 그렇게 적는다). 호출부가 그것을 넘겨야 한다.
"""
from __future__ import annotations

import grade_labels as GL

# 등급 라벨의 심각도 순서. 정본은 grade_labels 다 — 여기서 다시 적지 않는다.
ORDER = tuple(GL.RISK4)


def monotone(counter, order=ORDER):
    """(성립 여부, 깨진 자리 목록). 표에 없는 라벨은 0 으로 본다."""
    seq = [(k, int(counter.get(k, 0))) for k in order]
    breaks = []
    for (a, na), (b, nb) in zip(seq, seq[1:]):
        if nb > na:
            breaks.append({"from": a, "to": b, "n_from": na, "n_to": nb,
                           "ratio": (nb / na) if na else float("inf")})
    return (not breaks), breaks


def report(dists, exempt=False, printer=print):
    """등급 컬럼별로 검사하고 사람이 읽을 줄을 찍는다. 반환: 깨진 컬럼 수."""
    if exempt:
        printer("  (보강셋 — 등급 분포 단조감소 요건 면제)")
        return 0
    bad = 0
    for col, counter in dists.items():
        if not any(k in counter for k in ORDER):
            continue                       # 등급 라벨 컬럼이 아니다
        ok, breaks = monotone(counter)
        if ok:
            continue
        bad += 1
        for b in breaks:
            printer(f"  🔴 등급 분포 단조감소 깨짐 — {col}: "
                    f"{b['to']} {b['n_to']:,} > {b['from']} {b['n_from']:,} "
                    f"({b['ratio']:.2f}배)")
    if bad:
        printer("     ⚠️ 규칙 결함인지 지형 사실인지는 **재서** 정하십시오 — "
                "`diag_a1_proximity.py` 로 항별 기여를 봅니다.")
        printer("     컷오프·R_OUTER 는 정박점입니다. 분포를 맞추려고 옮기지 마십시오.")
    return bad
