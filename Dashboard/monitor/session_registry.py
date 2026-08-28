# 실시간 모니터링용 다중 세션 탐색 및 로딩

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from core.contracts import ScenarioPayload
from core.registry import REPO_ROOT, SCENARIOS
from core.source_loader import (
    _extract_dto5_sequence,
    _fingerprint,
    _read_feature_file,
    _read_json_file,
    load_scenario_payload,
    resolve_source,
)
from utils.explanation import RISK_CAUTION, RISK_DANGER, RISK_WARNING, to_float
from monitor.state import ALERT_LEAD_MINUTES, wallclock_pos
from core import trainset


@dataclass(frozen=True)
class SessionEntry:
    scenario_id: str
    session_id: str
    features_path: Path | None
    dto5_path: Path | None
    from_sessions_dir: bool
    # Input/<ID>/synth 학습셋 세션이면 원본 session_id 정수 (아니면 None).
    # 학습셋 세션은 개별 파일이 아니라 통합 CSV에서 리더(core.trainset)로
    # 원본 컬럼 그대로 읽는다.
    synth_session_id: int | None = None
    # 실 safe_db 세션이면 hiking_sessions.session_id 문자열 (아니면 None).
    # DB 세션은 파일 없이 core.db_source(pipeline_api 경유)로 읽는다.
    db_session_id: str | None = None

    @property
    def key(self) -> str:
        return f"{self.scenario_id}::{self.session_id}"

    @property
    def is_synth(self) -> bool:
        return self.synth_session_id is not None

    @property
    def is_db(self) -> bool:
        return self.db_session_id is not None


@st.cache_data(show_spinner=False, max_entries=120)
def _peek_profile(path_text: str, fingerprint: tuple[int, int]) -> dict[str, Any]:
    """features 첫 행에서 세션 메타(uuid, 연령대)만 가볍게 읽는다."""
    del fingerprint
    try:
        head = pd.read_csv(path_text, nrows=1)
    except Exception:
        return {}
    if head.empty:
        return {}
    row = head.iloc[0]
    return {
        "uuid": str(row.get("uuid")) if pd.notna(row.get("uuid")) else None,
        "age_group": str(row.get("age_group")) if pd.notna(row.get("age_group")) else None,
    }


def _default_session_id(features_path: Path | None, scenario_id: str) -> str:
    if features_path is not None and features_path.exists():
        meta = _peek_profile(str(features_path), _fingerprint(features_path))
        if meta.get("uuid"):
            return str(meta["uuid"])
    return f"{scenario_id.lower()}_demo_user"


_SITUATION_SEVERITY = {"위험": 3, "경고": 2, "주의": 1, "정상": 0}

# 라이브 목록 표시 인원: 최신 수신순 상위 N명 (사람당 대표 세션 1개 축약 후 적용)
DB_DISPLAY_CAP = 10


