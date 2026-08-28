# [2] Feature Engineering Panel
# 입력값이 판정용 feature로 변환되는 과정 (구성과 디자인은 F1 [2]와 동일)

import pandas as pd

from scenarios.scenario_kit import render_feature_engineering
from scenarios.scenario_views import VIEWS


def render_feature_engineering_panel(
    row: pd.Series,
    features: pd.DataFrame,
    dto5_sequence: list[dict],
) -> None:
    render_feature_engineering(VIEWS["A2"], row, features, dto5_sequence)
