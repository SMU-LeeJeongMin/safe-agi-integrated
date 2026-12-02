# 실 safe_db 소스 어댑터: monitor가 쓰는 payload 형태로 DB 세션 제공
# 접점 유지: features는 pipeline_api의 20컬럼 표 (CSV와 동일 스키마)
# 위험도와 상태는 Phase 4(서버 inference_results 실적재) 전까지 규칙 오라클로 산출
from __future__ import annotations

import sys
from typing import Any

import pandas as pd
import streamlit as st
from sqlalchemy import text

from core.engine_bridge import dnn_serving_enabled, predict_minute
from core.registry import REPO_ROOT
from utils.explanation import MAX_HR_60S, RISK_CAUTION, RISK_DANGER, RISK_WARNING

# Input/F1 파이프라인 모듈 경로 등록 (pipeline_api와 내부 의존 모듈용)
_F1_DIR = REPO_ROOT / "Input" / "F1"
if str(_F1_DIR) not in sys.path:
    sys.path.insert(0, str(_F1_DIR))

from pipeline_api import build_features_for_session, get_engine

# 진행 중(라이브) 판정 창: activity_samples 마지막 수신이 현재로부터 이 분 수 이내면
# "산행 중"으로 표시. DB naive timestamp = UTC 확정(Step 2)이므로 UTC now와 비교
LIVE_WINDOW_MIN = 10

@st.cache_resource(show_spinner=False)
def _engine():
    # 앱 기동 시 1회만 생성하는 read-only 엔진 (요청마다 생성 금지)
    # 접속 슬롯 보호: 소규모 고정 풀(상시 2, 최대 5) + 죽은 연결 감지(pre_ping)
    # + 10분 주기 반납(recycle)으로 대시보드가 DB 슬롯을 점유하지 않게 제한
    import os

    from dotenv import load_dotenv
    from sqlalchemy import create_engine

    load_dotenv()
    host = os.environ.get("SAFE_DB_HOST")
    port = os.environ.get("SAFE_DB_PORT", "5432")
    db = os.environ.get("SAFE_DB_NAME", "safe_db")
    user = os.environ.get("SAFE_DB_USER")
    pw = os.environ.get("SAFE_DB_PASSWORD")
    if all([host, user, pw]):
        url = f"postgresql+psycopg2://{user}:{pw}@{host}:{port}/{db}"
        return create_engine(
            url,
            pool_size=2,
            max_overflow=3,
            pool_timeout=10,
            pool_recycle=600,
            pool_pre_ping=True,
            # connect_timeout: 서버에 닿지 않을 때 OS 기본 대기(수십 초) 대신 5초 안에 실패.
            #   POI처럼 DB 우선, 파일 대체 구조에서 화면이 오래 멈추지 않게 함
            connect_args={"options": "-c default_transaction_read_only=on",
                          "connect_timeout": 5},
        )
    # 접속 정보 부재 시 기존 경로 유지 (오류 메시지 동일)
    return get_engine()

@st.cache_data(ttl=10, show_spinner=False)
def list_db_sessions() -> list[dict[str, Any]]:
    # 세션 목록용 경량 집계 (env='real' 중 심박 보유 세션만, 개수 상한 없음)
    # 심박 미보유(워치 미착용) 세션은 F1 피처 산출이 불가하므로 목록에서 제외
    # 테이블별 1회 GROUP BY 후 조인 (세션별 상관 서브쿼리 금지: 인덱스 없이도 단일 스캔)
    # 정렬: 진행 중(최근 LIVE_WINDOW_MIN분 내 수신) 세션 우선, 그 안에서 최신 수신순
    # 사람 수 축약(사용자당 대표 세션 1개)은 session_registry.discover_sessions 담당
    # env='real'만 대상 (실사용 모니터링 취지, dev/unknown 테스트 세션 제외).
    # 원천 CTE에도 env 필터를 걸어 같은 session_id의 타 env 행과 섞이지 않게 함
    # (hiking_sessions가 (env, session_id) 단위라 env 무시 조인 시 중복 행 발생)
    query = text("""
        WITH act AS (
            SELECT session_id, max(ts) AS last_ts
            FROM activity_samples WHERE env = 'real' GROUP BY session_id
        ),
        hr_all AS (
            SELECT session_id, max(value_bpm) AS hr_max
            FROM heart_rate_intervals WHERE env = 'real' GROUP BY session_id
        ),
        sp_all AS (
            SELECT session_id, min(value_pct) AS spo2_min
            FROM spo2_intervals WHERE env = 'real' GROUP BY session_id
        ),
        hr_recent AS (
            SELECT h.session_id, max(h.value_bpm) AS hr_recent_max
            FROM heart_rate_intervals h
            JOIN act ON act.session_id = h.session_id
            WHERE h.env = 'real'
              AND h.start_time >= act.last_ts - interval '10 minutes'
            GROUP BY h.session_id
        ),
        sp_recent AS (
            SELECT p.session_id, min(p.value_pct) AS spo2_recent_min
            FROM spo2_intervals p
            JOIN act ON act.session_id = p.session_id
            WHERE p.env = 'real'
              AND p.start_time >= act.last_ts - interval '10 minutes'
            GROUP BY p.session_id
        )
        SELECT s.session_id, s.user_id, s.start_time, s.end_time, u.age_group,
               act.last_ts,
               (act.last_ts IS NOT NULL AND
                act.last_ts >= (now() AT TIME ZONE 'utc')
                               - make_interval(mins => :live_min)) AS is_live,
               hr_all.hr_max, sp_all.spo2_min,
               hr_recent.hr_recent_max, sp_recent.spo2_recent_min
        FROM hiking_sessions s
        LEFT JOIN users u ON u.user_id = s.user_id
        LEFT JOIN act ON act.session_id = s.session_id
        LEFT JOIN hr_all ON hr_all.session_id = s.session_id
        LEFT JOIN sp_all ON sp_all.session_id = s.session_id
        LEFT JOIN hr_recent ON hr_recent.session_id = s.session_id
        LEFT JOIN sp_recent ON sp_recent.session_id = s.session_id
        WHERE s.env = 'real'
          AND hr_all.session_id IS NOT NULL
        ORDER BY is_live DESC,
                 act.last_ts DESC NULLS LAST
    """)
    with _engine().connect() as conn:
        rows = conn.execute(
            query, {"live_min": LIVE_WINDOW_MIN}
        ).mappings().all()
    return [dict(row) for row in rows]

