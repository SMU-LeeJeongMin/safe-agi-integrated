# [2] Feature Engineering Panel
# DTO-1 기반 입력값이 모델 입력 feature로 어떻게 변환되었는지 

import html

import pandas as pd
import plotly.express as px
import streamlit as st
from html import escape

from components.panel_kit import feature_card, style_feature_fig, render_panel_banner, render_subsection
from utils.time_utils import to_kst_timestamp
from utils.explanation import build_feature_calculations, get_nested


# 대표 feature는 기여도 그래프의 축과 동일한 항목, 동일한 순서로 표시
KEY_FEATURES = ["hr_ratio_maxhr", "spo2_drop", "hr_z_norm"]


FEATURE_HELP = {
    "hr_ratio_maxhr": {
        "title": "현재 심박 부담도",
        "desc": "기준 최대심박수 대비 현재 평균 심박수의 부담 정도",
        "formula": "평균 심박수 ÷ 기준 최대심박수(연령대별, 미등록 시 성인 전체)",
    },
    "spo2_drop": {
        "title": "산소포화도 저하",
        "desc": "기준 산소포화도 대비 저하 폭을 0~1로 정규화한 값",
        "formula": "(기준 SpO2 − 현재 SpO2) ÷ 저하 범위",
    },
    "hr_z_norm": {
        "title": "개인 기준 편차 정규화",
        "desc": "개인 기준 심박 대비 상승 정도(표준화 점수)를 0~1로 정규화한 값",
        "formula": "개인 심박 편차(z) ÷ 기준 편차 상한",
    },
}


def _feature_title(feature: str) -> str:
    return FEATURE_HELP.get(feature, {}).get("title", feature)


def _feature_desc(feature: str) -> str:
    return FEATURE_HELP.get(feature, {}).get("desc", "")



def _feature_summary(feature: str, item: dict[str, str]) -> str:
    formula = FEATURE_HELP.get(feature, {}).get("formula", item.get("계산 과정", "-"))
    return feature_card(
        field=feature,
        title=_feature_title(feature),
        value=item.get("값", "-"),
        tooltip=_feature_desc(feature),
        box_label="공식",
        box_text=formula,
    )




def _render_feature_bands(calc_by_feature: dict[str, dict]) -> None:
    """대표 feature 4개를 feature명 헤더 카드 + 본문 카드 구성으로 렌더링한다.

    본문 카드 안: 제목(i 툴팁), 값, 공식, 현재 시점 실제 값이 대입된 계산.
    """
    cols_html: list[str] = []
    for feature in KEY_FEATURES:
        item = calc_by_feature.get(feature)
        if not item:
            continue
        title = _feature_title(feature)
        desc = _feature_desc(feature)
        formula = FEATURE_HELP.get(feature, {}).get("formula", item.get("계산 과정", "-"))
        value = item.get("값", "-")
        calc = item.get("계산 과정", "-")
        tooltip_html = (
            '<span class="dto1-tooltip" aria-label="설명 보기">i'
            f'<span class="dto1-tooltip-text">{escape(desc)}</span>'
            '</span>'
            if desc
            else ""
        )
        cols_html.append(
            '<div class="feat2-col">'
            f'<div class="feat2-head">{escape(feature)}</div>'
            '<div class="feat2-body">'
            f'<div class="feat2-sub">{escape(title)}{tooltip_html}</div>'
            f'<div class="feat2-text">{escape(str(value))}</div>'
            '<div class="feat2-sub">공식</div>'
            f'<div class="feat2-text">{escape(formula)}</div>'
            '<div class="feat2-sub">현재 시점 계산</div>'
            # 미산출 항목은 "식 = 값" 형태 대신 사유 문구만 표기
            f'<div class="feat2-text">{escape(calc) if str(calc).startswith("미산출") else f"{escape(calc)} = {escape(str(value))}"}</div>'
            '</div>'
            '</div>'
        )
    st.markdown(f'<div class="feat2-grid">{"".join(cols_html)}</div>', unsafe_allow_html=True)


