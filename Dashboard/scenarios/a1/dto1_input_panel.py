# [1] DTO-1 Input Panel
# 선택된 시점의 입력값 요약 (구성과 디자인은 F1 [1]과 동일, 정의는 scenario_views)

import pandas as pd

from scenarios.scenario_kit import render_dto1
from scenarios.scenario_views import VIEWS


def render_dto1_input_panel(
    row: pd.Series,
    features: pd.DataFrame | None = None,
    dto5_sequence: list[dict] | None = None,
) -> None:
    render_dto1(VIEWS["A1"], row, features, dto5_sequence)
