# -*- coding: utf-8 -*-
"""
test_window_position.py — 대시보드가 지도를 그릴 좌표가 창까지 오는가
====================================================================
대시보드 담당자 보고: **위치 정보가 안 들어온다.**

원인은 `META_COLS = ["persona_name", "age", "situation"]` 였다 —
세션 CSV 에는 `user_lat`/`user_lon` 이 있는데 **창 산출물로 넘어오지 않았다.**
`Dashboard/components/dto5_panel._render_map` 이 `row["user_lat"]` 을 읽으므로
값이 없어 지도가 그려지지 않았다.

⚠️ 좌표는 **집계하면 안 된다.** 평균 좌표는 실재하지 않는 지점이다 —
   굽은 능선의 두 끝을 평균하면 계곡 한가운데가 나온다.
   창의 **마지막 분**(경보가 난 시점)을 그대로 싣는다.
"""
from __future__ import annotations

import csv
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import pytest

import window_features_generic as WFG
from scenario_spec import REGISTRY


def _sessions_csv(tmp_path, n_min=20, with_pos=True):
    """F1 이 요구하는 신호만 담은 최소 세션 CSV."""
    dyn, ctx = REGISTRY["F1"].signals()
    cols = ["session_id", "minute_idx", "persona_name", "age", "situation"]
    if with_pos:
        cols += ["user_lat", "user_lon"]
    cols += list(dyn) + list(ctx)
    p = tmp_path / "s.csv"
    with open(p, "w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=cols)
        w.writeheader()
        for t in range(n_min):
            r = {"session_id": "0", "minute_idx": t, "persona_name": "s_0",
                 "age": 40, "situation": "on_trail"}
            if with_pos:
                # 분마다 뚜렷이 다른 좌표 — 평균과 마지막값이 갈리게 둔다
                r["user_lat"] = round(37.0 + t * 0.01, 6)
                r["user_lon"] = round(127.0 - t * 0.01, 6)
            for k in list(dyn) + list(ctx):
                r[k] = {"hr_ratio_maxhr": 0.75, "spo2_min_pct": 97.0,
                        "hr_z_personal": 4.2}.get(k, 1.0)
            w.writerow(r)
    return str(p)


def _label(tmp_path, src, name="w.csv"):
    out = str(tmp_path / name)
    WFG.build_windows_to_csv(src, out, specs=(REGISTRY["F1"],),
                             warn_default_specs=False)
    return list(csv.DictReader(open(out, encoding="utf-8")))


def test_position_reaches_the_window_output(tmp_path):
    rows = _label(tmp_path, _sessions_csv(tmp_path))
    assert rows, "창이 하나도 안 나왔습니다."
    assert "user_lat" in rows[0] and "user_lon" in rows[0], (
        "창 산출물에 좌표가 없습니다 — 대시보드가 지도를 못 그립니다.")


def test_position_is_the_last_minute_not_an_average(tmp_path):
    """⚠️ 평균이면 잡는다. 평균 좌표는 실재하지 않는 지점이다."""
    rows = _label(tmp_path, _sessions_csv(tmp_path))
    for r in rows:
        w, j = int(r["window_size"]), int(r["start_min"])
        want_lat = round(37.0 + (j + w - 1) * 0.01, 6)
        got = float(r["user_lat"])
        assert abs(got - want_lat) < 1e-6, (
            f"창(size={w}, start={j}) 의 좌표가 {got} 입니다. "
            f"마지막 분 좌표는 {want_lat} 입니다 — 집계하고 있습니다.")


def test_wide_window_differs_from_its_start(tmp_path):
    """폭이 넓은 창은 시작 분과 좌표가 달라야 한다 — 같으면 첫 분을 싣는 것이다."""
    rows = _label(tmp_path, _sessions_csv(tmp_path))
    wide = [r for r in rows if int(r["window_size"]) >= 10]
    assert wide, "넓은 창이 없습니다 — 픽스처 길이를 늘리십시오."
    r = wide[0]
    j, w = int(r["start_min"]), int(r["window_size"])
    assert abs(float(r["user_lat"]) - round(37.0 + j * 0.01, 6)) > 1e-6, (
        "넓은 창인데 시작 분 좌표를 싣고 있습니다.")


def test_missing_position_does_not_crash(tmp_path):
    """세션 CSV 에 좌표가 없어도 죽지 않는다(DB 경로·구버전 산출물)."""
    rows = _label(tmp_path, _sessions_csv(tmp_path, with_pos=False), "w2.csv")
    assert rows
    assert "user_lat" not in rows[0], "없는 좌표를 만들어 냈습니다."


def test_position_does_not_change_labels(tmp_path):
    """위치는 표시용이다 — 점수·라벨에 들어가면 안 된다."""
    a = _label(tmp_path, _sessions_csv(tmp_path, with_pos=True), "a.csv")
    b = _label(tmp_path, _sessions_csv(tmp_path, with_pos=False), "b.csv")
    assert len(a) == len(b)
    for ra, rb in zip(a, b):
        for k, v in rb.items():
            if k.startswith("y_") or k in ("e1", "e2"):
                assert ra.get(k) == v, f"{k} 이 좌표 유무에 따라 달라졌습니다."
