# -*- coding: utf-8 -*-
"""프로브가 **아무거나 난이도라고 부르지 않는지** 지킨다."""
import os, tempfile
import probe_trail_difficulty as P


def _csv(d, name, text, enc="utf-8-sig"):
    p = os.path.join(d, name)
    open(p, "w", encoding=enc, newline="").write(text)
    return p


def test_finds_a_real_grade_column():
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "a.csv", "노선명,난이도\n" + "".join(
            f"코스{i},{'상중하'[i % 3]}\n" for i in range(30)))
        good = P.verdict([P.scan_csv(os.path.join(d, "a.csv"))])
        assert good and good[0]["column"] == "난이도"


def test_an_id_column_is_not_a_grade():
    """결함 주입: '등급' 이 이름에 있지만 값이 전부 다른 식별자면 등급이 아니다."""
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "b.csv", "코스등급코드\n" + "".join(f"{1000+i}\n" for i in range(30)))
        assert not P.verdict([P.scan_csv(os.path.join(d, "b.csv"))]), (
            "고유값 30개짜리 식별자를 난이도 등급이라고 불렀다")


def test_a_length_column_is_not_a_grade():
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "c.csv", "길이\n" + "".join(f"{600+i*7}\n" for i in range(40)))
        assert not P.verdict([P.scan_csv(os.path.join(d, "c.csv"))])


def test_too_few_rows_is_not_enough():
    """표본 3행으로 '등급을 찾았다' 고 말하면 안 된다."""
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "d.csv", "난이도\n상\n중\n하\n")
        assert not P.verdict([P.scan_csv(os.path.join(d, "d.csv"))])


def test_cp949_file_is_read_not_skipped():
    """공공데이터 CSV 는 cp949 가 흔하다 — 못 읽고 '없음' 이라고 하면 거짓이 된다."""
    with tempfile.TemporaryDirectory() as d:
        _csv(d, "e.csv", "난이도\n" + "".join(
            f"{'상중하'[i % 3]}\n" for i in range(30)), enc="cp949")
        r = P.scan_csv(os.path.join(d, "e.csv"))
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
