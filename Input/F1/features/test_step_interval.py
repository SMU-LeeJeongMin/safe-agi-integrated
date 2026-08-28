"""
걸음 구간 안분 회귀 검사
=====================================================================
`step_intervals.value_steps` 는 **구간 길이가 한 규격이 아니다.**

실측 (env='real' · 2026-08-23):

    구간   60초   13,209건 · 걸음 p50   52 · max   161   → 분당 걸음
    구간 ~600초      443건 · 걸음 p50  990 · max 1,777   → 10분치 합계

종전 어댑터는 `start_time` 만 반환했고 상류가 1분 버킷에 **합산**했다.
600초치 990걸음이 **한 분에 통째로** 들어가, 실측 `steps_1min` 최대가
**3,990**(초당 66걸음 — 물리적 불가)이 됐다.

누적값이어서가 아니라 **구간 길이를 무시**해서 생긴 결함이다.
(단조증가 비율 85.4% 로 '누적'은 기각됐다.)

→ 구간을 걸친 분들에 **겹친 시간 비율로 안분**한다. 총합이 보존된다.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta

_HERE = os.path.dirname(os.path.abspath(__file__))
_F1 = os.path.abspath(os.path.join(_HERE, ".."))
_DBA = os.path.join(_F1, "data_adapters")
for _p in (_F1, _DBA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from db_adapter import distribute_step_intervals, SESSION_MAX_MIN  # noqa: E402

T0 = datetime(2026, 8, 12, 4, 0)
_fails = []


def check(cond, label, detail=""):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    if not cond:
        _fails.append(label)


def main():
    print("\n[1] 60초 구간 — 그대로 그 분에 들어간다")
    r = distribute_step_intervals([(T0, T0 + timedelta(seconds=60), 52.0)])
    check(len(r) == 1 and abs(r[0][1] - 52.0) < 1e-6, "1분 구간 = 1개 버킷 52걸음", str(r))

    print("\n[2] 600초 구간 — 10개 분에 안분된다  ← 핵심")
    r = distribute_step_intervals([(T0, T0 + timedelta(seconds=600), 990.0)])
    check(len(r) == 10, "10개 분 버킷 생성", f"{len(r)}개")
    check(all(abs(v - 99.0) < 1e-6 for _, v in r), "각 분 99걸음", f"{[v for _,v in r][:4]}…")
    check(abs(sum(v for _, v in r) - 990.0) < 1e-6, "총합 보존", f"{sum(v for _,v in r)}")

    print("\n[3] 결함 주입 — 안분이 없으면 어떻게 되나")
    naive = 990.0                      # 종전: 한 분에 통째로
    check(naive > 200, "종전 방식은 분당 200걸음(물리 상한)을 넘는다",
          f"{naive:.0f}걸음/분 = 초당 {naive/60:.0f}걸음")
    check(max(v for _, v in r) <= 200, "안분 후에는 물리 범위 안", f"{max(v for _,v in r):.0f}걸음/분")

    print("\n[4] 분 경계에 걸친 구간도 비율대로 나뉜다")
    st = T0 + timedelta(seconds=30)                       # 04:00:30
    r = distribute_step_intervals([(st, st + timedelta(seconds=120), 120.0)])
    check(len(r) == 3, "3개 분에 걸침 (30초 + 60초 + 30초)", f"{len(r)}개")
    vals = [v for _, v in r]
    check(abs(vals[0] - 30.0) < 1e-6 and abs(vals[1] - 60.0) < 1e-6
          and abs(vals[2] - 30.0) < 1e-6, "30 / 60 / 30 으로 안분", str(vals))
    check(abs(sum(vals) - 120.0) < 1e-6, "총합 보존", f"{sum(vals)}")

    print("\n[5] 같은 분에 여러 구간이 오면 더해진다")
    r = distribute_step_intervals([
        (T0, T0 + timedelta(seconds=30), 20.0),
        (T0 + timedelta(seconds=30), T0 + timedelta(seconds=60), 25.0)])
    check(len(r) == 1 and abs(r[0][1] - 45.0) < 1e-6, "한 버킷에 45걸음", str(r))

    print("\n[6] 비정상 구간은 버린다 (세션 경계 파손 방어)")
    r = distribute_step_intervals([(T0, T0 + timedelta(days=3), 5000.0)])
    check(r == [], "3일짜리 구간 제외", f"{len(r)}개 버킷")
    check(SESSION_MAX_MIN == 720.0, "세션 상한 상수와 정합 확인용", f"{SESSION_MAX_MIN}분")

    print("\n[7] end_time 이 없거나 역전이면 시점값으로 처리")
    r = distribute_step_intervals([(T0, None, 40.0)])
    check(len(r) == 1 and abs(r[0][1] - 40.0) < 1e-6, "end 없음 → 시점값", str(r))
    r = distribute_step_intervals([(T0, T0 - timedelta(seconds=10), 40.0)])
    check(len(r) == 1 and abs(r[0][1] - 40.0) < 1e-6, "end < start → 시점값", str(r))

    print("\n[8] 실측 두 규격이 섞여 들어와도 각각 맞게 처리")
    rows = [(T0, T0 + timedelta(seconds=60), 52.0),                       # 1분 규격
            (T0 + timedelta(minutes=5), T0 + timedelta(minutes=15), 990.0)]  # 10분 규격
    r = distribute_step_intervals(rows)
    tot = sum(v for _, v in r)
    check(abs(tot - 1042.0) < 1e-6, "총합 = 52 + 990", f"{tot}")
    check(max(v for _, v in r) <= 200, "최대 분당 걸음이 물리 범위",
          f"{max(v for _,v in r):.0f}")

    print("\n" + "=" * 60)
    print(f" 결과: {'전항 PASS' if not _fails else f'{len(_fails)}건 실패 — {_fails}'}")
    print("=" * 60)
    return 1 if _fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
