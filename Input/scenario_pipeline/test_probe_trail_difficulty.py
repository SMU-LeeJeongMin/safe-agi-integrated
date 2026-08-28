# -*- coding: utf-8 -*-
"""프로브가 **아무거나 난이도라고 부르지 않는지** 지킨다."""
import os, tempfile
import pytest
import probe_trail_difficulty as P


def _csv(d, name, text, enc="utf-8-sig"):
    p = os.path.join(d, name)
    open(p, "w", encoding=enc, newline="").write(text)
    return p


def _scan(path):
    """실제 수집 경로와 **같은 함수**로 읽는다.

    ⚠️ 테스트만 다른 진입점을 쓰면 실물에서 못 읽는 형식을 못 잡는다 —
       이 프로브가 실제로 그렇게 빈손으로 돌아왔다(중첩 zip · 확장자 없는 파일).
    """
    return P._scan_one(open(path, "rb").read(), os.path.basename(path))


def _scan_n(path, max_rows):
    return P._scan_one(open(path, "rb").read(), os.path.basename(path), max_rows)


def _scan_for(path, target):
    return P._scan_one(open(path, "rb").read(), os.path.basename(path), 4000, target)


def test_finds_a_real_grade_column():
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "a.csv", "노선명,난이도\n" + "".join(
            f"코스{i},{'상중하'[i % 3]}\n" for i in range(30)))
        good, _, un = P.verdict([_scan(os.path.join(d, "a.csv"))])
        assert good and good[0]["column"] == "난이도"


def test_an_id_column_is_not_a_grade():
    """결함 주입: '등급' 이 이름에 있지만 값이 전부 다른 식별자면 등급이 아니다."""
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "b.csv", "코스등급코드\n" + "".join(f"{1000+i}\n" for i in range(30)))
        g, i, u = P.verdict([_scan(os.path.join(d, "b.csv"))])
        assert not g and not i and not u, "고유값 30개짜리 식별자를 난이도라고 불렀다"


def test_a_length_column_is_not_a_grade():
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "c.csv", "길이\n" + "".join(f"{600+i*7}\n" for i in range(40)))
        g, i, u = P.verdict([_scan(os.path.join(d, "c.csv"))])
        assert not g and not i and not u


def test_too_few_rows_is_not_enough():
    """표본 3행으로 '등급을 찾았다' 고 말하면 안 된다."""
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "d.csv", "난이도\n상\n중\n하\n")
        g, i, u = P.verdict([_scan(os.path.join(d, "d.csv"))])
        assert not g and not i and not u, "표본 3행으로 등급을 찾았다고 말했다"


def test_cp949_file_is_read_not_skipped():
    """공공데이터 CSV 는 cp949 가 흔하다 — 못 읽고 '없음' 이라고 하면 거짓이 된다."""
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "e.csv", "난이도\n" + "".join(
            f"{'상중하'[i % 3]}\n" for i in range(30)), enc="cp949")
        r = _scan(os.path.join(d, "e.csv"))
        assert r["encoding"] in ("cp949", "euc-kr"), r["encoding"]
        assert "난이도" in r["candidates"]


def test_empty_folder_is_an_error_not_a_silent_no():
    """CSV 가 하나도 없는데 '난이도 없음' 이라고 답하면 조사한 척이 된다."""
    import subprocess, sys
    with tempfile.TemporaryDirectory() as d:
        import build_anchor_sets as BAS
        r = subprocess.run([sys.executable, "probe_trail_difficulty.py", "--src", d],
                           cwd=os.path.dirname(os.path.abspath(__file__)),
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=BAS._child_env())
        assert r.returncode != 0


