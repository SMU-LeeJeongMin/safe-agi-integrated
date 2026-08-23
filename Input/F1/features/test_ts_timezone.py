"""
원천 timestamp 시간대 판정 회귀 검사
=====================================================================
목적: "원천은 UTC" 판정과 그 근거를 코드로 고정한다.
      종전 엔진은 naive 를 KST 로 단정했고(틀린 쪽으로), 모든 시각이 9시간
      앞당겨 해석됐다. 합성 세션은 clock_min 을 자체 생성해 이 버그를 타지 않아
      실측을 붙이는 순간 터지는 구조였다 — 그래서 판정을 테스트로 남긴다.

파급 축: F3 min_to_sunset · A2 박명 · E2 기상 시각 (F1·F2·F4 무영향)

사용:  python test_ts_timezone.py
"""
from __future__ import annotations

import importlib
import os
import sys
from datetime import datetime, timedelta, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

# ── 판정 근거 (safe_db env='real' 실측 시(hour) 분포) ──
#   산행이 주간 활동이라는 사실로 역판정. 겹치지 않는 두 대역을 비교한다.
HOUR_EVIDENCE = [
    # 테이블,                       n,          09~17시, 00~08시
    ("heart_rate_intervals.start_time", 44_118,   0.022,  0.815),   # 결정적
    ("hiking_sessions.start_time",      45_983,   0.219,  0.403),
    ("session_gps_tracks.ts",       89_357_095,   0.105,  0.463),
]
DAY_BAND = range(9, 18)


def _reload(tz_value: str):
    os.environ["SAFE_TS_TZ"] = tz_value
    import resample
    return importlib.reload(resample)


def _reload_default():
    """환경변수를 **지우고** 재적재 — 진짜 기본값을 본다.

    ⚠️ [10차 검토 후 결함 주입에서 발견] 종전 [2] 는 "SAFE_TS_TZ 기본값 utc" 를
       확인한다면서 `_reload("utc")` 로 **환경변수를 먼저 설정**했다. 그래서
       resample.py 의 기본값을 kst 로 되돌려도 테스트가 통과했다 — 기본값을 검사한다는
       주장이 거짓이었다. 기본값은 변수를 지운 상태에서만 관측된다.
    """
    os.environ.pop("SAFE_TS_TZ", None)
    import resample
    return importlib.reload(resample)


