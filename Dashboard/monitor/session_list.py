# 사이드바 산행 세션 리스트
# 세션별 현재 수신 시점의 위험 등급 dot과 필터, 정렬, 관찰 전환 링크를 담당한다.

from __future__ import annotations

import hashlib
import re

import pandas as pd
from urllib.parse import quote

import streamlit as st

from components.layout import safe_html
from monitor.session_registry import SessionEntry, session_snapshot
from monitor.state import PAUSED_TICK_KEY, _get_state, current_tick


# 등급별 표시 표본 수 (등급마다 이 개수만큼 랜덤 표본 표시)
GRADE_SAMPLE_LIMIT = 5

# 목록에 한 번에 띄우는 세션 수 상한 (시연 CSV 리플레이)
#   등급별 표본을 위험 등급이 높은 쪽부터 번갈아 뽑아 등급 다양성은 유지하고
#   총원만 제한함. 실 DB 목록은 사람당 세션 1개라 이 상한을 적용하지 않음
LIST_SAMPLE_LIMIT = 10

# 시연용 고정 표시 세션: 표본 추출과 무관하게 항상 목록에 유지
PINNED_SESSION_IDS = {"synth25_kn003"}

# 고정 표본 유지 시간 (벽시계 틱 단위, 900틱 x 2초 = 실제 30분)
# 이 창이 유지되는 동안 목록 구성원은 고정되고 등급 dot만 실시간 변동
ROSTER_REFRESH_TICKS = 900


def _anchor_tick() -> int:
    """현재 벽시계 틱이 속한 표본 창의 시작 틱 (일시정지 시 동결된 틱 기준)."""
    return (current_tick() // ROSTER_REFRESH_TICKS) * ROSTER_REFRESH_TICKS


_NATURAL_SPLIT = re.compile(r"(\d+)")


def _natural_key(session_id: str) -> tuple:
    """id 자연 정렬 키. 숫자 구간은 수치로 비교 (synth2 < synth11 < synth104)."""
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part)
        for part in _NATURAL_SPLIT.split(session_id)
    )


def _stable_rank(key: str, anchor: int) -> int:
    """창 단위 결정적 랜덤 순번. 프로세스 해시와 달리 리로드, 재시작과 무관."""
    digest = hashlib.md5(f"{key}::{anchor}".encode("utf-8")).hexdigest()
    return int(digest[:12], 16)


def _grade_roster(pairs: list[tuple[SessionEntry, dict]], anchor: int) -> list[str]:
    """창 시작 시점 등급 기준 고정 표본 key 목록 (총 LIST_SAMPLE_LIMIT개).

    등급별로 나눈 뒤 위험 등급이 높은 쪽부터 한 개씩 번갈아 담아,
    총원을 줄여도 등급이 한쪽으로 쏠리지 않게 함
    """
    by_grade: dict[str, list[str]] = {}
    for entry, snap in pairs:
        # 재생 위치 계산식은 session_snapshot 안에 한 곳만 두고 tick만 넘김
        #   (여기서 따로 계산하면 알림 직전 시작 규칙과 어긋남)
        grade = session_snapshot(entry, tick=anchor)["grade"]
        by_grade.setdefault(grade, []).append(entry.key)
    for keys in by_grade.values():
        keys.sort(key=lambda k: _stable_rank(k, anchor))
    ordered = [by_grade[grade] for grade in reversed(GRADE_ORDER) if grade in by_grade]
    ordered += [keys for grade, keys in by_grade.items() if grade not in GRADE_ORDER]
    roster: list[str] = []
    for index in range(GRADE_SAMPLE_LIMIT):
        for keys in ordered:
            if index < len(keys):
                roster.append(keys[index])
                if len(roster) >= LIST_SAMPLE_LIMIT:
                    return roster
    return roster

GRADE_ORDER = ["정상", "주의", "경고", "위험"]
GRADE_DOT_CLASS = {"정상": "normal", "주의": "caution", "경고": "warning", "위험": "danger"}
GRADE_DOT_COLOR = {"normal": "#1f7a5a", "caution": "#d99a1b", "warning": "#e07a2f", "danger": "#c83e3e"}


