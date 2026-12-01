# 실시간 모니터링 페이지 (BETA)
# 특정 관찰 대상(세션/사용자)을 선택해 유입값을 스트리밍으로 관찰하고,
# 워치 유입값을 인위적으로 변동시키는 이벤트 주입으로 위험 반응을 확인

# 성능 원칙:
#  - 이 페이지 모듈은 monitor 페이지 진입 시점에만 import된다 (main.py lazy import)
#  - 자동 갱신은 st.fragment(run_every=...)로 갱신 영역만 부분 rerun
#    → 9종 시나리오가 붙어도 다른 페이지 성능에 영향을 주지 않음
#  - 차트는 최근 window 구간만 slice해서 그림 (전체 시계열 렌더 금지)

from __future__ import annotations

from typing import Any, Callable
from urllib.parse import quote

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

from components.layout import render_risk_gauge, safe_html
from components.sidebar import render_sidebar_topbar
from components.panel_kit import render_location_map, render_subsection
from components.sidebar import render_sidebar_links
from core.registry import SCENARIOS
from core import trainset
from scenarios.common import render_back_buttons, render_payload_messages, render_source_waiting_card
from monitor.charts import (
    _metric_card,
    _render_metric_sparkline,
    _series_with_injection,
)
from monitor.history import _render_alert_log, _render_risk_history_compare
from monitor.injection import (
    INJECT_HR_RANGE,
    INJECT_HR_STEP,
    INJECT_SPO2_RANGE,
    INJECT_SPO2_STEP,
    INJECT_STEPS_RANGE,
    INJECT_STEPS_STEP,
    _injected_feature_dict,
)
from monitor.session_list import _render_session_list
from monitor.session_registry import discover_sessions, load_entry_payload
from monitor.state import _get_state, _set_state, wallclock_pos
from utils.explanation import format_profile, to_float

# F1 모델 함수는 Model/ (B 영역)의 확정 공식을 그대로 재사용한다.
from Model.f1_model import compute_e1_e2, judge_fatigue

REFRESH_OPTIONS = {"수동": None, "2초": 2, "5초": 5}


# 수신 소스 모드. CSV 리플레이는 미래 데이터를 미리 알지만 실시간 소스는 알 수 없다.
# safe_db 폴링 또는 REST 수신으로 전환 시 False로 바꾸면 리플레이 전용 UI(빨리 감기)가 숨겨진다.
SOURCE_IS_REPLAY = True

# 데이터 소스 선택 라디오 노출 여부. False면 사이드바에서 숨기고 항상 실시간(safe_db).
# 시연(CSV 리플레이)이 필요한 발표 때 True로 되돌리면 기존 전환 UI가 그대로 복원됨
SHOW_SOURCE_RADIO = True










# 세션 좌표 기반 산 이름 표시용 참조 좌표 (대략적 중심점, 근접 판정 전용).
# 산출물(Input)에 산 이름 필드가 추가되면 그 값을 우선 사용하도록 교체 예정.
MOUNTAIN_REFS = [
    ("청계산", 37.42, 127.06),
    ("관악산", 37.44, 126.96),
    ("북한산", 37.66, 126.98),
    ("도봉산", 37.70, 127.01),
    ("수락산", 37.69, 127.08),
    ("불암산", 37.66, 127.09),
]


# 지도 알림 지점의 등급 표기: 라벨, 등급 공통 색(session_list의 GRADE_DOT_COLOR와 동일)
_MAP_GRADE = {
    1: ("주의", "d99a1b", [217, 154, 27, 235]),
    2: ("경고", "e07a2f", [224, 122, 47, 235]),
    3: ("위험", "c83e3e", [200, 62, 62, 240]),
}


# 이동 경로 표기 (분 단위 GPS 궤적)
#   학습셋 세션에 user_lat, user_lon이 분 단위로 들어 있어 궤적을 그릴 수 있다
#   현재 시점을 끝점으로 하는 선만 그린다 (이후 구간은 미표시)
_TRACK_HEX = "2e6b35"        # 이동 경로 (진초록)

# 좌표 정제 기준
#
#   실 GPS 궤적에는 측정 초반에 직전 위치가 그대로 찍히는 사례가 있다.
#   서울에서 앱을 켜 두고 산에 도착해 산행을 시작하면 첫 좌표가 서울로 남아,
#   그 점과 실제 산행 구간을 이어 그리면 수십 km 직선이 지도를 가로지른다.
#   (관제 화면에서 실제로 관측된 현상)
#
#   그래서 세 단계로 걸러낸다
#     1) 국내 좌표 범위 밖 제거 — POI 검증에서 쓴 것과 같은 경계
#     2) 세션 마지막 좌표에서 지나치게 먼 점 제거 — 한 세션이 30 km를 넘지 않음
#     3) 도보로 불가능한 도약에서 선을 끊음 — 이어 붙이지 않고 나눠 그림
#
#   3)이 중요하다. 튀는 점을 지우는 것만으로는 중간에 섞인 이상값을 못 막고,
#   억지로 이어 붙이면 없던 이동을 그린 셈이 되므로 선을 끊는 편이 정확하다
_TRACK_LAT_RANGE = (33.0, 39.5)
_TRACK_LON_RANGE = (124.0, 132.0)
_TRACK_MAX_FROM_CENTER_M = 30_000.0   # 궤적 중앙에서 이 거리를 넘으면 이상값
_TRACK_MAX_STEP_M = 2_000.0           # 1분에 2 km 초과는 도보 불가
_TRACK_ANCHOR_SCAN = 40               # 기준점 후보 최대 개수 (긴 궤적은 균등 추출)
#   40개면 전체의 2.5% 이상을 차지하는 무리마다 후보가 하나씩 들어감.
#   이상값은 정의상 소수이므로 이 정도로 충분하고, 3,000점 궤적에서 30 ms 수준임


