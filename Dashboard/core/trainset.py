# 학습셋 범용 리더
# 1순위: Input/<시나리오ID>/synth/ 전용 학습셋 (F1 방식)
# 2순위: Input/scenario_pipeline/out/ 통합 산출물을 시나리오별로 잘라 읽기
#        (all_sessions.csv 세션 신호 + all_windows*.csv 분 단위 정답 라벨)

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from core.registry import REPO_ROOT
from core.source_loader import _fingerprint

# ── scenario_pipeline 통합 산출물 규약 ──
PIPELINE_OUT_DIR = REPO_ROOT / "Input" / "scenario_pipeline" / "out"
# 통합 CSV의 active_scenario 값 기준으로 잘라 읽는 시나리오 목록
PIPELINE_SCENARIOS = ("A1", "F4", "A2", "E1", "F2", "F3")
# 통합 세션의 archetype(situation) 화면 표기
SITUATION_LABELS = {
    "on_trail": "정상 산행",
    "viewpoint_peek": "전망 지점 접근",
    "off_trail_approach": "지정로 이탈 접근",
    "overload_course": "과부하 코스",
    "wildlife_zone": "야생동물 구역 통과",
    "fall_unresponsive": "낙상 및 무응답",
    "sunset_delayed": "일몰 지연",
    "sunset_critical": "일몰 임박 심각",
    "f2_moderate": "복합 부하 경미",
    "f2_combined": "복합 부하 누적",
}
# 시나리오별 정답 라벨 컬럼 규약 (core.rulebook.LABEL_COLUMNS와 동일 정의를
# import 순환 없이 유지 — window_features_generic 산출물 컬럼 기준)
PIPELINE_LABEL_COLUMNS: dict[str, dict[str, Any]] = {
    "A1": {"scores": ("y_a1", "y_a2"), "rep": "y_a1_rep",
           "level": "y_a1_level", "label": "y_a1_label"},
    "F4": {"scores": ("y_f4_course", "y_f4_combined"), "rep": "y_f4_rep",
           "level": "y_f4_action_code", "label": "y_f4_action"},
    "A2": {"scores": ("y_a2_zone", "y_a2_combined"), "rep": "y_a2_rep",
           "level": "y_a2_level", "label": "y_a2_label"},
    "E1": {"scores": ("y_er1", "y_er2"), "rep": "y_er_rep",
           "level": "y_e1_level", "label": "y_e1_action", "trigger": "y_e1_trigger"},
    "F2": {"scores": ("y_f2_risk", "y_f2_combined"), "rep": "y_f2_rep",
           "level": "y_f2_level", "label": "y_f2_label", "advice": "y_f2_advice"},
    "F3": {"scores": ("y_f3",), "rep": "y_f3_rep",
           "level": "y_f3_level", "label": "y_f3_action"},
}
# 산출물 구버전(신규 시나리오 미포함) 감지용 필수 컬럼
# 세션 CSV와 라벨 CSV에 아래 컬럼이 없으면 파이프라인 갱신 이전 산출물로 보고 재생성
PIPELINE_REQUIRED_SESSION_COLUMNS = ("stress_index", "sunset_margin_min")
PIPELINE_REQUIRED_LABEL_COLUMNS = tuple(
    spec["rep"] for spec in PIPELINE_LABEL_COLUMNS.values()
)

# 세션 CSV의 메타 컬럼 (신호 컬럼 추론 시 제외 대상)
SESSION_META_COLUMNS = ("session_id", "persona_name", "age", "situation", "minute_idx")
# window CSV의 메타 컬럼
WINDOW_META_COLUMNS = (
    "window_id",
    "session_id",
    "persona_name",
    "age",
    "situation",
    "window_size",
    "start_min",
)

RISK_LABEL_TO_LEVEL = {"정상": 0, "주의": 1, "경고": 2, "위험": 3}
LEVEL_TO_RISK_LABEL = {v: k for k, v in RISK_LABEL_TO_LEVEL.items()}