def _load_max_hr_table() -> dict:
    """연령대별 기준 최대심박 표 — Input/F1 baseline_reference 단일 출처 추종."""
    try:
        import sys
        from pathlib import Path

        features_dir = Path(__file__).resolve().parents[3] / "Input" / "F1" / "features"
        if str(features_dir) not in sys.path:
            sys.path.insert(0, str(features_dir))
        import baseline_reference

        return dict(baseline_reference.MAX_HR)
    except Exception:
        return {"30s": 184, "60s": 163}  # Tanaka 폴백


def _build_f1_story(row: pd.Series) -> dict:
    """[2] 하단 설명 카드 내용 — F1 확정 공식(e1 분해)과 개인 기준 심박으로 생성."""
    from scenarios.f1.model_explanation_panel import _score_components
    from utils.explanation import HR_OVERLOAD_RATIO, ref_hr_baseline, risk_label_from_score
    from scenarios.scenario_kit import story_shares
    from core import trainset
    from utils.explanation import to_float as _to_float

    comp = _score_components(row)
    rep = max(comp["e1_calc"], comp["e2_calc"])
    _level, label = risk_label_from_score(rep)
    baseline = ref_hr_baseline(row)
    hr = _to_float(row.get("hr_mean_bpm"))
    ratio = _to_float(row.get("hr_ratio_maxhr"))
    pct = ratio * 100
    cumulative = _to_float(row.get("cumulative_min"))
    age_text = trainset.display_age_group(row.get("age")) or str(row.get("age_group") or "해당 연령대")
    max_hr_table = _load_max_hr_table()
    # 비교 연령대: 사용자와 다른 연령대를 골라야 비교 문장이 의미가 있음
    #   (50세 미만이면 60대, 이상이면 30대와 비교)
    age_value = _to_float(row.get("age"), default=None)
    if age_value is not None and age_value < 50:
        compare_label, compare_max = "60대", float(max_hr_table.get("60s", 163))
    else:
        compare_label, compare_max = "30대", float(max_hr_table.get("30s", 184))
    minute = _to_float(row.get("minute_idx"), default=None)

    shares = story_shares([
        ("hr_ratio_maxhr", 0.5, comp["hr_ratio"]),
        ("spo2_drop", 0.3, comp["spo2_drop"]),
        ("hr_z_norm", 0.2, comp["hr_z_norm"]),
    ])
    top_name, top_share = max(shares, key=lambda item: item[1])
    return {
        "headline": f'지금 심장은 개인 한계의 <span class="story-hl">{pct:.0f}%</span> 세기',
        "items": [
            (f'현재 심박수 <b>{hr:.0f} bpm</b>은 {age_text} 기준 최대심박수 {baseline["max_hr"]:.0f} bpm의 {pct:.0f}% 수준', False),
            (f'심박 과부하 기준(최대심박수의 {HR_OVERLOAD_RATIO * 100:.0f}%)을 {"넘은 상태" if ratio >= HR_OVERLOAD_RATIO else "넘지 않은 상태"}, 산행 시작 후 <b>{cumulative:.0f}분</b> 경과', False),
            (f'같은 심박수 {hr:.0f} bpm이라도 {compare_label}(최대심박수 {compare_max:.0f} bpm)에게는 {hr / compare_max * 100:.0f}% 수준이므로, 절대값이 아닌 <b>개인 기준 대비 비율</b>로 판단', True),
        ],
        "shares": shares,
        "score_name": "위험 점수",
        "conclusion": f'가장 큰 몫은 {top_name}({top_share * 100:.0f}%) → 위험 점수 <b>{rep:.4f}</b>',
        "extra": '심박 과부하 5분 지속 여부, 산소포화도 등급, 90분 휴식 주기는 피로 상태 판정에 따로 반영',
        "badge": f"규칙 기준, {minute:.0f}분차" if minute is not None else "규칙 기준",
        "label": label,
    }


