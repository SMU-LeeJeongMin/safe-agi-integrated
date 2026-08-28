# -*- coding: utf-8 -*-
"""
쉼터 정박 — **어느 산의 쉼터를 보고 있는지**를 지킨다.

종전 상태: `load_shelters()` 는 03 POI shapefile(청계산 판본)만 읽었다.
11차에 위험 POI 를 DB `pois.cate_cd` 로 옮겼는데 쉼터는 두고 갔고, 대상 산을
북한산으로 확정한 뒤에도 쉼터만 청계산을 보고 있었다. **그리고 아무도 그
사실을 말하지 않았다** — 사고점에서 한 번 겪은 형태다.
"""
import json, os, sys, tempfile
import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_F1 = os.path.abspath(os.path.join(_HERE, "..", "F1"))
if _F1 not in sys.path:
    sys.path.insert(0, _F1)

import build_shelter_poi as S
from data_adapters import location as L
from data_adapters.location import REST_POI_PRIORITY


def _row(name, cd, lat, lon, mtn, alt=None):
    """`build_anchor_poi_db.fetch_pois` 가 돌려주는 행 모양 그대로.

    ⚠️ 이 픽스처가 실제 질의 결과와 어긋나면 테스트가 통과하면서 실행이
       죽는다 — 실제로 그렇게 죽었다(poi_nm / mntn_nm 로 SQL 을 따로 썼다).
       그래서 아래 test_row_shape_matches_the_real_query 가 실제 SELECT 절과
       이 픽스처의 키를 대조한다.
    """
    return {"poi_id": 1, "mountain_id": 1, "mountain_name": mtn,
            "poi_name": name, "cate_cd": cd, "lat": lat, "lon": lon,
            "altitude_m": alt}


def _pt(name, cd, lat, lon, mtn):
    return S.to_points([_row(name, cd, lat, lon, mtn)])[0]


