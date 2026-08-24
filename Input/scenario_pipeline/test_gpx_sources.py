# -*- coding: utf-8 -*-
"""
test_gpx_sources.py — 대조 도구가 **실물에서 사실을 뽑는지** 확인한다
======================================================================
GPX 실파일은 저장소에 없다(gitignore). 그래서 **합성 GPX 를 만들어** 도구가
무엇을 재는지 검증한다. 합성으로 통과한다고 실물이 통과하는 것은 아니므로,
도구는 실물에서 한 번 더 돌려야 한다 — 이번 사이클의 교훈 그대로다.

⚠️ 합성 픽스처는 **알려진 함정을 일부러 심는다**.
   시간축 없음 · 고도 일부 없음 · NFD 폴더명 · 100m 초과 점프 · 좌표 반올림.
"""
from __future__ import annotations

import os
import sys
import unicodedata as ud

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import diag_gpx_sources as G

_HEAD = ('<?xml version="1.0" encoding="UTF-8"?>'
         '<gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">')


def _gpx(points, name="코스"):
    body = []
    for la, lo, ele, tm in points:
        s = f'<trkpt lat="{la}" lon="{lo}">'
        if ele is not None:
            s += f"<ele>{ele}</ele>"
        if tm is not None:
            s += f"<time>{tm}</time>"
        body.append(s + "</trkpt>")
    return (_HEAD + f"<trk><name>{name}</name><trkseg>"
            + "".join(body) + "</trkseg></trk></gpx>")


def _line(n, la0=37.60, lo0=127.00, step=0.0002, ele=True, tm=False, jump_at=None):
    pts = []
    for i in range(n):
        lo = lo0 + step * i
        if jump_at is not None and i >= jump_at:
            lo += 0.02                      # ≈ 1.7km 점프
        pts.append((round(la0, 6), round(lo, 6),
                    100 + i if ele else None,
                    f"2026-08-24T0{i%9}:00:00Z" if tm else None))
    return pts


@pytest.fixture
def two_sources(tmp_path):
    """A = 아이나비 모사(시간 없음 · 고도 없음), B = 공식 모사(고도 있음)."""
    a = tmp_path / "inavi"
    b = tmp_path / "official"
    # A: 북한산(NFD 폴더명) — 고도·시간 둘 다 없음
    nfd = ud.normalize("NFD", "북한산")
    (a / nfd).mkdir(parents=True)
    (a / nfd / "3046-1.gpx").write_text(_gpx(_line(30, ele=False, tm=False)),
                                        encoding="utf-8")
    # A: 광교산 — A 에만 있는 산
    (a / "광교산").mkdir(parents=True)
    (a / "광교산" / "1.gpx").write_text(_gpx(_line(20, la0=37.30, ele=False)),
                                       encoding="utf-8")
    # B: 북한산 — 고도 있음 + 100m 초과 점프 하나
    (b / "북한산").mkdir(parents=True)
    (b / "북한산" / "1787-1.gpx").write_text(
        _gpx(_line(30, ele=True, jump_at=20)), encoding="utf-8")
    # B: 설악산 — B 에만
    (b / "설악산").mkdir(parents=True)
    (b / "설악산" / "1.gpx").write_text(_gpx(_line(25, la0=38.11, ele=True)),
                                       encoding="utf-8")
    return str(a), str(b)


@pytest.fixture
def surveyed(two_sources):
    a, b = two_sources
    A = G.survey(a, "아이나비")
    B = G.survey(b, "공식")
    return A, B, G.cross(A, B)


def test_counts_every_file_and_point(surveyed):
    A, B, _ = surveyed
    assert A["n_files"] == 2 and B["n_files"] == 2
    assert A["n_points"] == 50 and B["n_points"] == 55
    assert not A["errors"] and not B["errors"]


def test_detects_missing_time_axis(surveyed):
    """🔴 아이나비 GPX 의 확인된 사실 — 시간축이 없다."""
    A, B, _ = surveyed
    assert A["n_time"] == 0, "시간축 없음을 못 잡았습니다"