def discover_sessions(scenario_ids: list[str], one_per_person: bool = False, include_db: bool = False) -> list[SessionEntry]:
    entries: list[SessionEntry] = []
    for scenario_id in scenario_ids:
        seen_dto5: set[Path] = set()

        sessions_root = REPO_ROOT / "Input" / scenario_id / "outputs" / "sessions"
        if sessions_root.is_dir():
            for session_dir in sorted(p for p in sessions_root.iterdir() if p.is_dir()):
                dto5_path = session_dir / "dto5_sequence.json"
                if not dto5_path.exists():
                    continue
                features_path = next(
                    (session_dir / name for name in _feature_candidates(scenario_id) if (session_dir / name).exists()),
                    None,
                )
                entries.append(
                    SessionEntry(scenario_id, session_dir.name, features_path, dto5_path, True)
                )
                seen_dto5.add(dto5_path.resolve())

        definition = SCENARIOS.get(scenario_id)
        if definition is None or definition.source_spec is None:
            continue
        spec = definition.source_spec
        dto5_source = resolve_source("dto5", spec.inference)
        if dto5_source.resolved_path is None:
            continue
        if dto5_source.resolved_path.resolve() in seen_dto5:
            continue
        feature_source = resolve_source("features", spec.features)
        session_id = _default_session_id(feature_source.resolved_path, scenario_id)
        entries.append(
            SessionEntry(
                scenario_id,
                session_id,
                feature_source.resolved_path,
                dto5_source.resolved_path,
                False,
            )
        )

    # Input/<ID>/synth 학습셋 세션 (전 시나리오 공통 규격, 통합 CSV를 리더로 읽음).
    # 구 outputs/ 산출물이 삭제되어 표준 경로 세션이 비더라도 목록이 유지되고,
    # 이후 시나리오(A2, F4, E1 등)가 같은 구조로 산출되면 코드 수정 없이 노출된다.
    for scenario_id in scenario_ids:
        if not trainset.available(scenario_id):
            continue
        sessions_path = trainset.sessions_csv(scenario_id)
        labels_path = trainset.windows_csv(scenario_id) or sessions_path
        existing_keys = {entry.key for entry in entries}
        metas = trainset.list_sessions(scenario_id)
        if one_per_person:
            best: dict[str, dict] = {}
            for meta in metas:
                persona = meta.get("persona_name") or str(meta["session_id"])
                severity = _SITUATION_SEVERITY.get(str(meta.get("situation")), -1)
                kept = best.get(persona)
                kept_severity = _SITUATION_SEVERITY.get(str(kept.get("situation")), -1) if kept else -2
                if kept is None or severity > kept_severity:
                    best[persona] = meta
            metas = sorted(best.values(), key=lambda m: m["session_id"])
        for meta in metas:
            entry = SessionEntry(
                scenario_id=scenario_id,
                session_id=str(meta["label"]),
                features_path=sessions_path,
                dto5_path=labels_path,
                from_sessions_dir=False,
                synth_session_id=int(meta["session_id"]),
            )
            if entry.key not in existing_keys:
                entries.append(entry)
                
    # 실 safe_db 세션 (라이브 모드 전용). 현재 DB 파이프라인은 F1만 연결됨
    if include_db and "F1" in scenario_ids:
        try:
            from core import db_source
            # real 세션 전체 조회 후 사람당 대표 세션 1개로 축약,
            # 최신 수신순 상위 DB_DISPLAY_CAP명만 표시
            metas = db_source.list_db_sessions()
        except Exception as exc:
            st.sidebar.error(f"실 DB 세션 조회 실패: {exc}")
            metas = []
        existing_keys = {entry.key for entry in entries}
        seen_users: set[str] = set()
        added = 0
        for meta in metas:
            if added >= DB_DISPLAY_CAP:
                break
            sid = str(meta["session_id"])
            uid = meta.get("user_id")
            # 사람 1명 = 대표 세션 1개 (동일 user_id의 나머지 세션은 생략,
            # 목록이 진행 중 우선 + 최신 수신순이라 가장 최근 세션이 대표가 됨)
            if uid is not None:
                if uid in seen_users:
                    continue
                seen_users.add(uid)
            entry = SessionEntry(
                scenario_id="F1",
                session_id=f"user_{uid}" if uid else f"db_{sid[:8]}",
                features_path=None,
                dto5_path=None,
                from_sessions_dir=False,
                db_session_id=sid,
            )
            if entry.key not in existing_keys:
                existing_keys.add(entry.key)
                entries.append(entry)
                added += 1
    return entries


def risk_grade(representative: float) -> str:
    if representative < RISK_CAUTION:
        return "정상"
    if representative < RISK_WARNING:
        return "주의"
    if representative < RISK_DANGER:
        return "경고"
    return "위험"


def alert_start_pos(representatives: list[Any]) -> int:
    """재생 시작 위치 — 첫 알림 직전 (알림이 없는 세션이면 0)

    첫 알림 시점은 위험도가 경고(RISK_WARNING)에 처음 닿는 분과 같음.
    F1 세션 14건 전량에서 두 값이 일치함을 확인하고 이 판정을 씀 (2026-08-25).
    무거운 DTO-5 생성 없이 목록의 위험도 조회표만으로 계산되므로,
    목록의 등급 점과 상세 화면이 같은 위치를 보게 됨
    """
    first = next((i for i, value in enumerate(representatives)
                  if to_float(value) >= RISK_WARNING), None)
    if first is None:
        return 0
    return max(0, int(first) - ALERT_LEAD_MINUTES)


def session_snapshot(entry: SessionEntry, pos: int | None = None,
                     tick: int | None = None) -> dict[str, Any]:
    if entry.is_db:
        return _db_snapshot(entry)

    if entry.is_synth:
        return _synth_snapshot(entry, pos, tick)
    try:
        raw = _read_json_file(str(entry.dto5_path), _fingerprint(entry.dto5_path))
        sequence = _extract_dto5_sequence(raw)
    except Exception:
        sequence = []
    total = len(sequence)
    if pos is None:
        reps = [(item.get("risk") or {}).get("representative") for item in sequence]
        pos = wallclock_pos(total, entry.scenario_id, entry.session_id,
                            alert_start_pos(reps), tick)
    safe_pos = min(max(int(pos), 0), total - 1) if total else 0
    representative = 0.0
    if total:
        risk = sequence[safe_pos].get("risk") or {}
        representative = to_float(risk.get("representative"))

    age_group = None
    if entry.features_path is not None and entry.features_path.exists():
        meta = _peek_profile(str(entry.features_path), _fingerprint(entry.features_path))
        age_group = meta.get("age_group")

    return {
        "total": total,
        "pos": safe_pos,
        "representative": representative,
        "grade": risk_grade(representative) if total else "-",
        "age_group": age_group or "미등록",
    }


