# 대시보드 제목 및 F3 시나리오 요약

import pandas as pd

from scenarios.scenario_kit import render_title
from scenarios.scenario_views import VIEWS


def render_title_panel(row: pd.Series | None = None, dto5: dict | None = None, report: dict | None = None) -> None:
    del row, dto5, report
    render_title(VIEWS["F3"])
