# -*- coding: utf-8 -*-
"""
test_missing_representation.py — 결측 표현 규약 검증 (§2-6)
============================================================
실측 데이터가 붙기 전에 '결측을 무엇으로 표현하는가'를 불변식으로 고정한다.

아이나비·워치 데이터에서 결측은 최소 4가지 형태로 도착한다.

  ① SQL NULL / JSON null      → Python None
  ② 문자열 "null" / "NULL" / "" → JSON·CSV 직렬화 경유 시 흔함
  ③ 센서 0 값 (0 bpm, 0 %)    → 물리적으로 불가능한 '측정 실패' 표현
  ④ 고도 0                    → 판정 보류. 해수면(정상)일 수도, 결측일 수도.

①~③ 은 반드시 제외되어야 한다. 0 bpm 이 유효값으로 새면 hr_mean 이
끌어내려지고 F1 심박 경고가 발생하지 않는다 — false negative 방향이라
안전 시스템에서 가장 위험한 실패다.

④ 는 의도적으로 '결정하지 않은' 항목이다. 산악 세션에서 고도 0 은 사실상
결측이지만, 해안 산(변산반도·달마산·금산 등 payload 에 실존)에서는 진짜
저고도가 나올 수 있다. 임의 규칙을 코드에 넣지 않고, 현행 동작만 여기에
문서화해 둔다. 확정은 아이나비 실측 수신 후 박사님 협의 사항.

이 파일은 회귀 방지용이다. 통과가 목표가 아니라, 어댑터를 고칠 때
결측 처리가 조용히 사라지지 않게 하는 것이 목적임.
"""
from __future__ import annotations

import json
import os
import sys
import zipfile
from datetime import datetime

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
# F1/ 에는 __init__.py 가 없어 F1.data_adapters 경로로 import 되지 않는다.
# data_adapters 자체는 패키지(상대 import 사용)이므로 F1/ 을 sys.path 에 올려
# 최상위 패키지로 취급한다.
sys.path.insert(0, os.path.join(_HERE, "..", "F1"))

from data_adapters import biometric, location  # noqa: E402


# ══════════════════════════════════════════════════════════
#  헬퍼 — 어댑터가 요구하는 zip/CSV 형태를 메모리에서 만든다
# ══════════════════════════════════════════════════════════
def _make_zip(tmp_path, entries: dict[str, str]) -> zipfile.ZipFile:
    p = tmp_path / "sample.zip"
    with zipfile.ZipFile(p, "w") as z:
        for name, body in entries.items():
            z.writestr(name, body)
    return zipfile.ZipFile(p)


_HR_HEADER = "heart_rate.start_time,heart_rate.heart_rate,heart_rate_min,heart_rate_max"


def _hr_zip(tmp_path, rows: list[str]):
    """삼성헬스 CSV 형식: 1행 메타, 2행 헤더, 3행부터 데이터 (common.load_csv 규약)."""
    body = "\n".join(["com.samsung.shealth.tracker.heart_rate,1", _HR_HEADER] + rows)
    return _make_zip(tmp_path, {"com.samsung.shealth.tracker.heart_rate.csv": body})


# ══════════════════════════════════════════════════════════
#  ① / ② / ③  심박 결측 표현
# ══════════════════════════════════════════════════════════
@pytest.mark.parametrize("raw,label", [
    ("null", '문자열 "null"'),
    ("NULL", '문자열 "NULL"'),
    ("", "빈 문자열"),
    ("None", '문자열 "None"'),
    ("nan", '문자열 "nan"'),
])
def test_hr_string_null_excluded(tmp_path, raw, label):
    """문자열형 결측이 심박 유효값으로 새지 않는다.

    'nan' 은 float('nan') 이 예외를 던지지 않고 NaN 을 반환하므로 특히
    위험하다 — NaN 은 비교 연산이 전부 False 라서 hr <= 0 가드를
    그대로 통과한다.
    """
    z = _hr_zip(tmp_path, [f"2026-08-01 09:00:00.000,{raw},60,80"])
    out = biometric.load_heart_rate(z)
    bad = [r for r in out if r[1] != r[1] or r[1] <= 0]   # NaN 또는 비양수
    assert not bad, f"{label} 이 심박값으로 통과됨: {bad}"


@pytest.mark.parametrize("raw", ["0", "0.0", "-1", "-72"])
def test_hr_zero_and_negative_excluded(tmp_path, raw):
    """0 bpm·음수 bpm 은 측정 실패이며 유효값이 아니다."""
    z = _hr_zip(tmp_path, [f"2026-08-01 09:00:00.000,{raw},60,80"])
    out = biometric.load_heart_rate(z)
    assert out == [], f"비물리 심박 {raw} 가 통과됨: {out}"


def test_hr_valid_row_survives(tmp_path):
    """정상 행은 남는다 — 위 가드가 과잉 차단이 아님을 확인."""
    z = _hr_zip(tmp_path, ["2026-08-01 09:00:00.000,72,60,80"])
    out = biometric.load_heart_rate(z)
    assert len(out) == 1 and out[0][1] == 72.0


