# -*- coding: utf-8 -*-
"""
test_dataset_manifest.py — 매니페스트가 **실제로** 재현성을 지키는지
=================================================================
매니페스트는 적어 두기만 하면 거짓말이 되기 쉬운 종류의 산출물이다.
그래서 여기서는 세 가지를 **결함 주입으로** 확인한다.

  [1] SYNTH_ANCHORS 목록이 load_geo_context 소스와 일치하는가
      — 정박점을 하나 추가하고 목록에 안 적으면, 그 파일이 달라도
        지문이 같게 나온다. 그 순간 매니페스트는 무해한 게 아니라
        **틀린 보증**이 된다.
  [2] 정박점 1바이트를 바꾸면 지문이 실제로 바뀌는가
  [3] verify() 가 세 경우를 구별하는가 — 재현(0)·비결정성(1)·정박점 상이(2)
"""
from __future__ import annotations

import json
import os
import re
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import dataset_manifest as DM


def test_synth_anchor_list_matches_source():
    """[1] 목록이 소스를 따라가는가.

    load_geo_context 가 data_dir 에서 읽는 파일명을 소스에서 직접 뽑아
    SYNTH_ANCHORS 와 대조한다. 새 정박점을 붙이면 이 테스트가 먼저 깨진다."""
    src = open(os.path.join(_HERE, "a1_session_synth.py"), encoding="utf-8").read()
    body = src[src.index("def load_geo_context"):]
    # 다음 최상위 def 까지가 함수 본문
    nxt = re.search(r"\n(?:def |class )", body[1:])
    if nxt:
        body = body[:nxt.start() + 1]
    found = set(re.findall(r'os\.path\.join\(\s*data_dir\s*,\s*"([^"]+)"\s*\)', body))
    missing = found - set(DM.SYNTH_ANCHORS)
    assert not missing, (
        f"load_geo_context 가 읽는데 SYNTH_ANCHORS 에 없는 정박점: {sorted(missing)}\n"
        "  → 이 파일이 환경마다 달라도 지문이 같게 나옵니다. "
        "매니페스트가 틀린 보증을 하게 됩니다. SYNTH_ANCHORS 에 추가하십시오.")
    stale = set(DM.SYNTH_ANCHORS) - found
    assert not stale, (
        f"SYNTH_ANCHORS 에 있는데 load_geo_context 가 안 읽는 정박점: {sorted(stale)}\n"
        "  → 세션 CSV 와 무관한 파일이 지문을 흔듭니다(멀쩡한 환경이 불일치로 보임).")


def _fake_dir(tmp_path, poi_bytes: bytes):
    d = tmp_path / "data"
    d.mkdir(exist_ok=True)
    (d / "hazard_poi.json").write_bytes(poi_bytes)
    return str(d)


def test_fingerprint_moves_when_anchor_moves(tmp_path):
    """[2] 결함 주입 — 정박점 1바이트가 바뀌면 지문이 바뀌어야 한다."""
    a = DM.build_manifest(data_dir=_fake_dir(tmp_path, b'[{"lat":37.4,"lon":127.0}]'),
                          out_dir=str(tmp_path / "no_out"))
    b = DM.build_manifest(data_dir=_fake_dir(tmp_path, b'[{"lat":37.5,"lon":127.0}]'),
                          out_dir=str(tmp_path / "no_out"))
    assert a["anchors"]["synth_md5"] != b["anchors"]["synth_md5"], (
        "정박점이 달라졌는데 지문이 그대로입니다 — 매니페스트가 아무것도 보증하지 못합니다.")


def test_missing_anchor_is_recorded_as_absent(tmp_path):
    """없는 정박점은 '없음'으로 남아야 한다 — 빈칸과 구별되지 않으면 안 된다."""
    man = DM.build_manifest(data_dir=str(tmp_path / "empty"), out_dir=str(tmp_path / "x"))
    for name, e in man["anchors"]["synth"].items():
        assert e["present"] is False and e["md5"] is None, name


def _man(anchor_md5: str, rows: int, md5: str):
    return {"anchors": {"synth_md5": anchor_md5,
                        "synth": {n: {"md5": None, "n": None, "origin": None}
                                  for n in DM.SYNTH_ANCHORS}},
            "outputs": {"train_ready.csv": {"present": True, "rows": rows, "cols": 203,
                                            "md5": md5}}}


def test_verify_distinguishes_three_cases(capsys):
    """[3] verify 의 세 결론이 서로 다른 코드를 내는가.

    같은 정박점 + 다른 산출물을 '당연한 차이'로 넘기면 진짜 비결정성을 놓치고,
    다른 정박점 + 다른 산출물을 '결함'이라 부르면 없는 버그를 쫓게 된다."""
    same = _man("A", 94147, "m1")
    assert DM.verify(same, _man("A", 94147, "m1")) == 0     # 재현됨
    assert DM.verify(same, _man("A", 94007, "m2")) == 1     # 정박점 같은데 다름 = 결함
    assert DM.verify(same, _man("B", 94007, "m2")) == 2     # 정박점부터 다름 = 비교 무효
    out = capsys.readouterr().out
    assert "비결정성" in out and "비교하면 안 됩니다" in out