def _synth_snapshot(entry: SessionEntry, pos: int | None,
                    tick: int | None = None) -> dict[str, Any]:
    """학습셋 세션용 리스트 요약. 위험도는 규칙 오라클 정답 기준.

    세션마다 DTO-5 시퀀스를 통째로 만들지 않고, 캐시된 조회 테이블
    (session_risk_lookup, session_meta_map)에서 O(1)로 읽는다.
    세션 500개 x 주기 갱신 규모에서의 목록 부하 대응.
    """
    reps = trainset.session_risk_lookup(entry.scenario_id).get(entry.synth_session_id, [])
    total = len(reps)
    if pos is None:
        pos = wallclock_pos(total, entry.scenario_id, entry.session_id,
                            alert_start_pos(reps), tick)
    safe_pos = min(max(int(pos), 0), total - 1) if total else 0
    representative = to_float(reps[safe_pos]) if total else 0.0

    meta = trainset.session_meta_map(entry.scenario_id).get(entry.synth_session_id)
    age_group = trainset.display_age_group(meta.get("age")) if meta else None

    return {
        "total": total,
        "pos": safe_pos,
        "representative": representative,
        "grade": risk_grade(representative) if total else "-",
        "age_group": age_group or "미등록",
    }

def _db_snapshot(entry: SessionEntry) -> dict[str, Any]:
    """실 DB 세션용 리스트 요약 (경량).

    파이프라인 계산 없이 원시 신호 통계로 간이 등급을 표시한다.
    정식 판정(규칙 오라클)은 세션 선택 후 상세 화면에서 수행된다.
    """
    from core import db_source

    empty = {"total": 0, "pos": 0, "representative": 0.0, "grade": "-", "age_group": "미등록"}
    try:
        stats = db_source.session_stats_map().get(entry.db_session_id)
    except Exception:
        return empty
    if not stats:
        return empty
    representative, grade = db_source.rough_risk(
        stats.get("hr_recent_max"), stats.get("spo2_recent_min")
    )
    age_group = stats.get("age_group")
    return {
        "total": 1,
        "pos": 0,
        "representative": float(representative),
        "grade": grade,
        "age_group": str(age_group) if age_group else "미등록",
        # 진행 중 여부: 목록의 산행 중 배지 표시용 (db_source의 UTC 기준 판정)
        "live": bool(stats.get("is_live")),
        # 최종 수신 시각: 목록의 최근 수신순 정렬용 (naive UTC)
        "last_ts": stats.get("last_ts"),
    }

def load_entry_payload(entry: SessionEntry) -> ScenarioPayload:
    if entry.is_db:
        from core import db_source
        return db_source.build_db_payload(entry.db_session_id)
    
    if entry.is_synth:
        return trainset.build_payload(entry.scenario_id, entry.synth_session_id)

    if not entry.from_sessions_dir:
        definition = SCENARIOS.get(entry.scenario_id)
        if definition is not None and definition.source_spec is not None:
            return load_scenario_payload(definition.source_spec)

    payload = ScenarioPayload(scenario_id=entry.scenario_id)
    if entry.features_path is not None and entry.features_path.exists():
        try:
            payload.features = _read_feature_file(
                str(entry.features_path), _fingerprint(entry.features_path)
            )
        except Exception as exc:
            payload.errors.append(f"세션 feature 파일을 읽지 못했습니다: {exc}")
    try:
        raw = _read_json_file(str(entry.dto5_path), _fingerprint(entry.dto5_path))
        payload.dto5_sequence = _extract_dto5_sequence(raw)
    except Exception as exc:
        payload.errors.append(f"세션 DTO-5 파일을 읽지 못했습니다: {exc}")

    if not payload.features.empty and payload.dto5_sequence and len(payload.features) != len(payload.dto5_sequence):
        payload.warnings.append(
            f"Feature 행 수({len(payload.features)})와 DTO-5 개수({len(payload.dto5_sequence)})가 다릅니다. 공통 범위까지만 표시합니다."
        )
    return payload