TRAINSET_NOTE = (
    "학습셋 세션(Input/{scenario_id}/synth) 관찰 중: 위험도와 상태는 규칙 오라클 정답(y) 기준이며 "
    "모델 추론 결과가 아닙니다. 위치와 실측 시각 등 학습셋에 없는 항목은 표시되지 않습니다."
)
NO_LABELS_NOTE = "이 학습셋에는 정답 라벨(windows/)이 없어 신호 시계열만 표시합니다."


def trainset_root(scenario_id: str) -> Path:
    return REPO_ROOT / "Input" / scenario_id / "synth"


# 세션/윈도우 데이터가 아닌 보조 CSV (Phase 2부터 생성 재료가 같은 폴더에 커밋됨)
_NON_DATA_CSV_PREFIXES = ("dist_summary", "dist_samples", "interp_validation")


def _first_csv(directory: Path) -> Path | None:
    """폴더에서 학습 데이터 CSV를 고른다.

    - 분포표 등 생성 재료 CSV는 제외하고, session/window 명명 파일을 우선한다.
    - 파이프라인 재생성 산출물이 저장되는 out/ 하위 폴더도 함께 탐색한다.
      (직접 배치된 파일이 있으면 그것을 우선하고, 없으면 out/의 재생성본 사용)
    - 데이터 파일이 어디에도 없으면 None을 돌려줘 available()이 False가 되고
      기존 payload 폴백 경로를 타게 한다.
    """
    for search_dir in (directory, directory / "out"):
        if not search_dir.is_dir():
            continue
        candidates = [
            p for p in sorted(search_dir.glob("*.csv"))
            if not p.name.startswith(_NON_DATA_CSV_PREFIXES)
        ]
        named = [p for p in candidates if "session" in p.name or "window" in p.name]
        picked = named or candidates
        if picked:
            return picked[0]
    return None


def sessions_csv(scenario_id: str) -> Path | None:
    return _first_csv(trainset_root(scenario_id) / "sessions")


def windows_csv(scenario_id: str) -> Path | None:
    return _first_csv(trainset_root(scenario_id) / "windows")


# ── scenario_pipeline 통합 산출물 경로 탐색 ──

def _pipeline_sessions_csv() -> Path | None:
    if not PIPELINE_OUT_DIR.is_dir():
        return None
    candidates = sorted(PIPELINE_OUT_DIR.glob("all_sessions*.csv"))
    return candidates[0] if candidates else None


def _pipeline_labels_csv() -> Path | None:
    if not PIPELINE_OUT_DIR.is_dir():
        return None
    candidates = sorted(PIPELINE_OUT_DIR.glob("all_windows*.csv"))
    return candidates[0] if candidates else None


# 통합 산출물 자동 생성 (Streamlit Cloud 등 clone 직후 환경 대응)
# .gitignore 정책상 out/ CSV는 미커밋이므로, 파일이 없거나 구버전이면 seed 고정
# 생성 스크립트를 1회 실행해 로컬과 배포 환경이 같은 데이터를 갖게 한다.
_PIPELINE_EXPORT_SCRIPT = REPO_ROOT / "Input" / "scenario_pipeline" / "export_dashboard_trainset.py"


def _csv_header(path: Path | None) -> set[str]:
    if path is None or not path.is_file():
        return set()
    try:
        with open(path, encoding="utf-8") as fp:
            return {name.strip() for name in fp.readline().split(",")}
    except Exception:
        return set()


def _pipeline_outputs_fresh() -> bool:
    """산출물 존재 + 신규 시나리오(F2, F3 등) 필수 컬럼 포함 여부 확인.

    파이프라인 merge로 신호와 라벨이 늘었는데 out/ CSV가 구버전이면
    False를 돌려 재생성을 유도한다 (컬럼 존재 검사라 버전 문자열에 비의존).
    """
    session_header = _csv_header(_pipeline_sessions_csv())
    label_header = _csv_header(_pipeline_labels_csv())
    if not session_header or not label_header:
        return False
    if not all(column in session_header for column in PIPELINE_REQUIRED_SESSION_COLUMNS):
        return False
    return all(column in label_header for column in PIPELINE_REQUIRED_LABEL_COLUMNS)


