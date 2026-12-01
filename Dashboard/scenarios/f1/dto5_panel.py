# [6] DTO-5 Output Panel
# 최종 AI 분석 결과가 아이나비 서버로 전달될 DTO-5 구조

from __future__ import annotations

import pandas as pd
import streamlit as st

from components.panel_kit import (
    render_subsection,
    render_panel_banner,
    render_json_expander,
    render_location_map,
    render_panel_header,
    server_icon_b64,
)
from components.panel_kit import BUBBLE_COLORS
from core import dto5_spec
from utils.explanation import to_float


def _fmt_float(value: object, digits: int = 4) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except Exception:
        return "-"


def _est_min_text(value: object) -> str:
    """예상 시간 표기. 반올림 0분(보행 50m/분 기준 25m 안쪽)은 "약 0분" 대신 "1분 미만"으로 표기"""
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return "-"
    return "1분 미만" if minutes <= 0 else f"약 {minutes}분"


def _bubble_block(label: str, value: object, tooltip: str | None = None, wide: bool = False) -> str:
    """말풍선 내부 라벨+값 블록. 툴팁 HTML(<br /> 포함)을 그대로 허용한다."""
    if tooltip:
        wide_class = " dto1-tooltip-wide" if wide else ""
        label_html = (
            '<div class="dto1-label-row">'
            f'<div class="dto1-label">{label}</div>'
            f'<span class="dto1-tooltip{wide_class}" aria-label="설명 보기">i'
            f'<span class="dto1-tooltip-text">{tooltip}</span>'
            '</span>'
            '</div>'
        )
    else:
        label_html = f'<div class="dto1-label">{label}</div>'
    return f'<div class="dto1-block">{label_html}<div class="dto1-value">{value}</div></div>'


def _quad_bubble(index: int, title: str, blocks_html: str, horizontal: bool = True) -> str:
    color = BUBBLE_COLORS[index % len(BUBBLE_COLORS)]
    if horizontal:
        blocks_html = f'<div class="dto5-quad-row">{blocks_html}</div>'
    return (
        f'<div class="dto1-bubble dto5-quad-bubble" style="--bubble:{color};">'
        f'<div class="dto1-bubble-title">{title}</div>'
        f'{blocks_html}'
        '</div>'
    )