# ══════════════════════════════════════════════════════════
#  실물에서 빈손으로 돌아온 형식들 — 그 자리를 못질한다
# ══════════════════════════════════════════════════════════
def test_extensionless_table_is_read():
    """공공데이터 배포본에 확장자 없는 CSV 가 흔하다.

    실물에서 `age_band gender` · `poi` · `정상과 입구` 가 그랬고,
    프로브는 "CSV 를 찾지 못했습니다" 로 끝났다.
    """
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "정상과 입구")
        open(p, "w", encoding="utf-8-sig", newline="").write(
            "이름,난이도,고도\n" + "".join(
                f"봉{i},{'상중하'[i % 3]},{100+i}\n" for i in range(30)))
        reports, skipped = P.collect(d)
        assert reports, f"확장자 없는 표를 읽지 못했다 (건너뜀: {skipped})"
        assert P.verdict(reports)[0]


def test_zip_is_read_without_extracting():
    """등산로 3종이 전부 중첩 zip 이었다. 한 겹만 풀면 조사하지 못한다."""
    import zipfile
    with tempfile.TemporaryDirectory() as d:
        z = os.path.join(d, "산림청_등산로정보.zip")
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("trail.csv", "노선,난이도\n" + "".join(
                f"코스{i},{'상중하'[i % 3]}\n" for i in range(30)))
        reports, _ = P.collect(d)
        assert reports and P.verdict(reports)[0], "zip 안을 읽지 못했다"


def test_unreadable_files_are_counted_not_ignored():
    """못 읽은 것을 세지 않으면 '없다' 의 범위가 거짓이 된다."""
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "대시보드.docx"), "wb").write(b"PK\x03\x04junk")
        reports, skipped = P.collect(d)
        assert skipped, "읽지 못한 파일을 조용히 버렸다"


def test_empty_folder_still_errors():
    import subprocess, sys
    with tempfile.TemporaryDirectory() as d:
        import build_anchor_sets as BAS
        r = subprocess.run([sys.executable, "probe_trail_difficulty.py", "--src", d],
                           cwd=os.path.dirname(os.path.abspath(__file__)),
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=BAS._child_env())
        assert r.returncode != 0


# ══════════════════════════════════════════════════════════
#  실물이 가르쳐 준 두 가지
# ══════════════════════════════════════════════════════════
def test_a_column_whose_name_says_nothing_is_still_measured():
    """`PMNTN_DFFL` — 산림빅데이터거래소 등산로 표준데이터의 난이도.

    이름으로 후보를 좁혔더니 "난이도 후보 컬럼 없음" 으로 넘어갔다.
    이름으로 유형을 붙이지 않는다 — **전 컬럼을 재고 값이 판정한다.**
    """
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "t.csv", "PMNTN_SN,ZZZ_UNKNOWN\n" + "".join(
            f"{i},{(i % 3) + 1}\n" for i in range(30)))
        good, _, un = P.verdict([_scan(os.path.join(d, "t.csv"))])
        cols = [g["column"] for g in good + un]
        assert "ZZZ_UNKNOWN" in cols, (
            f"이름이 아무 말도 안 하는 범주형 컬럼을 재지도 않았다: {cols}")
        # 다만 '등급을 찾았다' 고 **올리지는** 않는다 — 값만으로는 ID 와 구별 못 한다.
        assert "ZZZ_UNKNOWN" not in [g["column"] for g in good]


def test_a_continuous_index_is_not_called_a_grade():
    """결함 주입: 국립공원공단 탐방로의 `난이도` 2.15 · 2.88 · 1.61.

    등급이 아니라 계산된 지수다. 고유값이 6개인 건 노선이 6개뿐이라서다.
    등급이라고 부르면 1~4 경계를 남의 값으로 갈아탄 척하게 된다.
    """
    with tempfile.TemporaryDirectory() as d:
        vals = ["2.15", "2.5", "2.88", "1.61", "2.33", "1.42"]
        _csv(d, "np.csv", "난이도\n" + "".join(
            f"{vals[i % 6]}\n" for i in range(60)))
        good, idxs, un = P.verdict([_scan(os.path.join(d, "np.csv"))])
        assert not good, "연속 지수를 등급이라고 불렀다"
        assert idxs and idxs[0]["column"] == "난이도", "지수를 버리지도 않는다"


