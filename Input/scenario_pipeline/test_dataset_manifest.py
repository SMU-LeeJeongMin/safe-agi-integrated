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
    if not fb:
        return
    absent = [n for n, e in man["anchors"]["synth"].items() if not e["present"]]
    if absent:
        return                      # 폴백이 있다는 말과 파일 부재가 일치한다
    # ── 여기서 갈린다 — '낡았다' 와 '거짓말이다' 는 다른 말이다 ──────
    # ⚠️ [14차] 종전에는 여기서 곧바로 "둘 중 하나가 거짓말" 이라고 했다.
    #    그런데 실제 원인은 **산출물이 낡은 것**이었다(age_risk 를 정박한 뒤
    #    옛 out/ 의 meta 가 여전히 anchor_fallback=['age_risk']).
    #    매니페스트가 이제 그 사실을 들고 다니므로 구별해서 말한다.
    st = man.get("stale") or {}
    assert st, "매니페스트가 build 절과 anchors 절의 시점 차이를 말하지 않습니다"
    assert st.get("stale") or not st.get("comparable"), (
        "meta 는 폴백이 있다는데 매니페스트의 정박점은 전부 존재하고, "
        f"정박점 지문도 그대로입니다 — 둘 중 하나가 거짓말입니다. fallback={fb}")


def test_manifest_marks_a_stale_output(tmp_path):
    """결함 주입: 산출물을 만든 뒤 정박점을 바꾸면 **낡았다고 말해야 한다.**

    말하지 않으면 매니페스트가 서로 다른 두 시점을 한 문서에 적으면서
    그 사실을 숨긴다.
    """
    d, o = tmp_path / "data", tmp_path / "out"
    d.mkdir(); o.mkdir()
    (d / "hazard_poi.json").write_text('[{"lat":1,"lon":2}]', encoding="utf-8")
    (o / "all_sessions.csv").write_text("a\n1\n", encoding="utf-8")
    was = DM.anchor_synth_md5(str(d))
    (o / "all_sessions_meta.json").write_text(
        json.dumps({"seed": 1, "anchor_fallback": ["age_risk"],
                    "anchor_synth_md5": was}), encoding="utf-8")

    fresh = DM.build_manifest(data_dir=str(d), out_dir=str(o))
    assert fresh["stale"]["stale"] is False

    # 정박점을 바꾼다 — 산출물은 그대로.
    (d / "hazard_poi.json").write_text('[{"lat":9,"lon":9}]', encoding="utf-8")
    after = DM.build_manifest(data_dir=str(d), out_dir=str(o))
    assert after["stale"]["stale"] is True, "정박점이 바뀌었는데 낡았다고 말하지 않는다"
    assert after["stale"]["anchor_synth_md5_at_build"] == was
    assert after["stale"]["anchor_synth_md5_now"] != was


def test_old_meta_without_the_stamp_says_it_cannot_compare(tmp_path):
    """구버전 산출물은 '모른다' 고 말한다 — '같다' 고 하지 않는다."""
    d, o = tmp_path / "data", tmp_path / "out"
    d.mkdir(); o.mkdir()
    (d / "hazard_poi.json").write_text("[]", encoding="utf-8")
    (o / "all_sessions.csv").write_text("a\n1\n", encoding="utf-8")
    (o / "all_sessions_meta.json").write_text(json.dumps({"seed": 1}),
                                              encoding="utf-8")
    man = DM.build_manifest(data_dir=str(d), out_dir=str(o))
    assert man["stale"]["comparable"] is False
    assert "anchor_synth_md5" in man["stale"]["why"]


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


# ══════════════════════════════════════════════════════════
#  [12차] 장치가 침묵했던 자리 — 그 침묵을 막는다
# ══════════════════════════════════════════════════════════
# 작업 PC(Windows)에서 실패하고 컨테이너(Linux)에서 통과한 일이 있었다.
# 원인은 데이터가 아니라 git autocrlf 였고, 그 파일은
#   ① 감시 목록에 없었고        (data/*.json 만 봤다)
#   ② CSV 라 정규형 지문이 없었다 (_content_md5 가 JSON 만 처리했다)
# 그래서 **매니페스트는 아무 말도 하지 않았다.** 아래가 그 두 구멍을 지킨다.

