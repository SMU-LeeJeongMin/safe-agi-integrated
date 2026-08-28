# -*- coding: utf-8 -*-
"""
test_env_key_lookup.py — 인증키를 못 찾으면 **어디를 봤는지 말하는가**
======================================================================
11차 실측: `.env` 에 키를 넣었는데도 "KMA_SERVICE_KEY 가 없습니다" 만 나왔다.
어느 파일을 봤는지, 그 파일이 있기는 한지, 무슨 키가 들어 있는지 말하지
않으니 사용자가 확인할 방법이 없었다 — 오늘 내내 고쳐 온 '조용한 실패' 다.

그리고 원인 자체가 흔한 함정 둘이다.
  · 메모장이 `.env.txt` 로 저장한다(파일 형식을 안 바꾸면)
  · 메모장이 UTF-8 **BOM** 을 붙여 첫 키 이름이 '\\ufeffKMA_SERVICE_KEY' 가 된다
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import pytest

import build_weather_extremes as B


def test_leading_bom_from_notepad(tmp_path):
    """메모장이 붙이는 **파일 맨 앞** BOM — 첫 줄 키 이름이 달라진다."""
    p = tmp_path / "a.env"
    p.write_bytes(b'\xef\xbb\xbfKMA_SERVICE_KEY="abc123"\n')
    assert B._read_env_file(str(p)) == "abc123"


def test_mid_file_bom_from_paste(tmp_path):
    """⚠️ utf-8-sig 는 맨 앞 하나만 벗긴다 — 복붙으로 줄 중간에 들어오면
    키 이름이 '\ufeffKMA_SERVICE_KEY' 가 되어 조용히 안 잡힌다."""
    p = tmp_path / "a2.env"
    p.write_bytes(b'SAFE_DB_HOST=x\n\xef\xbb\xbfKMA_SERVICE_KEY="abc123"\n')
    assert B._read_env_file(str(p)) == "abc123", (
        "줄 중간 BOM 때문에 키를 못 찾습니다.")


def test_plain_and_single_quoted(tmp_path):
    p = tmp_path / "b.env"
    p.write_text("KMA_SERVICE_KEY='k2'\n", encoding="utf-8")
    assert B._read_env_file(str(p)) == "k2"
    p.write_text("# 주석\nKMA_SERVICE_KEY = k3 \n", encoding="utf-8")
    assert B._read_env_file(str(p)) == "k3"


def test_value_with_url_encoding_survives(tmp_path):
    """data.go.kr 키는 %2B·%2F·%3D 를 담는다 — 잘리면 안 된다."""
    p = tmp_path / "c.env"
    p.write_text("KMA_SERVICE_KEY=aB%2Bc%2Fd%3D%3D\n", encoding="utf-8")
    assert B._read_env_file(str(p)) == "aB%2Bc%2Fd%3D%3D"


def test_missing_key_names_every_path_it_checked(monkeypatch, capsys):
    """못 찾았을 때 **확인한 경로를 전부** 말하는가."""
    monkeypatch.delenv(B.ENV_VAR, raising=False)
    monkeypatch.setattr(B, "_read_env_file", lambda p: None)
    with pytest.raises(SystemExit) as e:
        B._key()
    msg = str(e.value)
    assert "확인한 곳" in msg
    for p in B._env_candidates():
        assert p in msg, f"확인한 경로 {p} 가 안내에 없습니다."
    assert "명령줄에 적지 마십시오" in msg


def test_env_var_wins_over_files(monkeypatch):
    monkeypatch.setenv(B.ENV_VAR, "from-env")
    assert B._key() == "from-env"