def render_dto5_panel(row: pd.Series, dto5: dict, reason_text: str,
                      active_alert: dict | None = None) -> None:
    del reason_text
    render_panel_banner(6, "DTO-5 Output Panel", "사용자 앱에 뜨는 알림과 서버로 보내는 결과")

    risk = dto5.get("risk", {})
    fatigue = dto5.get("fatigue", {})
    nearest_shelter = fatigue.get("nearest_shelter")
    alerts = dto5.get("alerts") or []
    first_alert = alerts[0] if alerts else {}
    # 이 분에 새로 발송된 알림이 없으면, 상태가 유지되는 동안 유효한 직전 알림을 표시
    carried = None
    if not first_alert and isinstance(active_alert, dict) and active_alert.get("alert"):
        first_alert = active_alert["alert"]
        carried = active_alert

    render_subsection("DTO-5 핵심 필드", first=True)

    # DTO v1.5 기준 risk 객체는 e1_biometric, e2_combined, representative 3개 필드로 구성
    # (risk.level은 v1.2에서 제거되어 alerts[].level로 일원화됨)
    risk_html = (
        _bubble_block(
            "representative",
            _fmt_float(risk.get("representative")),
            "대표 위험도<br />e1_biometric과 e2_combined 중 최대값",
        )
        + _bubble_block("e1_biometric", _fmt_float(risk.get("e1_biometric")))
        + _bubble_block("e2_combined", _fmt_float(risk.get("e2_combined")))
    )
    # DTO-5에 confidence 값이 없으면 자리표시 대시 대신 미산출 사유를 표기
    confidence_text = _fmt_float(fatigue.get("confidence"))
    if confidence_text == "-":
        confidence_text = "미산출 (DTO-5 미포함)"
    fatigue_html = (
        _bubble_block("fatigue_state", fatigue.get("state", "-"))
        + _bubble_block(
            "confidence",
            confidence_text,
            "피로 상태 판정에 대한 신뢰도<br />산출식: confidence = 0.5 + |representative - 0.65| × 1.5",
            wide=True,
        )
    )
    if isinstance(nearest_shelter, dict):
        # 이름 규약: pois.poi_name 이 유형명과 같은 점(200200 계곡 전량)은
        #   안내 문구로 못 씀. 그 사실을 툴팁에 남기고 유형명으로 표기함
        if nearest_shelter.get("name_usable", True):
            shelter_tip = ("safe_db pois 쉼터 코드 8종 실측 좌표에서<br />"
                           "현재 위치 기준 최근접 점으로 선택.<br />"
                           "개방 여부와 운영 시간은 pois 에 없음 &mdash; "
                           "위치는 실측이고 지금 쓸 수 있다는 것은 아님")
        else:
            shelter_tip = ("safe_db pois 쉼터 코드 8종 실측 좌표에서<br />"
                           "현재 위치 기준 최근접 점으로 선택.<br />"
                           "이 점은 고유 이름이 없어 유형명으로 표기함<br />"
                           "(개방 여부와 운영 시간도 pois 에 없음)")
        shelter_html = (
            _bubble_block(
                "추천 쉼터",
                nearest_shelter.get("name", "-"),
                shelter_tip,
                wide=True,
            )
            + _bubble_block("거리", f"{nearest_shelter.get('distance_m', '-')} m")
            + _bubble_block("예상 시간", _est_min_text(nearest_shelter.get("est_min")))
        )
    else:
        shelter_html = _bubble_block("추천 쉼터", "없음")
    # 표시 문구는 DTO v1.5 5.7.1 확정 문구 테이블로 고정 (모델 반환 문구와 무관)
    alert_level = first_alert.get("level")
    spec_phrase = (
        dto5_spec.alert_phrase("F1", int(alert_level))
        if isinstance(alert_level, int) and alert_level >= 1
        else None
    )
    if spec_phrase is not None:
        alert_title, alert_message = spec_phrase
    else:
        alert_title = dto5_spec.NO_ALERT_TITLE
        alert_message = dto5_spec.no_alert_message("F1")
    alert_html = (
        _bubble_block("level", str(alert_level) if first_alert else "-")
        + _bubble_block("제목", alert_title)
        + _bubble_block("메시지", alert_message)
    )
    if carried is not None:
        sent_minute = carried.get("minute")
        sent_text = (f"{int(sent_minute)}분차 발송" if isinstance(sent_minute, (int, float))
                     else f"{int(carried.get('index', 0))}분차 발송")
        alert_html += _bubble_block(
            "발송 시점",
            f"{sent_text}, 현재 유지 중",
            "알림은 피로 상태가 올라간 분에 한 번 발송되고<br />"
            "상태가 내려갈 때까지 유효함 (같은 알림을 매분 다시 보내지 않음)",
            wide=True,
        )

    # 나비형 4분할 + 중앙 서버 아이콘
    st.markdown(
        (
            '<div class="dto5-quad">'
            + _quad_bubble(0, "Risk", risk_html)
            + _quad_bubble(1, "Fatigue", fatigue_html)
            + _quad_bubble(2, "Nearest Shelter", shelter_html)
            + _quad_bubble(3, "Alert", alert_html)
            + '</div>'
        ),
        unsafe_allow_html=True,
    )

    # DTO-5 상세 보기 (나비 구성 바로 아래로 이동)
    # user_location은 DTO-5 최상위 필드 (v1.5 규격 — row 좌표를 규격 위치로 승격)
    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    _lat = to_float(row.get("user_lat"), default=None)
    _lon = to_float(row.get("user_lon"), default=None)
    display_dto5 = (
        {"user_location": {"lat": _lat, "lon": _lon}, **dto5}
        if isinstance(dto5, dict) and dto5 and _lat and _lon
        else dto5
    )
    render_json_expander(display_dto5)

    st.markdown('<div class="dto5-section-gap"></div>', unsafe_allow_html=True)
    render_subsection("현재 위치(user_location)와 추천 쉼터")
    # 추천 쉼터가 없어도 현재 위치가 수집되어 있으면 지도 표시
    user_lat = to_float(row.get("user_lat"), default=None)
    user_lon = to_float(row.get("user_lon"), default=None)
    has_user_location = user_lat is not None and user_lon is not None
    has_shelter = isinstance(nearest_shelter, dict) and nearest_shelter.get("lat") is not None

    points: list[dict] = []
    legend: list[tuple[str, str]] = []
    if has_user_location:
        points.append({"lat": user_lat, "lon": user_lon, "label": "현재 위치", "kind": "current"})
        legend.append(("dot-blue", "현재 위치"))
    if has_shelter:
        shelter_name = nearest_shelter.get("name") or "쉼터"
        points.append(
            {
                "lat": to_float(nearest_shelter.get("lat")),
                "lon": to_float(nearest_shelter.get("lon")),
                "label": "",
                "kind": "shelter",
                "marker": "house",
                "color": [37, 99, 235, 240],
                "tooltip": f"추천 쉼터: {shelter_name}",
            }
        )
        legend.append(("icon:#2563eb:house", "추천 쉼터"))

    if points:
        render_location_map(points=points, zoom=13.25, legend=legend)
        # 쉼터가 안 찍힌 경우에도 안내 박스를 두지 않음. 지도에 현재 위치만
        #   보이는 것으로 상태가 이미 드러나고, 정박점 사유를 박스로 띄우면
        #   화면마다 안내가 쌓임 (2026-08-25 방침)
    else:
        # 좌표가 없으면 지도를 그리지 않음. 안내 박스는 두지 않음
        pass