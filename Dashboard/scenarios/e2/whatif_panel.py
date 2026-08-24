# [4] What-If Simulating Panel
# 입력값 변경 시 규칙 오라클 재판정 비교 (구성과 디자인은 F1 [4]와 동일)

import pandas as pd

from scenarios.scenario_kit import render_whatif
from scenarios.scenario_views import VIEWS


def render_whatif_panel(row: pd.Series, dto5: dict) -> None:
    render_whatif(VIEWS["E2"], row, dto5)
