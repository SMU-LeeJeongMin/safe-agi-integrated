# A1 시나리오 (페이지 흐름과 panel 구성은 F1 page와 동일)

from __future__ import annotations

from core.contracts import ScenarioDefinition, ScenarioPayload
from scenarios.scenario_kit import render_page
from scenarios.scenario_views import VIEWS
from scenarios.a1.title_panel import render_title_panel
from scenarios.a1.dto1_input_panel import render_dto1_input_panel
from scenarios.a1.feature_engineering_panel import render_feature_engineering_panel
from scenarios.a1.model_explanation_panel import render_model_explanation_panel
from scenarios.a1.whatif_panel import render_whatif_panel
from scenarios.a1.personalization_panel import render_personalization_panel
from scenarios.a1.dto5_panel import render_dto5_panel
from scenarios.a1.inferenceresult_panel import render_inferenceresult_panel


def render(payload: ScenarioPayload, definition: ScenarioDefinition) -> None:
    del definition
    render_page(
        VIEWS["A1"],
        payload,
        render_title_panel,
        {
            "dto1": render_dto1_input_panel,
            "feature": render_feature_engineering_panel,
            "model": render_model_explanation_panel,
            "whatif": render_whatif_panel,
            "personalization": render_personalization_panel,
            "dto5": render_dto5_panel,
            "inference": render_inferenceresult_panel,
        },
    )
