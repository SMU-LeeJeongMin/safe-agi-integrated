# -*- coding: utf-8 -*-
"""
test_viz_pipeline.py — 그림이 **자료에서 나오는지** 지킨다
===========================================================
가시화의 위험은 그림이 예뻐지면서 자료에서 멀어지는 것이다.
여기서 지키는 것은 미학이 아니라 다음 다섯이다.

  ① 자립 HTML — 외부 요청이 없다 (발표장 네트워크에 의존하지 않는다)
  ② 그림의 점 수가 정박점 파일의 개수와 **같다** (표본을 몰래 줄이지 않는다)
  ③ 폴백 정박점이 섞이면 **그림 안에 그 사실이 적힌다**
  ④ 등급 색은 상태 팔레트이고 계열색을 재사용하지 않는다
  ⑤ 예시 세션을 고른 **기준이 적혀 있다** (유리한 사례를 몰래 고르지 않는다)
"""
from __future__ import annotations

import os
import re
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import anchor_map as AM
import grade_labels as GL
import viz_pipeline as V

_DATA = os.path.join(_HERE, "data")
_OUT = os.path.join(_HERE, "out")
_needs = pytest.mark.skipif(
    not os.path.exists(os.path.join(_OUT, "train_ready.csv")),
    reason="out/train_ready.csv 없음 — export 를 먼저 실행")


@pytest.fixture(scope="module")
def page():
    A = V.read_anchors(_DATA)
    sess = V.read_session(_OUT, "on_trail")
    win = V.read_windows(_OUT, sess["session_id"]) if sess else None
    L = V.read_lineage(_OUT)
    return A, sess, win, L, V.render(A, sess, win, L, None)


@_needs
def test_page_is_self_contained(page):
    """① 외부 호스트 요청이 없다."""
    _, _, _, _, html = page
    urls = set(re.findall(r'(?:src|href)\s*=\s*["\']https?://[^"\']+', html))
    assert not urls, f"외부 요청이 있습니다: {urls}"
    assert "<script" not in html.lower(), "외부·인라인 스크립트 없이 그린다"


@_needs
def test_every_poi_is_drawn(page):
    """② 점을 몰래 줄이지 않는다 — 정박점 개수와 그려진 원 수가 같다."""
    A, _, _, _, html = page
    assert len(A["poi"]) > 0
    assert html.count('class="poi ') == len(A["poi"]), (
        f'POI {len(A["poi"])}점인데 원이 {html.count(chr(34) + "poi ")}개')


@_needs
def test_every_cluster_is_drawn(page):
    A, _, _, _, html = page
    n = len([c for c in A["clusters"] if c.get("center_lat")])
    assert html.count('class="clu"') == n


@_needs
def test_fallback_anchors_are_disclosed(page):
    """③ 폴백이면 그림이 그 사실을 말한다."""
    A, _, _, _, html = page
    fb = [k for k, v in A["origin"].items() if v["grade"] in AM.UNGROUNDED]
    if fb:
        assert "폴백 정박점을 포함한다" in html
        for k in fb:
            assert k in html, f"폴백 정박점 {k} 이 그림에 적히지 않았습니다"
    # 등급 표가 항상 있어야 한다 — 그림만 있고 등급이 없으면 과장이 된다.
    for k in A["origin"]:
        assert k in html


@_needs
def test_grade_colors_are_the_status_palette(page):
    """④ 등급에 계열색을 쓰지 않는다 — 상태는 상태 팔레트다."""
    assert set(V.STATUS) == set(GL.RISK4)
    _, _, _, _, html = page
    for c in V.STATUS.values():
        assert c in html
    # 계열 슬롯 1~3 이 등급 색으로 새어 들어오지 않았는지
    assert not (set(V.STATUS.values()) & {"#2a78d6", "#eb6834", "#1baf7a"})


@_needs
def test_session_choice_is_disclosed(page):
    """⑤ 고른 기준을 적는다."""
    _, sess, _, _, html = page
    assert sess and sess.get("why")
    assert "고른 기준" in html and sess["why"] in html


@_needs
def test_window_bands_cover_every_size(page):
    """윈도우 크기를 몰래 빼지 않는다 — 있는 크기 전부에 띠가 있다."""
    _, _, win, _, html = page
    assert win and len(win["sizes"]) >= 2
    for sz in win["sizes"]:
        assert f">{sz}분</text>" in html, f"{sz}분 띠가 없습니다"


@_needs
def test_lineage_numbers_come_from_the_outputs(page):
    """계보의 숫자가 산출물에서 나온다 — 손으로 적은 값이 아니다."""
    _, _, _, L, html = page
    assert L["train"] and L["sessions"]
    assert f'{L["train"]["rows"]:,}행' in html
    assert f'{L["train"]["cols"]}컬럼' in html


def test_projection_shrinks_longitude_by_cos_lat():
    """경도를 cos(lat) 로 줄이지 않으면 한국 위도에서 지도가 좌우로 늘어난다."""
    f, _ = V._proj([37.0, 37.01], [127.0, 127.01], 400, 400)
    x0, y0 = f(37.0, 127.0)
    x1, _ = f(37.0, 127.01)
    _, y1 = f(37.01, 127.0)
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    import math
    assert dx == pytest.approx(dy * math.cos(math.radians(37.005)), rel=0.02)


if __name__ == "__main__":
    sys.exit(pytest.main([os.path.abspath(__file__), "-q"]))
