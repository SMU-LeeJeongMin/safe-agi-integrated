# DTO-6 [4] What-If Simulating Panel
# 프로필 값을 바꿨을 때 추천 순위가 어떻게 달라지는지 좌우로 대비 표기

from __future__ import annotations

from html import escape
import streamlit as st

from components.panel_kit import render_panel_banner
from dto6 import profile, spec

# ── [4] What-If Simulating Panel ──────────────────────────

# (라벨, 단위, (하한, 상한), step, 프로필 필드, 표기 형식)
# 라벨은 시나리오 [4]처럼 한 줄에 들어가는 길이로 유지
WHATIF_METRICS = [
    ("소화 부하", "km", (5.0, 35.0), 0.5, "load_capacity_km", "{:.1f}"),
    ("선호 난이도", "", (1.0, 5.0), 0.5, "pref_difficulty", "{:.1f}"),
    ("허용 경사", "도", (8.0, 40.0), 1.0, "slope_tolerance", "{:.0f}"),
    ("산행 시간", "분", (90.0, 480.0), 10.0, "available_min", "{:.0f}"),
    ("1km당 소요", "분", (7.0, 22.0), 0.5, "minutes_per_load_km", "{:.1f}"),
]

# 좌우 대비 열 비율. 시나리오 [4]와 같은 구도이며 라벨이 한글 두 단어라 라벨 열만 넓힘
WHATIF_HEAD_COLS = [0.42, 1.33, 0.12, 0.42, 1.33]
WHATIF_ROW_COLS = [0.42, 0.99, 0.34, 0.12, 0.42, 0.99, 0.34]


def _pct(value: float, low: float, high: float) -> float:
    if high <= low:
        return 0.0
    return max(0.0, min(1.0, (value - low) / (high - low))) * 100


def _course_status_line(label_prefix: str, course: dict) -> str:
    """시나리오 [4] 상태 줄과 동일 규격 (chip 표기)"""
    return (
        '<div class="whatif-side-status">'
        f'{escape(label_prefix)} <span class="whatif-chip">{course["score"]:.2f}</span>'
        f'&nbsp;1위 코스 <span class="whatif-chip" style="color:#16734f; background:#ddeee6;">'
        f'{escape(course["name"])}</span>'
        '</div>'
    )


def render_whatif_panel(courses: list[dict], base_user: profile.UserProfile,
                        popular_low: float, popular_high: float) -> None:
    render_panel_banner(
        4,
        "What-If Simulating Panel",
        "개인 프로필 값을 바꿨을 때 추천 순위와 적합도가 어떻게 달라지는지 확인하는 panel",
    )

    prefix = f"whatif_DTO6_{base_user.key}"
    for _label, _unit, bounds, _step, field, _fmt in WHATIF_METRICS:
        current = float(getattr(base_user, field))
        st.session_state.setdefault(f"{prefix}::{field}", min(max(current, bounds[0]), bounds[1]))
    changed = {field: float(st.session_state[f"{prefix}::{field}"])
               for _l, _u, _b, _s, field, _f in WHATIF_METRICS}

    adjusted_user = profile.adjusted(
        base_user,
        load_capacity_km=changed["load_capacity_km"],
        pref_difficulty=changed["pref_difficulty"],
        slope_tolerance=changed["slope_tolerance"],
        available_min=int(changed["available_min"]),
        minutes_per_load_km=changed["minutes_per_load_km"],
    )
    base_scored = spec.rank_courses(courses, base_user, popular_low, popular_high)
    adjusted_scored = spec.rank_courses(courses, adjusted_user, popular_low, popular_high)

    _hlab_l, head_l, _hgap, _hlab_r, head_r = st.columns(
        WHATIF_HEAD_COLS, vertical_alignment="top"
    )
    with head_l:
        st.markdown('<div class="whatif-side-title">현재 프로필</div>', unsafe_allow_html=True)
        st.markdown(_course_status_line("최고 적합도", base_scored[0]), unsafe_allow_html=True)
    with head_r:
        st.markdown('<div class="whatif-side-title">시뮬레이션 프로필</div>', unsafe_allow_html=True)
        st.markdown(_course_status_line("최고 적합도", adjusted_scored[0]), unsafe_allow_html=True)

    # 오른쪽 슬라이더 게이지 시각 주입 (시나리오 [4]와 동일한 채움 방식)
    gauge_styles = []
    for _label, _unit, bounds, _step, field, _fmt in WHATIF_METRICS:
        pct = _pct(changed[field], bounds[0], bounds[1])
        gauge_styles.append(
            f'.st-key-wfbar_DTO6_{field} div[data-baseweb="slider"] > div:first-child::before {{'
            'content:""; position:absolute; left:2px; right:2px; top:calc(50% + 10px);'
            'transform:translateY(-50%); height:26px; border-radius:999px; z-index:0;'
            f'background: linear-gradient(to right, #c9d4bb 0 {pct:.1f}%, #ecefe2 {pct:.1f}% 100%);'
            '}'
        )
    st.markdown("<style>" + "".join(gauge_styles) + "</style>", unsafe_allow_html=True)

    for label, unit, bounds, step, field, fmt in WHATIF_METRICS:
        current = min(max(float(getattr(base_user, field)), bounds[0]), bounds[1])
        new_value = changed[field]
        current_pct = _pct(current, bounds[0], bounds[1])
        unit_suffix = f" {unit}" if unit else ""

        lab_l, bar_l, v_l, _gap, lab_r, bar_r, v_r = st.columns(
            WHATIF_ROW_COLS, vertical_alignment="center"
        )
        with lab_l:
            st.markdown(f'<div class="whatif-metric-label gray">{escape(label)}</div>', unsafe_allow_html=True)
        with bar_l:
            st.markdown(
                (
                    '<div class="whatif-track gray">'
                    f'<div class="whatif-fill gray" style="width:{current_pct:.1f}%;"></div>'
                    '</div>'
                ),
                unsafe_allow_html=True,
            )
        with v_l:
            st.markdown(
                f'<div class="whatif-bar-value">{fmt.format(current)}{unit_suffix}</div>',
                unsafe_allow_html=True,
            )
        with lab_r:
            st.markdown(f'<div class="whatif-metric-label">{escape(label)}</div>', unsafe_allow_html=True)
        with bar_r:
            with st.container(key=f"wfbar_DTO6_{field}"):
                st.slider(
                    label,
                    min_value=bounds[0],
                    max_value=bounds[1],
                    step=step,
                    key=f"{prefix}::{field}",
                    label_visibility="collapsed",
                )
        with v_r:
            st.markdown(
                f'<div class="whatif-bar-value">{fmt.format(new_value)}{unit_suffix}</div>',
                unsafe_allow_html=True,
            )
