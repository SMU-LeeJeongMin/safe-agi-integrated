# A5 대시보드 제목 및 시나리오 요약
# 문구는 scenario_views.A5_VIEW와 단일 출처로 맞춤 (중복 정의 방지)

from __future__ import annotations

from components.panel_kit import render_scenario_header
from scenarios.scenario_views import VIEWS


def render_title_panel() -> None:
    view = VIEWS["A5"]
    render_scenario_header(
        eyebrow=view.eyebrow,
        title=view.title,
        summary_html=view.summary_html,
    )
