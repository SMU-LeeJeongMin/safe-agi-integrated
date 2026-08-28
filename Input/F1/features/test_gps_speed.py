"""
GPS 속도 산출 회귀 검사 — 표본 주기 독립성
=====================================================================
목적: **표본 주기가 촘촘해져도 이동 축이 죽지 않는다**를 고정한다.

## 무엇이 문제였나

종전 `gps_speed_1min` 은 인접 두 점을 그대로 비교해 8 m/s 를 넘으면 잡음으로
버렸다. 데모 GPS 는 5초 간격이라 잘 동작했다. 그런데 실 safe_db 의
`activity_samples` 는 표본 간격이 **0.09~1.46초**다.

dt=0.09초면 GPS 정밀도 잡음 1m 만으로도 11 m/s 가 되어 판정에 걸린다 —
**정상 보행 구간이 거의 전부 제외된다.**

실측 확인 (16세션 3,422행, 2026-08-23):
  speed_mean_mpm > 0 인 행이 **9행**뿐이었고, 좌표는 실제로 수 km 이동했다.
  F1 6개 dynamic 신호 중 하나가 통째로 죽어 있었다.

## 고친 방식

잡음은 시간에 비례해 커지지 않지만 실제 이동은 비례한다. 그래서 **최소
MIN_SEG_SEC 이상 벌어진 점끼리** 비교하면 같은 8 m/s 기준이 표본 주기와
무관하게 동작한다.
"""
from __future__ import annotations

import os
import random
import sys
from datetime import datetime, timedelta

_HERE = os.path.dirname(os.path.abspath(__file__))
_F1 = os.path.abspath(os.path.join(_HERE, ".."))
if _F1 not in sys.path:
    sys.path.insert(0, _F1)

from features.resample import gps_speed_1min, _floor_min, MIN_SEG_SEC  # noqa: E402

T0 = datetime(2026, 8, 12, 4, 10)
JITTER_M = 4.0            # 소비자 GPS 수평 정밀도 상단
DB_INTERVALS = [0.09, 0.22, 1.0, 1.46]   # 실측 activity_samples 간격 (db_probe3 A3b)

_fails = []


def check(cond, label, detail=""):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    if not cond:
        _fails.append(label)


def measure(dt_s, walk_mps, jitter_m=JITTER_M, seed=7):
    rng = random.Random(seed)
    lat, lon, t, pts = 37.44, 127.05, T0, []
    for _ in range(max(int(60 / dt_s), 2)):
        lat += walk_mps * dt_s / 111_320.0
        pts.append((t, lat + rng.uniform(-jitter_m, jitter_m) / 111_320.0,
                    lon + rng.uniform(-jitter_m, jitter_m) / 111_320.0, None))
        t += timedelta(seconds=dt_s)
    return gps_speed_1min(pts, [_floor_min(T0)])[_floor_min(T0)][3]


def main():
    true = 1.2 * 60      # 보행 1.2 m/s = 72 m/min

    print(f"\n[1] 실측 표본 주기 전 대역에서 이동이 잡힌다 (참값 {true:.0f} m/min)")
    for dt in DB_INTERVALS:
        v = measure(dt, 1.2)
        check(v > 0, f"dt={dt}s 에서 speed > 0", f"{v:.1f} m/min")

    print("\n[2] 표본 주기가 달라도 결과가 크게 흔들리지 않는다")
    vals = [measure(dt, 1.2) for dt in DB_INTERVALS + [5.0]]
    spread = (max(vals) - min(vals)) / true
    check(spread < 0.35, "주기별 편차가 참값의 35% 이내",
          f"{min(vals):.1f}~{max(vals):.1f} · 편차 {spread:.0%}")
    check(all(abs(v - true) / true < 0.35 for v in vals),
          "전 주기에서 참값의 ±35% 이내", f"{[round(v,1) for v in vals]}")

    print("\n[3] 결함 주입 — 최소 간격이 없으면 고빈도에서 어떻게 되나")
    # MIN_SEG_SEC 을 되돌리면 dt=0.09s 에서 잡음이 8m/s 판정을 상시 초과한다.
    import features.resample as R
    saved = R.MIN_SEG_SEC
    try:
        R.MIN_SEG_SEC = 0.0
        broken = measure(0.09, 1.2)
        check(abs(broken - true) / true > 0.5,
              "최소 간격 0 이면 고빈도에서 값이 무너진다",
              f"{broken:.1f} m/min vs 참값 {true:.0f}")
    finally:
        R.MIN_SEG_SEC = saved

    print("\n[4] 위성 재획득 점프는 여전히 걸러진다 (원래 목적 유지)")
    pts = []
    lat, lon, t = 37.44, 127.05, T0
    for k in range(12):
        if k == 6:
            lat += 400.0 / 111_320.0        # 400m 순간 점프
        else:
            lat += 1.2 * 5 / 111_320.0
        pts.append((t, lat, lon, None))
        t += timedelta(seconds=5)
    v = gps_speed_1min(pts, [_floor_min(T0)])[_floor_min(T0)][3]
    check(v < 120.0, "점프가 분당 이동량을 지배하지 않는다", f"{v:.1f} m/min")

    print("\n[5] 알려진 한계를 기록으로 고정 (정지 시 잡음 누출)")
    rest = measure(1.0, 0.0)
    check(rest > 0, "정지 상태에서도 0 이 아니다 — 구간합산 편향",
          f"{rest:.1f} m/min (참값 0)")
    check(rest < 52.0, "다만 SPEED_BASELINE(52) 을 넘지는 않는다",
          f"{rest:.1f} < 52 — 넘으면 정지가 '정상 이동'으로 읽힌다")
    check(MIN_SEG_SEC == 10.0, "MIN_SEG_SEC 상수", f"{MIN_SEG_SEC}s")

    print("\n" + "=" * 60)
    print(f" 결과: {'전항 PASS' if not _fails else f'{len(_fails)}건 실패 — {_fails}'}")
    print("=" * 60)
    return 1 if _fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
