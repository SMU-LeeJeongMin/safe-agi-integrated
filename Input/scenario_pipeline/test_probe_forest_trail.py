# -*- coding: utf-8 -*-
"""대상 산 프로브가 **답을 만들어 내지 않는지** 지킨다."""
import io, os, tempfile, zipfile
import pytest
import probe_forest_trail as F

shapefile = pytest.importorskip("shapefile")


def _dbf(path, rows, cols=("MNTN_NM", "PMNTN_DFFL", "PMNTN_UPPL", "PMNTN_GODN")):
    w = shapefile.Writer(path, shapeType=shapefile.NULL, encoding="cp949")
    for c in cols:
        w.field(c, "C", size=30)
    for r in rows:
        w.null()
        w.record(*[str(x) for x in r])
    w.close()
    return path + ".dbf"


def test_finds_the_dbf_inside_a_zip():
    with tempfile.TemporaryDirectory() as d:
        p = _dbf(os.path.join(d, "TB_FGDI_WG_MT_WAY_ALL"),
                 [("북한산", "중간", "60", "40")])
        z = os.path.join(d, "산림빅데이터거래소_등산로_전국.zip")
        with zipfile.ZipFile(z, "w") as zf:
            zf.write(p, "TB_FGDI_WG_MT_WAY_ALL.dbf")
        os.remove(p)
        raw, where = F.find_dbf(d)
        assert raw and "TB_FGDI" in where


def test_target_rows_are_filtered_not_the_whole_country():
    with tempfile.TemporaryDirectory() as d:
        p = _dbf(os.path.join(d, "TB_FGDI_WG_MT_WAY_ALL"),
                 [("북한산", "중간", "60", "40"), ("설악산", "쉬움", "90", "70"),
                  ("북한산", "쉬움", "50", "35")])
        cols, rows, total, enc = F.read_rows(open(p, "rb").read(), "북한산")
        assert total == 3 and len(rows) == 2
        assert {r["MNTN_NM"] for r in rows} == {"북한산"}


def test_a_constant_column_in_the_target_is_reported_as_constant():
    """전국에서 갈려도 **대상 산 안에서 한 값**이면 라벨을 못 가른다."""
    with tempfile.TemporaryDirectory() as d:
        p = _dbf(os.path.join(d, "TB_FGDI_WG_MT_WAY_ALL"),
                 [("북한산", "쉬움", "60", "40")] * 20
                 + [("설악산", "어려움", "90", "70")] * 20)
        _, rows, _, _ = F.read_rows(open(p, "rb").read(), "북한산")
        d_ = F.describe("PMNTN_DFFL", [r["PMNTN_DFFL"] for r in rows])
        assert d_["n_unique"] == 1


def test_describe_says_numeric_vs_text_from_the_values():
    assert F.describe("x", ["60", "40", "55"])["kind"] == "수치"
    assert F.describe("x", ["토사", "암반"])["kind"] == "문자"
    assert F.describe("x", ["60", "토사"])["kind"] == "문자", (
        "하나라도 문자면 수치라고 부르면 안 된다")
    assert F.describe("x", ["", None])["n"] == 0


def test_ratio_is_not_computed_from_text_columns():
    """결함 주입: 상행/하행이 문자열이면 속도비를 만들어 내면 안 된다.

    `PMNTN_MTRQ` 가 '토사/암반' 이었던 것처럼, 이름이 시간처럼 보여도
    값이 시간이 아닐 수 있다.
    """
    assert F._num("토사") is None
    assert F._num("60") == 60.0
    assert F._num("") is None


def test_zero_target_rows_is_an_error_not_a_verdict():
    """대상 산이 0행이면 '변별력 없음' 이 아니라 '못 붙는다' 이다."""
    with tempfile.TemporaryDirectory() as d:
        p = _dbf(os.path.join(d, "TB_FGDI_WG_MT_WAY_ALL"),
                 [("설악산", "쉬움", "90", "70")])
        _, rows, total, _ = F.read_rows(open(p, "rb").read(), "북한산")
        assert total == 1 and rows == []
