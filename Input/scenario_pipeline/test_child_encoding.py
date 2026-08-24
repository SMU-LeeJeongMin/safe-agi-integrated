# -*- coding: utf-8 -*-
"""
test_child_encoding.py — 감싸 실행한 자식이 **한글·기호를 찍다 죽지 않는가**
==========================================================================
11차 실측(Windows): `build_anchor_sets.py` 가 `build_hazard_poi.py` 를
subprocess 로 부르자 자식이 죽었다.

    UnicodeEncodeError: 'cp949' codec can't encode character '\\u2014'

원인은 내용이 아니라 **파이프의 인코딩**이다. Windows 에서 stdout 이 파이프면
파이썬이 로케일 인코딩(cp949)을 쓰는데, 이 저장소 출력에는 em dash(—) 가 흔하다.
사람이 콘솔에서 직접 실행하면 나지 않고 **감싸 실행할 때만** 난다 — 그래서
개발 환경에서 안 보이고 사용자 환경에서만 터진다.
"""
from __future__ import annotations

import os
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import build_anchor_sets as BAS

# 이 저장소 출력에 실제로 쓰이는 문자들
TRICKY = "— · ⚠️ 정박점 ①②③ ≠ ≥ →"


def test_child_env_forces_utf8():
    assert BAS._child_env().get("PYTHONIOENCODING") == "utf-8"


def test_cp949_child_really_dies_without_the_fix(tmp_path):
    """⚠️ 이 테스트가 없으면 아래 테스트는 **리눅스에서 장식**이다.

    리눅스 기본 인코딩은 UTF-8 이라, 고침 없이도 통과한다. 그래서 문제를
    재현하는 쪽을 먼저 둔다 — cp949 를 강제하면 실제로 죽는지."""
    script = tmp_path / "cp.py"
    script.write_text("# -*- coding: utf-8 -*-\nprint(%r)\n" % TRICKY,
                      encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "cp949"
    r = subprocess.run([sys.executable, str(script)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode != 0 and "UnicodeEncodeError" in (r.stderr or ""), (
        "cp949 를 강제했는데도 죽지 않았습니다 — 이 테스트가 재현하는 것이 "
        "실제 사용자 환경의 실패와 다릅니다.")


def test_wrapped_child_can_print_repo_characters(tmp_path):
    """위와 **같은 문자·같은 방식**인데 _child_env 로는 살아야 한다."""
    script = tmp_path / "p.py"
    script.write_text(
        "# -*- coding: utf-8 -*-\nprint(%r)\n" % TRICKY, encoding="utf-8")
    r = subprocess.run([sys.executable, str(script)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace",
                       env=BAS._child_env())
    assert r.returncode == 0, (
        f"자식이 죽었습니다:\n{r.stderr[-500:]}\n"
        "  → 파이프 인코딩이 고정되지 않았습니다(Windows cp949).")
    assert "—" in r.stdout and "정박점" in r.stdout


def test_run_helper_decodes_utf8(tmp_path):
    """_run 이 자식 출력을 UTF-8 로 **읽는지** — 쓰기만 고쳐도 읽기가 깨지면 같다."""
    script = tmp_path / "q.py"
    script.write_text("print('정박점 — 확인')\n", encoding="utf-8")
    out = BAS._run([str(script)], "인코딩 자기검사")
    assert "정박점 — 확인" in out