def _render_session_list(entries: list[SessionEntry], selected_key: str | None) -> str | None:
    """사이드바 세션 리스트: 필터, 정렬, 세션별 위험 dot과 관찰 선택.

    dot 색은 각 세션의 현재 수신 시점(pos) 위험 등급 기준이며,
    경고 및 위험 세션은 붉은 pulse로 강조해 관제 화면에서 바로 골라낼 수 있게 한다.
    st.sidebar 컨텍스트 안에서 호출된다.
    """
    st.markdown(
        """
        <div class="sidebar-section-heading">산행 세션</div>
        <div class="sidebar-section-caption">세션별 현재 수신 시점의 위험 등급<br/>목록에서 사용자를 누르면 해당 세션으로 전환</div>
        """,
        unsafe_allow_html=True,
    )

    if not entries:
        st.markdown(
            '<div class="sidebar-section-caption">표시할 세션이 없습니다. '
            'Input 산출물이 연결되면 목록이 채워집니다.</div>',
            unsafe_allow_html=True,
        )
        return None

    snapshots: list[tuple[SessionEntry, dict]] = []
    for entry in entries:
        # 벽시계 모드: 각 세션의 현재 위치는 snapshot 내부에서 시계 기준으로 계산한다
        snapshots.append((entry, session_snapshot(entry)))

    age_options = sorted({snap["age_group"] for _, snap in snapshots})
    grade_filter = st.multiselect("등급 필터", GRADE_ORDER, default=[], key="monitor_grade_filter",
                                  placeholder="전체 등급")
    age_filter = st.multiselect("연령대 필터", age_options, default=[], key="monitor_age_filter",
                                placeholder="전체 연령대")
    sort_mode = st.selectbox(
        "정렬 기준",
        ["위험 등급순", "최근 수신순"],
        index=0,
        key="monitor_sort_mode",
    )

    visible = [
        (entry, snap)
        for entry, snap in snapshots
        if (not grade_filter or snap["grade"] in grade_filter)
        and (not age_filter or snap["age_group"] in age_filter)
    ]

    # 대규모 학습셋 대응: 등급별 랜덤 고정 표본 (roster)
    #  - 표본 창(ROSTER_REFRESH_TICKS) 시작 시점 등급으로 등급별 5개씩 확정,
    #    창이 유지되는 동안 목록 구성원 고정 (등급 dot만 실시간 변동)
    #    → 무관한 세션이 갑자기 등장하거나 사라지는 churn 없음
    #  - 순번이 md5 기반이라 리로드, 서버 재시작 후에도 같은 창에서는 같은 표본
    #  - 등급 필터 사용 시에는 현재 등급 기준 조회 (명시적 조회 의도 존중)
    #  - 세션 목록은 사용자당 대표 세션 1개(one_per_person)라 id 중복 없음
    #  - 관찰 중인 세션은 표본에서 빠져도 항상 목록에 유지
    anchor = _anchor_tick()
    sampled: list[tuple[SessionEntry, dict]]
    is_db_list = bool(visible) and all(entry.is_db for entry, _ in visible)
    if is_db_list:
        # 실 DB(라이브) 목록: 이미 사람당 대표 세션 1개로 축약된 상태이므로
        # 등급별 표본 추출(5개 제한)을 생략하고 전원 표시
        sampled = list(visible)
    elif not grade_filter:
        age_sig = tuple(sorted(age_filter))
        # 모드 전환(시연/실시간) 등으로 세션 구성이 바뀌면 표본 재생성
        entries_sig = tuple(sorted(pair[0].key for pair in visible))
        cache = st.session_state.get("monitor_list_roster")
        if (
            not cache
            or cache.get("anchor") != anchor
            or cache.get("age_sig") != age_sig
            or cache.get("entries_sig") != entries_sig
        ):
            cache = {
                "anchor": anchor,
                "age_sig": age_sig,
                "entries_sig": entries_sig,
                "keys": _grade_roster(visible, anchor),
            }
            st.session_state["monitor_list_roster"] = cache
        roster_keys = set(cache["keys"])
        sampled = [pair for pair in visible if pair[0].key in roster_keys]
    else:
        by_grade: dict[str, list[tuple[SessionEntry, dict]]] = {}
        for pair in visible:
            by_grade.setdefault(pair[1]["grade"], []).append(pair)
        sampled = []
        for pairs in by_grade.values():
            pairs.sort(key=lambda pair: _stable_rank(pair[0].key, anchor))
            sampled.extend(pairs[:GRADE_SAMPLE_LIMIT])
        # 등급 필터를 걸어도 총원 상한은 같게 유지
        sampled.sort(key=lambda pair: _stable_rank(pair[0].key, anchor))
        sampled = sampled[:LIST_SAMPLE_LIMIT]
    # 고정 표시 세션은 표본에서 빠져도 항상 추가
    for pair in visible:
        if pair[0].session_id in PINNED_SESSION_IDS and all(
            entry.key != pair[0].key for entry, _ in sampled
        ):
            sampled.append(pair)
    if selected_key and all(entry.key != selected_key for entry, _ in sampled):
        sampled += [pair for pair in visible if pair[0].key == selected_key]
    # 고정 표시와 관찰 중인 세션을 더한 뒤에도 총원 상한을 지킴
    #   (그 둘은 남기고 나머지를 뒤에서부터 덜어냄)
    if not is_db_list and len(sampled) > LIST_SAMPLE_LIMIT:
        keep_keys = {
            entry.key for entry, _ in sampled
            if entry.session_id in PINNED_SESSION_IDS or entry.key == selected_key
        }
        keep = [pair for pair in sampled if pair[0].key in keep_keys]
        rest = [pair for pair in sampled if pair[0].key not in keep_keys]
        sampled = (keep + rest)[:max(LIST_SAMPLE_LIMIT, len(keep))]
    visible = sampled

    # 정렬: session_id 오름차순을 기본 고정키로 두고 선택 기준을 위에 덮는다.
    # 위험도 수치 정렬은 매 틱 값이 바뀌어 행 순서가 흔들리므로 미사용
    visible.sort(key=lambda pair: _natural_key(pair[0].session_id))
    if sort_mode == "최근 수신순":
        # 진행 중(산행 중) 세션 우선, 그다음 최종 수신 최신순.
        # 최종 수신 시각이 없는 세션(시연 CSV 등)은 뒤로 보낸다
        def _recency_key(pair):
            snap = pair[1]
            last_ts = snap.get("last_ts")
            stamp = pd.Timestamp.min
            if last_ts is not None:
                try:
                    parsed = pd.to_datetime(last_ts)
                    stamp = parsed.tz_convert(None) if parsed.tzinfo is not None else parsed
                except Exception:
                    stamp = pd.Timestamp.min
            return (bool(snap.get("live")), stamp)

        visible.sort(key=_recency_key, reverse=True)
    else:
        grade_rank = {grade: i for i, grade in enumerate(GRADE_ORDER)}
        visible.sort(key=lambda pair: grade_rank.get(pair[1]["grade"], -1), reverse=True)

    if not visible:
        st.markdown(
            '<div class="sidebar-section-caption">필터 조건에 맞는 세션이 없습니다.</div>',
            unsafe_allow_html=True,
        )
        return selected_key
    
    visible_keys = {entry.key for entry, _ in visible}
    if selected_key not in visible_keys:
        selected_key = visible[0][0].key

    with st.expander(f"사용자 목록 ({len(visible)})", expanded=True):
        rows: list[str] = []
        for entry, snap in visible:
            dot_class = GRADE_DOT_CLASS.get(snap["grade"], "normal")
            # 인라인 스타일로 크기와 색을 보장한다 (CSS 로드 전에도 dot이 보이도록).
            # pulse 애니메이션은 layout.py의 클래스 CSS가 담당한다.
            dot_color = GRADE_DOT_COLOR.get(dot_class, "#1f7a5a")
            dot_html = (
                f'<span class="monitor-session-dot {dot_class}" '
                f'style="display:inline-block; flex:0 0 auto; width:10px; height:10px; '
                f'border-radius:999px; background:{dot_color}; margin-right:9px;"></span>'
            )
            shown_id = entry.session_id if len(entry.session_id) <= 16 else entry.session_id[:15] + "…"
            id_html = (
                f'<span class="monitor-session-id" title="{safe_html(entry.session_id)}">'
                f'{safe_html(shown_id)}</span>'
            )
            # 산행 중 배지: 실 DB 세션 중 최근 수신이 판정 창 이내인 세션에만 표시
            live_html = ""
            if snap.get("live"):
                live_html = (
                    '<span style="display:inline-block; flex:0 0 auto; margin-left:8px; '
                    'padding:2px 8px; border-radius:999px; background:#e8f1fd; '
                    'border:1px solid #c3d9f5; color:#1d5cb5; font-size:.74rem; '
                    'font-weight:800; white-space:nowrap;">산행 중</span>'
                )
            if entry.key == selected_key:
                # 관찰 중 배지: CSS 미적용 환경에서도 보이도록 인라인 스타일로 처리
                badge_html = (
                    '<span class="monitor-session-badge" '
                    'style="display:inline-block; flex:0 0 auto; margin-left:8px; padding:2px 8px; '
                    'border-radius:999px; background:#eaf8f0; border:1px solid #c7ead5; '
                    'color:#16734f; font-size:.74rem; font-weight:800; white-space:nowrap;">관찰 중</span>'
                )
                rows.append(
                    '<div class="monitor-session-item selected" '
                    f'style="display:flex; align-items:center; padding:6px 2px;">{dot_html}{id_html}{live_html}{badge_html}</div>'
                )
            else:
                href = f"?page=monitor&session={quote(entry.key)}"
                # 실시간 세션 링크는 리로드 후에도 라이브 모드가 유지되게 URL에 표시
                if entry.is_db:
                    href += "&source=live"
                frozen = st.session_state.get(PAUSED_TICK_KEY)
                if frozen is not None:
                    href += f"&tick={int(frozen)}"
                rows.append(
                    f'<a class="monitor-session-item" href="{href}" target="_self" '
                    f'style="display:flex; align-items:center; padding:6px 2px;">{dot_html}{id_html}{live_html}</a>'
                )
        st.markdown(
            '<div class="monitor-session-list" style="margin-bottom:6px;">' + "".join(rows) + "</div>",
            unsafe_allow_html=True,
        )
    return selected_key