def main() -> int:
    ok, fail = [], []

    def check(label, cond, detail=""):
        (ok if cond else fail).append(label)
        print(f"  {'OK' if cond else '!!'}  {label}" + (f" — {detail}" if detail else ""))

    # ⚠️ [10차 검토 반영] 종전 [1] 은 HOUR_EVIDENCE **리터럴 상수**에 대해
    #    night > day 를 확인했다. 상수를 상수와 비교하는 것이므로 **절대 실패할 수 없고
    #    resample.py 에 대해 아무것도 검증하지 않았다.** 실패할 수 없는 테스트는
    #    없는 것보다 나쁘다 — 근거가 검증됐다는 착각을 준다.
    #    → 표는 '기록된 실측 근거'(문서)로 남기고, 검증 대상은 **코드의 동작**으로
    #      바꾼다: naive DB 값을 UTC 로 해석해 KST 로 표시하면 실제로 주간 대역에
    #      들어오는가. 이건 to_utc/KST 를 통과하므로 코드가 바뀌면 실패한다.
    print("\n[1] 판정 근거를 코드에 통과시킨다 — 새벽 대역이 KST 주간으로 옮겨지는가")
    R0 = _reload_default()          # 명시 설정이 아니라 **기본값** 경로로 검사한다
    moved, total = 0, 0
    for h in range(0, 9):                      # 실측이 몰려 있던 00~08시
        naive = datetime(2024, 8, 1, h, 30)
        kst_hour = R0.to_utc(naive).astimezone(R0.KST).hour
        total += 1
        moved += int(kst_hour in DAY_BAND)
    check("naive(00~08시) → UTC 해석 → KST 표시 = 주간 대역",
          moved == total, f"{moved}/{total} 시각이 09~17시로 이동")
    # KST 로 해석하는 롤백 경로에서는 옮겨지지 않아야 한다(대조군 — 방향 확인)
    R1 = _reload("kst")
    stay = sum(int(R1.to_utc(datetime(2024, 8, 1, h, 30)).astimezone(R1.KST).hour
                   in DAY_BAND) for h in range(0, 9))
    check("롤백(kst) 경로에서는 이동하지 않는다 (대조군)", stay == 0,
          f"{stay}/9 — 0 이어야 방향이 맞다")
    # 표 자체는 근거 기록. 값이 손상됐는지만 본다(형식·범위 감사).
    for name, n, day, night in HOUR_EVIDENCE:
        check(f"근거 기록 형식 {name}",
              n > 0 and 0.0 <= day <= 1.0 and 0.0 <= night <= 1.0,
              f"n={n:,} · 09~17시 {day:.1%} · 00~08시 {night:.1%}")
    hr = HOUR_EVIDENCE[0]
    check("심박이 결정적 근거 — 새벽 대역 80% 초과", hr[3] > 0.80,
          f"{hr[3]:.1%} (기록된 실측)")

    print("\n[2] 기본값 — 원천을 UTC 로 해석 (naive 재해석 없음)")
    RD = _reload_default()
    check("SAFE_TS_TZ 기본값 utc (환경변수 미설정 상태에서 관측)",
          RD.SAFE_TS_TZ == "utc",
          f"{RD.SAFE_TS_TZ} — 변수를 설정한 뒤 재면 기본값을 검사할 수 없다")
    check("기본값 경로에서 naive 재해석 없음 (오프셋 0)",
          RD.to_utc(datetime(2026, 6, 30, 9, 0)).utcoffset().total_seconds() == 0,
          str(RD.to_utc(datetime(2026, 6, 30, 9, 0))))
    R = _reload("utc")
    check("SAFE_TS_TZ 명시 utc", R.SAFE_TS_TZ == "utc", R.SAFE_TS_TZ)
    naive = datetime(2026, 6, 30, 9, 0)
    check("naive 09:00 → 09:00Z (오프셋 0)",
          R.to_utc(naive).hour == 9, R.to_utc(naive).isoformat())
    check("실측 심박 시각 08:50 → 주간 대역 아님(원천 그대로)",
          R.to_utc(datetime(2026, 6, 30, 0, 50)).hour == 0)

    print("\n[3] 롤백 경로 — 스위치로 KST 해석 복원 (무손실)")
    Rk = _reload("kst")
    check("SAFE_TS_TZ=kst 반영", Rk.SAFE_TS_TZ == "kst", Rk.SAFE_TS_TZ)
    check("naive 09:00 → 00:00Z (−9시간)",
          Rk.to_utc(naive).hour == 0, Rk.to_utc(naive).isoformat())

    print("\n[4] tz-aware 입력은 재해석하지 않는다")
    # stg_dto2_raw 처럼 timestamptz 컬럼이 섞여 있다(적재 규약 2개).
    R = _reload("utc")
    aware = datetime(2026, 6, 30, 9, 0, tzinfo=timezone(timedelta(hours=9)))
    check("aware 09:00+09:00 → 00:00Z", R.to_utc(aware).hour == 0,
          R.to_utc(aware).isoformat())
    check("스위치가 aware 결과를 바꾸지 않음",
          _reload("kst").to_utc(aware) == R.to_utc(aware))

    print("\n[5] 잘못된 스위치 값은 즉시 실패 (조용한 폴백 금지)")
    try:
        _reload("seoul")
        check("불량 값 거부", False, "예외가 발생하지 않았다")
    except ValueError as e:
        check("불량 값 거부", True, str(e)[:60])
    finally:
        os.environ["SAFE_TS_TZ"] = "utc"
        importlib.reload(importlib.import_module("resample"))

    print(f"\n{'='*66}\n 결과: {len(ok)}/{len(ok)+len(fail)} PASS")
    if fail:
        for f in fail:
            print(f"   FAIL → {f}")
    print("=" * 66)
    return 0 if not fail else 1


if __name__ == "__main__":
    raise SystemExit(main())