def test_integer_levels_are_grades():
    """1·2·3 처럼 단계로 떨어지면 등급이다."""
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "g.csv", "난이도\n" + "".join(f"{(i % 3) + 1}\n" for i in range(30)))
        good, _, un = P.verdict([_scan(os.path.join(d, "g.csv"))])
        assert good and good[0]["column"] == "난이도"


def test_cp949_zip_entry_name_is_repaired():
    """zip 내부 파일명이 cp949 면 파이썬이 cp437 로 읽어 깨진다.

    실물에서 `▒╣╕│░°┐°...` 로 나왔다 — 사람이 어느 파일인지 알 수 없다.
    """
    import zipfile
    with tempfile.TemporaryDirectory() as d:
        z = os.path.join(d, "a.zip")
        with zipfile.ZipFile(z, "w") as zf:
            info = zipfile.ZipInfo("국립공원_탐방로.csv".encode("cp949")
                                   .decode("cp437"))
            info.flag_bits = 0
            zf.writestr(info, "난이도\n" + "".join(
                f"{(i % 3) + 1}\n" for i in range(30)))
        reports, _ = P.collect(d)
        assert reports and "국립공원_탐방로.csv" in str(reports[0]["path"]), (
            f"zip 내부 한글 파일명이 깨진 채다: {reports[0]['path'] if reports else None}")


def test_display_truncation_does_not_decide():
    """결함 주입: 분포를 12개로 잘라 놓고 그것으로 판정하면 식별자가 등급이 된다.

    실물에서 정확히 그랬다 — 고유값 30개짜리가 12단계 범주로 보였다.
    """
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "id.csv", "코드\n" + "".join(f"{2000+i}\n" for i in range(40)))
        r = _scan(os.path.join(d, "id.csv"))
        assert len(r["distribution"]["코드"]) <= 12, "표시는 잘려 있어야 한다"
        assert r["n_unique"]["코드"] == 40, "판정용 사실은 잘리면 안 된다"
        g, i, u = P.verdict([r])
        assert not g and not i and not u


# ══════════════════════════════════════════════════════════
#  실물 2차가 가르쳐 준 것
# ══════════════════════════════════════════════════════════
def test_id_and_flag_columns_are_not_promoted_to_grades():
    """결함 주입: `구분` `일련번호` `시작점_ID` `사용여부` — 전부 작은 정수 범주다.

    실물에서 이 8개가 통째로 "🟢 등급을 찾았습니다" 로 올라갔다. 8건 중 8건 오탐.
    **값만으로는 ID 와 등급을 구별할 수 없다.**
    """
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "np.csv", "일련번호,사용여부,코스ID,난이도\n" + "".join(
            f"{(i % 8) + 1},1,{(i % 4) + 10},{(i % 3) + 1}\n" for i in range(60)))
        good, _, un = P.verdict([_scan(os.path.join(d, "np.csv"))])
        assert [g["column"] for g in good] == ["난이도"], (
            f"등급으로 올린 것: {[g['column'] for g in good]}")
        # 버리지는 않는다 — 사람이 볼 수 있게 남긴다.
        assert {"일련번호", "사용여부"} <= {u["column"] for u in un}


def test_dbf_is_read_as_cp949():
    """국내 공공 shapefile 의 dbf 는 cp949 다.

    utf-8 로 읽었더니 `PMNTN_DFFL` 값이 `����=3941, �߰�=59` 로 나왔다 —
    고유값은 세어졌지만 사람이 무엇인지 알 수 없다.
    """
    shapefile = pytest.importorskip("shapefile")
    with tempfile.TemporaryDirectory() as d:
        base = os.path.join(d, "t")
        w = shapefile.Writer(base, shapeType=shapefile.NULL, encoding="cp949")
        w.field("PMNTN_DFFL", "C", size=20)
        for i in range(30):
            w.null()
            w.record(["쉬움", "중간", "어려움"][i % 3])
        w.close()
        r = P.scan_dbf(open(base + ".dbf", "rb").read(), "t.dbf")
        vals = set(r["distribution"]["PMNTN_DFFL"])
        assert vals == {"쉬움", "중간", "어려움"}, f"cp949 로 읽지 못했다: {vals}"