@st.cache_resource(show_spinner="통합 학습셋 생성 중 (최초 1회, seed 고정 재현)...")
def _ensure_pipeline_outputs() -> bool:
    """out/ 산출물 부재 또는 구버전 시 export 스크립트를 1회 실행. 성공 여부 반환"""
    if _pipeline_outputs_fresh():
        return True
    if not _PIPELINE_EXPORT_SCRIPT.exists():
        # 스크립트가 없으면 기존 산출물이라도 있는 경우 그대로 사용
        return _pipeline_sessions_csv() is not None
    import subprocess
    import sys

    try:
        result = subprocess.run(
            [sys.executable, str(_PIPELINE_EXPORT_SCRIPT), "--sessions", "60", "--minutes", "45"],
            cwd=str(_PIPELINE_EXPORT_SCRIPT.parent),
            capture_output=True,
            timeout=600,
        )
        del result
    except Exception:
        pass
    # 재생성 실패 시에도 기존 산출물이 있으면 구버전인 채로 계속 사용 (표시 우선)
    return _pipeline_sessions_csv() is not None


def uses_pipeline(scenario_id: str) -> bool:
    """전용 synth가 없고 통합 산출물로 잘라 읽는 시나리오 여부"""
    sid = scenario_id.upper()
    if sid not in PIPELINE_SCENARIOS:
        return False
    if sessions_csv(sid) is not None:
        return False
    # 부재 또는 구버전 산출물이면 1회 자동 재생성 시도 (실패 시 기존 흐름 유지)
    return _ensure_pipeline_outputs() and _pipeline_sessions_csv() is not None


def available(scenario_id: str) -> bool:
    return sessions_csv(scenario_id) is not None or uses_pipeline(scenario_id)


def _summary(directory: Path) -> dict[str, Any]:
    """폴더(및 out/ 재생성 폴더)에서 summary json을 읽어 병합한다. out/ 쪽이 우선."""
    merged: dict[str, Any] = {}
    for search_dir in (directory, directory / "out"):
        if not search_dir.is_dir():
            continue
        for path in sorted(search_dir.glob("*summary*.json")):
            try:
                with open(path, encoding="utf-8") as fp:
                    merged.update(json.load(fp))
            except Exception:
                continue
    return merged


def sessions_summary(scenario_id: str) -> dict[str, Any]:
    return _summary(trainset_root(scenario_id) / "sessions")


def windows_summary(scenario_id: str) -> dict[str, Any]:
    return _summary(trainset_root(scenario_id) / "windows")


@st.cache_data(show_spinner=False, max_entries=12)
def _read_csv(path_text: str, fingerprint: tuple[int, int]) -> pd.DataFrame:
    del fingerprint
    return pd.read_csv(path_text)


def _derive_age_band(frame: pd.DataFrame) -> pd.DataFrame:
    """age 컬럼만 있는 통합 세션에 화면 필터용 age_band(예: 60s) 파생"""
    if "age" in frame.columns and "age_band" not in frame.columns:
        ages = pd.to_numeric(frame["age"], errors="coerce")
        frame = frame.copy()
        frame["age_band"] = ages.map(
            lambda a: f"{int(a) // 10 * 10}s" if pd.notna(a) else None
        )
    return frame


