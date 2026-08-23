# -*- coding: utf-8 -*-
"""
test_session_date.py — 생성한 **날짜**가 학습셋에 새어 들어가지 못하게 한다
=====================================================================
11차 실측. 두 환경의 세션 CSV 가 갈렸는데, 첫 어긋난 칸이 `sunset_clock_min`
이었다 — 그 앞 14개 컬럼(user_lat·user_lon 포함)은 바이트까지 동일했다.
일몰 계산은 난수를 쓰지 않는다. 좌표가 같고 코드가 같은데 값이 다르다면
남은 입력은 **날짜**뿐이고, 공급자는 `date.today()` 로 떨어지고 있었다.

이건 환경 불일치보다 나쁘다. **같은 사람이 내일 다시 돌려도 다른 학습셋이 나온다.**
그리고 일몰은 F3 margin → 입산시각 역산 → clock 축 → 전 시나리오로 번진다.
"""
from __future__ import annotations

import hashlib
import os
import sys
from datetime import date

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import pytest

import f3_params as F3P
import kasi_sunset as KASI
from scenario_synth import build_sessions

_DATA = os.path.join(_HERE, "data")


def test_session_date_is_pinned_not_today():
    """기본값이 '오늘'이면 안 된다 — 고정된 날이어야 한다."""
    assert isinstance(F3P.SESSION_DATE, date)
    # 오늘과 우연히 같을 수는 있어도, **호출할 때마다 따라 움직이면** 안 된다.
    a = F3P.SESSION_DATE
    import importlib
    importlib.reload(F3P)
    assert F3P.SESSION_DATE == a


def test_no_provider_call_falls_back_to_today(tmp_path, monkeypatch):
    """결함 주입 방지 — 일몰 공급자가 date=None 으로 불리는 곳이 하나라도 있으면 잡는다.

    ⚠️ 'SESSION_DATE 를 정의했다'는 것과 '모든 호출부가 그걸 넘긴다'는 다르다.
       한 곳만 빠뜨려도 그 신호가 조용히 오늘 날짜를 탄다."""
    seen = []
    orig = KASI.SolarSunsetProvider._event_clock_min

    def spy(lat, lon, d, altitude_deg):
        seen.append(d)
        return orig(lat, lon, d, altitude_deg)

    monkeypatch.setattr(KASI.SolarSunsetProvider, "_event_clock_min", staticmethod(spy))
    build_sessions(24, 45, str(tmp_path / "s.csv"), _DATA, 20260804)
    assert seen, "일몰 공급자가 한 번도 안 불렸습니다 — 감시가 헛돌고 있습니다."
    bad = [i for i, d in enumerate(seen) if d is None]
    assert not bad, (
        f"일몰 공급자가 날짜 없이 {len(bad)}회 불렸습니다 (총 {len(seen)}회).\n"
        "  → date.today() 로 떨어져 학습셋이 생성한 날에 매입니다. "
        "호출부에 session_date 를 넘기십시오.")


def test_date_actually_moves_the_dataset(tmp_path):
    """날짜 고정이 **의미 있는** 고정인지 — 날짜를 바꾸면 실제로 달라져야 한다.

    달라지지 않는다면 이 테스트도 SESSION_DATE 도 아무것도 지키지 못하는 것이다."""
    def md5(d):
        p = str(tmp_path / f"{d}.csv")
        build_sessions(24, 45, p, _DATA, 20260804, session_date=d)
        return hashlib.md5(open(p, "rb").read()).hexdigest()

    assert md5(date(2026, 8, 23)) != md5(date(2026, 11, 23)), (
        "날짜를 3개월 옮겼는데 세션 CSV 가 같습니다 — 일몰이 데이터에 "
        "반영되지 않고 있거나, 고정이 헛돌고 있습니다.")


def test_same_date_is_byte_identical(tmp_path):
    """같은 날짜·같은 시드면 바이트까지 같아야 한다."""
    def md5(name):
        p = str(tmp_path / name)
        build_sessions(24, 45, p, _DATA, 20260804, session_date=date(2026, 8, 23))
        return hashlib.md5(open(p, "rb").read()).hexdigest()
    assert md5("a.csv") == md5("b.csv")


def test_meta_records_the_date(tmp_path):
    """meta 가 날짜를 각인하지 않으면 나중에 어느 날로 만든 셋인지 알 수 없다."""
    _, meta = build_sessions(24, 45, str(tmp_path / "s.csv"), _DATA, 20260804,
                             session_date=date(2026, 9, 1))
    assert meta["session_date"] == "2026-09-01"
