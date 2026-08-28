# [5] Meta Learning 개인화 Panel
# 개인 특성 반영 전후의 판정 차이 비교 (구성과 디자인은 F1 [5]와 동일)

import pandas as pd

from scenarios.scenario_kit import render_personalization
from scenarios.scenario_views import VIEWS


def render_personalization_panel(row: pd.Series, dto5: dict) -> None:
    render_personalization(VIEWS["F2"], row, dto5)
