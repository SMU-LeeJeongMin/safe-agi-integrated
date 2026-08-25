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

import pytest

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


# ══════════════════════════════════════════════════════════
#  🔴 [14차] 부르는 쪽만 막아 두면 **직접 실행**이 죽는다
# ══════════════════════════════════════════════════════════
# 11차 수정은 `build_anchor_sets._child_env()` — 부르는 쪽의 방어였다.
# 그런데 스크립트를 직접 파이프로 돌리면(테스트·리다이렉트·다른 도구가 호출)
# 그대로 죽는다. 실제로 14차에 `build_relief_wave.py` 가 그렇게 죽었다.
#
#     UnicodeEncodeError: 'cp949' codec can't encode character '⚠'
#
# 출력이 죽는 것과 계산이 틀린 것은 다르지만, **사람이 결과를 못 본다**는
# 점에서는 같다. 그래서 스크립트 자신도 막는다.

import glob

# 사람이 직접 돌리는 산출·조사 스크립트 — 전부 자기방어가 있어야 한다
_SELF_GUARD_REQUIRED = ("build_relief_wave.py", "build_descent_ratio.py",
                        "build_age_risk_table.py", "build_shelter_poi.py",
                        "probe_forest_trail.py", "probe_trail_difficulty.py")


@pytest.mark.parametrize("name", _SELF_GUARD_REQUIRED)
def test_script_defends_its_own_stdout(name):
    """부르는 쪽에 기대지 않고 스스로 stdout 을 utf-8 로 고정하는가."""
    p = os.path.join(_HERE, name)
    if not os.path.exists(p):
        pytest.skip(f"{name} 없음")
    src = open(p, encoding="utf-8").read()
    assert "_utf8_stdout" in src, (
        f"{name}: 파이프로 직접 실행하면 cp949 에서 죽습니다. "
        "reconfigure(encoding='utf-8') 자기방어를 두십시오.")


def test_the_guard_actually_survives_cp949(tmp_path):
    """결함 주입 대조: 자기방어가 **있으면 살고 없으면 죽는지** 실제로 돌려 본다.

    Windows 밖에서는 cp949 를 강제해 같은 조건을 만든다.
    """
    body = 'print("\\u26a0\\ufe0f \\uc815\\ubc15\\uc810 \\u2014 \\ud30c\\uc7a5")\n'
    bare = tmp_path / "bare.py"
    bare.write_text(body, encoding="utf-8")
    guarded = tmp_path / "guarded.py"
    guarded.write_text(
        "import sys\n"
        "try: sys.stdout.reconfigure(encoding='utf-8', errors='replace')\n"
        "except Exception: pass\n" + body, encoding="utf-8")

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "cp949"      # 부르는 쪽 방어를 **일부러 뺀다**
    def run(p):
        return subprocess.run([sys.executable, str(p)], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", env=env)
    assert run(bare).returncode != 0, (
        "방어 없는 쪽이 cp949 에서 살아남았다 — 이 검사가 장식이다")
    assert run(guarded).returncode == 0, "자기방어를 했는데도 죽는다"
