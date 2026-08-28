# -*- coding: utf-8 -*-
"""
diag_sunset.py — 일몰 계산의 **중간값을 전부 펼친다**
====================================================
0025 로 세션 기준일을 양쪽 2026-08-23 으로 못박았는데도 sunset_clock_min 이
1142.1 대 1152.6 으로 갈렸다. 좌표·날짜가 같고 난수를 안 쓰는데 값이 다르다면
남은 후보는 **코드가 실제로 같지 않거나, 상수가 다르거나, 공급자가 다른 것**뿐이다.

추측을 멈추고 한 줄씩 잰다. 최종값만 비교하면 어느 항에서 갈렸는지 알 수 없다.
"""
from __future__ import annotations

import hashlib
import math
import os
import platform
import sys
from datetime import date as _date

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import numpy as np

import f3_params as F3P
import kasi_sunset as KASI

# 11차 컨테이너(리눅스)에서 잰 값. 어긋난 항이 바로 보이도록 나란히 찍는다.
REF = {
    "provider": "SolarSunsetProvider",
    "KST_OFFSET_MIN": 540,
    "CIVIL_TWILIGHT_MIN": 30.0,
    "TERRAIN_SHADE_ADJ_MIN": 20.0,
    "USE_TERRAIN_SHADE_FN": False,
    "SESSION_DATE": "2026-08-23",
    "terrain_shade_min": 20.0,
    "event_-6.0": 1182.64,
    "event_-0.833": 1155.37,
    "dark_eff": 1162.64,
    "twilight_end": 1182.64,
    "sunset_clock": 1152.64,
    "src_kasi_sunset": None,      # 아래에서 채운다(줄바꿈 정규화 md5)
    "src_f3_params": None,
}

LAT, LON = 37.394349, 127.0333729     # 컨테이너 0번 세션의 첫 점


def _norm_src_md5(path):
    """줄바꿈(CRLF/LF)을 정규화한 소스 md5 — 윈도우 체크아웃 차이를 오탐하지 않는다."""
    b = open(path, "rb").read().replace(b"\r\n", b"\n")
    return hashlib.md5(b).hexdigest()


def _line(name, got, ref=None):
    if ref is None:
        print(f"  {name:<26} {got}")
        return
    same = (abs(got - ref) < 0.05) if isinstance(got, (int, float)) and \
        isinstance(ref, (int, float)) else (got == ref)
    print(f"  {name:<26} {got}    (컨테이너 {ref}){'' if same else '   ← 다름'}")


def main():
    d = F3P.SESSION_DATE
    prov = KASI.ACTIVE_PROVIDER
    print("■ 환경")
    _line("python", sys.version.split()[0])
    _line("platform", platform.platform())
    _line("numpy", np.__version__)
    print("■ 소스 (줄바꿈 정규화 md5)")
    for f in ("kasi_sunset.py", "f3_params.py", "scenario_synth.py"):
        _line(f, _norm_src_md5(os.path.join(_HERE, f)))
    print("■ 공급자·상수")
    _line("provider", type(prov).__name__, REF["provider"])
    _line("KST_OFFSET_MIN", getattr(type(prov), "KST_OFFSET_MIN", None),
          REF["KST_OFFSET_MIN"])
    _line("SESSION_DATE", d.isoformat(), REF["SESSION_DATE"])
    _line("CIVIL_TWILIGHT_MIN", float(F3P.CIVIL_TWILIGHT_MIN),
          REF["CIVIL_TWILIGHT_MIN"])
    _line("TERRAIN_SHADE_ADJ_MIN", float(F3P.TERRAIN_SHADE_ADJ_MIN),
          REF["TERRAIN_SHADE_ADJ_MIN"])
    _line("USE_TERRAIN_SHADE_FN", bool(F3P.USE_TERRAIN_SHADE_FN),
          REF["USE_TERRAIN_SHADE_FN"])
    _line("terrain_shade_min(lat,lon)", float(F3P.terrain_shade_min(LAT, LON)),
          REF["terrain_shade_min"])

    print(f"■ 계산 (lat={LAT}, lon={LON}, date={d})")
    ev6 = KASI.SolarSunsetProvider._event_clock_min(LAT, LON, d, -6.0)
    ev0 = KASI.SolarSunsetProvider._event_clock_min(LAT, LON, d, -0.833)
    _line("_event(-6.0) 시민박명종료", round(float(ev6), 2), REF["event_-6.0"])
    _line("_event(-0.833) 일몰", round(float(ev0), 2), REF["event_-0.833"])

    rng = np.random.default_rng(0)
    dark = prov.dark_eff_clock_min(rng, LAT, LON, d)
    twi = dark + F3P.terrain_shade_min(LAT, LON)
    sun = twi - F3P.CIVIL_TWILIGHT_MIN
    _line("dark_eff_clock", round(float(dark), 2), REF["dark_eff"])
    _line("twilight_end_clock", round(float(twi), 2), REF["twilight_end"])
    _line("sunset_clock_min", round(float(sun), 2), REF["sunset_clock"])

    # 원시 항까지 — 어느 단계에서 갈리는지 보려면 여기까지 필요하다
    print("■ 원시 항")
    n_days = d.toordinal() - _date(2000, 1, 1).toordinal()
    n = math.ceil(n_days - 0.5 + 0.0008)
    J_star = n - LON / 360.0
    M = math.radians((357.5291 + 0.98560028 * J_star) % 360.0)
    C = 1.9148 * math.sin(M) + 0.0200 * math.sin(2 * M) + 0.0003 * math.sin(3 * M)
    lam = math.radians((math.degrees(M) + C + 180.0 + 102.9372) % 360.0)
    J_transit = 2451545.0 + J_star + 0.0053 * math.sin(M) - 0.0069 * math.sin(2 * lam)
    dec = math.asin(math.sin(lam) * math.sin(math.radians(23.4397)))
    _line("n_days", n_days, 9731)
    _line("J_star", round(J_star, 6), 9730.64713)
    _line("J_transit", round(J_transit, 6), 2461275.649212)
    _line("dec(deg)", round(math.degrees(dec), 6), 11.615924)


if __name__ == "__main__":
    main()