@st.cache_data(show_spinner=False, max_entries=8)
def _pipeline_scenario_slice(path_text: str, fingerprint: tuple[int, int], scenario_id: str) -> pd.DataFrame:
    """통합 세션 CSV를 시나리오별로 잘라 읽는다.

    해당 시나리오를 발동시키는 세션(active_scenario == 시나리오ID)과
    정상 대조 세션(active_scenario == none)을 함께 포함해
    등급 상승과 정상 구간을 모두 관찰할 수 있게 구성한다.
    """
    frame = _read_csv(path_text, fingerprint)
    if frame.empty or "active_scenario" not in frame.columns:
        return pd.DataFrame()
    mask = frame["active_scenario"].astype(str).isin([scenario_id, "none"])
    sliced = frame[mask].copy()
    if "situation" in sliced.columns:
        sliced["situation"] = sliced["situation"].map(lambda s: SITUATION_LABELS.get(str(s), str(s)))
    return _derive_age_band(sliced).reset_index(drop=True)


def sessions_frame(scenario_id: str) -> pd.DataFrame:
    path = sessions_csv(scenario_id)
    if path is not None:
        return _read_csv(str(path), _fingerprint(path))
    if uses_pipeline(scenario_id):
        pipeline_path = _pipeline_sessions_csv()
        return _pipeline_scenario_slice(str(pipeline_path), _fingerprint(pipeline_path), scenario_id.upper())
    return pd.DataFrame()


@st.cache_data(show_spinner=False, max_entries=12)
def _read_minute_labels(path_text: str, fingerprint: tuple[int, int]) -> pd.DataFrame:
    """window 학습셋에서 분 단위(window_size == 1) 정답 행만 유지한다.

    window_size 컬럼이 없으면 전 행을 분 단위로 간주한다.
    """
    del fingerprint
    frame = pd.read_csv(path_text)
    if "window_size" in frame.columns:
        frame = frame[frame["window_size"] == 1].copy()
    sort_keys = [c for c in ("session_id", "start_min", "minute_idx") if c in frame.columns]
    if sort_keys:
        frame = frame.sort_values(sort_keys)
    return frame.reset_index(drop=True)


def minute_labels_frame(scenario_id: str) -> pd.DataFrame:
    path = windows_csv(scenario_id)
    if path is not None:
        return _read_minute_labels(str(path), _fingerprint(path))
    if uses_pipeline(scenario_id):
        labels_path = _pipeline_labels_csv()
        if labels_path is None:
            return pd.DataFrame()
        labels = _read_minute_labels(str(labels_path), _fingerprint(labels_path))
        if labels.empty or "session_id" not in labels.columns:
            return pd.DataFrame()
        sessions = sessions_frame(scenario_id)
        if sessions.empty or "session_id" not in sessions.columns:
            return labels
        keep_ids = set(sessions["session_id"].astype(int).unique())
        return labels[labels["session_id"].astype(int).isin(keep_ids)].reset_index(drop=True)
    return pd.DataFrame()


@st.cache_resource(show_spinner=False)
def _session_risk_lookup(path_text: str, fingerprint: tuple[int, int]) -> dict[int, list[float]]:
    """모니터 리스트용 조회 테이블: session_id -> 분 순서의 대표 위험도 목록.

    세션별 DTO-5 시퀀스를 매번 생성하는 대신, 분 단위 라벨 전체를
    한 번에 벡터 연산으로 정리해 캐시한다 (세션 500개 x 주기 갱신 대응).

    cache_resource 사용 이유: cache_data는 호출마다 반환값을 통째로
    복사하는데, 이 테이블은 크고(세션 x 분) 호출 빈도가 높아(엔트리마다)
    복사 비용이 갱신 렉의 주원인이 된다. 반환 dict는 읽기 전용으로만
    쓰고 절대 수정하지 않는다.
    """
    frame = _read_minute_labels(path_text, fingerprint)
    if frame.empty or "session_id" not in frame.columns:
        return {}
    minute_col = "start_min" if "start_min" in frame.columns else "minute_idx"
    score_cols = [c for c in ("y_e1", "y_e2") if c in frame.columns]
    if not score_cols:
        return {}
    work = frame[["session_id", minute_col] + score_cols].copy()
    work["representative"] = work[score_cols].max(axis=1)
    work = work.sort_values(["session_id", minute_col])
    return {
        int(session_id): group["representative"].astype(float).tolist()
        for session_id, group in work.groupby("session_id", sort=False)
    }