def _write(d, points, mountain):
    payload = S.build_payload(points, mountain)
    with open(os.path.join(d, "shelter_poi.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    return payload


# ══════════════════════════════════════════════════════════
#  코드 표를 두 벌 두지 않는다
# ══════════════════════════════════════════════════════════
def test_codes_come_from_the_single_source():
    assert set(S.SHELTER_CODES) == set(REST_POI_PRIORITY), (
        "쉼터 코드 목록이 두 곳에 있으면 한쪽이 낡는다")


def test_all_eight_probe_codes_are_covered():
    """db_probe8 이 DB 에서 확인한 8종이 전부 들어 있어야 한다."""
    for cd in ("300200", "300900", "300700", "300300",
               "300100", "600100", "600000", "200200"):
        assert cd in S.SHELTER_CODES, cd


# ══════════════════════════════════════════════════════════
#  DB 판을 쓰는가 · 폴백을 말하는가
# ══════════════════════════════════════════════════════════
def test_db_json_is_preferred_and_declares_measured():
    with tempfile.TemporaryDirectory() as d:
        _write(d, [_pt("백운대쉼터", "300200", 37.659, 126.977, "북한산")], "북한산")
        rows = L.load_shelters("북한산", data_dir=d)
        assert rows and rows[0][0] == "백운대쉼터"
        assert rows[0][2] == 126.977 and rows[0][3] == 37.659   # (lon, lat) 순서
        assert L.SHELTER_SOURCE["grade"] == "MEASURED"
        assert L.SHELTER_SOURCE["count"] == 1


def test_wrong_mountain_file_is_refused_not_used():
    """결함 주입: 청계산으로 만든 파일을 북한산에 쓰려 하면 **쓰지 않는다.**

    종전 사고점 결함과 같은 형태 — 파일이 있다는 것과 그 산이라는 것은 다르다.
    """
    with tempfile.TemporaryDirectory() as d:
        _write(d, [_pt("청계쉼터", "300200", 37.393, 127.052, "청계산")], "청계산")
        rows = L.load_shelters_db("북한산", data_dir=d)
        assert rows is None, "다른 산의 쉼터를 그대로 실었다"
        assert L.SHELTER_SOURCE["grade"] == "PLACEHOLDER"
        assert "청계산" in L.SHELTER_SOURCE["origin"]


def test_missing_file_reports_the_fallback_out_loud():
    with tempfile.TemporaryDirectory() as d:
        assert L.load_shelters_db("북한산", data_dir=d) is None


# ══════════════════════════════════════════════════════════
#  이름이 유형명과 같은 점 — 버리지 않고 표시한다
# ══════════════════════════════════════════════════════════
def test_valley_names_are_flagged_unusable():
    """db_probe8 실측: 200200 계곡 119건 전량 이름이 그냥 '계곡'.

    지도에는 찍을 수 있으나 안내 문구로는 못 쓴다.
    """
    pts = S.to_points([_row("계곡", "200200", 37.66, 126.98, "북한산"),
                       _row("백운대쉼터", "300200", 37.659, 126.977, "북한산")])
    by = {p["name"]: p for p in pts}
    assert by["계곡"]["name_usable"] is False
    assert by["백운대쉼터"]["name_usable"] is True
    assert S.build_payload(pts, "북한산")["name_unusable"] == 1


def test_unusable_names_are_kept_not_dropped():
    """쓸 수 없다는 것과 없다는 것은 다르다 — 좌표는 남는다."""
    pts = S.to_points([_row("계곡", "200200", 37.66, 126.98, "북한산")])
    assert len(pts) == 1 and pts[0]["lat"] == 37.66


# ══════════════════════════════════════════════════════════
#  재현성 · 정직한 문장
# ══════════════════════════════════════════════════════════
def test_point_order_is_canonical():
    """행 순서가 DB 반환 순서를 타면 파일 지문이 실행마다 흔들린다."""
    rows = [_row("나", "300100", 37.7, 126.9, "북한산"),
            _row("가", "300200", 37.6, 126.8, "북한산"),
            _row("다", "300700", 37.6, 126.8, "북한산")]
    a = S.to_points(rows)
    b = S.to_points(list(reversed(rows)))
    assert a == b


def test_origin_says_what_it_does_not_know():
    """'거기 있다' 는 실측이고 '지금 쓸 수 있다' 는 아니다."""
    pl = S.build_payload(S.to_points(
        [_row("백운대쉼터", "300200", 37.659, 126.977, "북한산")]), "북한산")
    assert pl["grade"] == "MEASURED"
    assert "개방" in pl["anchor_origin"] and "운영 시간" in pl["anchor_origin"]


def test_unknown_code_does_not_silently_become_a_shelter():
    pts = S.to_points([_row("무엇", "999999", 37.6, 126.9, "북한산")])
    assert pts[0]["priority"] == 9 and pts[0]["poi_type"] == "기타"


# ══════════════════════════════════════════════════════════
#  질의를 두 벌 두지 않는다 — 이 파일의 첫 실행이 여기서 죽었다
# ══════════════════════════════════════════════════════════
def test_query_is_not_duplicated():
    """쉼터 빌더는 자기 SQL 을 갖지 않는다.

    처음에 `SELECT poi_nm, ... mntn_nm FROM pois` 를 따로 썼다가 실제 스키마
    (`poi_name` · `mountains.mountain_name` 조인)와 어긋나 UndefinedColumn 으로
    죽었다. 표를 두 벌 두면 한쪽이 낡는다.
    """
    import inspect
    src = inspect.getsource(S)
    body = src[src.index("def fetch("):]
    assert "SELECT" not in body.upper().split("def to_points")[0], (
        "build_shelter_poi 가 자기 SQL 을 들고 있다 — "
        "build_anchor_poi_db.fetch_pois 를 쓰십시오")
    assert S.fetch.__module__ == S.__name__
    assert hasattr(S.PDB, "fetch_pois")


def test_row_shape_matches_the_real_query():
    """픽스처의 키가 실제 SELECT 절이 내는 이름과 같아야 한다.

    어긋나면 테스트는 통과하는데 실행이 죽는다 — 그게 실제로 일어났다.
    """
    import inspect, re
    sql = inspect.getsource(S.PDB.fetch_pois)
    select = sql[sql.index("SELECT"):sql.index("FROM")]
    cols = set(re.findall(r"\bp\.(\w+)|\bm\.(\w+)", select))
    names = {a or b for a, b in cols}
    fixture = set(_row("가", "300200", 37.6, 126.8, "북한산"))
    missing = names - fixture
    assert not missing, (
        f"실제 질의가 내는 컬럼인데 픽스처에 없습니다: {sorted(missing)}")


def test_altitude_missing_is_none_not_zero():
    """고도 결측을 0 으로 만들면 해수면에 쉼터가 생긴다."""
    p = S.to_points([_row("쉼터", "300200", 37.6, 126.8, "북한산", alt=None)])[0]
    assert p["altitude_m"] is None
    q = S.to_points([_row("쉼터", "300200", 37.6, 126.8, "북한산", alt=0.0)])[0]
    assert q["altitude_m"] == 0.0        # 진짜 0 은 통과시킨다