def _step_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """국소 평면 근사 거리 (m). 수 km 이내 비교 전용"""
    import math

    dlat = (lat2 - lat1) * 111_320.0
    dlon = (lon2 - lon1) * 111_320.0 * math.cos(math.radians((lat1 + lat2) / 2.0))
    return math.hypot(dlat, dlon)


def _clean_track(features: pd.DataFrame) -> list[tuple[int, float, float]]:
    """(행 위치, 위도, 경도) 목록. 이상 좌표를 걸러낸 결과

    행 위치를 함께 돌려주는 이유는 재생 위치(pos)와 대조해야 하기 때문임.
    행을 지우고 다시 번호를 매기면 현재 시점 판정이 어긋난다

    기준점을 "가장 많은 점을 끌어모으는 좌표"로 잡은 이유
      후보를 셋 검토했음
        재생 위치  프레임마다 달라져 지도 중심이 움직이고 화면이 깜빡임
        중앙값     궤적이 두 무리로 갈리면(서울 절반, 산 절반) 두 무리 사이에
                   놓여 양쪽이 다 남거나 다 사라짐
        끝점       이상값이 뒤에 오는 경우를 못 막음 (앞뒤 둘 다 관측 가능)
      가장 많은 점을 모으는 좌표는 재생과 무관해 세션 안에서 고정이고,
      이상값은 정의상 소수이므로 기준점이 될 수 없음
    """
    if features.empty or "user_lat" not in features.columns or "user_lon" not in features.columns:
        return []
    lats = features["user_lat"].to_numpy()
    lons = features["user_lon"].to_numpy()

    # 1) 국내 좌표 범위 안이고 0이 아닌 점만
    kept: list[tuple[int, float, float]] = []
    for index, (lat, lon) in enumerate(zip(lats, lons)):
        try:
            lat_f, lon_f = float(lat), float(lon)
        except (TypeError, ValueError):
            continue
        if pd.isna(lat_f) or pd.isna(lon_f) or lat_f == 0 or lon_f == 0:
            continue
        if not (_TRACK_LAT_RANGE[0] <= lat_f <= _TRACK_LAT_RANGE[1]):
            continue
        if not (_TRACK_LON_RANGE[0] <= lon_f <= _TRACK_LON_RANGE[1]):
            continue
        kept.append((index, lat_f, lon_f))
    if len(kept) < 2:
        return kept

    # 2) 가장 많은 점을 끌어모으는 좌표를 기준점으로 삼고, 그 반경 밖을 제거
    #    끝점이나 중앙값을 기준으로 쓰면 이상값이 그 자리에 앉는 경우를 못 막음
    #    (앞에 서울 좌표가 오는 경우와 뒤에 오는 경우가 둘 다 관측 가능함)
    candidates = kept if len(kept) <= _TRACK_ANCHOR_SCAN else kept[:: len(kept) // _TRACK_ANCHOR_SCAN]
    best_anchor, best_count = kept[0], -1
    for cand in candidates:
        count = sum(
            1 for q in kept
            if _step_m(cand[1], cand[2], q[1], q[2]) <= _TRACK_MAX_FROM_CENTER_M
        )
        if count > best_count:
            best_anchor, best_count = cand, count
    return [
        q for q in kept
        if _step_m(best_anchor[1], best_anchor[2], q[1], q[2]) <= _TRACK_MAX_FROM_CENTER_M
    ]


def _track_segments(points: list[tuple[int, float, float]]) -> list[list[tuple[int, float, float]]]:
    """도보로 불가능한 도약에서 끊은 구간 목록 (2점 이상인 구간만)"""
    segments: list[list[tuple[int, float, float]]] = []
    current: list[tuple[int, float, float]] = []
    for point in points:
        if current:
            prev = current[-1]
            gap_min = max(1, point[0] - prev[0])
            # 사이 행이 걸러졌으면 그만큼 시간이 흐른 것으로 보고 허용치를 늘림
            if _step_m(prev[1], prev[2], point[1], point[2]) > _TRACK_MAX_STEP_M * gap_min:
                if len(current) >= 2:
                    segments.append(current)
                current = []
        current.append(point)
    if len(current) >= 2:
        segments.append(current)
    return segments


def _track_layers(features: pd.DataFrame, pos: int) -> tuple[list[dict], list[dict]]:
    """세션 시작부터 현재 시점까지의 이동 경로 path 목록

    반환: (paths, points). points는 항상 빈 목록이며 호출부 형태 유지용임.
    이상 좌표에서 끊긴 구간은 각각 별개 선으로 그리며, 억지로 이어 붙이지 않는다

    선에는 tooltip을 넣지 않는다 — panel_kit이 tooltip 유무로 pickable을 정하므로
    선이 pickable이 되면 알림 지점 클릭 선택을 가로챌 수 있다
    """
    cleaned = [p for p in _clean_track(features) if p[0] <= int(pos)]
    paths = [
        {
            # deck.gl PathLayer는 [경도, 위도] 순서
            "path": [[p[2], p[1]] for p in segment],
            "color": [46, 107, 53, 225],
            "width": 5,
        }
        for segment in _track_segments(cleaned)
    ]
    return paths, []


def _demo_track_layers(demo: dict, pos: int) -> list[dict]:
    """시연 경로 path 목록 (실측 궤적과 같은 형식, 같은 색)

    시연 경로는 코스 폴리라인 위를 따라가므로 도약이 없어 구간을 끊지 않음
    """
    total = min(int(pos) + 1, len(demo["lat"]))
    if total < 2:
        return []
    return [{
        # deck.gl PathLayer는 [경도, 위도] 순서
        "path": [[float(demo["lon"][i]), float(demo["lat"][i])] for i in range(total)],
        "color": [46, 107, 53, 225],
        "width": 5,
    }]


def _track_center(features: pd.DataFrame) -> tuple[float, float] | None:
    """세션 GPS 궤적의 경계 상자 중심 (세션 안에서 변하지 않는 값)

    자동 갱신 화면의 지도 중심으로 씀. 현재 위치를 중심으로 두면 갱신마다
    중심이 이동해 deck.gl 시점이 다시 잡히고 화면이 튀어 보임

    정제된 좌표만 쓴다 — 이상값 하나가 남으면 경계 상자가 수십 km로 벌어져
    지도가 과도하게 축소된다 (관제 화면에서 관측된 현상)
    """
    cleaned = _clean_track(features)
    if not cleaned:
        return None
    lats = [p[1] for p in cleaned]
    lons = [p[2] for p in cleaned]
    return ((min(lats) + max(lats)) / 2.0, (min(lons) + max(lons)) / 2.0)


def _map_center_follow(
    scenario_id: str, target: str, lat: float, lon: float, threshold_m: float = 1200.0,
) -> tuple[float, float] | None:
    """현재 위치를 따라가는 지도 중심 (임계 거리 초과 시에만 재중심하는 방식)

    매 갱신마다 현재 위치를 중심으로 쓰면 시점이 계속 다시 잡혀 화면이 튀고,
    궤적 경계 상자 중심으로 고정하면 이동 범위가 넓은 세션에서 현재 위치가
    화면 밖으로 밀려나는 문제가 있음. 따라서 마지막으로 적용한 중심을 유지하다가
    현재 위치가 임계 거리(기본 1.2km, zoom 13.5 화면 반경의 절반 수준) 이상
    벗어난 때에만 현재 위치로 재중심하는 절충
    """
    if not lat or not lon:
        return None
    prev = _get_state(scenario_id, target, "map_center", None)
    if (
        isinstance(prev, (tuple, list)) and len(prev) == 2
        and _step_m(float(prev[0]), float(prev[1]), lat, lon) < threshold_m
    ):
        return float(prev[0]), float(prev[1])
    _set_state(scenario_id, target, "map_center", (lat, lon))
    return lat, lon


def _alert_map_points(payload, pos: int, demo: dict | None = None) -> list[dict]:
    """알림이 발송된 분의 좌표 목록 생성 (지도 표시용).

    분 단위 feature(좌표)와 DTO-5(정식 판정)가 같은 인덱스로 정렬되어 있어
    알림 발송 분의 위치를 그대로 지도 점으로 변환할 수 있다.
    점에는 등급 색과 클릭 연동용 분 인덱스(minute)를 포함 (점 위 글씨 없음).
    리플레이 모드에서는 현재 재생 위치까지만 표시 (미래 미공개).

    demo가 있으면(F1 전용 학습셋처럼 좌표 컬럼이 없는 세션) 시연 경로의
    같은 분 좌표를 씀. 이것이 없으면 CSV 리플레이에서는 알림이 떠도 지도에
    점이 하나도 찍히지 않았음 (실 DB 세션만 좌표가 있어 점이 보였음)
    """
    points: list[dict] = []
    if payload.features.empty:
        return points
    total = min(int(pos) + 1, payload.item_count)
    for i in range(total):
        dto5 = payload.dto5_at(i)
        if not dto5.get("alerts"):
            continue
        risk = dto5.get("risk") or {}
        try:
            level = int(risk.get("level") or 0)
        except (TypeError, ValueError):
            level = 0
        label, grade_hex, rgba = _MAP_GRADE.get(level, _MAP_GRADE[1])
        if demo is not None:
            index = min(max(i, 0), len(demo["lat"]) - 1)
            lat, lon = float(demo["lat"][index]), float(demo["lon"][index])
        else:
            row = payload.row_at(i)
            lat = to_float(row.get("user_lat"))
            lon = to_float(row.get("user_lon"))
        if not lat or not lon:
            continue
        # 마우스오버 툴팁: 등급명 아래에 발생 날짜와 시각(KST) 두 줄 표기
        ts_text = ""
        ts_raw = dto5.get("ts")
        if ts_raw:
            try:
                ts_text = "\n" + pd.to_datetime(ts_raw, utc=True).tz_convert("Asia/Seoul").strftime("%Y-%m-%d %H:%M")
            except Exception:
                ts_text = ""
        points.append({
            "lat": lat, "lon": lon,
            "label": "",                        # 점 위 글씨 없음 (색과 범례로만 구분)
            "grade": label,
            "tooltip": (f"{label} 알림{ts_text}"
                        + ("\n시연 경로 위 위치 (실측 좌표 아님)" if demo is not None else "")),
            "kind": "alert", "color": list(rgba),
            "grade_hex": grade_hex, "minute": i,
        })
    return points


# 수신 중 판정 창(분): 최종 수신이 이 시간 이내면 "LIVE 수신 중"
# (db_source.LIVE_WINDOW_MIN과 동일 기준 — 세션 목록의 "산행 중" 배지와 일치)
LIVE_RECV_WINDOW_MIN = 10


def _last_recv_minutes() -> float | None:
    """현재 선택된 실 DB 세션의 최종 수신 경과 시간(분). 판정 불가 시 None.

    DB의 naive timestamp는 UTC 확정(Step2)이라 UTC 현재 시각과 비교한다.
    """
    session_id = st.session_state.get("_monitor_db_session_id")
    if not session_id:
        return None
    try:
        from core import db_source

        stats = db_source.session_stats_map().get(str(session_id)) or {}
        last_ts = stats.get("last_ts")
        if last_ts is None:
            return None
        last = pd.to_datetime(last_ts)
        if last.tzinfo is not None:
            last = last.tz_convert(None)
        delta = pd.Timestamp.utcnow().tz_localize(None) - last
        return max(0.0, delta.total_seconds() / 60.0)
    except Exception:
        return None


def _elapsed_text(minutes: float) -> str:
    """경과 시간 표기: 분, 시간, 일 단위로 축약"""
    if minutes < 60:
        return f"{int(minutes)}분"
    if minutes < 60 * 24:
        return f"{int(minutes // 60)}시간"
    return f"{int(minutes // (60 * 24))}일"


def _nearest_mountain(lat: float, lon: float, max_deg: float = 0.045) -> str | None:
    """세션 좌표에서 가장 가까운 참조 산 이름. 반경(약 5km) 밖이면 None.

    산 중심점 기준 직선거리라 등산 여부 판정이 아닌 이름 병기 용도.
    GPX 또는 trail_nodes 적재 시 등산로와의 거리 기준으로 교체 예정.
    """
    if not lat or not lon:
        return None
    best_name, best_dist = None, max_deg
    for name, m_lat, m_lon in MOUNTAIN_REFS:
        dist = ((lat - m_lat) ** 2 + (lon - m_lon) ** 2) ** 0.5
        if dist < best_dist:
            best_name, best_dist = name, dist
    return best_name


def _render_live_area(
    payload,
    scenario_id: str,
    target: str,
    window: int,
    in_fragment: bool = False,
    live_source: bool = False,
) -> None:
    """벽시계 기준 현재 수신 시점 상태를 렌더링한다.

    재생 위치는 상태 저장 없이 현재 시각에서 계산하므로(wallclock_pos),
    모든 세션이 동시에 진행되고 페이지 이탈이나 새로고침과 무관하게 이어진다.
    순환 구간은 첫 알림 직전부터 세션 끝까지이며, 끝에 도달하면 그 시작점으로
    돌아간다 (알림이 없는 세션은 종전대로 전 구간 순환).
    """
    features = payload.features
    dto5_sequence = payload.dto5_sequence
    total = payload.item_count
    if total <= 0:
        return

    if live_source:
        # 실시간: 데이터에 존재하는 마지막 분이 곧 현재 시점 (벽시계 불필요)
        pos = total - 1
    else:
        # 시연 리플레이: 첫 알림 직전부터 순환 재생
        #   (목록 등급 점과 같은 판정을 쓰도록 session_registry의 함수를 재사용)
        from monitor.session_registry import alert_start_pos

        reps = [(item.get("risk") or {}).get("representative") for item in dto5_sequence]
        pos = wallclock_pos(total, scenario_id, target, alert_start_pos(reps))

    row = payload.row_at(pos)
    dto5 = payload.dto5_at(pos)
    risk = dto5.get("risk", {})
    fatigue = dto5.get("fatigue", {})
    rep = to_float(risk.get("representative"))

    # 배지 문구: 실 DB 수신 상태 우선, 시연 리플레이는 기존 문구 유지.
    # 기존 "LIVE 스트리밍"은 화면 재생 여부만 뜻해 데이터가 끊긴 세션도 LIVE로 보였으므로
    # 실 DB 세션은 최종 수신 경과 시간으로 "LIVE 수신 중 / 최근 수신 없음"을 구분한다
    recv_minutes = _last_recv_minutes() if live_source else None
    if recv_minutes is None:
        live_class, live_text = "", "LIVE 스트리밍"
    elif recv_minutes <= LIVE_RECV_WINDOW_MIN:
        live_class, live_text = "", "LIVE 수신 중"
    else:
        live_class = "paused"
        live_text = f"최근 수신 없음 ({_elapsed_text(recv_minutes)} 전 마지막 수신)"
    # 연령대 표기: 기존 산출물은 age_group, 학습셋은 원본 age 컬럼을 사용한다 (표시용 파생)
    profile_value = row.get("age_group") if not features.empty else None
    if (profile_value is None or (isinstance(profile_value, float) and pd.isna(profile_value))) and not features.empty:
        profile_value = trainset.display_age_group(row.get("age"))
    age_text = format_profile(profile_value)
    user_lat = to_float(row.get("user_lat")) if not features.empty else 0.0
    user_lon = to_float(row.get("user_lon")) if not features.empty else 0.0
    # 좌표가 없는 세션(F1 전용 학습셋)은 시연 경로로 대체함.
    #   실측 GPS 가 아니므로 지도 아래에 그 사실을 밝히고, 좌표가 있는 세션에서는
    #   demo_track 이 None 을 돌려주므로 실측을 덮지 않음
    from monitor.demo_track import demo_track as _demo_track

    demo = None if (user_lat and user_lon) else _demo_track(features)
    if demo is not None:
        index = min(max(int(pos), 0), len(demo["lat"]) - 1)
        user_lat, user_lon = float(demo["lat"][index]), float(demo["lon"][index])
    # [2] hr_z_personal 헤더 카드와 동일한 배경(#dfe6d6)에, 라벨은 회색 .95rem,
    # 값(synth25_kn003, 60대 등)은 헤더 글씨와 동일한 진초록(#2e6b35) 굵은 글씨
    def _status_pair(label_text: str, value_text: str) -> str:
        return (
            '<span style="display:inline-flex; align-items:baseline; gap:7px;">'
            f'<span style="color:#667085; font-size:.95rem; font-weight:500;">{safe_html(label_text)}</span>'
            f'<span style="color:#2e6b35; font-size:1.06rem; font-weight:800;">{safe_html(value_text)}</span>'
            '</span>'
        )
    # 위치 좌표 옆에 산 이름과 등산로까지의 거리를 괄호로 병기
    # (DTO-2 등산로 참조표 기준. 참조표 부재 시 기존 산 중심점 방식으로 폴백)
    from monitor.trail_ref import location_label

    loc_text = f"{user_lat:.5f}, {user_lon:.5f}"
    trail_label = location_label(user_lat, user_lon)
    if trail_label:
        loc_text += trail_label
    else:
        fallback_name = _nearest_mountain(user_lat, user_lon)
        if fallback_name:
            loc_text += f" ({fallback_name})"
    # 시연 경로일 때는 라벨에 그 사실을 적음 — 실측 좌표로 읽히면 안 됨
    loc_label = "위치 (시연)" if demo is not None else "위치"
    loc_pair = _status_pair(loc_label, loc_text) if (user_lat and user_lon) else ""
    st.markdown(
        (
            '<div style="display:flex; align-items:center; gap:16px; flex-wrap:wrap; '
            'margin:2px 0 14px; padding:14px 18px; border-radius:12px; background:#dfe6d6;">'
            f'<span class="monitor-live-pill {live_class}"><span class="monitor-live-dot"></span>{safe_html(live_text)}</span>'
            f'{_status_pair("관찰 대상", str(target))}'
            f'{_status_pair("연령대", str(age_text))}'
            f'{loc_pair}'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


    # 이벤트 주입 상태
    hr_boost = float(_get_state(scenario_id, target, "hr_boost", 0.0))
    spo2_drop = float(_get_state(scenario_id, target, "spo2_drop", 0.0))
    steps_delta = float(_get_state(scenario_id, target, "steps_delta", 0.0))
    inject_active = hr_boost != 0 or spo2_drop != 0 or steps_delta != 0
    injection_supported = scenario_id == "F1" and not features.empty

    injected: dict[str, Any] | None = None
    injected_rep: float | None = None
    injected_state: str | None = None
    if injection_supported and inject_active:
        injected = _injected_feature_dict(row, hr_boost, spo2_drop, steps_delta)
        e1_new, e2_new = compute_e1_e2(injected)
        injected_rep = max(e1_new, e2_new)
        injected_state = judge_fatigue(injected)

    # 현재 상태 카드
    display_hr = injected["hr_mean_bpm"] if injected else to_float(row.get("hr_mean_bpm"))
    display_spo2 = injected["spo2_min_pct"] if injected else to_float(row.get("spo2_min_pct"))
    display_steps = injected["steps_1min"] if injected else to_float(row.get("steps_1min"))
    display_speed = injected["speed_mean_mpm"] if injected else to_float(row.get("speed_mean_mpm"))
    display_rep = injected_rep if injected_rep is not None else rep
    display_state = injected_state if injected_state is not None else str(fatigue.get("state", "-"))
    suffix = " (변동값 반영)" if injected else ""
    # 지표별 표기: 해당 지표에 실제 변동이 들어간 경우에만 붙인다
    hr_suffix = " (변동값 반영)" if hr_boost != 0 else ""
    spo2_suffix = " (변동값 반영)" if spo2_drop != 0 else ""
    steps_suffix = " (변동값 반영)" if steps_delta != 0 else ""

    inject_start = _get_state(scenario_id, target, "inject_start", None) if inject_active else None

    # ── 배치: 좌측 지도, 우측 지표 카드 + 게이지 + 주입 ──
    map_col, metrics_col = st.columns([1.25, 1.75], gap="medium")
    legend_rows = 1  # 지도 범례 줄 수 (우측 컬럼 하강 높이 계산용)

    with map_col:
        if user_lat and user_lon:
            points = [{"lat": user_lat, "lon": user_lon, "label": "현재 위치", "kind": "current"}]
            legend = [("dot-blue", "현재 위치")]
            # 이동 경로: 세션 시작부터 현재 시점까지 (deck.gl PathLayer)
            if demo is not None:
                track_paths = _demo_track_layers(demo, pos)
                track_label = "시연 경로 (현재 시점까지)"
            else:
                track_paths, _track_marks = _track_layers(features, pos)
                track_label = "이동 경로 (현재 시점까지)"
            if track_paths:
                # 현재 위치와 같은 줄에 둠 (둘 다 "내가 지금 어디에 있나"를 말하는 항목)
                legend.append((f"icon:#{_TRACK_HEX}:━", track_label))
            # 알림 발송 지점 표시: 어느 위치에서 위험했었는지 확인 (관제 피드백 반영)
            alert_points = _alert_map_points(payload, pos, demo)
            if alert_points:
                points = alert_points + points  # 현재 위치 점이 위에 그려지게 뒤에 배치
                shown = {pt["grade"] for pt in alert_points}
                # 알림 등급은 짧은 항목이라 한 줄에 모아 둠 (앞 줄에 붙이면 접힘)
                marks = [(f"icon:#{g_hex}:●", f"{g_label} 알림")
                         for _lv, (g_label, g_hex, _rgba) in sorted(_MAP_GRADE.items())
                         if g_label in shown]
                if marks:
                    legend.append(("br", ""))
                    legend.extend(marks)
            # 산 이름은 상단 위치 좌표 옆 괄호 표기로 이동 (범례 미표시)
            # 주변 안전 지점(POI) 층: 현재 위치 반경 이내만 표시
            # (DB pois는 읽기 전용 조회, 표시 값은 시연용 예시 병행)
            from monitor.poi_layer import poi_map_points

            poi_points, poi_legend = poi_map_points(
                user_lat, user_lon, session_key=str(target)
            )
            if poi_points:
                points = poi_points + points  # 현재 위치 점이 위에 그려지게 뒤에 배치
                # POI 항목은 한 줄에 하나씩 둠.
                #   한 줄에 몰아 두면 위험 지점 문구가 길어 flex 줄바꿈이 일어나는데,
                #   그때 벌어지는 간격(gap 12px)이 줄 사이 간격(margin 2px)과 달라
                #   같은 목록인데 항목마다 간격이 달라 보임
                for item in poi_legend:
                    legend.append(("br", ""))
                    legend.append(item)
            # 범례 줄 수는 목록에서 직접 셈 (우측 컬럼 하강 높이 계산용)
            legend_rows = 1 + sum(1 for dot_class, _ in legend if dot_class == "br")
            # 등산로 선 표시는 미사용 (참조표는 위치 옆 산, 등산로 거리 판정에만 사용)
            shelter = fatigue.get("nearest_shelter")
            if isinstance(shelter, dict) and shelter.get("lat") is not None:
                shelter_name = shelter.get("name") or "쉼터"
                points.append(
                    {
                        "lat": to_float(shelter.get("lat")),
                        "lon": to_float(shelter.get("lon")),
                        "label": "",
                        "kind": "shelter",
                        # 추천 쉼터는 집 모양 파란 아이콘 (점, 세모와 모양으로 구분)
                        "marker": "house",
                        "color": [37, 99, 235, 240],
                        "tooltip": f"추천 쉼터: {shelter_name}",
                    }
                )
                legend.append(("icon:#2563eb:house", "추천 쉼터"))
            # 지도 중심: 현재 위치 추종 (임계 거리 초과 시에만 재중심)
            #   기존의 궤적 경계 상자 중심 고정 방식은 이동 범위가 넓은 세션에서
            #   현재 위치가 화면 밖으로 밀려나 지도에 아무것도 안 보이는 문제가
            #   있어 교체함. 좌표 부재 시 폴백은 기존 궤적 중심 유지
            map_center = (
                _map_center_follow(scenario_id, target, user_lat, user_lon)
                or (None if demo is not None else _track_center(features))
                or (user_lat, user_lon)
            )
            # 클릭 연동(on_select) 지도는 자동 갱신 중에는 사용하지 않음
            #   streamlit(1.45.1 확인)은 on_select가 켜진 pydeck의 요소 ID를
            #   지도 JSON 전체 해시로 계산함. 자동 갱신마다 현재 위치와 궤적이
            #   변해 JSON이 달라지고 ID가 매번 새로 생기므로, 프론트엔드가 지도를
            #   통째로 재생성해 사라졌다 나타나는 깜빡임이 발생함
            #   (key 인자를 줘도 해시에 spec이 함께 들어가 ID 고정이 안 됨)
            #   따라서 클릭 연동은 자동 갱신이 없는 수동 모드에서만 활성화하고,
            #   자동 갱신 중에는 key 고정 표시 전용 지도로 그리는 방식
            map_clickable = bool(alert_points) and not in_fragment
            # 높이는 우측 컬럼(지표 카드 + 이벤트 주입)과 맞춘 값
            selected_minute = render_location_map(
                points=points, zoom=13.5, legend=legend, height=500, paths=track_paths,
                center=map_center,
                select_key=(
                    f"monitor_map_sel::{scenario_id}::{target}" if map_clickable else None
                ),
                stable_key=(
                    None if map_clickable
                    else f"monitor_map::{scenario_id}::{target}"
                ),
            )
            if demo is not None:
                from monitor.demo_track import notice as _demo_notice

                st.markdown(
                    f'<div class="panel-description">{safe_html(_demo_notice(demo))}</div>',
                    unsafe_allow_html=True,
                )
            if alert_points:
                st.markdown(
                    (
                        '<div class="panel-description">지도의 알림 지점을 누르면 아래 알림 발송 로그에서 '
                        '해당 기록이 선택</div>'
                        if map_clickable else
                        '<div class="panel-description">알림 지점 클릭 연동은 자동 갱신을 수동으로 두면 활성화</div>'
                    ),
                    unsafe_allow_html=True,
                )
            if selected_minute is not None:
                # 같은 선택이 fragment 주기 재실행마다 반복 처리되지 않게 가드
                handled_key = f"monitor_map_sel_handled::{scenario_id}::{target}"
                if st.session_state.get(handled_key) != selected_minute:
                    st.session_state[handled_key] = selected_minute
                    # 알림 로그의 목록(radio) 선택값을 클릭된 분으로 지정
                    st.session_state[f"monitor_alert_sel::{scenario_id}::{target}"] = int(selected_minute)
                    st.session_state["monitor_scroll_to_alert_log"] = True
        else:
            st.caption("위치 데이터가 연결되면 사용자의 현재 위치 지도가 표시됩니다.")

    with metrics_col:
        # 좌측 지도 위 범례 높이만큼 아래로 내려 지도 하단과 우측 블록 하단을 맞춤
        st.markdown(
            f'<div style="height:{29 * legend_rows}px;"></div>', unsafe_allow_html=True
        )
        if not features.empty:
            start = max(0, pos - window + 1)
            metric_rows = [
                ("심박수", "bpm", "hr_mean_bpm", hr_boost, None, f"{display_hr:.0f} bpm", f"워치 유입 평균 심박{hr_suffix}"),
                ("SpO2", "%", "spo2_min_pct", -spo2_drop, None, f"{display_spo2:.0f} %", f"분 최저 산소포화도{spo2_suffix}"),
                ("걸음 수", "보", "steps_1min", steps_delta, 0.0, f"{display_steps:.0f} 보", f"최근 1분 걸음 수{steps_suffix}"),
            ]
            # 원본 컬럼이 있는 지표만 표시하고, 전부 없으면 (다른 시나리오 학습셋 등)
            # 신호 컬럼을 추론해 범용 스파크라인으로 폴백한다.
            metric_rows = [m for m in metric_rows if m[2] in features.columns]
            if not metric_rows:
                for column in trainset.numeric_signal_columns(features)[:3]:
                    current = to_float(row.get(column))
                    metric_rows.append((column, "", column, 0.0, None, f"{current:.2f}", "학습셋 신호"))
            metric_cols = st.columns(3)
            for col_ctx, (label, unit, column, delta, clamp, value_text, value_sub) in zip(metric_cols, metric_rows):
                with col_ctx:
                    with st.container(border=True):
                        xs, ys = _series_with_injection(features, column, start, pos, inject_start, delta=delta, clamp_min=clamp)
                        _render_metric_sparkline(label, unit, xs, ys, inject_start, key=f"spark_{column}::{scenario_id}")
                        # [1] 입력 카드와 동일한 라벨(회색), 값(굵은 네이비) 위계.
                        # monitor-spark-text 클래스는 카드 배경 CSS(:has)의 마커 겸용
                        st.markdown(
                            (
                                f'<div class="monitor-spark-text" style="padding: 0 6px 14px;">'
                                f'<div class="dto1-label">{safe_html(label)}</div>'
                                f'<div class="dto1-value" style="font-size: 1.06rem;">{safe_html(value_text)}</div>'
                                f'<div class="dto1-label">{safe_html(value_sub)}</div>'
                                '</div>'
                            ),
                            unsafe_allow_html=True,
                        )
        else:
            c1, c2, c3 = st.columns(3)
            with c1:
                st.markdown(_metric_card("심박수", f"{display_hr:.0f} bpm", f"워치 유입 평균 심박{hr_suffix}"), unsafe_allow_html=True)
            with c2:
                st.markdown(_metric_card("SpO2", f"{display_spo2:.0f} %", f"분 최저 산소포화도{spo2_suffix}"), unsafe_allow_html=True)
            with c3:
                st.markdown(_metric_card("이동량", f"{display_steps:.0f}보, {display_speed:.0f} m/min", f"걸음 수와 GPS 속도{steps_suffix}"), unsafe_allow_html=True)

        # 이벤트 주입 컨트롤 (지표 카드 바로 아래)
        st.markdown('<div style="height:16px;"></div>', unsafe_allow_html=True)
        render_subsection("이벤트 주입 (워치 유입값 인위 변동)")
        if injection_supported:
            st.markdown(
                '<div class="panel-description">버튼을 누르면 현재 시점 이후의 유입값에 변동이 적용되고, '
                '위험도가 즉시 재계산됩니다.</div>',
                unsafe_allow_html=True,
            )
            def _step_inject(name: str, step: float, bounds: tuple[float, float]) -> None:
                """누적 스텝 적용. 첫 주입 시점만 마커로 기록하고, 전부 원점이면 마커 해제."""
                lo, hi = bounds
                value = min(hi, max(lo, float(_get_state(scenario_id, target, name, 0.0)) + step))
                _set_state(scenario_id, target, name, value)
                _refresh_inject_start()
                st.rerun(scope="fragment" if in_fragment else "app")

            def _refresh_inject_start() -> None:
                active = (
                    float(_get_state(scenario_id, target, "hr_boost", 0.0)) != 0
                    or float(_get_state(scenario_id, target, "spo2_drop", 0.0)) != 0
                    or float(_get_state(scenario_id, target, "steps_delta", 0.0)) != 0
                )
                if active and _get_state(scenario_id, target, "inject_start", None) is None:
                    _set_state(scenario_id, target, "inject_start", pos)
                if not active:
                    _set_state(scenario_id, target, "inject_start", None)

            b1, b2, b3, b4 = st.columns(4)
            with b1:
                if st.button(f":gray[심박] **+{INJECT_HR_STEP:.0f}bpm**", key="inject_hr_up", use_container_width=True):
                    _step_inject("hr_boost", INJECT_HR_STEP, INJECT_HR_RANGE)
                if st.button(f":gray[심박] **−{INJECT_HR_STEP:.0f}bpm**", key="inject_hr_down", use_container_width=True):
                    _step_inject("hr_boost", -INJECT_HR_STEP, INJECT_HR_RANGE)
            with b2:
                if st.button(f":gray[SpO2] **+{INJECT_SPO2_STEP:.0f}%p**", key="inject_spo2_up", use_container_width=True):
                    _step_inject("spo2_drop", -INJECT_SPO2_STEP, INJECT_SPO2_RANGE)
                if st.button(f":gray[SpO2] **−{INJECT_SPO2_STEP:.0f}%p**", key="inject_spo2_down", use_container_width=True):
                    _step_inject("spo2_drop", INJECT_SPO2_STEP, INJECT_SPO2_RANGE)
            with b3:
                if st.button(f":gray[걸음 수] **+{INJECT_STEPS_STEP:.0f}보**", key="inject_steps_up", use_container_width=True):
                    _step_inject("steps_delta", INJECT_STEPS_STEP, INJECT_STEPS_RANGE)
                if st.button(f":gray[걸음 수] **−{INJECT_STEPS_STEP:.0f}보**", key="inject_steps_down", use_container_width=True):
                    _step_inject("steps_delta", -INJECT_STEPS_STEP, INJECT_STEPS_RANGE)
            with b4:
                if st.button("정상 복귀", key="inject_reset", use_container_width=True, type="primary"):
                    _set_state(scenario_id, target, "inject_start", None)
                    for name, default in (("hr_boost", 0.0), ("spo2_drop", 0.0), ("steps_delta", 0.0)):
                        _set_state(scenario_id, target, name, default)
                    st.rerun(scope="fragment" if in_fragment else "app")

            status_parts = []
            if hr_boost:
                status_parts.append(f"심박 {hr_boost:+.0f}bpm")
            if spo2_drop:
                status_parts.append(f"SpO2 {-spo2_drop:+.0f}%p")
            if steps_delta:
                status_parts.append(f"걸음 {steps_delta:+.0f}보")
            st.caption("현재 주입: " + (", ".join(status_parts) if status_parts else "없음"))
        else:
            st.caption(f"{scenario_id} 시나리오의 이벤트 주입은 해당 모델 함수 연결 시 활성화됩니다. 현재는 유입 스트림 관찰만 지원합니다.")

    # ── 전체 폭: 위험 구간 게이지 → 알림 발송 로그 ──
    st.markdown('<div style="height:10px;"></div>', unsafe_allow_html=True)
    if injected_rep is not None:
        render_risk_gauge(injected_rep, secondary_score=rep, primary_label="변동", secondary_label="원본")
    else:
        render_risk_gauge(display_rep)

    # 패널 배너 앞 간격: F1 패널 간 규격(96px)과 동일
    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    # 지도 알림 지점 클릭 시 이동 목적지 앵커
    st.markdown('<div id="monitor-alert-log-anchor"></div>', unsafe_allow_html=True)
    if st.session_state.pop("monitor_scroll_to_alert_log", False):
        components.html(
            """<script>
            const el = window.parent.document.getElementById('monitor-alert-log-anchor');
            if (el) { el.scrollIntoView({behavior: 'smooth', block: 'start'}); }
            </script>""",
            height=0,
        )
    _render_alert_log(dto5_sequence, features, pos, scenario_id, target)

    st.markdown('<div style="height:96px;"></div>', unsafe_allow_html=True)
    _render_risk_history_compare(dto5_sequence, features, pos, scenario_id, target)




# 페이지 엔트리
def render_monitor_page() -> None:
    # 사이드바 상단 바 (로고, 홈, 뒤로가기)
    render_sidebar_topbar("?page=monitor")

    # 사이드바: 관찰 설정
    st.sidebar.markdown(
        """
        <div class="sidebar-section-heading">관찰 설정</div>
        <div class="sidebar-section-caption">실시간 모니터링 대상과 갱신 주기</div>
        """,
        unsafe_allow_html=True,
    )
    # 시나리오 필터는 제거 (실 DB 세션은 시나리오 구분 없이 전부 F1로 등록되어 무의미)
    scan_ids = [sid for sid, d in SCENARIOS.items() if d.enabled and d.source_spec is not None]

    if SHOW_SOURCE_RADIO:
        # 데이터 소스 모드 복원: main.py가 이관한 세션 상태, URL 파라미터,
        # 선택 세션 키(db_ 접두어) 순으로 판별
        restored_key = str(
            st.query_params.get("session", "")
            or st.session_state.get("monitor_selected_session")
            or ""
        )
        default_live = (
            bool(st.session_state.get("monitor_source_live"))
            or st.query_params.get("source") == "live"
            or "::db_" in restored_key
        )
        # 라디오 점이 두 보기 사이에서 구분되지 않아 드롭다운으로 교체 (2026-08-25).
        #   바로 아래 "자동 갱신"과 같은 위젯이라 사이드바 모양도 통일됨
        source_label = st.sidebar.selectbox(
            "데이터 소스",
            ["시연 (CSV 리플레이)", "실시간 (safe_db)"],
            index=1 if default_live else 0,
            key="monitor_source_mode",
        )
        live_source = source_label.startswith("실시간")
    else:
        # 라디오 숨김: 항상 실시간(safe_db) 모드
        live_source = True
    # 세션 링크 클릭(전체 리로드) 후 모드 복원용 상태 저장
    st.session_state["monitor_source_live"] = live_source

    refresh_label = st.sidebar.selectbox("자동 갱신", list(REFRESH_OPTIONS.keys()), index=1)
    interval = REFRESH_OPTIONS[refresh_label]
    window = 10  # 표시 구간 고정 (최근 10분)

    # 산행 세션 리스트 (관찰 설정 바로 아래)
    st.sidebar.divider()
    # 실시간 연결 시 "id = 사람 1명 = 진행 중 세션 1개" 구조와 동일하게,
    # 학습셋 관찰도 사용자당 대표 세션 1개(상황 심각도 최상위)로 고정
    entries = discover_sessions(scan_ids, one_per_person=True, include_db=live_source)
    if live_source:
        # 실시간 모드에서는 실 DB 세션만 표시 (소스 교체 개념)
        entries = [e for e in entries if e.is_db]

    # 목록도 상세와 같은 주기로 부분 갱신해 등급 점이 벽시계 현재 시점을 따라간다.
    # (fragment 밖에 두면 마지막 상호작용 시점의 등급으로 멈춰 상세와 어긋남)
    @st.fragment(run_every=interval)
    def _session_list_fragment() -> None:
        current = st.session_state.get("monitor_selected_session")
        picked = _render_session_list(entries, current)
        st.session_state["monitor_selected_session"] = picked

    # fragment 내부에서 st.sidebar 호출은 금지 — fragment 자체를 sidebar 컨텍스트 안에서 실행
    with st.sidebar:
        _session_list_fragment()
    selected_key = st.session_state.get("monitor_selected_session")

    render_sidebar_links()

    # 본문 헤더
    render_back_buttons()
    st.markdown(
        (
            '<div class="scenario-hero">'
            '<div class="scenario-hero-eyebrow">REALTIME MONITORING</div>'
            '<div class="scenario-hero-title">실시간 모니터링</div>'
            '<div class="scenario-hero-sub">산에 있는 사람의 상태를 실시간으로 보고, 알림이 언제 왜 갔는지 확인하는 화면입니다.<br />'
            '워치에서 1분마다 들어오는 값을 보여 주며, 이벤트 버튼으로 값을 일부러 바꿔 위험 판단이 어떻게 반응하는지 볼 수 있습니다.</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )
    if not entries:
        st.markdown(
            '<div class="panel-description">표시할 세션이 없습니다. '
            'Input/&lt;시나리오&gt;/outputs 단일 산출물 또는 outputs/sessions/&lt;세션ID&gt;/ 규격의 산출물이 연결되면 목록이 채워집니다.</div>',
            unsafe_allow_html=True,
        )
        return

    entry = next((e for e in entries if e.key == selected_key), entries[0])
    scenario_id = entry.scenario_id
    target = entry.session_id
    # 과거 산행 기록(같은 user_id의 다른 세션) 조회용 현재 DB 세션 id
    st.session_state["_monitor_db_session_id"] = getattr(entry, "db_session_id", None)
    payload = load_entry_payload(entry)

    _render_stream_column(entry, payload, scenario_id, target, window, interval, live_source)

def _render_stream_column(entry, payload, scenario_id: str, target: str, window: int, interval, live_source: bool = False) -> None:
    """우측 스트림 영역: 선택된 세션의 재생 컨트롤과 라이브 화면."""
    render_payload_messages(payload)

    if payload.item_count <= 0:
        render_source_waiting_card(payload, scenario_id)
        return

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    # 재생, 일시정지 컨트롤과 안내 문구는 제거 (항상 재생 상태로 동작)
    if interval is not None and hasattr(st, "fragment"):

        @st.fragment(run_every=interval)
        def _live_fragment() -> None:
            # 실시간 모드는 주기마다 payload를 재조회 (ttl 캐시가 중복 계산 차단)
            fresh = load_entry_payload(entry) if live_source else payload
            _render_live_area(fresh, scenario_id, target, window, in_fragment=True, live_source=live_source)

        _live_fragment()
    else:
        _render_live_area(payload, scenario_id, target, window, live_source=live_source)