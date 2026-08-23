# -*- coding: utf-8 -*-
"""
test_synth_smoke.py — 세션 생성 경로 스모크 테스트
===================================================
왜 필요한가: Phase 2 에서 좌표 축척을 수정하다 `scenario_synth.py` 에
import 누락으로 `NameError` 를 남겼는데, **기존 32개 테스트가 전부
통과했다.** `_session_sighting`(A2 목격 좌표 생성) 같은 경로를 아무
테스트도 타지 않았기 때문이다.

기존 테스트는 규칙·컷오프·분포의 정합성 검사에 집중돼 있어 정작
'생성기가 끝까지 도는가'를 확인하지 않는다. 리팩터링에서 가장 흔한
실패(이름 오류·시그니처 불일치)를 바로 잡아내는 층이 없었다.

이 파일은 얇고 빠른 스모크 층이다. 값의 타당성은 다른 테스트가 보고,
여기서는 아래만 확인한다.

  ① 세션 생성이 예외 없이 끝난다 (전 아키타입 경로 통과)
  ② 좌표·고도가 물리적으로 말이 되는 범위에 있다
  ③ NaN·무한이 섞여 있지 않다
  ④ 같은 시드가 같은 결과를 낸다
"""
from __future__ import annotations

import csv
import math
import os
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import a1_session_synth as A1S     # noqa: E402
import scenario_synth as SYN       # noqa: E402

# 대한민국 육상 범위. payload 실측 산 분포(위도 33.1~38.3)를 포함한다.
LAT_RANGE = (32.5, 39.0)
LON_RANGE = (124.0, 132.0)
ALT_RANGE = (-50.0, 2000.0)        # 한라산 1947m 이 상한 근처

N_SMALL = 12                       # 스모크는 작게. 전 아키타입만 타면 됨.

# 정박점 폴더 (절대 경로). SYN.build_sessions 기본값 data_dir="data" 는 CWD
# 상대라, 저장소 루트에서 pytest 를 돌리면 정박점을 못 찾고 하위 폴더에서
# 돌리면 찾는다 — 같은 커밋이 실행 위치에 따라 다른 결과를 낸다. 고정한다.
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def _rows(path):
    with open(path, encoding="utf-8") as fp:
        return list(csv.DictReader(fp))


def _floats(rows, col):
    out = []
    for r in rows:
        v = r.get(col)
        if v in (None, "", "None"):
            continue
        try:
            out.append(float(v))
        except ValueError:
            pytest.fail(f"{col} 에 수치가 아닌 값: {v!r}")
    return out


# ══════════════════════════════════════════════════════════
#  ① 생성이 끝까지 돈다
# ══════════════════════════════════════════════════════════
def test_a1_session_synth_runs(tmp_path):
    """A1 단독 세션 생성이 예외 없이 완료된다."""
    out = str(tmp_path / "a1.csv")
    A1S.build_sessions(n_sessions=N_SMALL, n_min=30, out_csv=out,
                       data_dir=str(tmp_path / "nodata"), seed=1)
    rows = _rows(out)
    # 출력은 분당 1행이므로 행 수 == 세션 수가 아니다. 고유 세션 수로 센다.
    sids = {r.get("session_id") or r.get("sid") for r in rows}
    assert len(sids) == N_SMALL, f"세션 수 불일치: {len(sids)} (행 {len(rows)})"


def test_scenario_synth_runs(tmp_path):
    """통합 세션 생성이 예외 없이 완료된다.

    A2 목격 좌표 생성(_session_sighting) 등 A1 단독 경로에는 없는
    분기를 포함한다 — Phase 2 의 NameError 가 바로 이 경로였다.
    """
    out = str(tmp_path / "all.csv")
    SYN.build_sessions(n_sessions=N_SMALL, out_csv=out, data_dir=DATA_DIR)
    rows = _rows(out)
    sids = {r.get("session_id") or r.get("sid") for r in rows}
    assert len(sids) == N_SMALL, f"세션 수 불일치: {len(sids)} (행 {len(rows)})"


# ══════════════════════════════════════════════════════════
#  ②③ 물리 범위 · NaN
# ══════════════════════════════════════════════════════════
@pytest.fixture(scope="module")
def synth_rows(tmp_path_factory):
    d = tmp_path_factory.mktemp("smoke")
    out = str(d / "all.csv")
    SYN.build_sessions(n_sessions=40, out_csv=out, data_dir=DATA_DIR)
    return _rows(out)


