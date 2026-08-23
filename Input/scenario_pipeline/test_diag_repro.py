# -*- coding: utf-8 -*-
"""test_diag_repro.py — 첫 어긋남 탐지기가 실제로 첫 자리를 짚는가."""
from __future__ import annotations

import copy
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import pytest

import diag_repro as DR

_CSV = os.path.join(_HERE, "out", "all_sessions.csv")


def _toy(tmp_path, rows):
    p = tmp_path / "s.csv"
    p.write_text("session_id,minute_idx,situation,v\n" +
                 "".join(f"{a},{b},{c},{d}\n" for a, b, c, d in rows), encoding="utf-8")
    return str(p)


def test_identical_is_zero(tmp_path, capsys):
    p = _toy(tmp_path, [("0", "0", "on_trail", "1"), ("0", "1", "on_trail", "2"),
                        ("1", "0", "on_trail", "3")])
    f = DR.fingerprint(p)
    assert DR.verify(f, copy.deepcopy(f)) == 0
    assert "재현됨" in capsys.readouterr().out


def test_points_at_the_first_diverging_session(tmp_path, capsys):
    """세 번째 세션만 바꿨는데 첫 번째를 지목하면 원인을 엉뚱한 데서 찾게 된다."""
    base = [("0", "0", "a", "1"), ("1", "0", "a", "2"),
            ("2", "0", "a", "3"), ("3", "0", "a", "4")]
    mine = DR.fingerprint(_toy(tmp_path, base))
    other = list(base)
    other[2] = ("2", "0", "a", "999")
    ref = DR.fingerprint(_toy(tmp_path / "x" if False else tmp_path, other))
    assert DR.verify(mine, ref) == 1
    out = capsys.readouterr().out
    assert "**2번째 세션**" in out
    assert "첫 행에서 처음 다른 칸: **v**" in out


def test_reports_length_only_difference(tmp_path, capsys):
    """값은 같고 길이만 다른 경우 — 세션 절단 쪽이라는 신호다."""
    mine = DR.fingerprint(_toy(tmp_path, [("0", "0", "fall_unresponsive", "1"),
                                          ("0", "1", "fall_unresponsive", "2")]))
    ref = DR.fingerprint(_toy(tmp_path, [("0", "0", "fall_unresponsive", "1")]))
    assert DR.verify(mine, ref) == 1
    out = capsys.readouterr().out
    assert "첫 행은 동일" in out
    assert "fall_unresponsive" in out


@pytest.mark.skipif(not os.path.exists(_CSV), reason="세션 CSV 가 아직 없습니다")
def test_real_csv_fingerprints_every_session():
    f = DR.fingerprint(_CSV)
    assert f["n_sessions"] > 0
    assert f["n_rows"] == sum(s["n_rows"] for s in f["sessions"])
    assert len({s["session_id"] for s in f["sessions"]}) == f["n_sessions"]