def render_feature_engineering_panel(
    row: pd.Series,
    features: pd.DataFrame,
    dto5_sequence: list[dict],
) -> None:
    render_panel_banner(2, "Feature Engineering Panel", '들어온 값을 "위험 지점까지 31 m", "평소보다 심박 20% 높음"처럼 바로 판단할 수 있는 숫자로 바꾸는 단계')

    calc_rows = build_feature_calculations(row)
    calc_by_feature = {item["feature"]: item for item in calc_rows}
    # 기여도 그래프 축(spo2_drop, hr_z_norm)에 해당하는 계산 항목 보강
    # (e1 공식의 정규화 항 — model/f1_model.py와 동일한 계산)
    from Model.f1_model import SPO2_FLOOR_RANGE, SPO2_REF, Z_BASE, Z_MAX
    from utils.explanation import to_float as _to_float

    _clip01 = lambda x: max(0.0, min(1.0, float(x)))  # noqa: E731 - 짧은 정규화 헬퍼
    _spo2 = _to_float(row.get("spo2_min_pct"))
    _spo2_drop = _clip01((SPO2_REF - _spo2) / SPO2_FLOOR_RANGE) if _spo2 else 0.0
    _z = _to_float(row.get("hr_z_personal"))
    # 11차 확정(안 2) — 기준점 위 초과분 (f1_model과 동일식)
    _hr_z_norm = _clip01((_z - Z_BASE) / (Z_MAX - Z_BASE))
    calc_by_feature["spo2_drop"] = {
        "feature": "spo2_drop",
        "값": f"{_spo2_drop:.3f}",
        "계산 과정": (
            f"({SPO2_REF:.0f} − {_spo2:.1f}) ÷ {SPO2_FLOOR_RANGE:.0f}"
            if _spo2
            else "미산출 (SpO2 미수집)"
        ),
    }
    calc_by_feature["hr_z_norm"] = {
        "feature": "hr_z_norm",
        "값": f"{_hr_z_norm:.3f}",
        "계산 과정": f"({_z:.2f} − {Z_BASE:.2f}) ÷ {Z_MAX - Z_BASE:.2f}",
    }

    render_subsection("F1 시나리오에 사용되는 대표 Feature", first=True)
    st.markdown(
        '<div class="panel-description">F1은 "이 사람이 평소보다 힘들어하는가"를 판단합니다. '
        '그래서 심박 절대값이 아니라 개인 기준 대비 비율(ratio, z)로 변환합니다.</div>',
        unsafe_allow_html=True,
    )
    _render_feature_bands(calc_by_feature)

    # 설명 카드 — 기여도와 측정값과 판단 기준 (전체 테이블보다 위)
    from scenarios.scenario_kit import render_story_card

    story = _build_f1_story(row)
    tone_index = {"정상": 0, "주의": 1, "경고": 2, "위험": 3}.get(str(story.get("label")), 0)
    render_story_card(story, story.get("label", "-"), tone_index)

    st.markdown('<div class="feature-table-gap"></div>', unsafe_allow_html=True)
    with st.expander("전체 feature table 보기"):
        st.dataframe(features, use_container_width=True)


