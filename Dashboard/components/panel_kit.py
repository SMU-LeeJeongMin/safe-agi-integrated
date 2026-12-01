# 패널 공용 골격
# 시나리오마다 반복되는 카드, 헤더, 저장 결과 표시 골격을 한곳에 모음
# 새 시나리오 페이지는 이 골격 함수를 호출하고 내용(문구, 값)만 넣으면 되고,
# 디자인 변경은 이 파일과 layout.py의 CSS만 수정하면 모든 시나리오에 함께 반영

from __future__ import annotations

import html
import json
from typing import Any

import pandas as pd
import streamlit as st
from pathlib import Path

from utils.explanation import to_float


def _safe(text: object) -> str:
    return html.escape("" if text is None else str(text))


# 카드 골격
def metric_card(label: str, value: Any, description: str, card_class: str = "model-metric-card") -> str:
    """라벨, 큰 값, 설명 한 줄로 구성된 지표 카드 HTML을 반환한다."""
    return (
        f'<div class="safe-card soft {card_class}">'
        '<div class="dto1-label-row">'
        f'<span class="dto1-label">{_safe(label)}</span>'
        '</div>'
        f'<div class="dto1-value model-metric-value">{_safe(value)}</div>'
        f'<div class="model-metric-desc">{_safe(description)}</div>'
        '</div>'
    )


def formula_line(label: str, text: Any) -> str:
    """카드 하단의 '라벨: 내용' 한 줄 HTML을 반환한다."""
    text_html = _safe(text).replace("\n", "<br />")
    return (
        '<div class="model-formula-line">'
        f'<span class="model-formula-label">{_safe(label)}</span>'
        f'<span class="model-formula-text">{text_html}</span>'
        '</div>'
    )


def step_card(title: str, summary: str, value: Any, rows: list[tuple[str, Any]]) -> str:
    """[3] 모델 계산 단계에서 쓰는 Step 카드 HTML을 반환한다.

    [2] feature 카드(feat2)와 동일한 규격: 연초록 머리글 + 연초록 본문,
    본문은 회색 라벨(feat2-sub)과 진한 값(feat2-text)의 반복 구성
    """
    rows_html = "".join(
        f'<div class="feat2-sub">{_safe(label)}</div>'
        f'<div class="feat2-text">{_safe(text).replace(chr(10), "<br />")}</div>'
        for label, text in rows
    )
    return (
        '<div class="feat2-col model-step-card">'
        f'<div class="feat2-head">{_safe(title)}</div>'
        '<div class="feat2-body">'
        f'<div class="feat2-sub">{_safe(summary)}</div>'
        f'<div class="feat2-text">{_safe(value)}</div>'
        f'{rows_html}'
        '</div>'
        '</div>'
    )