# A5 클러스터 신호는 앵커(사고 클러스터 결합분포) 부재 시 의도적으로 NaN 을
# 낸다 — sample_cluster_attrs 가 ctx["cl_joint"] 없으면 nan 을 반환한다.
# '앵커 없음'을 0 으로 위장하지 않는 설계이므로 결함이 아니다. A5 가
# STRUCTURAL_ONLY 인 이유가 이것이고, READY 전환 시 이 예외는 제거해야 한다.
ANCHOR_ABSENT_NAN_OK = {"accident_cluster_density", "accident_severity"}


def test_no_nan_or_inf_in_numeric_columns(synth_rows):
    """수치 컬럼에 NaN·무한이 없다.

    NaN 은 비교 연산이 전부 False 라서 하류 임계 검사를 조용히
    통과한다 — 경고가 발생하지 않는 false negative 로 이어진다.

    A5 앵커 부재 컬럼은 ANCHOR_ABSENT_NAN_OK 로 제외한다.
    """
    bad = []
    for col in synth_rows[0]:
        if col in ANCHOR_ABSENT_NAN_OK:
            continue
        for r in synth_rows:
            v = r.get(col)
            if v in (None, "", "None"):
                continue
            try:
                f = float(v)
            except ValueError:
                break              # 문자열 컬럼 — 다음 컬럼으로
            if math.isnan(f) or math.isinf(f):
                bad.append(f"{col}={v!r}")
                break
    assert not bad, f"NaN/Inf 발견: {bad[:10]}"


@pytest.mark.parametrize("col,rng", [
    ("lat", LAT_RANGE), ("latitude", LAT_RANGE),
    ("lon", LON_RANGE), ("longitude", LON_RANGE),
])
def test_coordinates_in_korea(synth_rows, col, rng):
    """좌표가 대한민국 범위 안에 있다. 컬럼이 없으면 skip."""
    if col not in synth_rows[0]:
        pytest.skip(f"{col} 컬럼 없음")
    v = _floats(synth_rows, col)
    if not v:
        pytest.skip(f"{col} 유효값 없음")
    lo, hi = min(v), max(v)
    assert rng[0] <= lo and hi <= rng[1], (
        f"{col} 범위 이탈: {lo}~{hi} (허용 {rng}). 좌표 축척 환산이 "
        "잘못되면 여기서 먼저 드러난다."
    )


def test_altitude_plausible(synth_rows):
    """고도가 물리적으로 가능한 범위."""
    cols = [c for c in synth_rows[0] if "alt" in c.lower()]
    if not cols:
        pytest.skip("고도 컬럼 없음")
    for c in cols:
        v = _floats(synth_rows, c)
        if not v:
            continue
        assert ALT_RANGE[0] <= min(v) and max(v) <= ALT_RANGE[1], (
            f"{c} 범위 이탈: {min(v):.1f}~{max(v):.1f} (허용 {ALT_RANGE}). "
            "종단거리 환산 오류가 고도로 전파되면 여기서 드러난다."
        )


def test_slope_plausible(synth_rows):
    """경사 컬럼이 물리 범위(0~90도) 안에 있다.

    단위가 도(度)로 유지되는지 확인하는 역할도 겸한다. 90 을 넘으면
    percent·decidegree 가 도 컬럼에 섞여 들어온 것이다.
    """
    cols = [c for c in synth_rows[0] if "slope" in c.lower()]
    if not cols:
        pytest.skip("경사 컬럼 없음")
    for c in cols:
        v = [abs(x) for x in _floats(synth_rows, c)]
        if not v:
            continue
        assert max(v) <= 90.0, (
            f"{c} 최대 {max(v):.1f} — 도(度) 범위 초과. 단위 혼입 의심."
        )


# ══════════════════════════════════════════════════════════
#  ④ 재현성
# ══════════════════════════════════════════════════════════
def test_same_seed_same_output(tmp_path):
    """동일 시드가 동일 결과를 낸다 — 학습셋 재현성의 전제."""
    a, b = str(tmp_path / "a.csv"), str(tmp_path / "b.csv")
    for p in (a, b):
        A1S.build_sessions(n_sessions=N_SMALL, n_min=30, out_csv=p,
                           data_dir=str(tmp_path / "nodata"), seed=777)
    with open(a, "rb") as fa, open(b, "rb") as fb:
        assert fa.read() == fb.read(), "동일 시드에서 결과가 달라짐"


def test_different_seed_different_output(tmp_path):
    """다른 시드는 다른 결과를 낸다 — 시드가 실제로 먹는지 확인."""
    a, b = str(tmp_path / "a.csv"), str(tmp_path / "b.csv")
    for p, s in ((a, 1), (b, 2)):
        A1S.build_sessions(n_sessions=N_SMALL, n_min=30, out_csv=p,
                           data_dir=str(tmp_path / "nodata"), seed=s)
    with open(a, "rb") as fa, open(b, "rb") as fb:
        assert fa.read() != fb.read(), "시드가 결과에 반영되지 않음"
