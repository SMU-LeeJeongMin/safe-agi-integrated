# 대시보드 실행 파일
# streamlit run Dashboard/main.py 명령어로 실행

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

REPO_ROOT = Path(__file__).resolve().parents[1]
DASHBOARD_DIR = Path(__file__).resolve().parent

for path in (REPO_ROOT, DASHBOARD_DIR):
    path_text = str(path)
    if path_text not in sys.path:
        sys.path.insert(0, path_text)

from components.layout import inject_global_css, render_intro_page, render_scenario_select_page
from core.registry import get_scenario
from core.router import load_renderer
from core.source_loader import load_scenario_payload


def _query_value(name: str) -> str | None:
    value = st.query_params.get(name)
    if isinstance(value, list):
        return value[0] if value else None
    return value


def main() -> None:
    st.set_page_config(
        page_title="산행안전 AI 대시보드",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_global_css()

    if "page" not in st.session_state:
        st.session_state["page"] = "intro"

    query_page = _query_value("page")
    query_scenario = _query_value("scenario")
    query_session = _query_value("session")
    query_tick = _query_value("tick")
    query_source = _query_value("source")

    query_applied = False
    if query_page in {"intro", "scenario", "dashboard", "monitor", "dto6"}:
        st.session_state["page"] = query_page
        query_applied = True
    if query_scenario:
        st.session_state["selected_scenario"] = query_scenario.upper()
        query_applied = True
    if query_session:
        # 모니터링 세션 전환 링크(?session=<key>)는 전체 리로드를 유발하므로
        # 파라미터를 세션 선택 상태로 옮겨 담아야 클릭한 세션이 유지됨.
        # 재생 위치는 벽시계 기준(wallclock_pos)이라 리로드 후에도 이어서 재생됨.
        st.session_state["monitor_selected_session"] = query_session
        query_applied = True
    if query_source:
        # 세션 링크의 source=live를 세션 상태로 이관
        # (아래 query_params.clear() 이후에도 monitor가 모드를 복원할 수 있게 함.
        #  기존에는 clear로 소실되어 링크 클릭 시 시연 모드로 되돌아가는 버그 존재)
        st.session_state["monitor_source_live"] = (query_source == "live")
        query_applied = True
    if query_tick:
        # 일시정지 중 세션 전환: 동결 tick을 복원해 같은 시점에서 이어 관찰
        try:
            st.session_state["monitor_frozen_tick"] = int(query_tick)
        except ValueError:
            pass
        query_applied = True
    if query_applied:
        st.query_params.clear()

    page = st.session_state["page"]

    if page == "intro":
        render_intro_page()
        return

    if page == "scenario":
        render_scenario_select_page()
        return

    if page == "monitor":
        from monitor.page import render_monitor_page

        render_monitor_page()
        return

    if page == "dto6":
        # DTO-6 응답 뷰어 골격 (서버 연동 전 구조 표시)
        from dto6.page import render_dto6_page

        render_dto6_page()
        return

    selected_scenario = st.session_state.get("selected_scenario", "F1")
    definition = get_scenario(selected_scenario)

    if not definition.enabled or definition.source_spec is None:
        st.session_state["page"] = "scenario"
        st.warning(f"{definition.scenario_id} 시나리오는 아직 준비 중입니다.")
        render_scenario_select_page()
        return

    payload = load_scenario_payload(definition.source_spec)
    renderer = load_renderer(definition)
    renderer(payload, definition)


if __name__ == "__main__":
    main()