def test_content_md5_is_blind_to_line_endings(tmp_path):
    """🔴 이것이 그날 침묵의 직접 원인이다.

    같은 내용이 LF/CRLF 로 오면 **같은 내용**이라고 말해야 한다.
    바이트 md5 는 달라야 하고(그건 사실이다), 내용 지문은 같아야 한다."""
    body = "a,b,c\n1,2,3\n4,5,6\n"
    lf = tmp_path / "lf.csv"
    crlf = tmp_path / "crlf.csv"
    lf.write_bytes(body.encode())
    crlf.write_bytes(body.replace("\n", "\r\n").encode())

    assert DM._md5_file(str(lf)) != DM._md5_file(str(crlf)), (
        "바이트 md5 는 달라야 합니다 — 실제로 파일이 다릅니다")
    assert DM._content_md5(str(lf)) == DM._content_md5(str(crlf)), (
        "줄바꿈만 다른 CSV 를 '내용이 다르다' 고 말하면 "
        "멀쩡한 환경을 계속 의심하게 됩니다.")


def test_content_md5_still_sees_real_csv_differences(tmp_path):
    """반대쪽 — 정규화가 과해서 실제 차이를 덮으면 더 나쁘다."""
    a = tmp_path / "a.csv"
    b = tmp_path / "b.csv"
    a.write_text("x,y\n1,2\n", encoding="utf-8")
    b.write_text("x,y\n1,3\n", encoding="utf-8")
    assert DM._content_md5(str(a)) != DM._content_md5(str(b))


def test_content_md5_strips_bom_and_trailing_blank_lines(tmp_path):
    """BOM 과 파일 끝 빈 줄은 내용이 아니다 — 실제 원본에 둘 다 있다."""
    p1 = tmp_path / "p1.csv"
    p2 = tmp_path / "p2.csv"
    p1.write_bytes("x,y\n1,2\n".encode())
    p2.write_bytes(b"\xef\xbb\xbf" + "x,y\n1,2\n\n\n".encode())
    assert DM._content_md5(str(p1)) == DM._content_md5(str(p2))


def test_content_md5_is_none_for_binary(tmp_path):
    """못 쟀으면 None 이어야 한다 — '같다' 와 구별되어야 한다."""
    p = tmp_path / "x.shp"
    p.write_bytes(bytes(range(256)))
    assert DM._content_md5(str(p)) is None


def test_manifest_watches_the_input_originals():
    """🔴 두 번째 구멍 — 정박점의 **원재료**가 감시 밖이었다.

    data/*.json 만 보고 그것을 만든 KNHANES·소방청 CSV 는 안 봤다."""
    raw, raw_md5 = DM._raw_inputs()
    assert raw, ("입력 원재료를 하나도 감시하지 않습니다 — "
                 "external_sources 등재부를 읽는지 확인하십시오")
    assert raw_md5, "원재료 통합 지문이 없습니다"
    for rel, e in raw.items():
        assert e["source_id"], f"{rel}: 어느 등재 항목의 재료인지 없습니다"


def test_raw_watch_list_comes_from_the_registry_not_a_copy():
    """목록을 두 벌 만들면 한쪽이 낡는다 — 등재부가 정본이어야 한다."""
    import external_sources as ES
    registered = {rel for s in ES.SOURCES for rel in s.get("artifacts", ())}
    raw, _ = DM._raw_inputs()
    # 감시 중인 것은 전부 등재부에 있어야 한다(손으로 더한 것이 없다).
    assert set(raw) <= registered, f"등재부에 없는 감시 대상: {set(raw) - registered}"
    # 등재부에 있고 파일도 있는 것은 전부 감시돼야 한다(빠뜨린 것이 없다).
    import os as _os
    root = _os.path.abspath(_os.path.join(_HERE, "..", ".."))
    should = {rel for rel in registered
              if _os.path.exists(_os.path.join(root, rel))}
    assert should == set(raw), f"감시에서 빠진 원재료: {should - set(raw)}"


def test_manifest_includes_the_raw_section():
    man = DM.build_manifest(data_dir=os.path.join(_HERE, "data"),
                            out_dir=os.path.join(_HERE, "out"))
    assert "raw" in man["anchors"] and "raw_content_md5" in man["anchors"]