def session_risk_lookup(scenario_id: str) -> dict[int, list[float]]:
    path = windows_csv(scenario_id)
    if path is None:
        return {}
    return _session_risk_lookup(str(path), _fingerprint(path))


@st.cache_resource(show_spinner=False)
def _session_meta_map_cached(path_text: str, fingerprint: tuple[int, int], scenario_id: str) -> dict[int, dict[str, Any]]:
    """session_id -> 메타 dict 조회 테이블 (리스트 선형 탐색 제거용).

    cache_resource라 반환 dict는 공유 객체 — 읽기 전용으로만 사용한다.
    """
    del path_text, fingerprint  # 데이터 파일 변경 감지용 캐시 키
    return {meta["session_id"]: meta for meta in list_sessions(scenario_id)}


def session_meta_map(scenario_id: str) -> dict[int, dict[str, Any]]:
    path = sessions_csv(scenario_id)
    if path is None:
        return {}
    return _session_meta_map_cached(str(path), _fingerprint(path), scenario_id)


def signal_columns(scenario_id: str) -> list[str]:
    declared = sessions_summary(scenario_id).get("signal_columns")
    frame = sessions_frame(scenario_id)
    if isinstance(declared, list) and declared:
        return [c for c in declared if c in frame.columns]
    return numeric_signal_columns(frame)


def numeric_signal_columns(frame: pd.DataFrame) -> list[str]:
    """메타를 제외한 수치 컬럼을 신호로 간주하는 폴백 추론."""
    if frame.empty:
        return []
    exclude = set(SESSION_META_COLUMNS) | set(WINDOW_META_COLUMNS)
    return [
        c
        for c in frame.columns
        if c not in exclude and pd.api.types.is_numeric_dtype(frame[c])
    ]


def y_columns(scenario_id: str) -> list[str]:
    declared = windows_summary(scenario_id).get("y_columns")
    frame = minute_labels_frame(scenario_id)
    if isinstance(declared, list) and declared:
        return [c for c in declared if c in frame.columns]
    return [c for c in frame.columns if c.startswith("y_")]


def list_sessions(scenario_id: str) -> list[dict[str, Any]]:
    """세션 메타 목록. 필드는 원본 이름을 유지하고, 목록 표기용 label만 파생한다."""
    frame = sessions_frame(scenario_id)
    if frame.empty or "session_id" not in frame.columns:
        return []
    metas: list[dict[str, Any]] = []
    for session_id, group in frame.groupby("session_id", sort=True):
        head = group.iloc[0]
        persona = head.get("persona_name")
        gender = head.get("gender")
        metas.append(
            {
                "session_id": int(session_id),
                "persona_name": None if pd.isna(persona) else str(persona),
                "age": head.get("age"),
                "age_band": None if pd.isna(head.get("age_band")) else str(head.get("age_band")),
                "gender": None if gender is None or pd.isna(gender) else str(gender),
                "situation": None if pd.isna(head.get("situation")) else str(head.get("situation")),
                "rows": int(len(group)),
                "label": display_session_label(int(session_id), persona),
            }
        )
    return metas


def session_frame(scenario_id: str, session_id: int) -> pd.DataFrame:
    """세션 1개의 행을 원본 컬럼 그대로 반환한다 (분 순서 정렬만 수행)."""
    frame = sessions_frame(scenario_id)
    if frame.empty or "session_id" not in frame.columns:
        return pd.DataFrame()
    session = frame[frame["session_id"] == int(session_id)].copy()
    if "minute_idx" in session.columns:
        session = session.sort_values("minute_idx")
    return session.reset_index(drop=True)