def render_time_series_section(
    row: pd.Series,
    features: pd.DataFrame,
    dto5_sequence: list[dict],
) -> None:
    """시간 흐름 그래프 섹션. [1] DTO-1 Input Panel에서 호출한다."""
    render_subsection("시간별 데이터 흐름 그래프")

    # 신호 시계열은 features 전체를 기준으로 그린다.
    # 정답 라벨(dto5)이 일부 세션에 없어도 (예: 윈도우 샘플 미커버 세션)
    # 심박수, SpO2 등 신호 탭은 정상 표시되고 위험도만 빈 상태가 된다.
    n = len(features)
    graph_df = features.iloc[:n].copy()
    # 시간축: 실측 산출물은 ts(UTC -> KST), 학습셋은 원본 minute_idx(산행 경과 분)를 그대로 쓴다.
    has_ts = "ts" in graph_df.columns
    if has_ts:
        graph_df["ts_kst"] = [to_kst_timestamp(x) for x in graph_df["ts"]]
        x_axis_label = "한국시간"
    else:
        graph_df["ts_kst"] = (
            graph_df["minute_idx"] if "minute_idx" in graph_df.columns else pd.Series(range(n))
        )
        x_axis_label = "산행 경과(분)"

    label_n = min(n, len(dto5_sequence))
    graph_df["risk_representative"] = [
        get_nested(x, ["risk", "representative"], 0)
        for x in dto5_sequence[:label_n]
    ] + [None] * (n - label_n)

    graph_df["fatigue_state"] = [
        get_nested(x, ["fatigue", "state"], "없음")
        for x in dto5_sequence[:label_n]
    ] + [None] * (n - label_n)

    if has_ts:
        selected_ts = to_kst_timestamp(row.get("ts"))
        format_kst_text = selected_ts.strftime("%Y-%m-%d %H:%M") + " KST" if selected_ts is not None else ""
        axis_title = f"현재 시점: {format_kst_text}" if selected_ts is not None else x_axis_label
    else:
        minute = row.get("minute_idx")
        selected_ts = None if minute is None or pd.isna(minute) else int(minute)
        axis_title = f"현재 시점: {selected_ts}분차" if selected_ts is not None else x_axis_label

    # 현재 시점 표시 색: [1] 말풍선의 연한 초록과 통일
    SELECTED_LINE_COLOR = "#a3b285"

    def add_selected_line(fig):
        if selected_ts is not None:
            fig.add_vline(x=selected_ts, line_dash="dash", line_color=SELECTED_LINE_COLOR)
        fig.update_xaxes(
            title_text=axis_title,
            title_font=dict(color=SELECTED_LINE_COLOR),
        )
        return style_feature_fig(fig)

    tab1, tab2, tab3, tab4 = st.tabs(["심박수", "SpO2", "위험도", "걸음/속도"])

    with tab1:
        fig_hr = px.line(
            graph_df,
            x="ts_kst",
            y="hr_mean_bpm",
            title="시간별 평균 심박수 변화",
            labels={"ts_kst": x_axis_label, "hr_mean_bpm": "평균 심박수(bpm)"},
        )
        st.plotly_chart(add_selected_line(fig_hr), use_container_width=True)

    with tab2:
        fig_spo2 = px.line(
            graph_df,
            x="ts_kst",
            y="spo2_min_pct",
            title="시간별 SpO2 변화",
            labels={"ts_kst": x_axis_label, "spo2_min_pct": "SpO2(%)"},
        )
        st.plotly_chart(add_selected_line(fig_spo2), use_container_width=True)

    with tab3:
        fig_risk = px.line(
            graph_df,
            x="ts_kst",
            y="risk_representative",
            title="시간별 대표 위험도 변화",
            labels={"ts_kst": x_axis_label, "risk_representative": "대표 위험도"},
        )
        st.plotly_chart(add_selected_line(fig_risk), use_container_width=True)

    with tab4:
        col_a, col_b = st.columns(2)

        with col_a:
            fig_steps = px.line(
                graph_df,
                x="ts_kst",
                y="steps_1min",
                title="시간별 최근 1분 걸음 수",
                labels={"ts_kst": x_axis_label, "steps_1min": "걸음 수"},
            )
            st.plotly_chart(add_selected_line(fig_steps), use_container_width=True)

        with col_b:
            fig_speed = px.line(
                graph_df,
                x="ts_kst",
                y="speed_mean_mpm",
                title="시간별 평균 속도",
                labels={"ts_kst": x_axis_label, "speed_mean_mpm": "속도(m/min)"},
            )
            st.plotly_chart(add_selected_line(fig_speed), use_container_width=True)