def test_a_truncated_sample_says_so():
    """표본이 잘렸는데 말하지 않으면 '전량 이렇다' 로 읽힌다."""
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "big.csv", "a,b\n" + "".join(f"{i},{i%3}\n" for i in range(50)))
        r = _scan_n(os.path.join(d, "big.csv"), 10)
        assert r["truncated"] is True and r["rows_scanned"] <= 11
        r2 = _scan_n(os.path.join(d, "big.csv"), 500)
        assert r2["truncated"] is False


def test_join_coverage_reports_whether_our_mountain_is_there():
    """난이도가 있어도 **대상 산이 없으면** 정박점이 안 된다."""
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "j.csv", "MNTN_NM,PMNTN_DFFL\n" + "".join(
            f"{'북한산' if i % 2 else '설악산'},{'쉬움' if i % 3 else '중간'}\n"
            for i in range(40)))
        p = os.path.join(d, "j.csv")
        cov = P.join_coverage([_scan_for(p, "북한산")], "북한산")
        assert cov and cov[0]["has_target"] is True
        assert cov[0]["target_rows"] == 20
        assert P.join_coverage([_scan_for(p, "청계산")], "청계산")[0]["has_target"] is False


def test_coverage_is_not_decided_by_the_truncated_display():
    """결함 주입: 산 이름 컬럼의 고유값이 표시 상한보다 많아도 찾아내야 한다.

    실물에서 MNTN_NM 이 "고유값 49"(그것도 세다 만 값)로 보였고, 상위 12개만
    보고 "표본에 북한산 없음" 이라고 답했다. **잘린 표시로 판정한 세 번째다.**
    """
    with tempfile.TemporaryDirectory() as d:
        rows = ["MNTN_NM,PMNTN_DFFL"]
        for i in range(300):                       # 흔한 산 300개
            rows.append(f"산{i:03d},쉬움")
        rows.append("북한산,중간")                  # 맨 뒤에 딱 한 줄
        p = os.path.join(d, "many.csv")
        open(p, "w", encoding="utf-8-sig", newline="").write("\n".join(rows) + "\n")
        r = _scan_for(p, "북한산")
        assert len(r["distribution"]["MNTN_NM"]) <= 12, "표시는 잘려 있다"
        cov = P.join_coverage([r], "북한산")
        assert cov[0]["has_target"] is True, "잘린 표시 밖의 값을 못 찾았다"
        assert cov[0]["target_rows"] == 1


def test_unique_count_says_when_it_stopped_counting():
    """세다 만 값을 세었다고 말하면 안 된다."""
    import probe_trail_difficulty as PP
    old = PP.UNIQUE_CAP
    try:
        PP.UNIQUE_CAP = 5
        with tempfile.TemporaryDirectory() as d:
            _csv(d, "u.csv", "x\n" + "".join(f"v{i}\n" for i in range(50)))
            r = _scan(os.path.join(d, "u.csv"))
            assert "x" in r["n_unique_capped"], "상한에 걸린 사실을 말하지 않는다"
    finally:
        PP.UNIQUE_CAP = old


def test_a_near_constant_column_is_flagged():
    """등급이어도 98%가 한 값이면 라벨을 못 가른다.

    실물 PMNTN_DFFL: 쉬움 56,950 · 중간 845 · 어려 21 → 최빈값 98.4%.
    """
    assert P.imbalance({"쉬움": 56950, "중간": 845, "어려": 21}) > 0.95
    assert P.imbalance({"상": 30, "중": 35, "하": 35}) < 0.5