def session_minute_labels(scenario_id: str, session_id: int) -> pd.DataFrame:
    labels = minute_labels_frame(scenario_id)
    if labels.empty or "session_id" not in labels.columns:
        return pd.DataFrame()
    return labels[labels["session_id"] == int(session_id)].reset_index(drop=True)


def _risk_level_and_label(value: Any) -> tuple[int | None, str | None]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None, None
    if isinstance(value, str):
        return RISK_LABEL_TO_LEVEL.get(value), value
    try:
        level = int(value)
        return level, LEVEL_TO_RISK_LABEL.get(level)
    except (TypeError, ValueError):
        return None, str(value)


# 알림 발송 레벨 (Model/dto5.py 규격 표55와 동일 기준)
ALERT_LEVEL_BY_STATE = {"휴식 권고": 1, "즉시 중단": 2}


def _generic_session_dto5(scenario_id: str, rows: pd.DataFrame) -> list[dict[str, Any]]:
    """F1 외 시나리오의 분 단위 정답 라벨을 DTO-5 유사 구조로 투영한다.

    risk 블록에 시나리오 점수 dict(scores), 대표값, level, label을 싣고
    E1은 trigger(T-1/T-2/T-3)를 함께 실어 패널에서 그대로 표시한다.
    """
    spec = PIPELINE_LABEL_COLUMNS[scenario_id]
    sequence: list[dict[str, Any]] = []
    for _, row in rows.iterrows():
        scores = {
            col: round(float(row[col]), 4)
            for col in spec["scores"]
            if col in rows.columns and not pd.isna(row.get(col))
        }
        rep = row.get(spec["rep"])
        level_raw = row.get(spec["level"])
        label = row.get(spec["label"])
        minute = row.get("start_min", row.get("minute_idx"))
        try:
            level = int(level_raw) if level_raw is not None and not pd.isna(level_raw) else 0
        except (TypeError, ValueError):
            level = 0
        item: dict[str, Any] = {
            "uuid": None,
            "ts": None,
            "minute": None if pd.isna(minute) else int(minute),
            "risk": {
                "scores": scores,
                "representative": None if rep is None or pd.isna(rep) else round(float(rep), 4),
                "level": level,
                "label": "-" if label is None or pd.isna(label) else str(label),
                "source": "rule_oracle",
            },
            "alerts": [],
        }
        # 시나리오별 부가 라벨 (E1 trigger, F2 advice 등) — 있으면 risk 블록에 실음
        for extra_key in ("trigger", "advice"):
            extra_col = spec.get(extra_key)
            if extra_col and extra_col in rows.columns:
                extra_value = row.get(extra_col)
                item["risk"][extra_key] = None if pd.isna(extra_value) else str(extra_value)
        sequence.append(item)
    return sequence


