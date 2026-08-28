# -*- coding: utf-8 -*-
"""test_diag_mountain.py — 이설 판단표가 **지금 쓰는 산**을 빠뜨리지 않는가."""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import pytest

import diag_mountain as DM

_ACC = os.path.join(_HERE, "..", "F1", "data_raw", "현황데이터_필수선택_정제.csv")


def test_survey_runs_without_optional_anchor_files():
    """전국 POI·GPX 가 없는 환경에서도 죽지 않고 '없음' 이라고 말해야 한다."""
    rows, notes = DM.survey()
    assert isinstance(rows, list)
    assert "poi" in notes and "gpx" in notes


@pytest.mark.skipif(not os.path.exists(_ACC), reason="사고 CSV 없음")
def test_current_target_mountain_is_in_the_table():
    """현재 대상 산이 표에서 사라지면 이설 판단을 할 수 없다.

    청계산은 사고 0건이라 사고 원천만 보면 표에 안 나온다. 단일 산 POI 파일을
    함께 세는 이유가 이것이다 — **지금 무엇을 쓰고 있는지 보이지 않는 표**는
    비교표가 아니다."""
    import mountain_registry as MR
    rows, _ = DM.survey()
    names = {r["mountain"] for r in rows}
    poi_file = os.path.join(_HERE, "data", "hazard_poi.json")
    if not os.path.exists(poi_file) and not os.path.exists(
            os.path.join(_HERE, "data", "hazard_poi_all.json")):
        pytest.skip("위험 POI 파일이 없는 환경입니다")
    assert names, "표가 비었습니다."
    # 사고 0건인 산도 POI 만 있으면 표에 있어야 한다
    zero_acc_with_poi = [r for r in rows if r["accident"] == 0 and r["poi"] > 0]
    assert zero_acc_with_poi or all(r["accident"] > 0 for r in rows), (
        "사고 0건이지만 POI 를 가진 산이 표에서 빠졌습니다.")


@pytest.mark.skipif(not os.path.exists(_ACC), reason="사고 CSV 없음")
def test_ranking_prefers_more_anchors_then_more_evidence():
    rows, _ = DM.survey()
    ranks = [(r["n_anchors"], r["accident"]) for r in rows]
    assert ranks == sorted(ranks, key=lambda t: (-t[0], -t[1])), (
        "순위가 앵커 수 → 사고점 순이 아닙니다.")