# 시나리오 대시보드 상단 헤더 골격
def render_scenario_header(eyebrow: str, title: str, summary_html: str, notice_html: str | None = None) -> None:
    """eyebrow, 제목, 배너 안 요약 문구, (선택) 안내 박스를 렌더링한다.

    summary_html과 notice_html은 <br/> 등을 포함할 수 있어 이스케이프하지 않는다.
    호출하는 쪽에서 신뢰할 수 있는 문자열만 넘겨야 한다.
    """
    # 초록 배너(제목)와 배너 안 요약 문구 (panel 배너처럼 제목 밑에 설명)
    st.markdown(
        (
            '<div class="scenario-hero">'
            f'<div class="scenario-hero-eyebrow">{_safe(eyebrow)}</div>'
            f'<h1 class="scenario-hero-title">{_safe(title)}</h1>'
            f'<div class="scenario-hero-sub">{summary_html}</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )

    if notice_html:
        st.markdown(
            (
                '<div style="height:22px;"></div>'
                '<div style="background:#eef1e8; border-radius:10px; padding:18px 20px;'
                ' color:#33402c; line-height:1.65; font-size:1rem;">'
                f'{notice_html}'
                '</div>'
            ),
            unsafe_allow_html=True,
        )


# [7] 저장 결과 표시 골격
def render_saved_records(
    saved_df: pd.DataFrame,
    summary_columns: list[str],
    file_prefix: str,
    records: list[dict] | None = None,
    source_caption: str | None = None,
) -> None:
    """저장된 InferenceResult 요약 표, 전체 컬럼 expander, 다운로드 expander를 렌더링한다.

    records를 넘기면 JSON 다운로드 버튼도 함께 표시한다.
    source_caption은 saved_df에 source 컬럼이 두 종류 이상일 때만 표시한다.
    """
    st.markdown("#### 저장된 InferenceResult 요약")
    existing = [column for column in summary_columns if column in saved_df.columns]
    st.dataframe(saved_df[existing], use_container_width=True, hide_index=True)

    if source_caption and "source" in saved_df.columns and saved_df["source"].nunique() > 1:
        st.caption(source_caption)

    with st.expander("전체 저장 컬럼 보기"):
        st.dataframe(saved_df, use_container_width=True, hide_index=True)

    with st.expander("결과 다운로드"):
        st.download_button(
            label=f"{file_prefix}.csv 다운로드",
            data=saved_df.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"{file_prefix}.csv",
            mime="text/csv",
        )
        if records is not None:
            st.download_button(
                label=f"{file_prefix}.json 다운로드",
                data=json.dumps(records, ensure_ascii=False, indent=2),
                file_name=f"{file_prefix}.json",
                mime="application/json",
            )


# 패널 헤더와 [1] Input 골격
def render_panel_banner(number: int, title: str, description: str) -> None:
    """번호 + 사선 초록 배너형 패널 제목. 제목은 크게, 설명은 작게 배너 안에 표시한다."""
    st.markdown(
        (
            '<div class="panel-banner">'
            f'<div class="panel-banner-num">{number:02d}</div>'
            '<div class="panel-banner-body">'
            f'<div class="panel-banner-title">{_safe(title)}</div>'
            f'<div class="panel-banner-desc">{_safe(description)}</div>'
            '</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


def render_subsection(title: str, tooltip: str | None = None, first: bool = False) -> None:
    """panel 내부 소제목. 제목 배너와 같은 사다리꼴 모티프의 얇은 리본을
    글씨 아래에 깐다. tooltip이 있으면 제목 오른쪽에 (i) 아이콘으로 표시한다."""
    indent_class = " first" if first else ""  # 배너 직후 첫 소제목은 위 여백 제거
    tooltip_html = ""
    if tooltip:
        tooltip_html = (
            '<span class="dto1-tooltip" aria-label="설명 보기" style="margin-left:8px;">i'
            f'<span class="dto1-tooltip-text">{_safe(tooltip)}</span>'
            '</span>'
        )
    st.markdown(
        f'<div class="panel-subsection{indent_class}"><span>{_safe(title)}</span>{tooltip_html}</div>',
        unsafe_allow_html=True,
    )


def render_soft_notice(text: str) -> None:
    """연한 초록 안내 박스. 파란 st.info 대체용 공통 디자인."""
    st.markdown(
        (
            '<div class="soft-notice">'
            f'{_safe(text)}'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


def render_panel_header(title: str, description: str) -> None:
    """패널 제목(st.header)과 회색 설명 한 줄을 렌더링한다."""
    st.header(title)
    st.markdown(
        f'<div class="panel-description">{description}</div>',
        unsafe_allow_html=True,
    )


def metric_block(label: str, value: Any, note: str | None = None, nowrap: bool = False) -> str:
    """[1] Input 카드 내부의 '라벨 + 값(+ 물음표 툴팁)' 한 블록 HTML을 반환한다.

    nowrap=True면 툴팁 문구를 줄바꿈 없이 한 줄로 표시한다."""
    nowrap_class = " dto1-tooltip-nowrap" if nowrap else ""
    tooltip_html = (
        f'<span class="dto1-tooltip{nowrap_class}" aria-label="설명 보기">i'
        f'<span class="dto1-tooltip-text">{_safe(note)}</span>'
        '</span>'
        if note
        else ""
    )
    return (
        '<div class="dto1-metric-block">'
        '<div class="dto1-label-row">'
        f'<span class="dto1-label">{_safe(label)}</span>'
        f'{tooltip_html}'
        '</div>'
        f'<div class="dto1-value">{_safe(value)}</div>'
        '</div>'
    )


def info_card(kind: str, title: str, body_html: str, extra_class: str = "dto1-card") -> str:
    """색상 종류(kind)와 제목, 본문 HTML로 구성된 카드 HTML을 반환한다."""
    return (
        f'<div class="safe-card {kind} {extra_class}">'
        f'<h4>{_safe(title)}</h4>'
        f'{body_html}'
        '</div>'
    )


def render_time_card(time_text: str) -> None:
    """[1] Input 상단의 '현재 시점' 카드를 렌더링한다."""
    st.markdown(
        (
            '<div class="safe-card soft dto1-time-card">'
            '<b>현재 시점</b>'
            f'<span class="dto1-time-value">{_safe(time_text)}</span>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


@st.cache_data(show_spinner=False)
def server_icon_b64() -> str:
    """진한 초록으로 재채색한 서버 아이콘(base64)."""
    import base64
    path = Path(__file__).resolve().parent.parent / "assets" / "server_green.png"
    return base64.b64encode(path.read_bytes()).decode("ascii")


@st.cache_data(show_spinner=False)
def _watch_icon_b64() -> str:
    """진한 초록으로 재채색한 워치 아이콘(base64)."""
    import base64
    path = Path(__file__).resolve().parent.parent / "assets" / "watch_green.png"
    return base64.b64encode(path.read_bytes()).decode("ascii")


@st.cache_data(show_spinner=False)
def input_icon_b64(filename: str) -> str:
    """[1] Input 카드 왼쪽 아이콘 (assets 파일명 지정, base64).

    워치 유입이 아닌 입력(DTO-6 앱 요청 등)에서 아이콘만 바꿔 쓰기 위한 진입점
    """
    import base64
    path = Path(__file__).resolve().parent.parent / "assets" / filename
    return base64.b64encode(path.read_bytes()).decode("ascii")


# 말풍선 배경색 (연한 세이지 그린 팔레트, 제목 배너의 진초록과 구분)
BUBBLE_COLORS = ["#a3b285"]  # [2] 패널 연한 초록으로 통일 ([1] 말풍선, [6] 꽃잎 공용)


def render_input_bubbles(
    bubbles: list[tuple[str, list[tuple]]],
    time_text: str | None = None,
    clock_title: str = "현재 시점",
    icon_file: str = "watch_green.png",
    icon_alt: str = "워치",
) -> None:
    """[1] Input 데이터를 왼쪽 현재 시점 카드 + 오른쪽 2x2 입력 카드 구도로 렌더링한다.

    bubbles: (카드 제목, 블록 목록) 목록. 블록은 metric_block과 동일 형식.
    왼쪽 카드는 "현재 시점" 제목과 날짜, 시각을 왼쪽 정렬로 표기하고
    하단 왼쪽에 손목 워치 아이콘을 배치한다.
    입력 카드 내부 블록은 라벨/값 2열 그리드로 배치한다.
    clock_title, icon_file, icon_alt는 워치 유입이 아닌 입력(DTO-6 앱 요청 등)에서
    제목과 아이콘만 바꿔 같은 구도를 재사용하기 위한 선택 인자.
    """
    cards_html = "".join(
        (
            '<div class="dto1-input-card">'
            f'<div class="dto1-bubble-title">{_safe(title)}</div>'
            '<div class="dto1-card-body">'
            + "".join(metric_block(*block) for block in blocks)
            + '</div>'
            '</div>'
        )
        for title, blocks in bubbles
    )
    # 사용자 정보 카드와 동일한 위계: 윗줄(회색) 날짜, 아랫줄(굵은 값) 시각.
    # ts 원천 미수집 시 (학습셋 등) 날짜 자리는 20xx-xx-xx, 값 자리는 미수집으로 표기
    date_part, clock_part = "20xx-xx-xx", "미수집"
    if time_text and str(time_text) != "-":
        parts = str(time_text).split(" ")
        date_part = parts[0] if parts else str(time_text)
        clock_part = " ".join(parts[1:]) if len(parts) > 1 else date_part
    st.markdown(
        (
            '<div class="dto1-grid">'
            '<div class="dto1-clock-card">'
            '<div class="dto1-clock-head">'
            f'<div class="dto1-clock-title">{_safe(clock_title)}</div>'
            '<div class="dto1-metric-block">'
            '<div class="dto1-label-row">'
            f'<span class="dto1-label">{_safe(date_part)}</span>'
            '</div>'
            f'<div class="dto1-value">{_safe(clock_part)}</div>'
            '</div>'
            '</div>'
            '<div class="dto1-clock-wrap">'
            f'<img class="dto1-watch-img" src="data:image/png;base64,{input_icon_b64(icon_file)}"'
            f' alt="{_safe(icon_alt)}" />'
            '</div>'
            '</div>'
            f'<div class="dto1-input-cards">{cards_html}</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


def render_input_cards(cards: list[tuple[str, str, list[tuple]]]) -> None:
    """[1] Input의 카드 행을 렌더링한다.

    cards: (색상 kind, 카드 제목, 블록 목록) 목록.
    블록은 (라벨, 값) 또는 (라벨, 값, 툴팁 설명) 튜플.
    """
    columns = st.columns(len(cards))
    for column, (kind, title, blocks) in zip(columns, cards):
        body = "".join(metric_block(*block) for block in blocks)
        with column:
            st.markdown(info_card(kind, title, body), unsafe_allow_html=True)


def render_detail_expander(
    rows: list[dict] | None,
    title: str = "원본 입력 상세 보기",
    empty_text: str | None = None,
) -> None:
    """[1] Input 하단의 원본 상세 expander를 렌더링한다."""
    st.markdown('<div class="dto1-expander-gap"></div>', unsafe_allow_html=True)
    with st.expander(title):
        if not rows:
            st.caption(empty_text or "연결된 원본 입력이 없습니다.")
        else:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


# [6] DTO-5 골격
def _dto5_label(label: str, tooltip: str | None, wide: bool) -> str:
    if not tooltip:
        return f'<div class="dto1-label">{_safe(label)}</div>'
    wide_class = " dto1-tooltip-wide" if wide else ""
    return (
        '<div class="dto1-label-row">'
        f'<span class="dto1-label">{_safe(label)}</span>'
        f'<span class="dto1-tooltip{wide_class}">i'
        f'<span class="dto1-tooltip-text">{tooltip}</span>'
        '</span>'
        '</div>'
    )


def dto5_card(title: str, blocks: list[dict], class_name: str = "soft") -> str:
    """[6] DTO-5 핵심 필드 카드 HTML을 반환한다.

    blocks 항목: {"label", "value", "note"(선택), "tooltip"(선택, HTML 허용), "wide"(선택)}
    """
    body = []
    for block in blocks:
        note = block.get("note")
        body.append(
            '<div class="dto5-field-block">'
            f'{_dto5_label(block["label"], block.get("tooltip"), bool(block.get("wide")))}'
            f'<div class="dto1-value dto5-value">{_safe(block["value"])}</div>'
            + (f'<div class="dto1-note dto5-note">{_safe(note)}</div>' if note else "")
            + '</div>'
        )
    return (
        f'<div class="safe-card {class_name} dto5-core-card">'
        f'<h4>{_safe(title)}</h4>'
        f'{"".join(body)}'
        '</div>'
    )


def alert_wide_card(title: str, message: str) -> str:
    """[6] 하단의 가로형 Alerts 카드 HTML을 반환한다."""
    return (
        '<div class="safe-card green dto5-alert-wide">'
        '<h4>Alerts</h4>'
        '<div class="dto5-alert-grid">'
        '<div>'
        '<div class="dto1-label">알림 제목</div>'
        f'<div class="dto1-value dto5-alert-title">{_safe(title)}</div>'
        '</div>'
        '<div>'
        '<div class="dto1-label">알림 문구</div>'
        f'<div class="dto5-alert-message">{_safe(message)}</div>'
        '</div>'
        '</div>'
        '</div>'
    )


def render_json_expander(data: Any, title: str = "DTO-5 JSON 상세 보기", empty_text: str | None = None) -> None:
    """DTO-5 원본 JSON expander를 렌더링한다."""
    with st.expander(title):
        if data:
            st.json(data)
        else:
            st.caption(empty_text or "DTO-5 파일이 연결되면 공식 JSON을 그대로 표시합니다.")


_ICON_PX = 32  # 아이콘 원본 픽셀 크기


@st.cache_data(show_spinner=False)
def _triangle_icon(color: tuple) -> dict:
    """위쪽 꼭지점 삼각형 마커 아이콘 (PNG data URL).

    글자 마커(TextLayer)는 한글, 특수문자 폰트 아틀라스가 깨져 거대한 사각형이
    그려지고, SVG data URL은 브라우저에 따라 원본 크기 판정이 달라져 아이콘이
    거대하게 확대되는 사례가 있어 PNG 비트맵으로 고정한다.
    """
    import base64
    import io

    from PIL import Image, ImageDraw

    r, g, b = (int(c) for c in list(color)[:3])
    size = _ICON_PX
    # 경계 매끄럽게: 4배 크기로 그린 뒤 축소
    scale = 4
    canvas = Image.new("RGBA", (size * scale, size * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    w = size * scale
    draw.polygon(
        [(w * 0.5, w * 0.09), (w * 0.94, w * 0.91), (w * 0.06, w * 0.91)],
        fill=(r, g, b, 235),
    )
    icon = canvas.resize((size, size), Image.LANCZOS)
    buffer = io.BytesIO()
    icon.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return {
        "url": "data:image/png;base64," + encoded,
        "width": size,
        "height": size,
        "anchorY": size // 2,  # 좌표에 삼각형 중심이 오도록 정렬
    }


@st.cache_data(show_spinner=False)
def _house_icon(color: tuple) -> dict:
    """집 모양 마커 아이콘 (PNG data URL). 추천 쉼터 표시용

    점(동그라미)은 현재 위치, 세모는 위험 지점이라, 쉼터는 모양으로 바로 구분되게
    지붕과 몸체로 된 집 모양을 씀 (1027 보고서 1차 수정 4번)
    """
    import base64
    import io

    from PIL import Image, ImageDraw

    r, g, b = (int(c) for c in list(color)[:3])
    size = _ICON_PX
    scale = 4
    w = size * scale
    canvas = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    fill = (r, g, b, 240)
    outline = (255, 255, 255, 255)
    # 지붕 삼각형과 몸체 사각형. 흰 테두리로 지도 배경과 분리
    roof = [(w * 0.50, w * 0.06), (w * 0.95, w * 0.48), (w * 0.05, w * 0.48)]
    body = [w * 0.18, w * 0.44, w * 0.82, w * 0.94]
    draw.polygon(roof, fill=fill, outline=outline, width=scale * 2)
    draw.rectangle(body, fill=fill, outline=outline, width=scale * 2)
    # 지붕과 몸체 경계의 흰 선 제거용 덧칠
    draw.rectangle([w * 0.20, w * 0.42, w * 0.80, w * 0.52], fill=fill)
    # 문
    draw.rectangle([w * 0.42, w * 0.64, w * 0.58, w * 0.94], fill=outline)
    icon = canvas.resize((size, size), Image.LANCZOS)
    buffer = io.BytesIO()
    icon.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return {
        "url": "data:image/png;base64," + encoded,
        "width": size,
        "height": size,
        "anchorY": size // 2,
    }


def _marker_icon(marker: str, color: tuple) -> dict:
    """marker 값에 맞는 아이콘. "house"면 집 모양, 그 밖은 세모"""
    if str(marker) == "house":
        return _house_icon(color)
    return _triangle_icon(color)


def _legend_house_svg(color: str) -> str:
    """범례용 집 모양 아이콘 (인라인 SVG)"""
    return (
        '<svg width="14" height="14" viewBox="0 0 14 14" '
        'style="margin-right:6px;vertical-align:-2px;">'
        f'<path d="M7 1 L13 6.5 L11.5 6.5 L11.5 13 L2.5 13 L2.5 6.5 L1 6.5 Z" fill="{_safe(color)}"/>'
        '<rect x="6" y="9" width="2" height="4" fill="#ffffff"/>'
        '</svg>'
    )


def render_location_map(
    points: list[dict],
    zoom: float,
    legend: list[tuple[str, str]] | None = None,
    circle: dict | None = None,
    height: int | None = None,
    select_key: str | None = None,
    paths: list[dict] | None = None,
    center: tuple[float, float] | None = None,
    stable_key: str | None = None,
) -> int | None:
    """현재 위치와 대상 지점을 표시하는 공용 지도.

    points: {"lat", "lon", "label", "kind"} 목록. kind가 "current"면 파란 점, 아니면 붉은 점.
      선택 필드: "color"([r,g,b,a] 점 색 직접 지정), "label_size"(점 위 글씨 크기),
      "minute"(클릭 연동용 분 인덱스), "grade_hex"(폴백 지도용 색)
    legend: (legend-dot CSS 클래스, 문구) 목록. 예: [("dot-blue", "현재 위치"), ("icon:#2563eb:house", "추천 쉼터")]
      "icon:<색상>:<문자>"는 색 문자 마커, "icon:<색상>:house"는 집 모양 마커
    points의 "marker"가 "house"면 집 모양 아이콘, 그 밖의 글자면 세모 아이콘으로 표시
    circle: {"lat", "lon", "radius"}를 주면 대상 주변에 반경 원을 함께 그린다.
    select_key: 지정 시 점 클릭 이벤트를 받아 클릭된 점의 minute 값을 반환
      (미지원 환경에서는 표시만 하고 None 반환)
    paths: [{"path": [[lon, lat], ...]}] 목록. 등산로 등 선형 요소를 점 아래에 깔아 그린다.
    center: (위도, 경도)를 주면 이 값을 지도 중심으로 고정한다. 자동 갱신 화면에서
      현재 위치를 중심으로 쓰면 갱신마다 중심이 달라져 화면이 튀므로,
      세션 내내 변하지 않는 값(궤적 중심 등)을 넘겨 깜빡임을 줄이는 용도.
    stable_key: 클릭 연동을 쓰지 않는 지도에 붙이는 고정 key. 부분 갱신(fragment)
      재실행 때 streamlit이 같은 요소로 인식해 다시 만들지 않게 한다.
    """
    map_df = pd.DataFrame(points)

    # height 미지정 시 kwargs 자체를 생략 (신버전 Streamlit이 height=None을 거부하므로,
    # 값이 있을 때만 전달해 구버전과 신버전 모두에서 기본 높이로 동작하게 하는 처리)
    _height_kw = {"height": int(height)} if height else {}

    if legend:
        def _legend_marker(dot_class: str) -> str:
            # "icon:<색상>:<문자>" 형식이면 색 문자를 마커로 사용 (예: "icon:#1f7a5a:▲")
            if dot_class.startswith("icon:"):
                _, color, char = dot_class.split(":", 2)
                if char == "house":
                    return _legend_house_svg(color)
                return (
                    f'<span style="color:{color}; font-weight:800; margin-right:6px; '
                    f'font-size:1rem; line-height:1;">{_safe(char)}</span>'
                )
            return f'<span class="legend-dot {dot_class}"></span>'

        # ("br", "") 항목은 줄바꿈 지시자. 빈 flex 항목으로 끼우면 빈 줄이 하나 더
        # 생겨 간격이 벌어지므로, 항목을 줄 단위로 나눠 각각 별도 행으로 그린다
        rows: list[list[tuple[str, str]]] = [[]]
        for dot_class, text in legend:
            if dot_class == "br":
                rows.append([])
                continue
            rows[-1].append((dot_class, text))
        rows_html = "".join(
            # row-gap을 줄 간격(margin 2px + 2px)과 맞춤 — 한 줄 안에서 항목이
            #   접힐 때 벌어지는 간격이 줄 사이 간격과 달라 보이던 문제
            '<div class="icon-row dto5-map-legend" style="margin:2px 0;row-gap:4px;">'
            + "".join(
                f'<span>{_legend_marker(dot_class)}{_safe(text)}</span>'
                for dot_class, text in row
            )
            + '</div>'
            for row in rows
            if row
        )
        st.markdown(rows_html, unsafe_allow_html=True)

    try:
        import pydeck as pdk

        # 점 종류별 기본 색상과 크기. 개별 점이 "color", "size"를 지정하면 우선 적용
        _kind_color = {
            "current": [46, 107, 53, 215],   # 현재 위치 (진초록)
            "alert": [200, 62, 62, 235],     # 알림 지점 기본색 (등급 색 미지정 시)
        }
        _kind_size = {"current": 75, "alert": 68}
        records = []
        for pt in points:
            rec = dict(pt)
            rec["color"] = pt.get("color") or _kind_color.get(pt.get("kind"), [200, 62, 62, 225])
            rec["size"] = pt.get("size") or _kind_size.get(pt.get("kind"), 92)
            rec["label_size"] = pt.get("label_size") or 15
            # 마우스오버 툴팁: 지정값 우선, 없으면 점 위 글씨(label) 재사용
            rec["tooltip"] = pt.get("tooltip") or pt.get("label") or ""
            if "minute" not in rec:
                rec["minute"] = None
            records.append(rec)
        all_df = pd.DataFrame(records)
        if "marker" not in all_df.columns:
            all_df["marker"] = None
        # marker 글자(예: POI 세모 "▲")가 지정된 점은 점 대신 글자 마커로 표시
        marker_mask = all_df["marker"].astype(str).str.len() > 0
        marker_df = all_df[marker_mask & all_df["marker"].notna()].copy()
        scatter_df = all_df[~(marker_mask & all_df["marker"].notna())].copy()

        # 라벨이 있는 점만 위에 작은 글씨 표시 (알림 지점의 등급 표기 등).
        # 한글 라벨은 기본 폰트 아틀라스(ASCII)에 없어 깨진 조각으로 그려지므로 제외하고
        # 범례와 마우스오버 툴팁으로 안내한다 (아틀라스 확장은 렌더 파손 사례 있음)
        text_df = scatter_df[
            scatter_df["label"].astype(str).str.len().gt(0)
            & scatter_df["label"].astype(str).map(lambda s: s.isascii())
        ].copy()
        text_df["lat"] = text_df["lat"] + 0.00018

        layers = [
            pdk.Layer(
                "ScatterplotLayer",
                id="map-points",
                data=scatter_df,
                get_position="[lon, lat]",
                get_radius="size",
                # 점 크기 줌 연동: 반경은 미터 기준으로 두되 화면 픽셀 크기를
                # 최소, 최대 범위로 제한. 축소해도 점이 사라지지 않고
                # 확대해도 점이 화면을 덮을 만큼 커지지 않음
                radius_units="meters",
                radius_min_pixels=6,
                radius_max_pixels=16,
                get_fill_color="color",
                pickable=True,
            ),
            pdk.Layer(
                "TextLayer",
                data=text_df,
                get_position="[lon, lat]",
                get_text="label",
                get_size="label_size",
                get_color=[20, 35, 63, 255],
                get_text_anchor="middle",
                get_alignment_baseline="bottom",
            ),
        ]
        if len(marker_df):
            # POI 세모 마커 층: 색은 점과 동일하게 color 필드에서 아이콘 생성
            marker_df = marker_df.copy()
            marker_df["icon"] = [
                _marker_icon(m, tuple(int(v) for v in list(c)[:3]))
                for m, c in zip(marker_df["marker"], marker_df["color"])
            ]
            layers.append(
                pdk.Layer(
                    "IconLayer",
                    id="map-markers",
                    data=marker_df,
                    get_position="[lon, lat]",
                    get_icon="icon",
                    get_size=22,
                    size_units="pixels",
                    # 크기 상한, 하한 고정: 환경에 따라 아이콘이 과대 확대되는 것을 차단
                    size_min_pixels=14,
                    size_max_pixels=24,
                    pickable=True,
                )
            )

        if paths:
            # 등산로 폴리라인은 가장 아래에 깔아 점과 마커가 위에 보이게 함
            path_df = pd.DataFrame(paths)
            # 항목이 color([r,g,b,a]) 또는 width를 지정하면 선별로 다른 색과 굵기를 적용
            # (DTO-6 추천 코스 3건 구분 등). 미지정 시 기존 연초록 등산로 선 유지
            path_color = "color" if "color" in path_df.columns else [104, 142, 93, 170]
            path_width = "width" if "width" in path_df.columns else 4
            layers.insert(
                0,
                pdk.Layer(
                    "PathLayer",
                    data=path_df,
                    get_path="path",
                    get_color=path_color,
                    get_width=path_width,
                    width_units="pixels",
                    width_min_pixels=2,
                    pickable="tooltip" in path_df.columns,
                ),
            )

        if circle is not None and to_float_or_none(circle.get("radius")) and float(circle["radius"]) > 0:
            radius_df = pd.DataFrame([circle])
            layers.insert(
                0,
                pdk.Layer(
                    "ScatterplotLayer",
                    data=radius_df,
                    get_position="[lon, lat]",
                    get_radius="radius",
                    get_fill_color=[200, 62, 62, 35],
                    get_line_color=[200, 62, 62, 150],
                    stroked=True,
                ),
            )

        # 중심: center 지정이 최우선, 없으면 현재 위치, 그다음 점 평균
        # (center를 쓰는 이유는 위 docstring 참고 — 자동 갱신 화면의 깜빡임 억제)
        if center is not None:
            _lat, _lon = float(center[0]), float(center[1])
        else:
            _cur = next((p for p in points if p.get("kind") == "current"), None)
            _lat = _cur["lat"] if _cur else sum(p["lat"] for p in points) / len(points)
            _lon = _cur["lon"] if _cur else sum(p["lon"] for p in points) / len(points)
        view_state = pdk.ViewState(latitude=_lat, longitude=_lon, zoom=zoom, pitch=0)
        deck = pdk.Deck(
            map_style=None,
            initial_view_state=view_state,
            layers=layers,
            tooltip={"text": "{tooltip}"},
        )
        if select_key:
            # 점 클릭 이벤트 수신 (Streamlit 1.40 이상). 클릭된 점의 minute 반환
            try:
                event = st.pydeck_chart(
                    deck,
                    use_container_width=True,
                    **_height_kw,
                    on_select="rerun",
                    selection_mode="single-object",
                    key=select_key,
                )
                selection = getattr(event, "selection", None)
                objects = getattr(selection, "objects", None) or {}
                for rows in objects.values():
                    for picked in rows:
                        minute = picked.get("minute") if isinstance(picked, dict) else None
                        try:
                            if minute is not None and pd.notna(minute):
                                return int(minute)
                        except (TypeError, ValueError):
                            continue
            except TypeError:
                # 구버전 Streamlit: 클릭 연동 없이 표시만 수행
                st.pydeck_chart(deck, use_container_width=True, **_height_kw)
            return None
        if stable_key:
            # key를 주면 부분 갱신 때 요소가 재생성되지 않아 지도가 덜 깜빡임
            try:
                st.pydeck_chart(
                    deck,
                    use_container_width=True,
                    **_height_kw,
                    key=stable_key,
                )
                return None
            except TypeError:
                pass  # key 미지원 버전은 아래 기본 호출로 내려감
        st.pydeck_chart(
            deck,
            use_container_width=True,
            **_height_kw,
        )
        return None
    except Exception:
        fallback = pd.DataFrame(
            [
                {
                    "lat": p["lat"],
                    "lon": p["lon"],
                    "color": (
                        "#2e6b35" if p.get("kind") == "current"
                        else ("#" + p["grade_hex"]) if p.get("grade_hex") else "#c83e3e"
                    ),
                    "size": 40 if p.get("kind") == "current" else 30,
                }
                for p in points
            ]
        )
        st.map(fallback, latitude="lat", longitude="lon", color="color", size="size", **_height_kw)
        return None


def to_float_or_none(value: Any):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result


def _clip01(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


# 가중치(계수) 설명
def _contrib_bar(name: str, weight: float, value: float, contribution: float, share: float, color: str) -> str:
    width = _clip01(share) * 100
    return (
        '<div class="model-contrib-row">'
        '<div class="model-contrib-head">'
        f'<span class="model-contrib-name">{_safe(name)} <span>가중치 {weight:.2f} × 항목 점수 {value:.3f}</span></span>'
        f'<span class="model-contrib-value">{contribution:.4f} ({share * 100:.0f}%)</span>'
        '</div>'
        '<div class="model-contrib-track">'
        f'<div class="model-contrib-fill {color}" style="width:{width:.1f}%;"></div>'
        '</div>'
        '</div>'
    )


def render_contribution_section_header() -> None:
    """기여도 분해 섹션 제목과 쉬운 설명. F1 외 시나리오에서도 동일하게 사용한다.

    [1], [2] 패널과 같은 소제목(panel-subsection) + 설명(panel-description) 규격
    """
    st.markdown(
        (
            '<div class="panel-subsection"><span>기여도 분해와 학습 가중치 근거</span></div>'
            '<div class="panel-description">'
            '막대는 위험 점수를 구성하는 각 항목이 이번 시점에 차지한 몫으로, 몫이 큰 항목일수록 판단에 크게 기여한 신호입니다.'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


def render_contribution_card(
    title: str,
    description: str,
    items: list[tuple[str, float, float, str]],
    bottom_label: str | None = None,
    bottom_text: str | None = None,
    waiting_text: str | None = None,
) -> None:
    """가중합 기여도 분해 카드.

    items: (항목 이름, 가중치 w, 항목 점수 x, 막대 색상) 목록. 비어 있으면 waiting_text를 표시한다.
    bottom_label, bottom_text: 카드 하단 한 줄 안내 (예: 가중치 출처, 학습 가중치 근거).
    """
    if items:
        contributions = [(name, weight, value, weight * value, color) for name, weight, value, color in items]
        total = sum(c for _, _, _, c, _ in contributions) or 1.0
        body = "".join(
            _contrib_bar(name, weight, value, contribution, contribution / total, color)
            for name, weight, value, contribution, color in contributions
        )
    else:
        body = f'<div class="safe-muted">{_safe(waiting_text or "가중치 공식이 확정되면 항목별 기여도 막대가 표시됩니다.")}</div>'

    bottom_html = (
        f'<div class="feat2-sub">{_safe(bottom_label)}</div>'
        f'<div class="feat2-text">{_safe(bottom_text)}</div>'
        if bottom_label and bottom_text
        else ""
    )

    # [2] feature 카드(feat2)와 동일 규격의 머리글 + 본문 구성
    st.markdown(
        (
            '<div class="feat2-col">'
            f'<div class="feat2-head">{_safe(title)}</div>'
            '<div class="feat2-body">'
            f'<div class="feat2-sub" style="margin-bottom:16px;">{_safe(description)}</div>'
            f'{body}'
            f'{bottom_html}'
            '</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


OFFLINE_EXPLANATION_NOTE = (
    "추후 딥러닝으로 가중치를 학습하면, 학습 시점에 만들어지는 explanation.json을 읽어 "
    "이 자리에 학습 근거를 표시합니다. 무거운 계산은 학습 단계에서 미리 끝내므로 대시보드 속도에는 영향이 없습니다."
)


def render_offline_weight_explanation(explanation: dict[str, Any] | None, scenario_id: str = "F1") -> None:
    """학습 가중치 근거 카드. 산출물이 없으면 연결 대기 틀만 표시한다."""
    if not explanation:
        st.markdown(
            (
                '<div class="feat2-col">'
                '<div class="feat2-head">학습 가중치 근거 — 연결 대기</div>'
                '<div class="feat2-body">'
                '<div class="feat2-sub">'
                '가중치를 딥러닝으로 학습한 뒤에는 "왜 이 계수가 나왔는지"를 이 카드에서 보여줍니다.<br/>'
                '기대 형식: <b>trained_at, method, summary, weights[]</b> '
                '(항목별 name, weight, prev, reason)'
                '</div>'
                '</div>'
                '</div>'
            ),
            unsafe_allow_html=True,
        )
        return

    trained_at = _safe(explanation.get("trained_at", "-"))
    method = _safe(explanation.get("method", "-"))
    summary = _safe(explanation.get("summary", ""))
    weights = explanation.get("weights") or explanation.get("rationale") or []

    items_html = ""
    for item in weights:
        if not isinstance(item, dict):
            continue
        name = _safe(item.get("name", "-"))
        weight = to_float(item.get("weight"))
        prev = item.get("prev")
        prev_text = f" (기존 {to_float(prev):.2f} → 학습 {weight:.2f})" if prev is not None else f" (학습 {weight:.2f})"
        reason = _safe(item.get("reason", ""))
        items_html += (
            '<div class="model-importance-item">'
            f'<div class="model-importance-title">{name}<span>{prev_text}</span></div>'
            f'<div class="model-importance-reason">{reason}</div>'
            '</div>'
        )

    st.markdown(
        (
            '<div class="feat2-col">'
            '<div class="feat2-head">학습 가중치 근거</div>'
            '<div class="feat2-body">'
            '<div class="feat2-sub" style="margin-bottom:16px;">'
            f'학습 시점 {trained_at}, 방법 {method}. 학습 파이프라인이 내보낸 explanation.json 내용을 표시합니다.'
            '</div>'
            f'{items_html}'
            + (f'<div class="feat2-sub">요약</div><div class="feat2-text">{summary}</div>' if summary else '')
            + '</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


# [2] Feature 카드, [4] What-If 결과 카드, [5] MAML 페르소나 카드 골격
def feature_card(field: str, title: str, value: Any, tooltip: str, box_label: str, box_text: str) -> str:
    """[2] Feature 카드 HTML. 상단은 feature 이름/제목/값, 하단 박스는 공식이나 출처 한 줄."""
    return (
        '<div class="safe-card soft feature-card">'
        f'<h4>{_safe(field)}</h4>'
        '<div class="feature-metric-block">'
        '<div class="dto1-label-row">'
        f'<span class="dto1-label">{_safe(title)}</span>'
        '<span class="dto1-tooltip">i'
        f'<span class="dto1-tooltip-text">{_safe(tooltip)}</span>'
        '</span>'
        '</div>'
        f'<div class="dto1-value">{_safe(value)}</div>'
        '</div>'
        '<div class="feature-formula-box">'
        '<div class="feature-formula-row">'
        f'<span class="feature-formula-label">{_safe(box_label)}</span>'
        f'<span class="feature-formula-text">{_safe(box_text)}</span>'
        '</div>'
        '</div>'
        '</div>'
    )


def style_feature_fig(fig):
    """[2] 시계열 차트의 공통 스타일(초록 라인, 글자 크기)을 적용한다."""
    safe_green = "#2e6b35"
    fig.update_traces(
        line=dict(color=safe_green, width=3),
        marker=dict(color=safe_green, size=7),
    )
    fig.update_layout(
        font=dict(size=16),
        title_font=dict(size=20),
        legend_font=dict(size=15),
        margin=dict(l=20, r=20, t=58, b=34),
    )
    fig.update_xaxes(title_font=dict(size=16), tickfont=dict(size=14))
    fig.update_yaxes(title_font=dict(size=16), tickfont=dict(size=14))
    return fig


def result_card(title: str, value_text: str, rows: list[tuple[str, Any]], class_name: str = "soft") -> str:
    """[4] What-If 결과 카드 HTML. 큰 값 하나와 '라벨: 값' 줄 목록으로 구성된다."""
    muted = "<br/>".join(f'{_safe(label)}: <b>{_safe(value)}</b>' for label, value in rows)
    return (
        f'<div class="safe-card {class_name}">'
        f'<h4>{_safe(title)}</h4>'
        f'<div class="big">{_safe(value_text)}</div>'
        f'<div class="safe-muted">{muted}</div>'
        '</div>'
    )


def risk_tone(label: str) -> str:
    """위험 라벨 문자열을 페르소나/필 색상 클래스(normal, caution, warning, danger)로 변환한다."""
    normalized = str(label).strip()
    if normalized == "정상":
        return "normal"
    if normalized == "주의":
        return "caution"
    if normalized == "경고":
        return "warning"
    if normalized in {"위험", "긴급"}:
        return "danger"
    return "neutral"


def persona_card(
    title: str,
    subtitle: str,
    metrics: list[tuple[str, Any]],
    risk_pill_class: str,
    risk_pill_text: str,
    state_pill_text: str,
    interpretation: str,
    tone: str,
) -> str:
    """[5] MAML 페르소나 카드 HTML.

    [2] feature 카드(feat2)와 동일 규격: 연초록 머리글 + 연초록 본문.
    본문 배경은 통일하고 등급 구분은 등급 캡슐 색으로만 표현한다.
    metrics: (라벨 HTML, 값) 목록. 라벨에는 툴팁 HTML을 넣을 수 있어 이스케이프하지 않는다.
    """
    del tone
    metric_html = "".join(
        f'<div class="feat2-sub">{label_html}</div>'
        f'<div class="feat2-text">{_safe(value)}</div>'
        for label_html, value in metrics
    )
    return (
        '<div class="feat2-col maml-persona-card">'
        f'<div class="feat2-head">{_safe(title)}</div>'
        '<div class="feat2-body">'
        f'<div class="feat2-sub">{_safe(subtitle)}</div>'
        f'{metric_html}'
        '<div class="maml-result-row">'
        f'<span class="maml-risk-pill {risk_pill_class}">{_safe(risk_pill_text)}</span>'
        f'<span class="maml-state-pill">{_safe(state_pill_text)}</span>'
        '</div>'
        f'<div class="feat2-sub">{_safe(interpretation)}</div>'
        '</div>'
        '</div>'
    )


# 공용 버튼 문구
WHATIF_RERUN_LABEL = "변경값으로 다시 분석하기"
INFERENCE_SAVE_LABEL = "현재 시점 InferenceResult 저장"


def model_detail_button_label(scenario_id: str) -> str:
    return f"선택 시점의 {scenario_id} 모델 결과 상세 보기"

# ══════════════════════════════════════════════════════════
# [3][5] 동적 목업 v2 — 계산 과정, 실시간 개인화 애니메이션
# 자체 HTML/JS를 iframe(components.html)으로 삽입. IntersectionObserver로
# 화면에 해당 구역이 보이는 순간 자동 재생, 다시 보기 버튼 제공
# 값은 F1 예시 시점 실측 기반 목업 (방향 확정 후 선택 시점 값으로 치환 예정)
# ══════════════════════════════════════════════════════════

import streamlit.components.v1 as _st_components

def _mock_badge(text: str = "동적 목업") -> str:
    return (
        '<span style="display:inline-block;background:#fff4db;color:#8a5900;'
        'border-radius:999px;padding:2px 10px;font-size:0.75rem;font-weight:600;'
        f'margin-left:8px;vertical-align:middle;">{text}</span>'
    )


_P3_ANIM_HTML = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>[3] 모델 작동 라이브 중계 목업</title>
<style>
  :root {
    --g1:#2e6b35; --g2:#688e5d; --g3:#a3b285; --g4:#c3cfa8;
    --grey:#667085; --ink:#1f2937;
    --card:#ecefe2; --chipbg:#dfe6d6; --bubble:#e2e8d9;
    --z1:#ddeee6; --z2:#fbecc4; --z3:#f9dcbc; --z4:#eda6a6;
  }
  body { font-family:'Noto Sans KR','Malgun Gothic',sans-serif; background:#fff;
         margin:0; padding:4px 2px 0; color:var(--ink); }
  .titlebar { display:flex; align-items:center; gap:14px; flex-wrap:wrap; }
  .title { font-size:1.25rem; font-weight:800; }
  .badge { display:inline-block; background:#fff4db; color:#8a5900; border-radius:999px;
           padding:2px 10px; font-size:0.75rem; font-weight:600; }
  .desc { color:var(--grey); font-size:0.95rem; margin:6px 0 14px; }

  /* 상단 상태 바 — 실시간 모니터링 상단 바와 동일 규격 (#dfe6d6 배경 + LIVE 필) */
  .statusbar { display:flex; align-items:center; gap:16px; background:var(--chipbg);
               border-radius:12px; padding:14px 18px; flex-wrap:wrap; }
  .live-pill { display:inline-flex; align-items:center; gap:8px; padding:6px 12px;
               border-radius:999px; background:#f2fbf7; border:1px solid #cdebdc;
               color:#16734f; font-weight:800; font-size:.9rem; }
  .live-pill.paused { background:#f2f4f7; border-color:#e4e7ec; color:#667085; }
  .live-dot { width:9px; height:9px; border-radius:999px; background:#1f7a5a;
              animation:mpulse 1.4s ease-in-out infinite; }
  .live-pill.paused .live-dot { background:#98a2b3; animation:none; }
  @keyframes mpulse {
    0% { box-shadow:0 0 0 0 rgba(31,122,90,.45); }
    70% { box-shadow:0 0 0 8px rgba(31,122,90,0); }
    100% { box-shadow:0 0 0 0 rgba(31,122,90,0); }
  }
  .spair .lbl { color:#667085; font-size:.95rem; font-weight:500; margin-right:7px; }
  .spair .val { color:#2e6b35; font-size:1.06rem; font-weight:800; }
  .wstat { font-size:.95rem; font-weight:500; color:#667085; }
  .pill { display:inline-block; border-radius:999px; padding:1px 11px; font-weight:700;
          font-size:0.95rem; line-height:1.5; }
  .pill.neutral { background:#eef1e8; color:#111827; }
  .pill.normal { background:#ddeee6; color:#16734f; }
  .pill.cau { background:#fbecc4; color:#8a5900; }
  .pill.warn { background:#f9dcbc; color:#a8571a; }
  .pill.dang { background:#eda6a6; color:#7a1f1f; }
  .controls { margin-left:auto; display:flex; gap:8px; }
  .cbtn { background:#fff; border:none; color:var(--g1); border-radius:8px; padding:6px 14px;
          font-weight:700; font-size:0.9rem; cursor:pointer; font-family:inherit; }
  .cbtn.on { background:var(--g1); color:#fff; }

  /* 파이프라인 5단계 — 모든 단계 카드 동일 초록 배경 */
  .pipe { display:flex; align-items:stretch; gap:12px; margin-top:16px; }
  .station { flex:1; background:var(--card); border-radius:12px; padding:12px 14px;
             min-width:0; }
  .station .st-name { font-size:0.98rem; font-weight:800; color:var(--g1); }
  .station .st-row { display:flex; justify-content:space-between; font-size:0.92rem; margin-top:11px; }
  .station .st-row .lk { color:var(--grey); font-weight:500; }
  .station .st-row .lv { font-weight:700; }

  /* 실시간 위험도 차트 */
  .chart-sub { font-size:1.06rem; font-weight:800; color:#374151; margin:22px 0 8px 22px; }
  canvas { width:100%; height:300px; display:block; }

  /* 중계 로그 — [1] 원본 입력 상세 보기 expander와 동일 방식 (기본 접힘, 가운데 라벨) */
  .log-details { margin-top:14px; }
  .log-details summary { display:flex; justify-content:center; align-items:center; gap:8px;
                         cursor:pointer; list-style:none; color:#31333f; font-size:14px;
                         font-weight:400; padding:6px 0; user-select:none;
                         font-family:'Pretendard Variable', Pretendard, 'Malgun Gothic', sans-serif; }
  .log-details summary::-webkit-details-marker { display:none; }
  .log-details summary .chev { display:inline-flex; align-items:center; transition:transform .2s; }
  .log-details[open] summary .chev { transform:rotate(180deg); }
  .log { background:#ffffff; border-radius:20px; padding:14px 20px; max-height:240px;
         overflow-y:auto; font-size:1rem; line-height:1.6; }
  .log .line { display:flex; align-items:baseline; gap:9px; margin:8px 0;
               color:var(--grey); font-weight:500; }
  .log .line::before { content:""; width:7px; height:7px; border-radius:99px;
                       background:currentColor; flex:0 0 auto; position:relative; top:-2px; }
  .log .line b { color:var(--ink); font-weight:700; }
  .log .line.event { color:var(--ink); font-weight:700; }
  .log .line.alert { font-weight:800; }
</style>
</head>
<body>


<div class="statusbar">
  <span class="live-pill" id="livepill"><span class="live-dot"></span><span id="livetext">LIVE 중계</span></span>
  <span class="spair"><span class="lbl">산행 경과</span><span class="val"><span id="min">0</span>분차 / <span id="total">116</span>분</span></span>
  <span class="wstat">위험 등급 <span class="pill normal" id="grade">정상</span></span>
  <span class="wstat">피로 상태 <span class="pill neutral" id="fs">정상</span></span>
  <span class="controls">
    <button class="cbtn" id="sp05" onclick="setSpeed(0.5)">0.5배속</button>
    <button class="cbtn on" id="sp1" onclick="setSpeed(1)">1배속</button>
    <button class="cbtn" id="sp2" onclick="setSpeed(2)">2배속</button>
    <button class="cbtn" id="sp3" onclick="setSpeed(3)">3배속</button>
    <button class="cbtn" id="pauseBtn" onclick="togglePause()">일시정지</button>
  </span>
</div>

<div class="pipe">
  <div class="station" id="st0">
    <div class="st-name">1. 신호 수신</div>
    <div class="st-row"><span class="lk">심박</span><span class="lv"><span id="v_hr">-</span> bpm</span></div>
    <div class="st-row"><span class="lk">SpO2</span><span class="lv"><span id="v_spo2">-</span> %</span></div>
    <div class="st-row"><span class="lk">이동</span><span class="lv"><span id="v_move">-</span></span></div>
  </div>
  <div class="station" id="st1">
    <div class="st-name">2. Feature 변환</div>
    <div class="st-row"><span class="lk">심박 부담</span><span class="lv" id="v_hrr">-</span></div>
    <div class="st-row"><span class="lk">산소 저하</span><span class="lv" id="v_sdrop">-</span></div>
    <div class="st-row"><span class="lk">개인 편차</span><span class="lv" id="v_hrz">-</span></div>
  </div>
  <div class="station" id="st2">
    <div class="st-name">3. 모델 계산</div>
    <div class="st-row"><span class="lk">e1 생체</span><span class="lv" id="v_e1">-</span></div>
    <div class="st-row"><span class="lk">e2 복합</span><span class="lv" id="v_e2">-</span></div>
    <div class="st-row"><span class="lk">공식</span><span class="lv" id="v_form" style="color:var(--grey);font-weight:500;">가중합</span></div>
  </div>
  <div class="station" id="st3">
    <div class="st-name">4. 등급 판정</div>
    <div class="st-row"><span class="lk">대표 위험도</span><span class="lv" id="v_rep">-</span></div>
    <div class="st-row"><span class="lk">등급</span><span class="lv" id="v_lb">-</span></div>
    <div class="st-row"><span class="lk">판정 주체</span><span class="lv" id="v_eng" style="color:var(--grey);font-weight:500;">-</span></div>
  </div>
  <div class="station" id="st4">
    <div class="st-name">5. 앱 전송</div>
    <div class="st-row"><span class="lk">DTO-5</span><span class="lv">매 분 발행</span></div>
    <div class="st-row"><span class="lk">알림</span><span class="lv" id="v_alert">대기</span></div>
    <div class="st-row"><span class="lk">누적 발송</span><span class="lv"><span id="v_alcount">0</span>건</span></div>
  </div>
</div>

<div class="chart-sub">대표 위험도 흐름 (표시된 부분은 알림 발송 시점)</div>
<canvas id="chart" width="1200" height="300"></canvas>

<details class="log-details" id="logdetails">
  <summary>중계 로그 보기 <span class="chev"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#31333f" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"></polyline></svg></span></summary>
  <div class="log" id="log"></div>
</details>

<script>
const DATA = [{"m": 0, "hr": 71.1, "spo2": 99.0, "steps": 113, "spd": 25.7, "hrr": 0.434, "hrz": 1.94, "e1": 0.2654, "e2": 0.2215, "rep": 0.2654, "lb": "정상", "fs": "정상", "al": null}, {"m": 1, "hr": 72.5, "spo2": 99.0, "steps": 109, "spd": 26.5, "hrr": 0.442, "hrz": 1.91, "e1": 0.2688, "e2": 0.2231, "rep": 0.2688, "lb": "정상", "fs": "정상", "al": null}, {"m": 2, "hr": 75.7, "spo2": 97.0, "steps": 111, "spd": 25.3, "hrr": 0.462, "hrz": 1.8, "e1": 0.3145, "e2": 0.2519, "rep": 0.3145, "lb": "정상", "fs": "정상", "al": null}, {"m": 3, "hr": 81.3, "spo2": 98.9, "steps": 113, "spd": 24.9, "hrr": 0.496, "hrz": 1.86, "e1": 0.2943, "e2": 0.2428, "rep": 0.2943, "lb": "정상", "fs": "정상", "al": null}, {"m": 4, "hr": 79.5, "spo2": 98.3, "steps": 112, "spd": 25.2, "hrr": 0.485, "hrz": 1.85, "e1": 0.2886, "e2": 0.2403, "rep": 0.2886, "lb": "정상", "fs": "정상", "al": null}, {"m": 5, "hr": 80.8, "spo2": 98.0, "steps": 111, "spd": 25.7, "hrr": 0.493, "hrz": 1.88, "e1": 0.2933, "e2": 0.2432, "rep": 0.2933, "lb": "정상", "fs": "정상", "al": null}, {"m": 6, "hr": 81.4, "spo2": 99.0, "steps": 111, "spd": 25.0, "hrr": 0.496, "hrz": 2.14, "e1": 0.3016, "e2": 0.2502, "rep": 0.3016, "lb": "정상", "fs": "정상", "al": null}, {"m": 7, "hr": 74.5, "spo2": 99.0, "steps": 111, "spd": 25.0, "hrr": 0.454, "hrz": 1.92, "e1": 0.275, "e2": 0.237, "rep": 0.275, "lb": "정상", "fs": "정상", "al": null}, {"m": 8, "hr": 76.5, "spo2": 99.0, "steps": 112, "spd": 25.3, "hrr": 0.466, "hrz": 2.05, "e1": 0.2845, "e2": 0.2428, "rep": 0.2845, "lb": "정상", "fs": "정상", "al": null}, {"m": 9, "hr": 73.4, "spo2": 96.9, "steps": 113, "spd": 25.6, "hrr": 0.448, "hrz": 1.93, "e1": 0.3147, "e2": 0.2602, "rep": 0.3147, "lb": "정상", "fs": "정상", "al": null}, {"m": 10, "hr": 68.8, "spo2": 96.6, "steps": 109, "spd": 26.2, "hrr": 0.42, "hrz": 2.23, "e1": 0.3188, "e2": 0.2624, "rep": 0.3188, "lb": "정상", "fs": "정상", "al": null}, {"m": 11, "hr": 64.8, "spo2": 95.0, "steps": 114, "spd": 25.0, "hrr": 0.395, "hrz": 2.2, "e1": 0.3667, "e2": 0.2924, "rep": 0.3667, "lb": "정상", "fs": "정상", "al": null}, {"m": 12, "hr": 70.1, "spo2": 97.1, "steps": 109, "spd": 25.3, "hrr": 0.427, "hrz": 2.32, "e1": 0.3043, "e2": 0.2588, "rep": 0.3043, "lb": "정상", "fs": "정상", "al": null}, {"m": 13, "hr": 66.1, "spo2": 98.3, "steps": 115, "spd": 26.0, "hrr": 0.403, "hrz": 2.08, "e1": 0.2534, "e2": 0.2306, "rep": 0.2534, "lb": "정상", "fs": "정상", "al": null}, {"m": 14, "hr": 73.5, "spo2": 97.8, "steps": 110, "spd": 24.9, "hrr": 0.448, "hrz": 2.22, "e1": 0.2855, "e2": 0.2517, "rep": 0.2855, "lb": "정상", "fs": "정상", "al": null}, {"m": 15, "hr": 77.6, "spo2": 98.3, "steps": 108, "spd": 25.8, "hrr": 0.473, "hrz": 2.52, "e1": 0.2996, "e2": 0.2589, "rep": 0.2996, "lb": "정상", "fs": "정상", "al": null}, {"m": 16, "hr": 75.5, "spo2": 99.0, "steps": 112, "spd": 25.1, "hrr": 0.46, "hrz": 2.49, "e1": 0.2924, "e2": 0.2576, "rep": 0.2924, "lb": "정상", "fs": "정상", "al": null}, {"m": 17, "hr": 76.6, "spo2": 99.0, "steps": 109, "spd": 25.1, "hrr": 0.467, "hrz": 2.46, "e1": 0.2949, "e2": 0.2602, "rep": 0.2949, "lb": "정상", "fs": "정상", "al": null}, {"m": 18, "hr": 86.8, "spo2": 99.0, "steps": 110, "spd": 25.3, "hrr": 0.529, "hrz": 2.66, "e1": 0.3311, "e2": 0.281, "rep": 0.3311, "lb": "정상", "fs": "정상", "al": null}, {"m": 19, "hr": 84.5, "spo2": 98.9, "steps": 114, "spd": 25.5, "hrr": 0.515, "hrz": 2.45, "e1": 0.319, "e2": 0.2752, "rep": 0.319, "lb": "정상", "fs": "정상", "al": null}, {"m": 20, "hr": 89.6, "spo2": 96.6, "steps": 112, "spd": 26.7, "hrr": 0.546, "hrz": 2.8, "e1": 0.394, "e2": 0.3154, "rep": 0.394, "lb": "정상", "fs": "정상", "al": null}, {"m": 21, "hr": 84.9, "spo2": 99.0, "steps": 110, "spd": 25.2, "hrr": 0.517, "hrz": 2.69, "e1": 0.326, "e2": 0.282, "rep": 0.326, "lb": "정상", "fs": "정상", "al": null}, {"m": 22, "hr": 80.5, "spo2": 99.0, "steps": 113, "spd": 25.3, "hrr": 0.491, "hrz": 2.61, "e1": 0.3107, "e2": 0.2747, "rep": 0.3107, "lb": "정상", "fs": "정상", "al": null}, {"m": 23, "hr": 77.5, "spo2": 99.0, "steps": 113, "spd": 25.4, "hrr": 0.472, "hrz": 2.63, "e1": 0.3019, "e2": 0.2709, "rep": 0.3019, "lb": "정상", "fs": "정상", "al": null}, {"m": 24, "hr": 81.9, "spo2": 99.0, "steps": 110, "spd": 25.2, "hrr": 0.499, "hrz": 2.7, "e1": 0.3171, "e2": 0.2809, "rep": 0.3171, "lb": "정상", "fs": "정상", "al": null}, {"m": 25, "hr": 91.0, "spo2": 99.0, "steps": 110, "spd": 25.9, "hrr": 0.555, "hrz": 3.08, "e1": 0.3544, "e2": 0.3015, "rep": 0.3544, "lb": "정상", "fs": "정상", "al": null}, {"m": 26, "hr": 86.8, "spo2": 99.0, "steps": 112, "spd": 25.2, "hrr": 0.529, "hrz": 2.82, "e1": 0.335, "e2": 0.2932, "rep": 0.335, "lb": "정상", "fs": "정상", "al": null}, {"m": 27, "hr": 83.9, "spo2": 99.0, "steps": 109, "spd": 25.8, "hrr": 0.512, "hrz": 3.31, "e1": 0.3387, "e2": 0.2954, "rep": 0.3387, "lb": "정상", "fs": "정상", "al": null}, {"m": 28, "hr": 73.5, "spo2": 99.0, "steps": 107, "spd": 25.8, "hrr": 0.448, "hrz": 2.9, "e1": 0.2966, "e2": 0.2735, "rep": 0.2966, "lb": "정상", "fs": "정상", "al": null}, {"m": 29, "hr": 72.8, "spo2": 99.0, "steps": 114, "spd": 25.9, "hrr": 0.444, "hrz": 3.06, "e1": 0.2982, "e2": 0.2755, "rep": 0.2982, "lb": "정상", "fs": "정상", "al": null}, {"m": 30, "hr": 78.4, "spo2": 98.6, "steps": 111, "spd": 26.1, "hrr": 0.478, "hrz": 3.06, "e1": 0.3155, "e2": 0.2858, "rep": 0.3155, "lb": "정상", "fs": "정상", "al": null}, {"m": 31, "hr": 78.9, "spo2": 98.9, "steps": 111, "spd": 26.2, "hrr": 0.481, "hrz": 3.14, "e1": 0.3189, "e2": 0.2888, "rep": 0.3189, "lb": "정상", "fs": "정상", "al": null}, {"m": 32, "hr": 84.0, "spo2": 99.0, "steps": 110, "spd": 25.2, "hrr": 0.512, "hrz": 2.94, "e1": 0.3297, "e2": 0.2978, "rep": 0.3297, "lb": "정상", "fs": "정상", "al": null}, {"m": 33, "hr": 82.8, "spo2": 99.0, "steps": 113, "spd": 26.2, "hrr": 0.505, "hrz": 3.01, "e1": 0.3278, "e2": 0.2962, "rep": 0.3278, "lb": "정상", "fs": "정상", "al": null}, {"m": 34, "hr": 83.3, "spo2": 99.0, "steps": 110, "spd": 25.5, "hrr": 0.508, "hrz": 3.0, "e1": 0.329, "e2": 0.2994, "rep": 0.329, "lb": "정상", "fs": "정상", "al": null}, {"m": 35, "hr": 83.7, "spo2": 99.0, "steps": 110, "spd": 26.1, "hrr": 0.51, "hrz": 3.1, "e1": 0.3326, "e2": 0.3015, "rep": 0.3326, "lb": "정상", "fs": "정상", "al": null}, {"m": 36, "hr": 77.7, "spo2": 99.0, "steps": 116, "spd": 25.9, "hrr": 0.474, "hrz": 2.99, "e1": 0.3119, "e2": 0.2917, "rep": 0.3119, "lb": "정상", "fs": "정상", "al": null}, {"m": 37, "hr": 79.5, "spo2": 99.0, "steps": 116, "spd": 26.0, "hrr": 0.485, "hrz": 2.97, "e1": 0.3167, "e2": 0.2954, "rep": 0.3167, "lb": "정상", "fs": "정상", "al": null}, {"m": 38, "hr": 81.7, "spo2": 99.0, "steps": 111, "spd": 25.8, "hrr": 0.498, "hrz": 3.18, "e1": 0.3286, "e2": 0.3036, "rep": 0.3286, "lb": "정상", "fs": "정상", "al": null}, {"m": 39, "hr": 76.0, "spo2": 99.0, "steps": 109, "spd": 25.0, "hrr": 0.464, "hrz": 3.38, "e1": 0.3162, "e2": 0.2997, "rep": 0.3162, "lb": "정상", "fs": "정상", "al": null}, {"m": 40, "hr": 79.6, "spo2": 98.0, "steps": 110, "spd": 26.3, "hrr": 0.485, "hrz": 3.3, "e1": 0.3257, "e2": 0.3036, "rep": 0.3257, "lb": "정상", "fs": "정상", "al": null}, {"m": 41, "hr": 82.3, "spo2": 98.3, "steps": 114, "spd": 24.8, "hrr": 0.502, "hrz": 3.2, "e1": 0.331, "e2": 0.3106, "rep": 0.331, "lb": "정상", "fs": "정상", "al": null}, {"m": 42, "hr": 76.7, "spo2": 97.7, "steps": 113, "spd": 25.1, "hrr": 0.468, "hrz": 3.44, "e1": 0.3292, "e2": 0.3104, "rep": 0.3292, "lb": "정상", "fs": "정상", "al": null}, {"m": 43, "hr": 77.0, "spo2": 95.9, "steps": 115, "spd": 26.1, "hrr": 0.469, "hrz": 3.62, "e1": 0.4051, "e2": 0.3513, "rep": 0.4051, "lb": "정상", "fs": "정상", "al": null}, {"m": 44, "hr": 84.5, "spo2": 97.1, "steps": 109, "spd": 24.9, "hrr": 0.515, "hrz": 3.77, "e1": 0.3846, "e2": 0.3437, "rep": 0.3846, "lb": "정상", "fs": "정상", "al": null}, {"m": 45, "hr": 89.1, "spo2": 96.2, "steps": 107, "spd": 8.9, "hrr": 0.543, "hrz": 3.87, "e1": 0.4372, "e2": 0.4046, "rep": 0.4372, "lb": "정상", "fs": "정상", "al": null}, {"m": 46, "hr": 82.7, "spo2": 96.2, "steps": 100, "spd": 8.2, "hrr": 0.504, "hrz": 3.97, "e1": 0.4176, "e2": 0.3964, "rep": 0.4176, "lb": "정상", "fs": "정상", "al": null}, {"m": 47, "hr": 84.4, "spo2": 94.8, "steps": 95, "spd": 9.2, "hrr": 0.514, "hrz": 4.35, "e1": 0.4869, "e2": 0.4338, "rep": 0.4869, "lb": "정상", "fs": "정상", "al": null}, {"m": 48, "hr": 85.6, "spo2": 95.4, "steps": 89, "spd": 7.9, "hrr": 0.522, "hrz": 4.3, "e1": 0.4641, "e2": 0.4257, "rep": 0.4641, "lb": "정상", "fs": "정상", "al": null}, {"m": 49, "hr": 94.3, "spo2": 96.3, "steps": 87, "spd": 8.2, "hrr": 0.575, "hrz": 4.4, "e1": 0.463, "e2": 0.4276, "rep": 0.463, "lb": "정상", "fs": "정상", "al": null}, {"m": 50, "hr": 94.9, "spo2": 96.8, "steps": 79, "spd": 7.9, "hrr": 0.579, "hrz": 4.33, "e1": 0.443, "e2": 0.427, "rep": 0.443, "lb": "정상", "fs": "정상", "al": null}, {"m": 51, "hr": 94.0, "spo2": 96.7, "steps": 78, "spd": 6.9, "hrr": 0.573, "hrz": 4.59, "e1": 0.4498, "e2": 0.4351, "rep": 0.4498, "lb": "정상", "fs": "정상", "al": null}, {"m": 52, "hr": 89.3, "spo2": 97.1, "steps": 74, "spd": 9.0, "hrr": 0.544, "hrz": 4.66, "e1": 0.4228, "e2": 0.4221, "rep": 0.4228, "lb": "정상", "fs": "정상", "al": null}, {"m": 53, "hr": 89.2, "spo2": 97.7, "steps": 66, "spd": 9.2, "hrr": 0.544, "hrz": 4.94, "e1": 0.4049, "e2": 0.4227, "rep": 0.4227, "lb": "정상", "fs": "정상", "al": null}, {"m": 54, "hr": 86.6, "spo2": 97.7, "steps": 65, "spd": 8.5, "hrr": 0.528, "hrz": 4.89, "e1": 0.397, "e2": 0.4218, "rep": 0.4218, "lb": "정상", "fs": "정상", "al": null}, {"m": 55, "hr": 88.3, "spo2": 96.5, "steps": 58, "spd": 8.9, "hrr": 0.539, "hrz": 5.09, "e1": 0.4518, "e2": 0.4605, "rep": 0.4605, "lb": "정상", "fs": "정상", "al": null}, {"m": 56, "hr": 88.2, "spo2": 98.7, "steps": 57, "spd": 8.9, "hrr": 0.538, "hrz": 5.04, "e1": 0.3949, "e2": 0.4307, "rep": 0.4307, "lb": "정상", "fs": "정상", "al": null}, {"m": 57, "hr": 93.8, "spo2": 99.0, "steps": 46, "spd": 8.7, "hrr": 0.572, "hrz": 5.41, "e1": 0.4211, "e2": 0.459, "rep": 0.459, "lb": "정상", "fs": "정상", "al": null}, {"m": 58, "hr": 99.1, "spo2": 97.5, "steps": 44, "spd": 8.1, "hrr": 0.605, "hrz": 5.43, "e1": 0.4549, "e2": 0.4828, "rep": 0.4828, "lb": "정상", "fs": "정상", "al": null}, {"m": 59, "hr": 105.7, "spo2": 97.8, "steps": 40, "spd": 8.5, "hrr": 0.644, "hrz": 5.92, "e1": 0.4763, "e2": 0.4993, "rep": 0.4993, "lb": "정상", "fs": "정상", "al": null}, {"m": 60, "hr": 103.1, "spo2": 98.7, "steps": 37, "spd": 8.3, "hrr": 0.629, "hrz": 6.11, "e1": 0.4671, "e2": 0.4996, "rep": 0.4996, "lb": "정상", "fs": "정상", "al": null}, {"m": 61, "hr": 106.5, "spo2": 98.8, "steps": 28, "spd": 8.0, "hrr": 0.649, "hrz": 6.19, "e1": 0.4794, "e2": 0.5182, "rep": 0.5182, "lb": "주의", "fs": "정상", "al": null}, {"m": 62, "hr": 98.9, "spo2": 99.0, "steps": 27, "spd": 7.9, "hrr": 0.603, "hrz": 6.04, "e1": 0.4526, "e2": 0.5061, "rep": 0.5061, "lb": "주의", "fs": "정상", "al": null}, {"m": 63, "hr": 94.9, "spo2": 99.0, "steps": 20, "spd": 8.5, "hrr": 0.579, "hrz": 6.35, "e1": 0.4483, "e2": 0.5114, "rep": 0.5114, "lb": "주의", "fs": "정상", "al": null}, {"m": 64, "hr": 100.6, "spo2": 99.0, "steps": 19, "spd": 8.6, "hrr": 0.614, "hrz": 6.51, "e1": 0.4697, "e2": 0.5256, "rep": 0.5256, "lb": "주의", "fs": "정상", "al": null}, {"m": 65, "hr": 109.4, "spo2": 99.0, "steps": 12, "spd": 8.8, "hrr": 0.667, "hrz": 6.76, "e1": 0.5026, "e2": 0.5524, "rep": 0.5524, "lb": "주의", "fs": "정상", "al": null}, {"m": 66, "hr": 104.6, "spo2": 98.5, "steps": 12, "spd": 9.4, "hrr": 0.638, "hrz": 6.79, "e1": 0.4888, "e2": 0.5442, "rep": 0.5442, "lb": "주의", "fs": "정상", "al": null}, {"m": 67, "hr": 110.3, "spo2": 96.6, "steps": 9, "spd": 8.7, "hrr": 0.673, "hrz": 6.89, "e1": 0.5629, "e2": 0.5905, "rep": 0.5905, "lb": "주의", "fs": "정상", "al": null}, {"m": 68, "hr": 118.1, "spo2": 95.9, "steps": 14, "spd": 8.0, "hrr": 0.72, "hrz": 6.84, "e1": 0.6108, "e2": 0.6144, "rep": 0.6144, "lb": "주의", "fs": "정상", "al": null}, {"m": 69, "hr": 118.1, "spo2": 96.7, "steps": 10, "spd": 8.3, "hrr": 0.72, "hrz": 6.91, "e1": 0.5829, "e2": 0.6037, "rep": 0.6037, "lb": "주의", "fs": "정상", "al": null}, {"m": 70, "hr": 118.1, "spo2": 97.3, "steps": 14, "spd": 7.0, "hrr": 0.72, "hrz": 7.25, "e1": 0.5668, "e2": 0.5944, "rep": 0.5944, "lb": "주의", "fs": "정상", "al": null}, {"m": 71, "hr": 118.1, "spo2": 96.7, "steps": 11, "spd": 8.1, "hrr": 0.72, "hrz": 7.1, "e1": 0.5849, "e2": 0.6068, "rep": 0.6068, "lb": "주의", "fs": "정상", "al": null}, {"m": 72, "hr": 115.4, "spo2": 98.5, "steps": 8, "spd": 8.2, "hrr": 0.704, "hrz": 7.17, "e1": 0.531, "e2": 0.5819, "rep": 0.5819, "lb": "주의", "fs": "정상", "al": null}, {"m": 73, "hr": 118.1, "spo2": 97.8, "steps": 12, "spd": 8.7, "hrr": 0.72, "hrz": 7.32, "e1": 0.5492, "e2": 0.588, "rep": 0.588, "lb": "주의", "fs": "정상", "al": null}, {"m": 74, "hr": 118.1, "spo2": 98.5, "steps": 12, "spd": 8.9, "hrr": 0.72, "hrz": 7.39, "e1": 0.5446, "e2": 0.5856, "rep": 0.5856, "lb": "주의", "fs": "정상", "al": null}, {"m": 75, "hr": 118.1, "spo2": 98.5, "steps": 10, "spd": 8.9, "hrr": 0.72, "hrz": 7.31, "e1": 0.5427, "e2": 0.5886, "rep": 0.5886, "lb": "주의", "fs": "정상", "al": null}, {"m": 76, "hr": 118.1, "spo2": 99.0, "steps": 13, "spd": 7.9, "hrr": 0.72, "hrz": 7.51, "e1": 0.5477, "e2": 0.5909, "rep": 0.5909, "lb": "주의", "fs": "정상", "al": null}, {"m": 77, "hr": 118.1, "spo2": 98.8, "steps": 11, "spd": 8.4, "hrr": 0.72, "hrz": 7.98, "e1": 0.5596, "e2": 0.5997, "rep": 0.5997, "lb": "주의", "fs": "정상", "al": null}, {"m": 78, "hr": 118.1, "spo2": 98.0, "steps": 10, "spd": 8.3, "hrr": 0.72, "hrz": 7.72, "e1": 0.553, "e2": 0.5986, "rep": 0.5986, "lb": "주의", "fs": "정상", "al": null}, {"m": 79, "hr": 118.1, "spo2": 98.0, "steps": 12, "spd": 9.1, "hrr": 0.72, "hrz": 7.48, "e1": 0.5471, "e2": 0.593, "rep": 0.593, "lb": "주의", "fs": "정상", "al": null}, {"m": 80, "hr": 118.1, "spo2": 95.8, "steps": 9, "spd": 7.8, "hrr": 0.72, "hrz": 7.94, "e1": 0.6421, "e2": 0.6528, "rep": 0.6528, "lb": "경고", "fs": "휴식 권고", "al": "잠시 쉬어가세요"}, {"m": 81, "hr": 111.7, "spo2": 97.2, "steps": 10, "spd": 8.5, "hrr": 0.681, "hrz": 7.72, "e1": 0.5633, "e2": 0.6079, "rep": 0.6079, "lb": "주의", "fs": "정상", "al": null}, {"m": 82, "hr": 117.8, "spo2": 97.9, "steps": 12, "spd": 7.3, "hrr": 0.718, "hrz": 7.74, "e1": 0.5573, "e2": 0.6063, "rep": 0.6063, "lb": "주의", "fs": "정상", "al": null}, {"m": 83, "hr": 118.1, "spo2": 99.0, "steps": 9, "spd": 8.8, "hrr": 0.72, "hrz": 7.77, "e1": 0.5544, "e2": 0.6061, "rep": 0.6061, "lb": "주의", "fs": "정상", "al": null}, {"m": 84, "hr": 118.1, "spo2": 99.0, "steps": 16, "spd": 9.0, "hrr": 0.72, "hrz": 7.81, "e1": 0.5552, "e2": 0.6, "rep": 0.6, "lb": "주의", "fs": "정상", "al": null}, {"m": 85, "hr": 118.1, "spo2": 97.8, "steps": 11, "spd": 8.7, "hrr": 0.72, "hrz": 7.81, "e1": 0.5609, "e2": 0.6103, "rep": 0.6103, "lb": "주의", "fs": "정상", "al": null}, {"m": 86, "hr": 116.3, "spo2": 97.6, "steps": 13, "spd": 8.6, "hrr": 0.709, "hrz": 7.8, "e1": 0.564, "e2": 0.6116, "rep": 0.6116, "lb": "주의", "fs": "정상", "al": null}, {"m": 87, "hr": 109.3, "spo2": 96.9, "steps": 10, "spd": 8.0, "hrr": 0.666, "hrz": 7.73, "e1": 0.567, "e2": 0.6182, "rep": 0.6182, "lb": "주의", "fs": "정상", "al": null}, {"m": 88, "hr": 117.2, "spo2": 95.5, "steps": 9, "spd": 8.7, "hrr": 0.715, "hrz": 7.79, "e1": 0.646, "e2": 0.6629, "rep": 0.6629, "lb": "경고", "fs": "휴식 권고", "al": "잠시 쉬어가세요"}, {"m": 89, "hr": 118.1, "spo2": 97.5, "steps": 12, "spd": 7.8, "hrr": 0.72, "hrz": 7.69, "e1": 0.5728, "e2": 0.6226, "rep": 0.6226, "lb": "주의", "fs": "정상", "al": null}, {"m": 90, "hr": 118.1, "spo2": 99.0, "steps": 13, "spd": 4.5, "hrr": 0.72, "hrz": 7.96, "e1": 0.559, "e2": 0.6216, "rep": 0.6216, "lb": "주의", "fs": "정상", "al": null}, {"m": 91, "hr": 118.1, "spo2": 99.0, "steps": 28, "spd": 4.4, "hrr": 0.72, "hrz": 7.62, "e1": 0.5505, "e2": 0.6016, "rep": 0.6016, "lb": "주의", "fs": "정상", "al": null}, {"m": 92, "hr": 118.1, "spo2": 99.0, "steps": 28, "spd": 4.5, "hrr": 0.72, "hrz": 7.56, "e1": 0.549, "e2": 0.6013, "rep": 0.6013, "lb": "주의", "fs": "정상", "al": null}, {"m": 93, "hr": 118.1, "spo2": 99.0, "steps": 29, "spd": 4.8, "hrr": 0.72, "hrz": 7.52, "e1": 0.5481, "e2": 0.6006, "rep": 0.6006, "lb": "주의", "fs": "정상", "al": null}, {"m": 94, "hr": 118.1, "spo2": 98.6, "steps": 30, "spd": 4.4, "hrr": 0.72, "hrz": 7.3, "e1": 0.5425, "e2": 0.5988, "rep": 0.5988, "lb": "주의", "fs": "정상", "al": null}, {"m": 95, "hr": 118.1, "spo2": 97.6, "steps": 30, "spd": 4.0, "hrr": 0.72, "hrz": 7.24, "e1": 0.5556, "e2": 0.6072, "rep": 0.6072, "lb": "주의", "fs": "정상", "al": null}, {"m": 96, "hr": 118.1, "spo2": 98.2, "steps": 27, "spd": 5.4, "hrr": 0.72, "hrz": 7.11, "e1": 0.5377, "e2": 0.5994, "rep": 0.5994, "lb": "주의", "fs": "정상", "al": null}, {"m": 97, "hr": 114.9, "spo2": 97.4, "steps": 30, "spd": 3.6, "hrr": 0.701, "hrz": 6.97, "e1": 0.5464, "e2": 0.6058, "rep": 0.6058, "lb": "주의", "fs": "정상", "al": null}, {"m": 98, "hr": 118.1, "spo2": 97.2, "steps": 28, "spd": 4.3, "hrr": 0.72, "hrz": 6.87, "e1": 0.5623, "e2": 0.6168, "rep": 0.6168, "lb": "주의", "fs": "정상", "al": null}, {"m": 99, "hr": 118.1, "spo2": 98.0, "steps": 30, "spd": 5.0, "hrr": 0.72, "hrz": 6.84, "e1": 0.5311, "e2": 0.5973, "rep": 0.5973, "lb": "주의", "fs": "정상", "al": null}, {"m": 100, "hr": 118.1, "spo2": 95.6, "steps": 32, "spd": 4.2, "hrr": 0.72, "hrz": 6.85, "e1": 0.622, "e2": 0.6479, "rep": 0.6479, "lb": "주의", "fs": "정상", "al": null}, {"m": 101, "hr": 118.1, "spo2": 96.2, "steps": 33, "spd": 4.5, "hrr": 0.72, "hrz": 6.63, "e1": 0.5949, "e2": 0.633, "rep": 0.633, "lb": "주의", "fs": "정상", "al": null}, {"m": 102, "hr": 118.1, "spo2": 98.6, "steps": 27, "spd": 2.9, "hrr": 0.72, "hrz": 6.26, "e1": 0.5166, "e2": 0.6004, "rep": 0.6004, "lb": "주의", "fs": "정상", "al": null}, {"m": 103, "hr": 115.9, "spo2": 99.0, "steps": 31, "spd": 4.9, "hrr": 0.707, "hrz": 6.28, "e1": 0.5105, "e2": 0.5905, "rep": 0.5905, "lb": "주의", "fs": "정상", "al": null}, {"m": 104, "hr": 115.7, "spo2": 98.6, "steps": 27, "spd": 4.2, "hrr": 0.705, "hrz": 5.93, "e1": 0.5009, "e2": 0.5915, "rep": 0.5915, "lb": "주의", "fs": "정상", "al": null}, {"m": 105, "hr": 114.4, "spo2": 98.2, "steps": 29, "spd": 4.4, "hrr": 0.698, "hrz": 5.88, "e1": 0.4958, "e2": 0.5881, "rep": 0.5881, "lb": "주의", "fs": "정상", "al": null}, {"m": 106, "hr": 116.9, "spo2": 96.9, "steps": 28, "spd": 4.7, "hrr": 0.713, "hrz": 6.08, "e1": 0.5495, "e2": 0.6188, "rep": 0.6188, "lb": "주의", "fs": "정상", "al": null}, {"m": 107, "hr": 118.1, "spo2": 95.8, "steps": 29, "spd": 4.6, "hrr": 0.72, "hrz": 5.63, "e1": 0.582, "e2": 0.6367, "rep": 0.6367, "lb": "주의", "fs": "정상", "al": null}, {"m": 108, "hr": 118.1, "spo2": 96.9, "steps": 28, "spd": 4.7, "hrr": 0.72, "hrz": 5.58, "e1": 0.5404, "e2": 0.617, "rep": 0.617, "lb": "주의", "fs": "정상", "al": null}, {"m": 109, "hr": 112.8, "spo2": 99.0, "steps": 27, "spd": 4.4, "hrr": 0.688, "hrz": 5.39, "e1": 0.4787, "e2": 0.5857, "rep": 0.5857, "lb": "주의", "fs": "정상", "al": null}, {"m": 110, "hr": 109.8, "spo2": 99.0, "steps": 21, "spd": 3.7, "hrr": 0.669, "hrz": 5.23, "e1": 0.4655, "e2": 0.5875, "rep": 0.5875, "lb": "주의", "fs": "정상", "al": null}, {"m": 111, "hr": 105.9, "spo2": 98.2, "steps": 22, "spd": 4.0, "hrr": 0.645, "hrz": 5.02, "e1": 0.4482, "e2": 0.5771, "rep": 0.5771, "lb": "주의", "fs": "정상", "al": null}, {"m": 112, "hr": 107.1, "spo2": 96.5, "steps": 23, "spd": 3.3, "hrr": 0.653, "hrz": 4.96, "e1": 0.5056, "e2": 0.6109, "rep": 0.6109, "lb": "주의", "fs": "정상", "al": null}, {"m": 113, "hr": 111.4, "spo2": 95.4, "steps": 25, "spd": 3.3, "hrr": 0.679, "hrz": 5.0, "e1": 0.5603, "e2": 0.6399, "rep": 0.6399, "lb": "주의", "fs": "정상", "al": null}, {"m": 114, "hr": 113.2, "spo2": 95.6, "steps": 26, "spd": 3.7, "hrr": 0.69, "hrz": 4.9, "e1": 0.5564, "e2": 0.6374, "rep": 0.6374, "lb": "주의", "fs": "정상", "al": null}, {"m": 115, "hr": 114.6, "spo2": 95.0, "steps": 25, "spd": 2.8, "hrr": 0.699, "hrz": 5.0, "e1": 0.5855, "e2": 0.6575, "rep": 0.6575, "lb": "경고", "fs": "휴식 권고", "al": "잠시 쉬어가세요"}];
const N = DATA.length;
const $ = (id) => document.getElementById(id);
let idx = -1, timer = null, paused = false, speed = 1, alcount = 0, prevLb = null, lastAlertIdx = -99, prevOv = false;
const BASE_MS = 1000;  // 1배속 = 1분당 1초
// 배속별 1분 간격: 0.5배속 2초, 1배속 1초, 2배속 0.5초, 3배속 0.333초
const alertsAt = [];

const fmtv = (v, d) => (v == null ? "-" : Number(v).toFixed(d));
const GRADE_CLS = { "정상":"normal", "주의":"cau", "경고":"warn", "위험":"dang" };
const clip = (x) => Math.max(0, Math.min(1, x));

function setSpeed(s) {
  speed = s;
  ["sp05","sp1","sp2","sp3"].forEach(id => $(id).classList.remove("on"));
  $("sp" + String(s).replace(".", "")).classList.add("on");
  restartTimer();
}
function togglePause() {
  paused = !paused;
  $("pauseBtn").textContent = paused ? "재생" : "일시정지";
  $("livepill").classList.toggle("paused", paused);
  $("livetext").textContent = paused ? "일시정지" : "LIVE 중계";
}
function restartTimer() {
  clearInterval(timer);
  timer = setInterval(tick, BASE_MS / speed);
}

function drawChart() {
  const cv = $("chart"), ctx = cv.getContext("2d");
  const W = cv.width, H = cv.height, L = 46, R = 36, T = 10, B = 28;
  const pw = W - L - R, ph = H - T - B;
  const sx = (m) => L + pw * m / (N - 1);
  const sy = (v) => T + ph * (1 - v);
  ctx.clearRect(0, 0, W, H);
  // 흰 배경 + 컷오프 위치 연한 가로 눈금선
  ctx.strokeStyle = "#e7ebe4"; ctx.lineWidth = 1;
  for (const v of [0, 0.5, 0.65, 0.85, 1]) {
    ctx.beginPath(); ctx.moveTo(L, sy(v)); ctx.lineTo(L + pw, sy(v)); ctx.stroke();
  }
  // 눈금
  ctx.fillStyle = "#2a3f5f"; ctx.font = "14px 'Noto Sans KR','Malgun Gothic',sans-serif"; ctx.textAlign = "right";
  for (const v of [0, 0.5, 0.65, 0.85, 1]) ctx.fillText(v.toFixed(2), L - 6, sy(v) + 4);
  ctx.textAlign = "center";
  const ticks = [0];
  for (let m = 30; m < N - 12; m += 30) ticks.push(m);
  ticks.push(N - 1);
  for (const m of ticks) ctx.fillText(m + "분", sx(m), H - 8);
  if (idx < 0) return;
  // 위험도 곡선 — 등급이 바뀌면 위험 등급 그래프의 구간색으로 선 색 전환
  // 선 색: 위험 등급 그래프 구간색을 한 단계 짙게 (흰 배경에서 가독 확보)
  const ZONE_FILL = ["#b7d7c6", "#f2d98f", "#eec18c", "#e08282"];
  const zoneOf = (v) => (v < 0.5 ? 0 : v < 0.65 ? 1 : v < 0.85 ? 2 : 3);
  ctx.lineWidth = 3; ctx.lineJoin = "round"; ctx.lineCap = "round";
  for (let i = 1; i <= idx; i++) {
    ctx.strokeStyle = ZONE_FILL[zoneOf(DATA[i].rep)];
    ctx.beginPath();
    ctx.moveTo(sx(i - 1), sy(DATA[i - 1].rep));
    ctx.lineTo(sx(i), sy(DATA[i].rep));
    ctx.stroke();
  }
  // 알림 표시: 위험 등급 그래프 마커 글씨색과 동일 (등급 구간 기준)
  const ZONE_INK = ["#16734f", "#8a5900", "#a8571a", "#7a1f1f"];
  ctx.globalAlpha = 1;
  for (const m of alertsAt) {
    const x = sx(m), yTop = sy(DATA[m].rep) - 10;
    const ink = ZONE_INK[zoneOf(DATA[m].rep)];
    ctx.fillStyle = ink;
    ctx.strokeStyle = ink;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, yTop);
    ctx.lineTo(x - 7, yTop - 12);
    ctx.lineTo(x + 7, yTop - 12);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }
  // 현재 점
  const cx = sx(idx), cy = sy(DATA[idx].rep);
  const cur = DATA[idx].rep;
  ctx.fillStyle = ZONE_FILL[zoneOf(cur)];
  ctx.beginPath(); ctx.arc(cx, cy, 5, 0, 7); ctx.fill();
  ctx.strokeStyle = "#98a29b"; ctx.lineWidth = 1.5; ctx.stroke();
}

function addLog(html, cls, color) {
  const div = document.createElement("div");
  div.className = "line" + (cls ? " " + cls : "");
  if (color) div.style.color = color;
  div.innerHTML = html;
  const log = $("log");
  log.insertBefore(div, log.firstChild);
  while (log.children.length > 200) log.removeChild(log.lastChild);
  if ($("logdetails").open) fitFrame();
}

function tick() {
  if (paused) return;
  idx += 1;
  if (idx >= N) {
    addLog("세션 종료 — 3초 후 처음부터 다시 재생", "event");
    clearInterval(timer);
    // 리셋은 재시작 시점에 수행 (마지막 분 표시를 유지한 채 3초 정지)
    setTimeout(() => {
      idx = -1; alcount = 0; alertsAt.length = 0; prevLb = null; lastAlertIdx = -99; prevOv = false;
      $("v_alcount").textContent = "0"; $("v_alert").textContent = "대기";
      $("log").innerHTML = "";
      restartTimer();
    }, 3000);
    return;
  }
  const d = DATA[idx];

  $("min").textContent = d.m;
  $("v_hr").textContent = fmtv(d.hr, 1);
  $("v_spo2").textContent = fmtv(d.spo2, 1);
  $("v_move").textContent = (d.steps == null ? "-" : d.steps + "보, " + fmtv(d.spd, 0) + " m/min");
  // 기준점 공식으로 계산된 파이썬 값(b1~b3)을 그대로 표시 (재계산 금지 — 공식 이원화 방지)
  $("v_hrr").textContent = (d.b1 == null ? "-" : clip(d.b1).toFixed(2));
  $("v_sdrop").textContent = (d.b2 == null ? "-" : clip(d.b2).toFixed(2));
  $("v_hrz").textContent = (d.b3 == null ? "-" : clip(d.b3).toFixed(2));
  $("v_e1").textContent = fmtv(d.e1, 4);
  $("v_e2").textContent = fmtv(d.e2, 4);
  $("v_rep").textContent = fmtv(d.rep, 4);
  // 등급 칸은 등급명만 — 스테이션 칸이 좁아 백분율을 붙이면 줄이 꺾임.
  //   모델 신뢰도는 아래 중계 로그의 판정 계산 줄에서 확인함
  $("v_lb").textContent = d.lb;
  // 판정 주체는 엔진 이름만 — 컷 값과 게이트 조건은 섹션 설명에 이미 있음
  $("v_eng").textContent = (d.eng === "dnn" ? "학습 모델 (DNN)" : "확정 공식");
  $("fs").textContent = d.fs;

  const g = $("grade");
  g.textContent = d.lb;
  g.className = "pill " + (GRADE_CLS[d.lb] || "normal");

  const zof = (v) => (v < 0.5 ? 0 : v < 0.65 ? 1 : v < 0.85 ? 2 : 3);
  if (d.al) {
    alcount += 1; alertsAt.push(idx); lastAlertIdx = idx;
    $("v_alcount").textContent = alcount;
    $("v_alert").textContent = d.al;
    // 3) 알림 로그 줄과 dot을 해당 알림 등급의 글씨색으로
    const ZONE_INK2 = ["#16734f", "#8a5900", "#a8571a", "#7a1f1f"];
    addLog("[" + d.m + "분] 알림 발송 — \"" + d.al + "\"", "alert", ZONE_INK2[zof(d.rep)]);
  }

  if (prevLb !== null && d.lb !== prevLb) {
    addLog("[" + d.m + "분] 등급 변경: " + prevLb + " → <b>" + d.lb + "</b> (대표 위험도 " + d.rep.toFixed(4) + ")", "event");
  } else if (d.m % 5 === 0 || idx === 0) {
    // 판정 계산 표기 — DNN 모드는 추론 요약, 규칙 모드는 대입식
    let calc;
    if (d.eng === "dnn") {
      calc = "DNN e1 " + fmtv(d.e1, 4) + ", e2 " + fmtv(d.e2, 4)
        + " → rep " + fmtv(d.rep, 4)
        + (d.dc == null ? "" : " (모델 신뢰도 " + Math.round(d.dc * 100) + "%)");
    } else if (d.e1 != null && d.e2 != null && d.e2 >= d.e1 && d.mv != null && d.ac != null && d.ev != null) {
      calc = "representative(e2) = 0.55×" + fmtv(d.e1, 2) + " + 0.20×" + fmtv(d.mv, 2)
        + " + 0.15×" + fmtv(d.ac, 2) + " + 0.10×" + fmtv(d.ev, 2)
        + " → " + fmtv(d.rep, 4);
    } else if (d.e1 != null && d.e1 > (d.e2 == null ? -1 : d.e2) && d.b1 != null && d.b2 != null && d.b3 != null) {
      calc = "representative(e1) = 0.5×" + fmtv(d.b1, 2) + " + 0.3×" + fmtv(d.b2, 2)
        + " + 0.2×" + fmtv(d.b3, 2) + " → " + fmtv(d.rep, 4);
    } else {
      calc = "representative " + fmtv(d.rep, 4);
    }
    addLog("[" + d.m + "분] " + calc + " → " + d.lb);
  }
  // DNN 위험 게이트 발동 순간만 로그 (매 분 반복 기록 방지)
  if (d.do && !prevOv) {
    if (d.rep != null && d.rep >= 0.85) {
      addLog("[" + d.m + "분] 모델(DNN) 점수 " + fmtv(d.rep, 4) + "로 <b>위험</b>, 확정 공식 점수도 0.85 초과로 이중 안전장치와 같은 결론", "alert");
    } else {
      addLog("[" + d.m + "분] 확정 공식 점수가 0.85를 넘어 모델 판정을 <b>위험</b>으로 올림", "alert");
    }
  }
  prevOv = !!d.do;
  prevLb = d.lb;
  drawChart();
}

drawChart();
$("total").textContent = N;
// DNN 모드면 계산 스테이션의 공식 표기를 엔진 이름으로 전환
if (N > 0 && DATA[0].eng === "dnn") { $("v_form").textContent = "DNN"; }
const io = new IntersectionObserver((entries) => {
  entries.forEach(e => {
    if (e.isIntersecting && !timer) { restartTimer(); io.disconnect(); }
  });
}, { threshold: 0.35 });
io.observe(document.querySelector(".pipe"));
// 중계 로그 접힘/펼침에 따라 iframe 높이를 실제 내용 높이에 맞게 조정
function fitFrame() {
  if (window.frameElement) {
    window.frameElement.style.height = (document.body.scrollHeight + 8) + "px";
  }
}
$("logdetails").addEventListener("toggle", fitFrame);
window.addEventListener("load", fitFrame);
</script>
</body>
</html>
"""

_P5_LIVE_HTML = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>[5] 개인화 중계 목업</title>
<style>
  /* 디자인 규격: [3] 모델 계산 과정 중계와 완전 동일 */
  :root {
    --g1:#2e6b35; --g2:#688e5d; --g3:#a3b285; --g4:#c3cfa8;
    --grey:#667085; --ink:#1f2937; --warn:#a8571a;
    --card:#ecefe2; --chipbg:#dfe6d6;
  }
  body { font-family:'Noto Sans KR','Malgun Gothic',sans-serif; background:#fff;
         margin:0; padding:4px 2px 0; color:var(--ink); }
  .titlebar { display:flex; align-items:center; gap:14px; flex-wrap:wrap; }
  .title { font-size:1.25rem; font-weight:800; }
  .desc { color:var(--grey); font-size:0.95rem; margin:6px 0 14px; }

  /* 상단 상태 바 — 실시간 모니터링 상단 바와 동일 규격 */
  .statusbar { display:flex; align-items:center; gap:16px; background:var(--chipbg);
               border-radius:12px; padding:14px 18px; flex-wrap:wrap; }
  .live-pill { display:inline-flex; align-items:center; gap:8px; padding:6px 12px;
               border-radius:999px; background:#f2fbf7; border:1px solid #cdebdc;
               color:#16734f; font-weight:800; font-size:.9rem; }
  .live-pill.paused { background:#f2f4f7; border-color:#e4e7ec; color:#667085; }
  .live-dot { width:9px; height:9px; border-radius:999px; background:#1f7a5a;
              animation:mpulse 1.4s ease-in-out infinite; }
  .live-pill.paused .live-dot { background:#98a2b3; animation:none; }
  @keyframes mpulse {
    0% { box-shadow:0 0 0 0 rgba(31,122,90,.45); }
    70% { box-shadow:0 0 0 8px rgba(31,122,90,0); }
    100% { box-shadow:0 0 0 0 rgba(31,122,90,0); }
  }
  .spair .lbl { color:#667085; font-size:.95rem; font-weight:500; margin-right:7px; }
  .spair .val { color:#2e6b35; font-size:1.06rem; font-weight:800; }
  .wstat { font-size:.95rem; font-weight:500; color:#667085; }
  .pill { display:inline-block; border-radius:999px; padding:1px 11px; font-weight:700;
          font-size:0.95rem; line-height:1.5; }
  .pill.normal { background:#ddeee6; color:#16734f; }
  .pill.cau { background:#fbecc4; color:#8a5900; }
  .pill.warn { background:#f9dcbc; color:#a8571a; }
  .pill.dang { background:#eda6a6; color:#7a1f1f; }
  .controls { margin-left:auto; display:flex; gap:8px; }
  .cbtn { background:#fff; border:none; color:var(--g1); border-radius:8px; padding:6px 14px;
          font-weight:700; font-size:0.9rem; cursor:pointer; font-family:inherit; }
  .cbtn.on { background:var(--g1); color:#fff; }

  /* 단계 카드 — [3] 파이프라인과 동일 규격 (모든 단계 카드 동일 초록 배경) */
  .pipe { display:flex; align-items:stretch; gap:12px; margin-top:16px; }
  .station { flex:1; background:var(--card); border-radius:12px; padding:12px 14px;
             min-width:0; }
  .station .st-name { font-size:0.98rem; font-weight:800; color:var(--g1); }
  .station .st-row { display:flex; justify-content:space-between; font-size:0.92rem; margin-top:11px; }
  .station .st-row .lk { color:var(--grey); font-weight:500; }
  .station .st-row .lv { font-weight:700; }

  /* 제목 규격 — [4] 현재 입력값 라벨과 동일 */
  .chart-sub { font-size:1.06rem; font-weight:800; color:#374151; margin:22px 0 8px 22px; }

  /* 관측 스트림 — [2] 본문 배경 카드 */
  .tlwrap { background:transparent; border-radius:12px; padding:14px 4px 10px; }
  .tlhead { font-size:1rem; font-weight:500; color:var(--grey); display:flex; justify-content:space-between; }
  .plotrow { display:flex; margin-top:6px; }
  .yaxis { width:52px; position:relative; height:150px; flex:0 0 auto; }
  .yaxis .ylab { position:absolute; right:10px; transform:translateY(-50%);
                 font-size:14px; color:#2a3f5f; font-family:inherit; }
  .timeline { position:relative; height:150px; flex:1; }
  .gridline { position:absolute; left:0; right:0; border-top:1px solid #e7ebe4; }
  .dot { position:absolute; width:9px; height:9px; border-radius:5px; background:var(--g2);
         transform:scale(0); transition:transform .3s cubic-bezier(.2,1.6,.4,1); }
  .dot.show { transform:scale(1); }
  .dot.new { box-shadow:0 0 0 5px rgba(104,142,93,.25); }
  .baseline { position:absolute; left:0; right:0; border-top:2.5px dashed var(--g1); transition:top .5s; }
  .blabel { position:absolute; right:4px; font-size:0.9rem; color:var(--g1); font-weight:700;
            transition:top .5s; background:rgba(255,255,255,.9); padding:0 4px; }
  /* 개인화 전 기준선 — 위험 등급 게이지의 개인화 전 마커와 같은 역할.
     회색으로 통일하고 움직이지 않으므로 transition을 두지 않는다.
     라벨은 조정 기준선 라벨(right:4px, 선 위쪽)과 겹치지 않도록
     반대쪽(left:4px)에 두고 선 아래쪽에 배치한다 */
  .baseline.base { border-top:2.5px dashed var(--grey); opacity:0.75; transition:none; }
  .blabel.base { left:4px; right:auto; color:var(--grey); font-weight:600; transition:none; }
  .tl-x { display:flex; justify-content:space-between; font-size:14px; color:#2a3f5f;
          margin-top:6px; margin-left:52px; }

  /* 위험 등급 게이지 — [3] render_risk_gauge와 동일 규격 (이중 마커) */
  .risk-gauge-wrap { position:relative; padding-top:56px; }
  .risk-gauge { position:relative; height:32px; border-radius:999px; overflow:hidden;
    background:linear-gradient(to right,
      #ddeee6 0%, #ddeee6 50%, #fbecc4 50%, #fbecc4 65%,
      #f9dcbc 65%, #f9dcbc 85%, #eda6a6 85%, #eda6a6 100%); }
  .risk-marker { position:absolute; top:-4px; width:3px; height:40px; background:#a8571a;
                 border-radius:99px; box-shadow:0 0 0 2px #fff; transition:left .5s; }
  .risk-marker.base { opacity:0.55; }
  .risk-marker-label { position:absolute; transform:translateX(-50%); font-size:1rem;
                       font-weight:700; white-space:nowrap; color:#a8571a; transition:left .5s; }
  .risk-marker-label.base { top:0; opacity:0.7; }
  .risk-marker-label.main { top:26px; }
  .risk-axis { position:relative; height:46px; margin-top:4px; }
  .risk-axis .risk-label { position:absolute; top:0; transform:translateX(-50%);
                           color:var(--grey); font-size:1rem; font-weight:500; }
  .risk-axis .risk-tick { position:absolute; top:24px; transform:translateX(-50%);
                          color:var(--grey); font-size:1rem; font-weight:500; white-space:nowrap; }
  .risk-axis .risk-tick.first { transform:translateX(0); }
  .risk-axis .risk-tick.last { transform:translateX(-100%); }

  /* 중계 로그 — [1] 원본 입력 상세 보기 expander와 동일 방식 (기본 접힘, 가운데 라벨) */
  .log-details { margin-top:14px; }
  .log-details summary { display:flex; justify-content:center; align-items:center; gap:8px;
                         cursor:pointer; list-style:none; color:#31333f; font-size:14px;
                         font-weight:400; padding:6px 0; user-select:none;
                         font-family:'Pretendard Variable', Pretendard, 'Malgun Gothic', sans-serif; }
  .log-details summary::-webkit-details-marker { display:none; }
  .log-details summary .chev { display:inline-flex; align-items:center; transition:transform .2s; }
  .log-details[open] summary .chev { transform:rotate(180deg); }
  .log { background:#ffffff; border-radius:20px; padding:14px 20px; max-height:240px;
         overflow-y:auto; font-size:1rem; line-height:1.6; }
  .log .line { display:flex; align-items:baseline; gap:9px; margin:8px 0;
               color:var(--grey); font-weight:500; }
  .log .line::before { content:""; width:7px; height:7px; border-radius:99px;
                       background:currentColor; flex:0 0 auto; position:relative; top:-2px; }
  .log .line b { color:var(--ink); font-weight:700; }
  .log .line.event { color:var(--ink); font-weight:700; }
  .log .line.alert { font-weight:800; }
</style>
</head>
<body>


<div class="statusbar">
  <span class="live-pill" id="livepill"><span class="live-dot"></span><span id="livetext">LIVE 중계</span></span>
  <span class="spair"><span class="lbl">적응 진행</span><span class="val"><span id="min">0</span>분차 / 30분</span></span>
  <span class="wstat">위험 등급 <span class="pill warn" id="grade">경고</span></span>
  <span class="spair"><span class="lbl">기준 심박</span><span class="val"><span id="basev">58.0</span> bpm</span></span>
  <span class="controls">
    <button class="cbtn" id="sp05" onclick="setSpeed(0.5)">0.5배속</button>
    <button class="cbtn on" id="sp1" onclick="setSpeed(1)">1배속</button>
    <button class="cbtn" id="sp2" onclick="setSpeed(2)">2배속</button>
    <button class="cbtn" id="sp3" onclick="setSpeed(3)">3배속</button>
    <button class="cbtn" id="pauseBtn" onclick="togglePause()">일시정지</button>
  </span>
</div>

<div class="pipe">
  <div class="station" id="st0">
    <div class="st-name">1. 심박 관측</div>
    <div class="st-row"><span class="lk">이번 분 관측</span><span class="lv"><span id="v_obs">-</span> bpm</span></div>
    <div class="st-row"><span class="lk">누적 관측</span><span class="lv"><span id="v_cnt">0</span>건</span></div>
    <div class="st-row"><span class="lk">수집 구간</span><span class="lv">산행 초반 30분</span></div>
  </div>
  <div class="station" id="st1">
    <div class="st-name">2. 기준 조정</div>
    <div class="st-row"><span class="lk">처음 기준</span><span class="lv">__PRIOR__ bpm</span></div>
    <div class="st-row"><span class="lk">조정된 기준</span><span class="lv" id="v_base">58.0 bpm</span></div>
    <div class="st-row"><span class="lk">개인화 반영률</span><span class="lv" id="v_lam">0%</span></div>
  </div>
  <div class="station" id="st2">
    <div class="st-name">3. 모델 재계산</div>
    <div class="st-row"><span class="lk">현재 심박</span><span class="lv">__CUR_HR__ bpm</span></div>
    <div class="st-row"><span class="lk">representative</span><span class="lv" id="v_rep">0.6575</span></div>
    <div class="st-row"><span class="lk">개인화 전</span><span class="lv">__REP0__</span></div>
  </div>
  <div class="station" id="st3">
    <div class="st-name">4. 등급 판정</div>
    <div class="st-row"><span class="lk">등급</span><span class="lv" id="v_lb">경고</span></div>
    <div class="st-row"><span class="lk">컷오프</span><span class="lv" style="color:var(--grey);font-weight:500;">.50 / .65 / .85</span></div>
    <div class="st-row"><span class="lk">기준</span><span class="lv">개인 맞춤 재해석</span></div>
  </div>
</div>

<div class="chart-sub">심박 관측과 기준 조정 과정 (회색 점선 개인화 전 기준, 초록 점선 조정된 기준)</div>
<div class="tlwrap">
  <div class="plotrow">
    <div class="yaxis">
      <span class="ylab" style="top:140px;">40</span>
      <span class="ylab" style="top:110px;">60</span>
      <span class="ylab" style="top:80px;">80</span>
      <span class="ylab" style="top:51px;">100</span>
      <span class="ylab" style="top:21px;">120</span>
    </div>
    <div class="timeline" id="tl">
      <div class="gridline" style="top:140px;"></div>
      <div class="gridline" style="top:110px;"></div>
      <div class="gridline" style="top:80px;"></div>
      <div class="gridline" style="top:51px;"></div>
      <div class="gridline" style="top:21px;"></div>
      <div class="baseline base" id="bline0"></div>
      <div class="blabel base" id="blabel0">개인화 전 __PRIOR__ bpm</div>
      <div class="baseline" id="bline"></div>
      <div class="blabel" id="blabel">조정 58.0 bpm</div>
    </div>
  </div>
  <div class="tl-x"><span>0분</span><span>10분</span><span>20분</span><span>30분</span></div>
</div>

<div class="chart-sub">현재 심박(__CUR_HR__ bpm)에 대한 개인화 전후 위험 등급 그래프</div>
<div class="risk-gauge-wrap">
  <div class="risk-marker-label base" style="left:__REP0_PCT__%;">개인화 전 __REP0__</div>
  <div class="risk-marker-label main" id="mlabel" style="left:__REP0_PCT__%;">__REP0__</div>
  <div class="risk-gauge">
    <div class="risk-marker base" style="left:calc(__REP0_PCT__% - 2px);"></div>
    <div class="risk-marker" id="marker" style="left:calc(__REP0_PCT__% - 2px);"></div>
  </div>
  <div class="risk-axis">
    <span class="risk-label" style="left:25%;">정상</span>
    <span class="risk-label" style="left:57.5%;">주의</span>
    <span class="risk-label" style="left:75%;">경고</span>
    <span class="risk-label" style="left:92.5%;">위험</span>
    <span class="risk-tick first" style="left:0%;">0.00</span>
    <span class="risk-tick" style="left:50%;">0.50</span>
    <span class="risk-tick" style="left:65%;">0.65</span>
    <span class="risk-tick" style="left:85%;">0.85</span>
    <span class="risk-tick last" style="left:100%;">1.00</span>
  </div>
</div>

<details class="log-details" id="logdetails">
  <summary>중계 로그 보기 <span class="chev"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#31333f" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"></polyline></svg></span></summary>
  <div class="log" id="log"></div>
</details>

<script>
// 실제 적응 계산 결과 (kn000 주의 세션, PersonalBaselineAdapter 실계산)
const ADAPT = __ADAPT__; const _unused = [{"k": 0, "obs": null, "base": 58.0, "lam": 0, "rep": 0.6575, "lb": "경고"}, {"k": 1, "obs": 71.1, "base": 59.2, "lam": 9, "rep": 0.656, "lb": "경고"}, {"k": 2, "obs": 72.5, "base": 60.3, "lam": 17, "rep": 0.6547, "lb": "경고"}, {"k": 3, "obs": 75.7, "base": 61.5, "lam": 23, "rep": 0.6532, "lb": "경고"}, {"k": 4, "obs": 81.3, "base": 62.9, "lam": 29, "rep": 0.6515, "lb": "경고"}, {"k": 5, "obs": 79.5, "base": 64.0, "lam": 33, "rep": 0.666, "lb": "경고"}, {"k": 6, "obs": 80.8, "base": 65.1, "lam": 38, "rep": 0.6669, "lb": "경고"}, {"k": 7, "obs": 81.4, "base": 66.0, "lam": 41, "rep": 0.6678, "lb": "경고"}, {"k": 8, "obs": 74.5, "base": 66.5, "lam": 44, "rep": 0.67, "lb": "경고"}, {"k": 9, "obs": 76.5, "base": 67.0, "lam": 47, "rep": 0.6726, "lb": "경고"}, {"k": 10, "obs": 73.4, "base": 67.3, "lam": 50, "rep": 0.6744, "lb": "경고"}, {"k": 11, "obs": 68.8, "base": 67.4, "lam": 52, "rep": 0.6734, "lb": "경고"}, {"k": 12, "obs": 64.8, "base": 67.3, "lam": 55, "rep": 0.6699, "lb": "경고"}, {"k": 13, "obs": 70.1, "base": 67.4, "lam": 56, "rep": 0.6712, "lb": "경고"}, {"k": 14, "obs": 66.1, "base": 67.3, "lam": 58, "rep": 0.6707, "lb": "경고"}, {"k": 15, "obs": 73.5, "base": 67.6, "lam": 60, "rep": 0.6725, "lb": "경고"}, {"k": 16, "obs": 77.6, "base": 68.0, "lam": 62, "rep": 0.6735, "lb": "경고"}, {"k": 17, "obs": 75.5, "base": 68.3, "lam": 63, "rep": 0.6752, "lb": "경고"}, {"k": 18, "obs": 76.6, "base": 68.6, "lam": 64, "rep": 0.6765, "lb": "경고"}, {"k": 19, "obs": 86.8, "base": 69.2, "lam": 66, "rep": 0.6714, "lb": "경고"}, {"k": 20, "obs": 84.5, "base": 69.7, "lam": 67, "rep": 0.6694, "lb": "경고"}, {"k": 21, "obs": 89.6, "base": 70.3, "lam": 68, "rep": 0.6646, "lb": "경고"}, {"k": 22, "obs": 84.9, "base": 70.8, "lam": 69, "rep": 0.6636, "lb": "경고"}, {"k": 23, "obs": 80.5, "base": 71.1, "lam": 70, "rep": 0.6641, "lb": "경고"}, {"k": 24, "obs": 77.5, "base": 71.3, "lam": 71, "rep": 0.6652, "lb": "경고"}, {"k": 25, "obs": 81.9, "base": 71.6, "lam": 71, "rep": 0.6654, "lb": "경고"}, {"k": 26, "obs": 91.0, "base": 72.1, "lam": 72, "rep": 0.6617, "lb": "경고"}, {"k": 27, "obs": 86.8, "base": 72.5, "lam": 73, "rep": 0.6607, "lb": "경고"}, {"k": 28, "obs": 83.9, "base": 72.8, "lam": 74, "rep": 0.6606, "lb": "경고"}, {"k": 29, "obs": 73.5, "base": 72.8, "lam": 74, "rep": 0.6614, "lb": "경고"}, {"k": 30, "obs": 72.8, "base": 72.8, "lam": 75, "rep": 0.662, "lb": "경고"}];
const N = ADAPT.length - 1;   // 30분
const CUR_HR = "__CUR_HR__";
const $ = (id) => document.getElementById(id);
const fmtv = (v, d) => (v == null ? "-" : Number(v).toFixed(d));
const GRADE_CLS = { "정상":"normal", "주의":"cau", "경고":"warn", "위험":"dang" };
const ZONE_INK = ["#16734f", "#8a5900", "#a8571a", "#7a1f1f"];
const zof = (v) => (v < 0.5 ? 0 : v < 0.65 ? 1 : v < 0.85 ? 2 : 3);
const BASE_MS = 1000;  // 1배속 = 1분당 1초 ([3] 모델 계산 과정과 동일)
let k = -1, timer = null, paused = false, speed = 1, prevLb = null;

// 관측 y 좌표: 심박 40~130 bpm -> 140~6 px
// 하한을 55에서 40으로 내림 — 안정 심박이 낮은 사용자의 개인화 전 기준선이
// 55 아래로 내려가면 차트 밖으로 밀려 보이지 않는 문제가 있었음
// 눈금과 격자선 top 값(140, 110, 80, 51, 21)은 이 식의 hrY(40, 60, 80, 100, 120)임
const hrY = (hr) => 140 - (hr - 40) / (130 - 40) * 134;

// 개인화 전 기준선 (집단 평균 기준). 한 번만 그리고 이후 움직이지 않음
const PRIOR_HR = Number("__PRIOR__");
function placePriorBaseline() {
  if (!isFinite(PRIOR_HR)) return;
  const y = hrY(PRIOR_HR);
  $("bline0").style.top = y + "px";
  // 라벨 배치: 기본은 선 아래쪽(+4px)에 둬서 조정 기준선 라벨(선 위쪽 -22px)과
  // 세로로 갈라놓고, 선이 차트 아래쪽에 있으면 x축 눈금과 겹치므로 위쪽으로 올린다.
  // 가로로는 이미 반대쪽(left:4px 대 right:4px)이라 글씨끼리 겹치지 않음
  $("blabel0").style.top = (y > 108 ? y - 22 : y + 4) + "px";
}

function setSpeed(s) {
  speed = s;
  ["sp05","sp1","sp2","sp3"].forEach(id => $(id).classList.remove("on"));
  $("sp" + String(s).replace(".", "")).classList.add("on");
  restartTimer();
}
function togglePause() {
  paused = !paused;
  $("pauseBtn").textContent = paused ? "재생" : "일시정지";
  $("livepill").classList.toggle("paused", paused);
  $("livetext").textContent = paused ? "일시정지" : "LIVE 중계";
}
function restartTimer() { clearInterval(timer); timer = setInterval(tick, BASE_MS / speed); }

function addLog(html, cls, color) {
  const div = document.createElement("div");
  div.className = "line" + (cls ? " " + cls : "");
  if (color) div.style.color = color;
  div.innerHTML = html;
  const log = $("log");
  log.insertBefore(div, log.firstChild);
  while (log.children.length > 200) log.removeChild(log.lastChild);
  if ($("logdetails").open) fitFrame();
}

function apply(d) {
  $("min").textContent = d.k;
  $("v_obs").textContent = d.obs == null ? "-" : fmtv(d.obs, 1);
  $("v_cnt").textContent = d.k;
  $("basev").textContent = fmtv(d.base, 1);
  $("v_base").textContent = fmtv(d.base, 1) + " bpm";
  $("v_lam").textContent = d.lam + "%";
  $("v_rep").textContent = fmtv(d.rep, 4);
  $("v_lb").textContent = d.lb;
  const g = $("grade");
  g.textContent = d.lb;
  g.className = "pill " + (GRADE_CLS[d.lb] || "normal");
  // 기준선 이동
  const bt = hrY(d.base);
  $("bline").style.top = bt + "px";
  $("blabel").style.top = (bt - 22) + "px";
  $("blabel").textContent = "조정 " + fmtv(d.base, 1) + " bpm";
  // 게이지 마커 이동
  $("marker").style.left = "calc(" + (d.rep * 100) + "% - 2px)";
  $("marker").style.background = ZONE_INK[zof(d.rep)];
  const ml = $("mlabel");
  ml.style.left = (d.rep * 100) + "%";
  ml.style.color = ZONE_INK[zof(d.rep)];
  ml.textContent = fmtv(d.rep, 4);
}

function resetAll() {
  clearInterval(timer);
  document.querySelectorAll(".dot").forEach(el => el.remove());
  $("log").innerHTML = "";
  prevLb = null;
  apply(ADAPT[0]);
}

function tick() {
  if (paused) return;
  k += 1;
  if (k > N) {
    addLog("적응 완료 — 3초 후 처음부터 다시 재생", "event");
    clearInterval(timer);
    setTimeout(() => { k = -1; resetAll(); restartTimer(); }, 3000);
    return;
  }
  const d = ADAPT[k];
  if (k === 0) {
    apply(d);
    addLog("[0분] 산행 시작 — 집단 평균 기준(__PRIOR__ bpm)으로 판단", "event");
    prevLb = d.lb;
    return;
  }
  // 관측 점 추가 (실제 심박)
  const tl = $("tl");
  const dot = document.createElement("div");
  dot.className = "dot new";
  dot.style.left = (d.k / N * 97) + "%";
  dot.style.top = hrY(d.obs) + "px";
  tl.appendChild(dot);
  requestAnimationFrame(() => dot.classList.add("show"));
  setTimeout(() => dot.classList.remove("new"), 350);

  apply(d);

  if (d.lb !== prevLb) {
    addLog("[" + d.k + "분] 재해석 등급 변경: " + prevLb + " → <b>" + d.lb + "</b> (representative " + fmtv(d.rep, 4) + ")",
      "alert", ZONE_INK[zof(d.rep)]);
  } else if (d.k % 5 === 0 || d.k === 1) {
    addLog("[" + d.k + "분] 관측 " + fmtv(d.obs, 1) + " bpm → 기준 __PRIOR__ bpm → " + fmtv(d.base, 1)
      + " bpm (반영률 " + d.lam + "%) → representative " + fmtv(d.rep, 4) + " → " + d.lb);
  }
  if (d.k === 30) {
    addLog("[30분] 기준 확정 — " + fmtv(d.base, 1) + " bpm. 같은 심박 " + CUR_HR
      + "라도 개인화 전 __REP0__ → <b>" + fmtv(d.rep, 4) + "</b>로 재해석", "event");
  }
  prevLb = d.lb;
}

placePriorBaseline();
resetAll();
const io = new IntersectionObserver((entries) => {
  entries.forEach(e => { if (e.isIntersecting && !timer) { restartTimer(); io.disconnect(); } });
}, { threshold: 0.35 });
io.observe(document.querySelector(".pipe"));
// 중계 로그 접힘/펼침에 따라 iframe 높이를 실제 내용 높이에 맞게 조정
function fitFrame() {
  if (window.frameElement) {
    window.frameElement.style.height = (document.body.scrollHeight + 8) + "px";
  }
}
$("logdetails").addEventListener("toggle", fitFrame);
window.addEventListener("load", fitFrame);
</script>
</body>
</html>
"""


def _broadcast_rows(features, dto5_sequence, scenario_id: str = "F1") -> list[dict]:
    """현재 세션의 분 단위 실데이터를 중계용 행 목록으로 변환 (열 부재 시 None)

    DNN 엔진(Model/engines)이 사용 가능하면 분마다 DNN 판정도 함께 실음
    (dl = DNN 등급, dc = 모델 신뢰도, do = 위험 게이트 발동). 엔진이 없으면
    해당 키가 빠지고 위젯은 규칙 판정만 중계함 (기존 동작과 동일)

    시나리오 구분
      F1      분 단위 신호로 F1 엔진을 직접 호출 (기존 동작)
      그 외   F1 엔진을 부르지 않음. 종전에는 모든 시나리오 화면에서 F1 엔진을
              불러, torch 가 있는 환경에서는 F3, E2 같은 규칙 시나리오에도
              F1 모델 값이 "학습한 모델(DNN)"로 표시되는 문제가 있었음.
              DTO-5 시퀀스의 risk.source 가 dnn_v1 이면(그 시나리오 엔진이
              이미 추론한 값) DNN 판정으로 표기하고, 아니면 규칙 판정으로 표기
    """
    sid = str(scenario_id or "F1").upper()
    # 세션 전체 DNN 판정 (엔진 미설치, 실패 시 None — 중계는 그대로 진행)
    dnn_results = None
    if sid == "F1":
        try:
            from core import engine_bridge
            dnn_results = engine_bridge.predict_session(features, "F1")
        except Exception:
            dnn_results = None

    rows: list[dict] = []

    def _num(value, digits):
        try:
            v = float(value)
        except (TypeError, ValueError):
            return None
        if pd.isna(v):
            return None
        return round(v, digits)

    for i in range(len(features)):
        r = features.iloc[i]
        d = dto5_sequence[i] if i < len(dto5_sequence) else {}
        risk = d.get("risk") if isinstance(d, dict) and isinstance(d.get("risk"), dict) else {}
        fatigue = d.get("fatigue") if isinstance(d, dict) and isinstance(d.get("fatigue"), dict) else {}
        alerts = d.get("alerts") if isinstance(d, dict) else None
        alert_title = None
        if isinstance(alerts, list) and alerts and isinstance(alerts[0], dict):
            alert_title = alerts[0].get("title")
        steps = _num(r.get("steps_1min"), 0)

        def _clip01(v):
            return None if v is None else max(0.0, min(1.0, v))

        # e1, e2 대입식 표기용 구성 요소 (f1_model.compute_e1_e2와 동일 정규화)
        # 11차 확정(안 2) — 두 심박 축은 기준점 위 초과분만 잼 (f1_model과 동일식).
        # 화면 대입식이 모델과 다른 공식이면 표시 e1과 구성 요소가 어긋남
        from Model.f1_model import RATIO_CEILING, RATIO_HIKE_FLOOR, Z_BASE, Z_MAX
        hrr_v = _num(r.get("hr_ratio_maxhr"), 3)
        hrr_c = (_clip01(round((hrr_v - RATIO_HIKE_FLOOR)
                               / (RATIO_CEILING - RATIO_HIKE_FLOOR), 2))
                 if hrr_v is not None else None)
        spo2_v = _num(r.get("spo2_min_pct"), 1)
        sdrop_c = _clip01(round((98 - spo2_v) / 8, 2)) if spo2_v is not None else None
        hrz_v = _num(r.get("hr_z_personal"), 2)
        hrz_c = (_clip01(round((hrz_v - Z_BASE) / (Z_MAX - Z_BASE), 2))
                 if hrz_v is not None else None)
        spd_v = _num(r.get("speed_mean_mpm"), 1)
        move_c = None
        if steps is not None and spd_v is not None:
            step_drop = max(0.0, min(1.0, (90 - steps) / 90))
            speed_drop = max(0.0, min(1.0, (52 - spd_v) / 52))
            move_c = round(0.5 * step_drop + 0.5 * speed_drop, 2)
        accu_v = _num(r.get("cumulative_min"), 0)
        accu_c = _clip01(round(accu_v / 120, 2)) if accu_v is not None else None
        heat_v = _num(r.get("heat_index"), 1)
        acc_prior = _num(r.get("accident_prior"), 2)
        env_c = None
        if heat_v is not None and acc_prior is not None:
            heat_n = max(0.0, min(1.0, (heat_v - 28) / 10))
            env_c = round(0.6 * heat_n + 0.4 * max(0.0, min(1.0, acc_prior)), 2)

        # 이번 분의 DNN 판정 (엔진 없으면 None — 규칙 값으로 강등 표시)
        dnn = (dnn_results[i]
               if dnn_results is not None and i < len(dnn_results) else None)

        item = {
            "b1": hrr_c, "b2": sdrop_c, "b3": hrz_c,
            "mv": move_c, "ac": accu_c, "ev": env_c,
            "m": int(_num(r.get("minute_idx"), 0) if _num(r.get("minute_idx"), 0) is not None else i),
            "hr": _num(r.get("hr_mean_bpm"), 1),
            "spo2": _num(r.get("spo2_min_pct"), 1),
            "steps": int(steps) if steps is not None else None,
            "spd": _num(r.get("speed_mean_mpm"), 1),
            "hrr": _num(r.get("hr_ratio_maxhr"), 3),
            "hrz": _num(r.get("hr_z_personal"), 2),
            "e1": _num(risk.get("e1_biometric"), 4),
            "e2": _num(risk.get("e2_combined"), 4),
            "rep": _num(risk.get("representative"), 4) or 0.0,
            "lb": str(risk.get("label") or "-"),
            "fs": str(fatigue.get("state") or "-"),
            "al": alert_title,
            "eng": "rule",
            "dc": None,
            "do": 0,
        }
        if dnn is None and sid != "F1" and risk.get("source") == "dnn_v1":
            # 시나리오 엔진이 DTO-5 생성 단계에서 이미 추론한 값 (점수, 등급 그대로)
            item["eng"] = "dnn"
        if dnn is not None:
            # [3]은 DNN 출력이 정본 — 점수 e1, e2와 등급을 DNN 값으로 교체.
            # 알림(al)과 피로 상태(fs)는 파이프라인 발행 기록이라 유지
            d_e1 = _num(dnn.get("e1"), 4)
            d_e2 = _num(dnn.get("e2"), 4)
            item.update({
                "e1": d_e1,
                "e2": d_e2,
                "rep": max(d_e1 or 0.0, d_e2 or 0.0),
                "lb": str(dnn.get("risk_level") or item["lb"]),
                "eng": "dnn",
                "dc": _num(dnn.get("confidence"), 2),
                "do": (1 if dnn.get("rule_override") else 0),
            })
        rows.append(item)
    return rows


def render_training_progress_mockup(scenario_id: str) -> None:
    """[3] 하단: 모델 계산 과정 라이브 중계 — 선택한 세션의 실데이터가 분 단위로
    모델을 통과하는 전 과정(수신, 변환, 계산, 판정, 전송)을 끊김 없이 재생"""
    sid = str(scenario_id or "F1").upper()
    # 페이지 렌더러가 담아 둔 현재 세션 데이터 (세션 변경 시 함께 갱신)
    feed = st.session_state.get("_broadcast_feed")
    data_json = None
    has_dnn = False
    if feed is not None:
        features, dto5_sequence = feed
        if features is not None and len(features) > 0:
            rows = _broadcast_rows(features, dto5_sequence, sid)
            has_dnn = any(r.get("eng") == "dnn" for r in rows)
            data_json = json.dumps(rows, ensure_ascii=False)

    html = _P3_ANIM_HTML
    if data_json:
        d0 = html.index("const DATA = ") + len("const DATA = ")
        d1 = html.index(";", d0)
        html = html[:d0] + data_json + html[d1:]

    st.markdown('<div class="model-section-gap"></div>', unsafe_allow_html=True)
    render_subsection("모델 계산 과정")
    # 안내 문구: 시나리오의 판정 경로(F1 엔진, 시나리오 엔진, 확정 규칙)에 맞춰 구분
    try:
        from core.engine_bridge import dnn_serving_enabled
        dnn_expected = dnn_serving_enabled(sid)
    except Exception:
        dnn_expected = False
    if has_dnn and sid == "F1":
        _dnn_note = (
            ' 3번 계산과 4번 판정 칸의 값은 학습한 모델(DNN)이 낸 것입니다. '
            '모델이 그 등급이라고 확신하는 정도는 아래 중계 로그에 모델 신뢰도로 적습니다 '
            '(100%면 다른 등급일 가능성을 거의 안 본다는 뜻입니다). '
            '이중 안전장치로, 확정 공식으로 계산한 위험 점수가 0.85를 넘으면 '
            '모델 판정과 관계없이 위험으로 올립니다. '
            '5번 알림은 모델이 그때그때 내는 것이 아니라 파이프라인이 이미 발행한 기록입니다.'
        )
    elif has_dnn:
        _dnn_note = (
            f' 3번 계산과 4번 판정 칸의 값은 {sid} 시나리오의 학습한 모델(DNN)이 낸 것입니다. '
            '5번 알림은 모델이 그때그때 내는 것이 아니라 파이프라인이 이미 발행한 기록입니다.'
        )
    elif data_json and dnn_expected:
        _dnn_note = " (DNN 엔진 미연결 — 규칙 공식 값으로 중계 중)"
    elif data_json:
        _dnn_note = f" {sid} 시나리오는 확정 규칙 공식으로 판정하며, 3번과 4번 칸은 그 공식의 계산 값입니다."
    else:
        _dnn_note = ""
    st.markdown(
        (
            '<div class="panel-description">'
            '선택한 세션의 실제 데이터가 분 단위로 모델을 통과하는 전 과정을 중계합니다.'
            f'{_dnn_note}'
            '</div>'
        ),
        unsafe_allow_html=True,
    )
    # 중계 로그 접힘 상태 기준 높이 (펼치면 내부 fitFrame이 iframe 높이 재조정)
    _st_components.html(html, height=624, scrolling=False)


def render_adaptation_mockup(scenario_id: str, row=None) -> None:
    """[5] 개인화 중계 — 선택 세션의 실제 초반 30분 관측을 실제 적응 로직
    (PersonalBaselineAdapter)에 1분씩 넣어 기준 심박 조정 과정을 재생.
    F1 계열(심박 기반 개인화) 데이터가 아닐 때는 표시하지 않음"""
    feed = st.session_state.get("_broadcast_feed")
    if feed is None or row is None:
        return
    features, _seq = feed
    if features is None or len(features) < 31 or "hr_mean_bpm" not in features.columns:
        return

    try:
        from Model.personal_baseline import PersonalBaselineAdapter, personalized_features
        from Model.f1_model import infer_f1
        from utils.explanation import complete_f1_inputs, ref_hr_baseline

        row_dict = complete_f1_inputs(row)
        row_dict["ts"] = str(row_dict.get("ts"))
        baseline = ref_hr_baseline(row)
        prior = {"prior_mean": baseline["rest_hr"], "prior_std": baseline["rest_std"]}
        hr_obs = [float(features.iloc[i]["hr_mean_bpm"]) for i in range(30)]

        adapt_rows: list[dict] = []
        for k in range(0, 31):
            if k == 0:
                adapter = PersonalBaselineAdapter(**prior)
            else:
                adapter = PersonalBaselineAdapter.from_support(hr_obs[:k], **prior)
            d = infer_f1(personalized_features(dict(row_dict), adapter))
            summary = adapter.summary()
            adapt_rows.append({
                "k": k,
                "obs": round(hr_obs[k - 1], 1) if k > 0 else None,
                "base": round(float(summary.get("adapted_mean")), 1),
                "lam": round(float(summary.get("lambda", 0)) * 100),
                "rep": round(float(d["risk"]["representative"]), 4),
                "lb": str(d["risk"]["label"]),
            })
        cur_hr = f"{float(row_dict.get('hr_mean_bpm')):.1f}"
        rep0 = adapt_rows[0]["rep"]
        prior_text = f"{prior['prior_mean']:.1f}"
    except Exception:
        # 적응 계산이 불가능한 세션(다른 시나리오 데이터 등)은 섹션 미표시
        return

    html = (
        _P5_LIVE_HTML
        .replace("__ADAPT__", json.dumps(adapt_rows, ensure_ascii=False))
        .replace("__CUR_HR__", cur_hr)
        .replace("__REP0_PCT__", f"{rep0 * 100:.2f}")
        .replace("__REP0__", f"{rep0:.4f}")
        .replace("__PRIOR__", prior_text)
    )

    # 소제목 위 간격 48px 실측 규격 (흐름 카드 아래 배치 기준)
    st.markdown('<div class="model-section-gap"></div>', unsafe_allow_html=True)
    render_subsection("개인화 과정")
    st.markdown(
        (
            '<div class="panel-description">'
            '선택한 세션의 실제 초반 30분 심박 관측을 실제 적응 로직에 1분씩 넣어, 기준 심박이 개인 맞춤으로 조정되는 과정을 중계합니다.'
            '</div>'
        ),
        unsafe_allow_html=True,
    )
    # 중계 로그 접힘 상태 기준 높이 (펼치면 내부 fitFrame이 iframe 높이 재조정)
    _st_components.html(html, height=719, scrolling=False)