def test_hr_mixed_rows_keeps_only_valid(tmp_path):
    """결측이 섞인 실전 형태 — 유효 행만 남고 순서가 보존된다."""
    z = _hr_zip(tmp_path, [
        "2026-08-01 09:00:00.000,null,,",
        "2026-08-01 09:01:00.000,0,60,80",
        "2026-08-01 09:02:00.000,88,70,95",
        "2026-08-01 09:03:00.000,nan,,",
        "2026-08-01 09:04:00.000,91,70,95",
    ])
    out = biometric.load_heart_rate(z)
    assert [r[1] for r in out] == [88.0, 91.0], f"실제: {out}"


def test_hr_min_max_missing_becomes_none(tmp_path):
    """보조 컬럼(min/max) 결측은 None 으로 표현된다 — 0 으로 대체하지 않는다."""
    z = _hr_zip(tmp_path, ["2026-08-01 09:00:00.000,72,null,"])
    out = biometric.load_heart_rate(z)
    assert len(out) == 1
    assert out[0][2] is None and out[0][3] is None, f"실제: {out[0]}"


# ══════════════════════════════════════════════════════════
#  baseline 결측 전파
# ══════════════════════════════════════════════════════════
def test_baseline_empty_input_returns_none_not_zero():
    """심박 0건일 때 baseline 이 0 이 아니라 None 을 낸다.

    0 을 반환하면 hr_z_personal 계산에서 0 나눔 또는 비정상 z 값이 되고,
    '측정 안 됨'과 '안정시 심박 0'이 구분되지 않는다.
    """
    b = biometric.estimate_baseline([])
    assert b["n"] == 0
    assert b["resting_hr"] is None, f"실제: {b}"
    assert b["mean_hr"] is None and b["std_hr"] is None


# ══════════════════════════════════════════════════════════
#  ④ GPS · 고도 결측
# ══════════════════════════════════════════════════════════
def _loc_zip(tmp_path, items):
    return _make_zip(
        tmp_path,
        {"exercise/location_data.json": json.dumps(items, ensure_ascii=False)},
    )


def test_gps_null_latlon_excluded(tmp_path):
    """위경도 None 샘플은 제외된다(실내·터널 구간)."""
    z = _loc_zip(tmp_path, [
        {"latitude": None, "longitude": 127.05, "altitude": 300,
         "start_time": 1786000000000},
        {"latitude": 37.44, "longitude": None, "altitude": 300,
         "start_time": 1786000060000},
        {"latitude": 37.44, "longitude": 127.05, "altitude": 300,
         "start_time": 1786000120000},
    ])
    out = location.load_session_gps(z, "location_data.json")
    assert len(out) == 1, f"실제: {out}"


def test_gps_string_null_latlon_is_rejected_not_crashed(tmp_path):
    """위경도가 문자열 "null" 로 와도 크래시하거나 유효값으로 새지 않는다.

    현행 load_session_gps 는 None 만 검사하고 곧바로 float() 를 호출하므로
    문자열 "null" 에서 ValueError 로 죽는다. 파이프라인이 세션 하나 때문에
    통째로 중단되는 것은 결측 처리로 볼 수 없다 — 해당 샘플만 버려야 한다.
    """
    z = _loc_zip(tmp_path, [
        {"latitude": "null", "longitude": "null", "altitude": 300,
         "start_time": 1786000000000},
        {"latitude": 37.44, "longitude": 127.05, "altitude": 300,
         "start_time": 1786000060000},
    ])
    try:
        out = location.load_session_gps(z, "location_data.json")
    except (ValueError, TypeError) as e:
        pytest.fail(
            f"문자열 결측에서 예외 발생 — 샘플 단위로 버려야 함: {e!r}"
        )
    coords = [(r[1], r[2]) for r in out]
    assert coords == [(37.44, 127.05)], f"실제: {coords}"


def test_altitude_missing_stays_none_not_zero(tmp_path):
    """고도 결측은 None 으로 남고 0 으로 대체되지 않는다.

    0 으로 채우면 고도차가 실제보다 크게 잡혀 slope_deg 가 과대평가되고,
    A1 위험점수가 부풀려진다(false positive 방향).
    """
    z = _loc_zip(tmp_path, [
        {"latitude": 37.44, "longitude": 127.05, "altitude": None,
         "start_time": 1786000000000},
    ])
    out = location.load_session_gps(z, "location_data.json")
    assert len(out) == 1
    assert out[0][3] is None, f"고도 결측이 {out[0][3]!r} 로 채워짐"


def test_altitude_zero_is_documented_not_asserted(tmp_path):
    """고도 0 의 취급은 [UNRESOLVED] — 현행 동작만 기록한다.

    payload 에 해안 산(변산반도·달마산·금산 등)이 실존하므로 저고도가
    반드시 결측이라고 단정할 수 없다. 규칙 확정은 아이나비 실측 수신 후
    박사님 협의 사항. 지금은 '0 이 그대로 통과한다'는 사실만 고정해,
    누군가 조용히 결측 처리로 바꾸면 이 테스트가 알려주도록 한다.
    """
    z = _loc_zip(tmp_path, [
        {"latitude": 37.44, "longitude": 127.05, "altitude": 0,
         "start_time": 1786000000000},
    ])
    out = location.load_session_gps(z, "location_data.json")
    assert len(out) == 1
    assert out[0][3] == 0, (
        "고도 0 의 취급이 변경됨. [UNRESOLVED] 항목이므로 팀 협의 없이 "
        "바꾸지 말고, 결정되었다면 이 테스트를 함께 갱신할 것."
    )