@st.cache_data(show_spinner=False, max_entries=32)
def _features_for_token(session_id: str, freshness_token: str) -> pd.DataFrame:
    # freshness_token = 원천 데이터 max(ts). 같으면 캐시 재사용,
    # 새 데이터가 적재되어 토큰이 바뀔 때만 파이프라인 재계산
    del freshness_token
    frame = build_features_for_session(_engine(), session_id)
    if "ts" in frame.columns:
        frame["ts"] = pd.to_datetime(frame["ts"], errors="coerce", utc=True)
    return frame.reset_index(drop=True)


def load_features_db(session_id: str) -> pd.DataFrame:
    # 경량 통계(ttl=5)에서 신선도 토큰을 얻어 필요할 때만 무거운 계산 수행
    stats = session_stats_map().get(str(session_id)) or {}
    token = str(stats.get("last_ts"))
    return _features_for_token(session_id, token)


# F1 판정의 근거가 되는 심박 축. 둘 중 하나라도 비면 그 분은 판정 근거가 없음
SCORABLE_FEATURE_COLUMNS = ("hr_ratio_maxhr", "hr_z_personal")


def drop_unscorable_minutes(frame: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """판정 근거(심박 축)가 비어 있는 분을 제외하고 (남은 표, 제외한 분 수) 반환.

    파이프라인은 심박이 없는 분을 이미 거르지만, 원천이 값 자리에 NaN 을
    넣어 보내면 그 분이 표에 남아 판정 대상이 됨. 근거 없는 분은 위험도로
    바꾸지 않고 표에서 뺌 (0.0 으로 채우면 정상으로 읽혀 같은 오류가 됨)
    """
    columns = [c for c in SCORABLE_FEATURE_COLUMNS if c in frame.columns]
    if not columns or frame.empty:
        return frame, 0
    keep = frame[columns].notna().all(axis=1)
    dropped = int((~keep).sum())
    if dropped == 0:
        return frame, 0
    return frame[keep].reset_index(drop=True), dropped


def _risk_level_label(representative: float) -> tuple[int, str]:
    # 대표 위험도를 등급 레벨과 라벨로 변환 (기존 risk_grade와 동일 임계)
    if representative < RISK_CAUTION:
        return 0, "정상"
    if representative < RISK_WARNING:
        return 1, "주의"
    if representative < RISK_DANGER:
        return 2, "경고"
    return 3, "위험"


def _rule_dto5(frame: pd.DataFrame) -> list[dict[str, Any]]:
    # 20컬럼 feature에 F1 확정 공식(규칙 오라클)을 적용해 DTO-5 시퀀스 생성
    # trainset.session_dto5와 동일한 계약 구조 유지
    #
    # ENGINE_MODE=dnn이면 risk 값(e1/e2/representative/level/label)만 DNN 엔진
    # 실추론으로 교체한다. 분 단위 row → w1 window 변환(minute_row_to_window_features)은
    # 열화 입력임: 창 길이 1이라 집계 통계 중 std/slope가 0으로 고정되고
    # mean=max=min=last가 같은 값이 된다. fatigue 상태와 알림 발화는
    # 기존 규칙(judge_fatigue) 경로를 유지한다 (DNN에 피로 헤드 없음).
    # 분 단위 추론이 실패하면 그 분만 규칙 값 유지 + source="rule_fallback".
    from Model.f1_model import compute_e1_e2, judge_fatigue
    from core.dto5_spec import build_alert
    from core.trainset import ALERT_LEVEL_BY_STATE

    use_dnn = dnn_serving_enabled("F1")
    sequence: list[dict[str, Any]] = []
    prev_alert_level = 0
    for idx, (_, row) in enumerate(frame.iterrows()):
        feature = row.to_dict()
        e1, e2 = compute_e1_e2(feature)
        source = "rule_oracle_db"
        rule_override = False
        if use_dnn:
            pred = predict_minute(row, "F1")  # 실패 시 None (내부에서 warning 기록)
            if pred is not None:
                e1, e2 = float(pred["e1"]), float(pred["e2"])
                rule_override = bool(pred.get("rule_override"))
                source = "dnn_v1"
            else:
                source = "rule_fallback"
        representative = float(max(e1, e2))
        state = judge_fatigue(feature)
        level, label = _risk_level_label(representative)
        if rule_override:
            # dnn_engine의 F1 규칙 게이트(rule e1 ≥ 0.85 → '위험') 판정 그대로 신뢰
            level, label = 3, "위험"
        alert_level = ALERT_LEVEL_BY_STATE.get(state, 0)
        # 상태 상승 전환 시점에만 알림 기록 (매분 발송 억제, trainset과 동일 원칙)
        fired = build_alert("F1", alert_level) if alert_level > prev_alert_level else None
        alerts = [fired] if fired is not None else []
        prev_alert_level = alert_level
        ts = row.get("ts")
        sequence.append(
            {
                "uuid": row.get("uuid"),
                "ts": None if pd.isna(ts) else str(ts),
                "minute": idx,
                "course_recommendation": None,
                "risk": {
                    "e1_biometric": round(float(e1), 4),
                    "e2_combined": round(float(e2), 4),
                    "representative": round(representative, 4),
                    "level": level,
                    "label": label,
                    "source": source,
                },
                "fatigue": {
                    "state": state,
                    "confidence": None,
                    "nearest_shelter": None,
                },
                "descent_warning": {
                    "required": False,
                    "reason": None,
                    "remaining_daylight_min": None,
                },
                "alerts": alerts,
            }
        )
    return sequence


def build_db_payload(session_id: str):
    # 실 DB 세션 1개를 ScenarioPayload로 구성 (monitor와 상세 화면 공용)
    from core.contracts import ScenarioPayload

    payload = ScenarioPayload(scenario_id="F1")
    try:
        payload.features = load_features_db(session_id)
    except Exception as exc:
        payload.errors.append(f"실 DB feature 산출 실패: {exc}")
        return payload
    # 심박 축이 비어 있는 분 제외 (남겨 두면 결측이 위험도로 환산됨).
    #   화면에 안내 상자를 띄우지 않고 조용히 거름 — 아래 features.empty 분기가
    #   전부 걸러진 경우를 이미 안내함
    payload.features, _dropped_minutes = drop_unscorable_minutes(payload.features)
    if payload.features.empty:
        # F1 피처는 심박 기반(파이프라인이 심박 없는 분을 제외)이라
        # 심박 미적재 세션은 피처 0행이 정상 동작. 원인을 화면에 안내
        stats = session_stats_map().get(str(session_id)) or {}
        if stats.get("hr_max") is None:
            payload.errors.append(
                "이 세션은 심박 데이터가 적재되지 않은 GPS 전용 세션입니다 "
                "(워치 미착용 추정). F1 피로 판정은 심박 기반이라 지표를 표시할 수 "
                "없습니다. 목록에서 심박 보유 세션을 선택하세요."
            )
        else:
            payload.errors.append(
                "피처 산출 결과가 비어 있습니다. 원천 데이터 적재 상태 확인이 필요합니다."
            )
        return payload
    try:
        payload.dto5_sequence = _rule_dto5(payload.features)
    except Exception as exc:
        payload.errors.append(f"규칙 오라클 판정 실패: {exc}")
    return payload

def session_stats_map() -> dict[str, dict[str, Any]]:
    # 목록 스냅샷용 조회 테이블: session_id -> 경량 통계 (list_db_sessions 캐시 재사용)
    return {str(m["session_id"]): m for m in list_db_sessions()}


def rough_risk(hr_max: Any, spo2_min: Any) -> tuple[float, str]:
    # 목록 표시용 간이 등급: 원시 신호 최대/최소값 기준 판정
    # 임계는 PERSONA(60대) 대표 최대심박(MAX_HR_60S — Input baseline_reference의
    # 활성 방식 추종, Tanaka 기준 163) 60%/80% 과부하존과 SpO2 등급 준용
    # 상세 화면 진입 시 규칙 오라클 정식 판정으로 대체됨
    try:
        hr = float(hr_max) if hr_max is not None else None
    except (TypeError, ValueError):
        hr = None
    try:
        spo2 = float(spo2_min) if spo2_min is not None else None
    except (TypeError, ValueError):
        spo2 = None
    if hr is None and spo2 is None:
        return 0.0, "-"
    if spo2 is not None and spo2 < 90:
        return RISK_DANGER, "위험"
    if (spo2 is not None and spo2 < 95) or (hr is not None and hr >= MAX_HR_60S * 0.8):
        return RISK_WARNING, "경고"
    if hr is not None and hr >= MAX_HR_60S * 0.6:
        return RISK_CAUTION, "주의"
    return 0.0, "정상"