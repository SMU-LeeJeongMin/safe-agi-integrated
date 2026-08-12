# [3] Model Explanation Panel
# 점수 계산 단계와 판단 근거 (구성과 디자인은 F1 [3]과 동일)

from typing import Any

import pandas as pd

from scenarios.scenario_kit import render_model_explanation
from scenarios.scenario_views import VIEWS


def render_model_explanation_panel(
    row: pd.Series,
    dto5: dict,
    reason_text: str,
    explanation: dict[str, Any] | None = None,
) -> None:
    del reason_text  # 판단 근거는 키트가 구조화된 형태로 직접 그림
    render_model_explanation(VIEWS["F2"], row, dto5, explanation=explanation)
