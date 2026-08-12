# [7] InferenceResult 저장 Panel
# 실제 결과와 What-If 결과의 저장 및 비교 (구성과 디자인은 F1 [7]과 동일)

import pandas as pd

from scenarios.scenario_kit import render_inferenceresult
from scenarios.scenario_views import VIEWS


def render_inferenceresult_panel(row: pd.Series, dto5: dict, reason_text: str) -> None:
    render_inferenceresult(VIEWS["F3"], row, dto5, reason_text)
