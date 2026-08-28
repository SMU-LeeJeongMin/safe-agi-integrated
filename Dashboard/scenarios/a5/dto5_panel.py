# [6] DTO-5 Output Panel
# 판정 결과가 DTO-5 핵심 필드로 정리되는 과정 (구성과 디자인은 F1 [6]과 동일)

import pandas as pd

from scenarios.scenario_kit import render_dto5
from scenarios.scenario_views import VIEWS


def render_dto5_panel(row: pd.Series, dto5: dict, reason_text: str) -> None:
    del reason_text
    render_dto5(VIEWS["A5"], row, dto5)