def test_group_folds_many_files(tmp_path):
    """산별 정박점 101개가 매니페스트를 덮지 않는가 — 묶음 md5 로 접힌다."""
    d = tmp_path / "data"
    d.mkdir()
    for i in range(5):
        (d / f"trail_gpx_산{i}.json").write_text("{}", encoding="utf-8")
    (d / "trail_gpx_all.json").write_text("{}", encoding="utf-8")
    g = DM._group_entry(str(d), "trail_gpx_*.json")
    assert g["n_files"] == 5, "_all.json 은 묶음에서 빠져야 한다(따로 적힌다)"
    assert g["group_md5"]


@pytest.mark.skipif(not os.path.exists(os.path.join(_HERE, "out", "all_sessions.csv")),
                    reason="산출물이 아직 없습니다 (scenario_synth 를 먼저 실행)")
def test_real_manifest_declares_fallbacks():
    """실제 산출물이 있으면, 매니페스트가 폴백 정박점을 숨기지 않는지 본다.

    폴백이 있는 환경의 등급 분포를 다른 환경과 나란히 놓는 것이 11차 사고였다.
    매니페스트는 그 사실을 항상 들고 다녀야 한다."""
    man = DM.build_manifest(data_dir=os.path.join(_HERE, "data"),
                            out_dir=os.path.join(_HERE, "out"))
    assert man["anchors"]["synth_md5"]
    fb = (man.get("build") or {}).get("anchor_fallback")
    if fb:
        absent = [n for n, e in man["anchors"]["synth"].items() if not e["present"]]
        assert absent, ("meta 는 폴백이 있다는데 매니페스트의 정박점은 전부 존재합니다 "
                        f"— 둘 중 하나가 거짓말입니다. fallback={fb}")


# ── 내용 지문 (11차 2차 발견: 43점·origin 동일인데 바이트만 달랐다) ──────

def test_content_digest_ignores_order_and_float_noise(tmp_path):
    """점 집합의 순서와 소수 표기는 정박점의 차이가 아니다."""
    d = tmp_path / "d"
    d.mkdir()
    p = d / "hazard_poi.json"
    p.write_text(json.dumps([{"lat": 37.403946, "lon": 126.993433, "t": "a"},
                             {"lat": 37.414742, "lon": 127.015520, "t": "b"}]),
                 encoding="utf-8")
    one = DM._content_md5(str(p))
    # 순서를 뒤집고 · 소수 끝에 1e-9 를 얹고 · 키 순서를 바꾼다
    p.write_text(json.dumps([{"t": "b", "lon": 127.0155200000001, "lat": 37.414742},
                             {"t": "a", "lon": 126.993433, "lat": 37.4039460000000001}]),
                 encoding="utf-8")
    assert DM._content_md5(str(p)) == one, (
        "순서·표기만 다른데 내용 지문이 움직였습니다 — "
        "'직렬화 차이'를 '다른 데이터'로 오인하게 됩니다.")


def test_content_digest_catches_real_coordinate_change(tmp_path):
    """결함 주입 — 좌표가 1cm 넘게 움직이면 반드시 잡아야 한다."""
    d = tmp_path / "d"
    d.mkdir()
    p = d / "hazard_poi.json"
    p.write_text(json.dumps([{"lat": 37.403946, "lon": 126.993433}]), encoding="utf-8")
    one = DM._content_md5(str(p))
    p.write_text(json.dumps([{"lat": 37.403956, "lon": 126.993433}]), encoding="utf-8")
    assert DM._content_md5(str(p)) != one, (
        "좌표가 1m 움직였는데 같다고 합니다 — 정규화가 너무 느슨합니다.")


def test_scalar_lists_keep_their_order(tmp_path):
    """⚠️ 폴리라인은 순서가 곧 뜻이다 — 섞어서 정규화하면 다른 등산로가 같아진다."""
    a = DM._canon({"lat": [1.0, 2.0, 3.0], "lon": [1.0, 2.0, 3.0]})
    b = DM._canon({"lat": [3.0, 2.0, 1.0], "lon": [1.0, 2.0, 3.0]})
    assert a != b, ("스칼라 리스트를 정렬해 버렸습니다. "
                    "trail_network 의 다른 폴리라인이 같다고 보고됩니다.")


def _man2(byte_md5, content_md5, rows, out_md5):
    m = _man(byte_md5, rows, out_md5)
    m["anchors"]["synth_content_md5"] = content_md5
    for e in m["anchors"]["synth"].values():
        e["content_md5"] = None
    return m


def test_verify_separates_serialization_from_data(capsys):
    """2(다른 데이터)와 3(직렬화)은 조치가 정반대다 — 한 코드로 덮으면 안 된다."""
    mine = _man2("A", "C", 94147, "m1")
    assert DM.verify(mine, _man2("A", "C", 94147, "m1")) == 0
    assert DM.verify(mine, _man2("B", "C", 94007, "m2")) == 3   # 내용 같음 = 직렬화
    assert DM.verify(mine, _man2("B", "D", 94007, "m2")) == 2   # 내용부터 다름
    out = capsys.readouterr().out
    assert "직렬화" in out and "내용이 다릅니다" in out
