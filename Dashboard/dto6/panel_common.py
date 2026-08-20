# DTO-6 패널 공용 상수와 조각
# 패널 파일들이 함께 쓰는 색, 축 규격, story 기여도 막대 HTML을 모아 둔 모듈
# 패널별 구현은 scenarios/f1과 같은 방식으로 파일을 나눠 두었음
#   request_panel                [1] DTO-6 Request
#   feature_engineering_panel    [2] Course Feature
#   model_explanation_panel      [3] Model Explanation
#   whatif_panel                 [4] What-If Simulating
#   course_map_panel             [5] Course Map
#   output_panel                 [6] DTO-6 Output

from __future__ import annotations

from html import escape
from typing import Any

import streamlit as st

from components.panel_kit import render_subsection
from dto6 import spec

# 추천 순위별 색 (시나리오 [2] 기여도 막대 STORY_BAR_COLORS와 동일 계열)
RANK_COLORS_HEX = ("#2e6b35", "#688e5d", "#a3b285", "#c3cfa8")
RANK_COLORS_RGB = ([46, 107, 53], [104, 142, 93], [163, 178, 133])
SUMMIT_COLOR_RGB = [138, 89, 0]       # 정상 (DTO-3 POI 실좌표). 빨강은 위험 지점에 양보
ENDPOINT_COLOR_RGB = [102, 112, 133]  # 코스 도착점 (등산로망 최고 고도 노드 근사)
HAZARD_COLOR_RGB = [200, 62, 62]      # 코스 위 위험 지점 (DTO-3 POI 위험 계열)

# 코스 선형에서 이 거리 이내인 POI만 "코스 위 지점"으로 봄
# 폴리라인 정점 간격이 25m라 100m면 등산로에 접한 지점만 남음
POI_ON_COURSE_M = 100.0

# 시나리오 [2] story 막대와 동일한 세그먼트 색
STORY_BAR_COLORS = ("#2e6b35", "#688e5d", "#a3b285", "#c3cfa8")

# 시나리오 [1] 시계열 그래프 축 글씨 규격 (panel_kit.style_feature_fig와 동일 값)
AXIS_FONT = dict(size=16)
AXIS_TICK_FONT = dict(size=14)
CHART_TITLE_FONT = dict(size=20)
CHART_LEGEND_FONT = dict(size=15)
CHART_MARGIN = dict(l=20, r=20, t=58, b=34)


def _rank_color_rgb(rank: int, alpha: int = 220) -> list[int]:
    base = RANK_COLORS_RGB[min(rank - 1, len(RANK_COLORS_RGB) - 1)]
    return [*base, alpha]


def _difficulty_text(course: dict[str, Any]) -> str:
    return spec.DIFFICULTY_LABELS.get(int(course.get("difficulty", 0)), "-")


def _subsection(title: str, description: str, first: bool = False) -> None:
    """소제목 + 연한 회색 설명 한 줄 (시나리오 패널과 동일 규격).

    설명을 i 툴팁에 숨기지 않고 소제목 아래 panel-description으로 표기
    """
    render_subsection(title, first=first)
    st.markdown(f'<div class="panel-description">{escape(description)}</div>', unsafe_allow_html=True)


# ── story 규격 기여도 막대 (시나리오 [2]와 동일) ───────────


def _score_shares(course: dict[str, Any]) -> list[tuple[str, float]]:
    """적합도 항목별 기여 비중 (이름, 0~1). 시나리오 story_shares와 동일 방식"""
    contributions = [
        (spec.SCORE_ITEM_LABELS[key], spec.SCORE_WEIGHTS[key] * max(course["items"][key], 0.0))
        for key in spec.SCORE_WEIGHTS
    ]
    total = sum(amount for _name, amount in contributions)
    if total <= 0:
        total = sum(spec.SCORE_WEIGHTS.values()) or 1.0
        return [(spec.SCORE_ITEM_LABELS[key], spec.SCORE_WEIGHTS[key] / total) for key in spec.SCORE_WEIGHTS]
    return [(name, amount / total) for name, amount in contributions]


def _share_segments_html(shares: list[tuple[str, float]]) -> str:
    """story-wbar 세그먼트 HTML (시나리오 [2] 규격)"""
    segments = "".join(
        (
            f'<span style="width:{share * 100:.1f}%; background:{STORY_BAR_COLORS[min(i, 3)]}; color:#ffffff;">'
            + (f'{share * 100:.0f}%' if share >= 0.07 else "")
            + '</span>'
        )
        for i, (_name, share) in enumerate(shares)
        if share >= 0.005
    )
    return f'<div class="story-wbar">{segments}</div>'


def _share_legend_html(shares: list[tuple[str, float]]) -> str:
    """story-legend HTML (항목 이름만 표기, 비중은 세그먼트 안에 표시)"""
    legend = "".join(
        (
            f'<span><i style="background:{STORY_BAR_COLORS[min(i, 3)]};"></i>{escape(name)}</span>'
            if share >= 0.005
            else f'<span style="opacity:0.55;"><i style="background:#d5dbc9;"></i>{escape(name)}</span>'
        )
        for i, (name, share) in enumerate(shares)
    )
    return f'<div class="story-legend">{legend}</div>'


def _share_bar_html(shares: list[tuple[str, float]]) -> str:
    """세그먼트 + 범례를 함께 표기 (막대 1개만 그릴 때)"""
    return _share_segments_html(shares) + _share_legend_html(shares)


