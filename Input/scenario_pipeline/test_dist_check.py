# -*- coding: utf-8 -*-
"""
등급 분포 단조감소를 **실제로 재는지** 지킨다.

🔴 [14차] 이 저장소는 이 요건을 여러 곳에 적어 왔지만(scenario_synth 에만
   7군데) 산출물 분포를 검사하는 장치가 없었다. 북한산 A1 이 깨졌는데
   pytest 도 build_anchor_sets 도 아무 말이 없었다 — 사람이 눈으로 찾았다.
"""
import collections

import dist_check as DC
import grade_labels as GL


def _c(**kw):
    return collections.Counter(kw)


def test_a_monotone_distribution_passes():
    ok, breaks = DC.monotone(_c(정상=100, 주의=50, 경고=20, 위험=5))
    assert ok and not breaks


def test_the_real_broken_case_is_caught():
    """실물: 북한산 A1 — 경고 18,256 > 주의 12,976."""
    ok, breaks = DC.monotone(_c(정상=59967, 주의=12976, 경고=18256, 위험=2948))
    assert not ok
    assert breaks[0]["from"] == "주의" and breaks[0]["to"] == "경고"
    assert abs(breaks[0]["ratio"] - 18256 / 12976) < 1e-9


def test_every_break_is_listed_not_just_the_first():
    """두 곳이 깨지면 두 곳 다 말해야 한다 — 하나만 고치고 넘어가지 않게."""
    ok, breaks = DC.monotone(_c(정상=10, 주의=20, 경고=5, 위험=50))
    assert not ok and len(breaks) == 2


def test_missing_label_counts_as_zero():
    ok, _ = DC.monotone(_c(정상=10, 주의=5))
    assert ok


def test_order_comes_from_grade_labels_not_a_copy():
    """라벨 순서를 두 벌 두면 한쪽이 낡는다 — 이 저장소가 5벌까지 겪었다."""
    assert DC.ORDER == tuple(GL.RISK4)


def test_non_grade_columns_are_skipped():
    """`y_e1_trigger` 처럼 등급이 아닌 컬럼을 단조감소로 재면 안 된다."""
    out = []
    bad = DC.report({"y_e1_trigger": _c(**{"": 900, "T-1": 5, "T-2": 3})},
                    printer=out.append)
    assert bad == 0 and not out


def test_report_flags_the_broken_column(capsys=None):
    out = []
    bad = DC.report({"y_a1_label": _c(정상=59967, 주의=12976, 경고=18256, 위험=2948)},
                    printer=out.append)
    assert bad == 1
    joined = "\n".join(out)
    assert "단조감소 깨짐" in joined and "y_a1_label" in joined
    # 판정하지 않는다 — 재서 정하라고 말한다
    assert "재서" in joined
    assert "정박점" in joined, "컷오프를 옮기지 말라는 경고가 빠졌다"


def test_focus_set_is_exempt():
    """보강셋은 **의도적 편향**이라 요건 대상이 아니다."""
    out = []
    bad = DC.report({"y_a1_label": _c(정상=1, 주의=99)}, exempt=True,
                    printer=out.append)
    assert bad == 0 and "면제" in "\n".join(out)


def test_defect_injection_a_flat_checker_would_pass_everything():
    """결함 주입: 검사가 항상 True 면 위 실물 케이스도 통과한다 — 그걸 잡는다."""
    ok, _ = DC.monotone(_c(정상=1, 주의=2))
    assert not ok, "명백히 깨진 분포를 성립이라고 말한다 — 검사가 장식이다"
