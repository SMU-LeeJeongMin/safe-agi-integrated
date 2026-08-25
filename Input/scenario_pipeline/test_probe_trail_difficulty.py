# -*- coding: utf-8 -*-
"""프로브가 **아무거나 난이도라고 부르지 않는지** 지킨다."""
import os, tempfile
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


def test_finds_a_real_grade_column():
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "a.csv", "노선명,난이도\n" + "".join(
            f"코스{i},{'상중하'[i % 3]}\n" for i in range(30)))
        good = P.verdict([_scan(os.path.join(d, "a.csv"))])
        assert good and good[0]["column"] == "난이도"


def test_an_id_column_is_not_a_grade():
    """결함 주입: '등급' 이 이름에 있지만 값이 전부 다른 식별자면 등급이 아니다."""
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "b.csv", "코스등급코드\n" + "".join(f"{1000+i}\n" for i in range(30)))
        assert not P.verdict([_scan(os.path.join(d, "b.csv"))]), (
            "고유값 30개짜리 식별자를 난이도 등급이라고 불렀다")


def test_a_length_column_is_not_a_grade():
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "c.csv", "길이\n" + "".join(f"{600+i*7}\n" for i in range(40)))
        assert not P.verdict([_scan(os.path.join(d, "c.csv"))])


def test_too_few_rows_is_not_enough():
    """표본 3행으로 '등급을 찾았다' 고 말하면 안 된다."""
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "d.csv", "난이도\n상\n중\n하\n")
        assert not P.verdict([_scan(os.path.join(d, "d.csv"))])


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
        r = subprocess.run([sys.executable, "probe_trail_difficulty.py", "--src", d],
                           cwd=os.path.dirname(os.path.abspath(__file__)),
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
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
        assert P.verdict(reports)


def test_zip_is_read_without_extracting():
    """등산로 3종이 전부 중첩 zip 이었다. 한 겹만 풀면 조사하지 못한다."""
    import zipfile
    with tempfile.TemporaryDirectory() as d:
        z = os.path.join(d, "산림청_등산로정보.zip")
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("trail.csv", "노선,난이도\n" + "".join(
                f"코스{i},{'상중하'[i % 3]}\n" for i in range(30)))
        reports, _ = P.collect(d)
        assert reports and P.verdict(reports), "zip 안을 읽지 못했다"


def test_unreadable_files_are_counted_not_ignored():
    """못 읽은 것을 세지 않으면 '없다' 의 범위가 거짓이 된다."""
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "대시보드.docx"), "wb").write(b"PK\x03\x04junk")
        reports, skipped = P.collect(d)
        assert skipped, "읽지 못한 파일을 조용히 버렸다"


def test_empty_folder_still_errors():
    import subprocess, sys
    with tempfile.TemporaryDirectory() as d:
        r = subprocess.run([sys.executable, "probe_trail_difficulty.py", "--src", d],
                           cwd=os.path.dirname(os.path.abspath(__file__)),
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        assert r.returncode != 0