def test_detects_elevation_presence_separately_from_time(surveyed):
    """고도와 시간은 **다른 사실**이다 — '시간이 없다' 로 '고도도 없다' 를
    단정하면 안 된다. 그래서 따로 센다."""
    A, B, _ = surveyed
    assert A["n_ele"] == 0
    assert B["n_ele"] == B["n_points"], "공식 쪽 고도 보유율이 1 이어야 합니다"


def test_detects_nfd_folder_names(surveyed):
    """macOS 압축은 한글을 자모 분리한다 — 정확일치 매칭이 전부 실패한다."""
    A, _, _ = surveyed
    assert A["nfd_names"] >= 1


def test_mountain_names_are_normalized_for_comparison(surveyed):
    """NFD 로 온 이름도 커버리지 비교에서는 NFC 로 맞춰야 겹침이 보인다."""
    A, B, X = surveyed
    assert "북한산" in A["mountains"] and "북한산" in B["mountains"]
    assert X["both"] == ["북한산"]
    assert X["only_a"] == ["광교산"] and X["only_b"] == ["설악산"]


def test_detects_jumps_over_max_link(surveyed):
    """끊긴 코스가 이어붙은 자리 — 공식 GPX 에서 총연장 80%를 만들었던 문제."""
    _, B, _ = surveyed
    assert B["gap_over_max"] >= 1
    assert B["jump_length_share"] > 0.3, "점프가 총연장을 부풀리는 것을 못 잡았습니다"


def test_reports_gap_quantiles(surveyed):
    A, _, _ = surveyed
    assert A["gap_q"]["p50"] is not None and A["gap_q"]["p50"] > 0
    assert A["gap_under_min"] >= 0


def test_coordinate_decimals_are_counted(surveyed):
    A, _, _ = surveyed
    assert sum(A["decimals"].values()) == A["n_points"]


def test_parse_error_is_recorded_not_swallowed(tmp_path):
    """🔴 깨진 파일을 조용히 건너뛰면 '전수 확인' 이 거짓이 된다."""
    d = tmp_path / "broken" / "산"
    d.mkdir(parents=True)
    (d / "bad.gpx").write_text("<gpx><trk><trkseg>", encoding="utf-8")
    s = G.survey(str(tmp_path / "broken"), "깨짐")
    assert len(s["errors"]) == 1 and s["errors"][0]["error"]


def test_gpx_10_namespace_is_also_read(tmp_path):
    """GPX 1.0 으로 온 파일을 못 읽으면 '고도 없음' 으로 오판한다."""
    d = tmp_path / "v10" / "산"
    d.mkdir(parents=True)
    body = ('<?xml version="1.0"?><gpx version="1.0" '
            'xmlns="http://www.topografix.com/GPX/1/0">'
            '<trk><trkseg>'
            '<trkpt lat="37.6" lon="127.0"><ele>100</ele></trkpt>'
            '<trkpt lat="37.6002" lon="127.0"><ele>105</ele></trkpt>'
            "</trkseg></trk></gpx>")
    (d / "a.gpx").write_text(body, encoding="utf-8")
    s = G.survey(str(tmp_path / "v10"), "v10")
    assert s["n_points"] == 2 and s["n_ele"] == 2


def test_link_thresholds_come_from_the_builder():
    """임계를 사본으로 들고 있으면 생성기와 갈라진다."""
    import build_trail_gpx as B
    assert G.MIN_LINK_M == B.MIN_LINK_M and G.MAX_LINK_M == B.MAX_LINK_M


def test_report_runs_without_crashing(surveyed, capsys):
    A, B, X = surveyed
    G.print_report(A, B, X)
    out = capsys.readouterr().out
    assert "GPX 두 출처 대조" in out and "커버리지" in out
    assert "광교산" in out and "설악산" in out


if __name__ == "__main__":
    sys.exit(pytest.main([os.path.abspath(__file__), "-q"]))