def session_dto5(scenario_id: str, session_id: int) -> list[dict[str, Any]]:
    """분 단위 규칙 오라클 정답을 DTO-5 시퀀스로 투영한다.

    F1 외 시나리오(통합 라벨)는 _generic_session_dto5로 투영한다.
    사용하는 y 컬럼: y_e1, y_e2, y_risk_level, y_fatigue_state (있는 것만).
    ts는 학습셋에 실측 시각이 없으므로 None으로 두며, 차트는 분 index로
    폴백 표기한다. minute 필드에 원본 start_min 또는 minute_idx를 싣는다.

    alerts는 피로 상태가 상승 전환되는 시점에만 DTO v1.5 확정 문구 알림을 실음.
    상태 지속 중 매분 발송은 알림 트래픽 억제 취지와 어긋나므로 미기록.
    """
    from core.dto5_spec import build_alert

    rows = session_minute_labels(scenario_id, session_id)
    if rows.empty:
        return []

    sid = scenario_id.upper()
    if sid in PIPELINE_LABEL_COLUMNS and PIPELINE_LABEL_COLUMNS[sid]["rep"] in rows.columns:
        return _generic_session_dto5(sid, rows)

    sequence: list[dict[str, Any]] = []
    prev_alert_level = 0
    for _, row in rows.iterrows():
        e1 = row.get("y_e1")
        e2 = row.get("y_e2")
        scores = [round(float(v), 4) for v in (e1, e2) if v is not None and not pd.isna(v)]
        level, label = _risk_level_and_label(row.get("y_risk_level"))
        fatigue_state = row.get("y_fatigue_state")
        minute = row.get("start_min", row.get("minute_idx"))
        state_text = None if pd.isna(fatigue_state) else str(fatigue_state)
        alert_level = ALERT_LEVEL_BY_STATE.get(state_text, 0)
        fired = build_alert("F1", alert_level) if alert_level > prev_alert_level else None
        alerts = [fired] if fired is not None else []
        prev_alert_level = alert_level
        sequence.append(
            {
                "uuid": None,
                "ts": None,
                "minute": None if pd.isna(minute) else int(minute),
                "course_recommendation": None,
                "risk": {
                    "e1_biometric": scores[0] if len(scores) >= 1 else None,
                    "e2_combined": scores[1] if len(scores) >= 2 else None,
                    "representative": max(scores) if scores else None,
                    "level": level if level is not None else 0,
                    "label": label if label is not None else "-",
                    "source": "rule_oracle",
                },
                "fatigue": {
                    "state": None if pd.isna(fatigue_state) else str(fatigue_state),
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


def display_session_label(session_id: int, persona: Any) -> str:
    persona_text = None if persona is None or (isinstance(persona, float) and pd.isna(persona)) else str(persona)
    base = f"synth{int(session_id):02d}"
    return f"{base}_{persona_text}" if persona_text else base


def display_age_group(age: Any) -> str | None:
    """age 값(예: 30)을 화면 표기용 연령대 문구(예: '30대')로 만든다."""
    try:
        if age is None or pd.isna(age):
            return None
        decade = (int(age) // 10) * 10
    except (TypeError, ValueError):
        return None
    return f"{decade}대"


PIPELINE_TRAINSET_NOTE = (
    "통합 학습셋(Input/scenario_pipeline/out)을 {scenario_id} 시나리오 기준으로 잘라 관찰 중: "
    "위험도와 상태는 규칙 오라클 정답(y) 기준이며 모델 추론 결과가 아닙니다."
)


def trainset_note(scenario_id: str) -> str:
    if uses_pipeline(scenario_id):
        return PIPELINE_TRAINSET_NOTE.format(scenario_id=scenario_id)
    return TRAINSET_NOTE.format(scenario_id=scenario_id)


def build_payload(scenario_id: str, session_id: int):
    """학습셋 세션 1개를 ScenarioPayload로 구성한다.

    monitor(세션 리스트)와 시나리오 페이지(사이드바 선택)가 공용으로 사용한다.
    신호는 원본 컬럼 그대로, 정답 라벨은 DTO-5 계약으로 투영해 싣는다.
    """
    from core.contracts import ScenarioPayload

    payload = ScenarioPayload(scenario_id=scenario_id)
    try:
        payload.features = session_frame(scenario_id, session_id)
    except Exception as exc:
        payload.errors.append(f"학습셋 세션 신호를 읽지 못했습니다: {exc}")
    try:
        payload.dto5_sequence = session_dto5(scenario_id, session_id)
    except Exception as exc:
        payload.errors.append(f"학습셋 정답 라벨을 읽지 못했습니다: {exc}")
    if not payload.dto5_sequence:
        payload.warnings.append(NO_LABELS_NOTE)
    elif not payload.features.empty and len(payload.features) != len(payload.dto5_sequence):
        payload.warnings.append(
            f"신호 행 수({len(payload.features)})와 정답 라벨 개수({len(payload.dto5_sequence)})가 다릅니다. 공통 범위까지만 표시합니다."
        )
    return payload