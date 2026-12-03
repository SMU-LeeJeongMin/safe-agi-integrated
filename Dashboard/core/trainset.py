# 학습셋 범용 리더
# 1순위: Input/<시나리오ID>/synth/ 전용 학습셋 (F1 방식)
# 2순위: Input/scenario_pipeline/out/ 통합 산출물을 시나리오별로 잘라 읽기
#        (all_sessions.csv 세션 신호 + all_windows*.csv 분 단위 정답 라벨)

from __future__ import annotations

import functools
import json
import os
import time
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from core import anchor_ref, rulebook
from core.registry import REPO_ROOT
from core.source_loader import _fingerprint

# ── scenario_pipeline 통합 산출물 규약 ──
#
# 정본 세트 우선 탐색 (Input 14차)
#   build_anchor_sets.py 가 정박점 세트별로 산출 폴더를 나눔
#     out_bukhan     북한산 · 정본 (인계 대상)
#     out_cheonggye  청계산 · 대조(회귀 감시) — 대시보드는 읽지 않음
#     out            export_dashboard_trainset.py 를 단독 실행한 기본 경로
#   앞에서부터 처음 있는 것을 씀. 대조군을 후보에 넣지 않는 이유는
#   정본이 없을 때 조용히 다른 산의 학습셋을 읽게 되기 때문임
#   (Input 쪽도 같은 이유로 쉼터 POI 폴백을 막았음)
_PIPELINE_ROOT = REPO_ROOT / "Input" / "scenario_pipeline"
PIPELINE_OUT_CANDIDATES = ("out_bukhan", "out")

# 배포판용 정본 스냅샷 (Dashboard/tools/snapshot_trainset.py 산출, 저장소에 커밋됨)
#   out_bukhan 은 .gitignore 대상이라 배포판(Streamlit Cloud)에 없음. 종전에는
#   배포판이 정박점 없이 학습셋을 자동 생성해 PC판과 수치가 달랐음
#   (A5 미감지, F4 하산 권고 소실 등). 정본이 없을 때 이 스냅샷을 먼저 읽어
#   PC판과 같은 세션, 같은 라벨을 보게 함. 우선순위: out_bukhan > 스냅샷 > out
SNAPSHOT_DIR = REPO_ROOT / "Dashboard" / "assets" / "trainset_bukhan"

# 배포판용 정박점 스냅샷 (같은 도구 산출, 저장소에 커밋됨)
#   data_bukhan, data 도 .gitignore 대상이라 배포판에는 쉼터, 들머리, 위험 POI와
#   기복 파장, 하산 속도비가 없어 화면이 "없음"이나 반경 원, 기본 문구로 나왔음.
#   원본 폴더가 없을 때만 이 폴더를 읽음 (PC판은 원본 우선, 동작 불변)
#   사고 좌표 계열(accident_points, accident_cluster_anchor)은 넣지 않음
ANCHOR_SNAPSHOT_DIR = REPO_ROOT / "Dashboard" / "assets" / "anchors_bukhan"
_ANCHOR_DIR_NAMES = ("data_bukhan", "data")


def anchor_dirs() -> tuple[Path, ...]:
    """정박점 폴더 후보 (우선순위 순). 원본 세트 폴더 다음에 배포 스냅샷"""
    return (*(_PIPELINE_ROOT / name for name in _ANCHOR_DIR_NAMES), ANCHOR_SNAPSHOT_DIR)


def anchor_file(filename: str) -> Path | None:
    """정박점 파일 경로. 후보 폴더에서 처음 있는 것, 없으면 None"""
    for directory in anchor_dirs():
        path = directory / filename
        if path.is_file():
            return path
    return None


# ── 경로 탐색 결과의 짧은 메모 (TTL) ──
#
# 모니터 갱신 한 번에 세션 수 x 수 회 불리는 uses_pipeline() 등이 매번 폴더 glob와
# is_dir 로 같은 경로를 다시 찾고 있었음 (프로파일에서 호출당 비용의 대부분).
# 경로 탐색 결과는 거의 안 바뀌므로 몇 초만 기억한다.
#   - 파일 내용 변경은 여기서 다루지 않음: CSV 읽기 쪽 캐시가 파일 지문(mtime, size)으로 잡음
#   - 새 폴더나 파일이 생기는 경우는 최대 TTL 만큼 늦게 인지함
#   - 산출물을 재생성한 직후에는 _clear_path_memos() 로 바로 비움 (_ensure_pipeline_outputs)
#   - 결과가 None 이어도 기억함 (산출물 없음 상태에서 매번 glob 하지 않기 위함)
_PATH_MEMO_TTL_SEC = 5.0
_path_memos: list[dict[tuple, tuple[float, Any]]] = []


def _ttl_memo(func):
    store: dict[tuple, tuple[float, Any]] = {}
    _path_memos.append(store)

    @functools.wraps(func)
    def wrapper(*args):
        now = time.monotonic()
        hit = store.get(args)
        if hit is not None and now - hit[0] < _PATH_MEMO_TTL_SEC:
            return hit[1]
        value = func(*args)
        store[args] = (now, value)
        return value

    return wrapper


def _clear_path_memos() -> None:
    """경로 탐색 메모를 전부 비움 (산출물을 새로 만든 직후 호출)"""
    for store in _path_memos:
        store.clear()


def _out_dir_candidates() -> tuple[Path, ...]:
    """산출 폴더 후보 (우선순위 순)"""
    return (_PIPELINE_ROOT / PIPELINE_OUT_CANDIDATES[0], SNAPSHOT_DIR,
            *(_PIPELINE_ROOT / name for name in PIPELINE_OUT_CANDIDATES[1:]))


@_ttl_memo
def pipeline_out_dir() -> Path:
    """통합 산출물 폴더. 정본을 먼저 찾고, 없으면 마지막 후보를 그대로 반환"""
    candidates = _out_dir_candidates()
    for path in candidates:
        if path.is_dir() and any(path.glob("all_sessions*.csv")):
            return path
    for path in candidates:
        if path.is_dir():
            return path
    return candidates[-1]


def using_snapshot() -> bool:
    """정본 스냅샷을 읽는 중인지 (배포판 기본 경로)"""
    return pipeline_out_dir() == SNAPSHOT_DIR


def pipeline_set_name() -> str:
    """지금 읽고 있는 산출 폴더 이름 (화면 표기용)"""
    return pipeline_out_dir().name


def pipeline_manifest() -> dict[str, Any]:
    """산출물에 동봉된 dataset_manifest.json (컬럼 수와 정박점 시점의 정본)"""
    path = pipeline_out_dir() / "dataset_manifest.json"
    if not path.is_file():
        return {}
    try:
        with open(path, encoding="utf-8") as fp:
            return json.load(fp)
    except Exception:
        return {}


def pipeline_stale_note() -> str | None:
    """산출물이 낡은 정박점 위에서 만들어졌는지 (매니페스트 자체 판정)

    종전에는 대시보드가 파일 시각만으로 낡음을 추정했음. Input 14차에
    매니페스트가 build 절과 anchors 절의 시점을 스스로 대조해 stale 을
    담기 시작했으므로, 추정보다 그 판정을 앞세움.
    낡음이 아니면 None
    """
    stale = (pipeline_manifest().get("stale") or {})
    if not isinstance(stale, dict):
        return None
    why = str(stale.get("why") or "").strip()
    if stale.get("stale"):
        return ("이 산출물은 낡은 정박점 위에서 만들어졌습니다 — "
                "매니페스트의 build 절과 anchors 절이 서로 다른 시점입니다."
                + (f" {why}" if why else ""))
    if stale.get("comparable") is False and why:
        return why
    return None


# ── F1 nearest_shelter 정박점 (safe_db pois, 대체는 shelter_poi.json) ──
#
# 규격 5.6 nearest_shelter 는 종전까지 null 이었음. Input 14차에
# build_shelter_poi.py 가 DB pois 실측 코드 8종으로 shelter_poi.json 을
# 만들었으므로 그것을 읽어 현재 위치 기준 최근접 쉼터를 채움
#
# 2026-12-03 DB 전환: core.anchor_ref 가 pois 에서 같은 형식을 만들고, DB 조회가
# 실패하거나 0건이면 아래 JSON 을 읽음
#
# 세트별 폴더를 훑어 먼저 걸리는 것을 쓰지 않음 — 다른 산의 쉼터가 조용히
# 들어오는 것을 Input 쪽이 막았고 대시보드도 같은 규약을 씀
#   폴더 후보는 anchor_dirs() (원본 세트 폴더, 배포 스냅샷 순)

# 프레임 검사 상한 (미터)
#   POI 파일만 새 산으로 바꾸고 학습셋을 재생성하지 않으면, 세션 좌표는 옛 프레임에
#   남고 POI만 새 산이 되어 "현재 위치는 청계산인데 쉼터는 북한산"이 된다.
#   한 산의 POI는 아무리 넓어도 수 km 안이고 청계산과 북한산은 약 30 km 떨어져 있으므로
#   이 거리를 넘으면 같은 산이 아니라고 보고 찍지 않는다 (Input의 사고점 프레임 검사와 같은 규약)
FRAME_MAX_M = 15_000.0


def _shelter_from_payload(payload: dict[str, Any], source: str) -> dict[str, Any]:
    """shelter_poi.json 형식을 점 목록과 등급으로 정리. 쓸 점이 없으면 빈 dict"""
    points = [p for p in (payload.get("points") or [])
              if p.get("lat") is not None and p.get("lon") is not None]
    if not points:
        return {}
    return {
        "points": points,
        "grade": str(payload.get("grade") or "MEASURED"),
        "origin": str(payload.get("anchor_origin") or ""),
        "mountain": payload.get("mountain"),
        "dir": source,
    }


def _shelter_anchor() -> dict[str, Any]:
    """쉼터 점 목록과 등급. DB 우선, 실패하면 shelter_poi.json. 둘 다 없으면 빈 dict

    여기에는 캐시를 걸지 않음 — 대체 결과가 캐시에 남으면 DB 가 돌아와도 JSON 을 계속 씀
    (DB 결과와 파일 읽기는 각각 캐시됨)
    """
    payload = anchor_ref.shelter_from_db()
    anchor = _shelter_from_payload(payload, "db") if payload else {}
    if not anchor:
        anchor = _shelter_file()
    source = "db" if anchor.get("dir") == "db" else ("json" if anchor else "없음")
    anchor_ref.note_shelter_source(source, len(anchor.get("points", [])))
    return anchor


@st.cache_data(show_spinner=False)
def _shelter_file() -> dict[str, Any]:
    """shelter_poi.json 을 읽어 점 목록과 등급을 반환. 없으면 빈 dict"""
    for directory in anchor_dirs():
        path = directory / "shelter_poi.json"
        name = directory.name
        if not path.is_file():
            continue
        try:
            with open(path, encoding="utf-8") as fp:
                payload = json.load(fp)
        except Exception:
            continue
        anchor = _shelter_from_payload(payload, name)
        if not anchor:
            continue
        return anchor
    return {}


def shelter_anchor_status() -> dict[str, Any]:
    """쉼터 정박점 상태 (화면 안내 문구 생성용)"""
    anchor = _shelter_anchor()
    if not anchor:
        return {"available": False}
    points = anchor["points"]
    return {
        "available": True,
        "count": len(points),
        "grade": anchor["grade"],
        "origin": anchor["origin"],
        "mountain": anchor.get("mountain"),
        # 이름을 안내 문구로 쓸 수 없는 점 수 (200200 계곡은 이름이 전량 "계곡")
        "unusable_names": sum(1 for p in points if not p.get("name_usable", True)),
    }


def frame_mismatch_m(lat: Any, lon: Any) -> float | None:
    """세션 좌표와 쉼터 정박점이 다른 산일 때 그 거리. 같은 산이면 None

    화면이 "왜 쉼터가 안 뜨는가"를 사유로 말할 수 있게 거리를 돌려줌.
    정박점이나 좌표가 없으면 판정 대상이 아니므로 None
    """
    from core.poi_ref import haversine_m

    anchor = _shelter_anchor()
    if not anchor:
        return None
    try:
        user_lat, user_lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if pd.isna(user_lat) or pd.isna(user_lon):
        return None
    best = min((haversine_m(user_lat, user_lon, float(p["lat"]), float(p["lon"]))
                for p in anchor["points"]), default=None)
    if best is None or best <= FRAME_MAX_M:
        return None
    return best


def nearest_shelter(lat: Any, lon: Any, speed_mpm: float = 50.0) -> dict[str, Any] | None:
    """현재 위치에서 가장 가까운 쉼터. 정박점이나 좌표가 없으면 None

    est_min 은 거리 ÷ 보행 속도이며 개방 여부는 알 수 없음 — pois 에
    운영 시간이 없으므로 "거기 있다"까지만 말함
    """
    from core.poi_ref import haversine_m

    anchor = _shelter_anchor()
    if not anchor:
        return None
    try:
        user_lat = float(lat)
        user_lon = float(lon)
    except (TypeError, ValueError):
        return None
    if pd.isna(user_lat) or pd.isna(user_lon):
        return None

    best = None
    best_m = None
    for point in anchor["points"]:
        try:
            distance = haversine_m(user_lat, user_lon,
                                   float(point["lat"]), float(point["lon"]))
        except (TypeError, ValueError):
            continue
        if best_m is None or distance < best_m:
            best, best_m = point, distance
    if best is None:
        return None
    # 프레임 검사 — 세션 좌표와 POI가 다른 산이면 찍지 않음
    if best_m is not None and best_m > FRAME_MAX_M:
        return None

    # 점 스키마는 build_shelter_poi.to_points 규약 (name, poi_type, name_usable)
    usable = bool(best.get("name_usable", True))
    poi_type = str(best.get("poi_type") or "쉼터")
    name = str(best.get("name") or "").strip()
    return {
        # 이름을 못 쓰는 점은 유형 이름으로 대체 (200200 계곡은 이름이 전량 "계곡")
        "name": name if (usable and name) else poi_type,
        "name_usable": usable,
        "poi_type": poi_type,
        "lat": float(best["lat"]),
        "lon": float(best["lon"]),
        "distance_m": int(round(best_m)),
        "est_min": int(round(best_m / max(speed_mpm, 1.0))),
        "open_hours_known": False,
        "grade": anchor["grade"],
    }


# ── 능선 기복 파장 정박점 (Input build_relief_wave.py 산출물) ──
#
# altitude_m 은 실측 GPX 고도에 능선 기복 사인파를 얹어 만듦. 그 파장이
# 종전에는 국내 일반론 800m(PROJECT_DERIVED)였고, Input 14차에 그 산의
# 고도 프로파일에서 직접 재기 시작함(MEASURED). anchor_map 이 A5_terrain 을
# 정적 선언에서 이 런타임 정박점으로 옮겼으므로 화면 문구도 그것을 따라감
#
# ⚠️ 파장은 국소 경사에 영향을 주지 않음(능선 항의 미분에서 파장이 사라짐).
#    그래서 이 문구는 고도 축에만 붙이고 경사 축에는 붙이지 않음
@st.cache_data(show_spinner=False)
def _relief_wave_anchor() -> dict[str, Any]:
    """relief_wave.json 을 읽어 파장과 등급을 반환. 없으면 빈 dict"""
    for directory in anchor_dirs():
        path = directory / "relief_wave.json"
        name = directory.name
        if not path.is_file():
            continue
        try:
            with open(path, encoding="utf-8") as fp:
                payload = json.load(fp)
            wave = float(payload["relief_wave_m"])
        except Exception:
            continue
        if wave <= 0:
            continue
        return {
            "wave_m": wave,
            "grade": str(payload.get("grade") or "MEASURED"),
            "origin": str(payload.get("anchor_origin") or ""),
            "mountain": payload.get("mountain"),
            "dir": name,
        }
    return {}


@st.cache_data(show_spinner=False)
def descent_ratio_status() -> dict[str, Any]:
    """descent_ratio.json (하산 속도비) 상태. 없거나 읽기 실패면 available False

    F3 배수 자체는 Input f3_params 가 data/descent_ratio.json 에서 읽음.
    배포판에는 그 파일이 없어 화면 문구가 "미적용(1.0)"으로 나오지만, 배포판이
    읽는 학습셋 스냅샷은 PC에서 배수를 적용해 만든 것이라 문구와 데이터가 어긋남.
    화면 문구가 스냅샷 쪽 정박 문장을 대신 쓸 수 있게 함
    """
    path = anchor_file("descent_ratio.json")
    if path is None:
        return {"available": False}
    try:
        with open(path, encoding="utf-8") as fp:
            payload = json.load(fp)
        factor = float(payload["descent_speed_factor"])
    except Exception:
        return {"available": False}
    if factor <= 0:
        return {"available": False}
    return {"available": True, "factor": factor,
            "origin": str(payload.get("anchor_origin") or "")}


def relief_wave_status() -> dict[str, Any]:
    """능선 기복 파장 정박점 상태 (화면 문구 생성용)"""
    anchor = _relief_wave_anchor()
    if not anchor:
        return {"available": False}
    return {
        "available": True,
        "wave_m": anchor["wave_m"],
        "grade": anchor["grade"],
        "origin": anchor["origin"],
        "mountain": anchor.get("mountain"),
    }


# ── 부착 시나리오 목록 (유도 + 대조) ──────────────────────
#
# 후보는 scenario_spec.REGISTRY에서 유도하고(rulebook.label_columns), 실제 부착 여부는
# 산출된 라벨 CSV에 대표값 컬럼이 있는지로 판정한다. 목록을 손으로 관리하지 않으므로
# Input이 시나리오를 추가하면 자동으로 인지된다
#
# 아래는 "지금 부착되어 있다고 알고 있는 집합"이며 대조용 기대값이다
#   A5  9차 Phase 4~6에서 신호 방출 완료. Input 갱신(2026-08-23 수신)으로
#       정박점이 accident_cluster.py 실측 클러스터로 교체됨
#   E2  Input 갱신(2026-08-23 수신)으로 필요 신호가 방출되기 시작해 라벨
#       (y_ee_*)이 생성됨 — 부착 판정이 자동으로 E2를 포함하는 것을 확인하고
#       기대값에 추가함. weather_deteriorating, weather_critical archetype 신설
EXPECTED_ATTACHED_SCENARIOS = ("A1", "F4", "A2", "E1", "F2", "F3", "A5", "E2")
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
    "cluster_edge": "사고 다발 구간 인접",
    "cluster_core": "사고 다발 핵심부 진입",
    "weather_deteriorating": "기상 악화 진행",
    "weather_critical": "기상 급변 위기",
    "f1_critical": "급성 과부하 (즉시 중단)",
}
def pipeline_label_columns() -> dict[str, dict[str, Any]]:
    """시나리오별 정답 라벨 컬럼 규약 (scenario_spec에서 유도)

    이전에는 core.rulebook과 같은 정의를 이 파일에 복사해 두었는데,
    복사본이 낡아 신규 시나리오가 조용히 빠지는 문제가 있었다.
    rulebook.label_columns()가 단일 출처이며 순환 import는 없다
    """
    return rulebook.label_columns()


@st.cache_data(show_spinner=False)
def _pipeline_scenarios_cached(path_text: str, fingerprint: tuple[int, int]) -> tuple[str, ...]:
    """라벨 CSV 헤더를 읽어 부착 시나리오를 판정 (파일 지문 단위 캐시)

    uses_pipeline()이 모니터 갱신마다 세션 수 x 수 회 호출되는데, 그때마다
    라벨 CSV를 열어 헤더를 읽고 있었음 (시연 44초에 12,974회). 결과는 파일이
    바뀌지 않는 한 같으므로 파일 지문(mtime, size)을 키로 캐시한다.
    재생성이나 스냅샷 교체로 파일이 바뀌면 지문이 달라져 자동으로 다시 계산됨
    """
    del fingerprint
    candidates = pipeline_label_columns()
    header = _csv_header(Path(path_text))
    if not header:
        return tuple(candidates)
    return tuple(
        scenario_id for scenario_id, spec in candidates.items()
        if spec["rep"] in header
    )


def pipeline_scenarios() -> tuple[str, ...]:
    """통합 CSV로 잘라 읽는 시나리오 목록

    후보(스펙 유도) 중 라벨 CSV에 대표값 컬럼이 실제로 있는 것만 남긴다.
    산출물이 아직 없으면 후보 전체를 반환해 재생성 경로를 막지 않는다
    """
    path = _pipeline_labels_csv()
    if path is None or not path.is_file():
        return tuple(pipeline_label_columns())
    return _pipeline_scenarios_cached(str(path), _fingerprint(path))


def _required_session_columns() -> tuple[str, ...]:
    """산출물 신선도 검사용 필수 세션 신호 (부착 기대 집합에서 유도)

    검사값을 손으로 적어두면 파이프라인이 신호를 늘렸을 때 구버전 CSV가
    그대로 fresh로 판정되어 재생성이 발동하지 않는다.
    각 시나리오가 스펙에 선언한 required_dynamic, required_context를 합집합으로 쓴다
    (비어 있으면 F1 기본 신호를 뜻하므로 건너뜀)
    """
    registry = rulebook.spec_registry()
    columns: set[str] = set()
    for scenario_id in EXPECTED_ATTACHED_SCENARIOS:
        spec = registry.get(scenario_id)
        if spec is None:
            continue
        columns |= set(spec.required_dynamic) | set(spec.required_context)
    return tuple(sorted(columns))


def _required_label_columns() -> tuple[str, ...]:
    """신선도 검사용 필수 라벨 컬럼 (부착 기대 집합의 대표값 컬럼)"""
    derived = pipeline_label_columns()
    return tuple(
        derived[scenario_id]["rep"]
        for scenario_id in EXPECTED_ATTACHED_SCENARIOS
        if scenario_id in derived
    )


# 자동 재생성 시 만들 세션 수
#   60이면 9종에 나뉘어 시나리오당 6~10개뿐이라 시연 중 고를 폭이 없었음
#   484는 Input 검증 절차서가 쓰는 기준값이며 생성에 약 7초 소요 (60은 1초)
#   out/ 는 .gitignore 대상이라 레포 용량과 무관함
#   SAFE_TRAINSET_SESSIONS 환경변수로 조절 가능
PIPELINE_SESSION_COUNT = 484
PIPELINE_SESSION_MINUTES = 45


def _session_count_arg() -> str:
    raw = os.environ.get("SAFE_TRAINSET_SESSIONS", "")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return str(PIPELINE_SESSION_COUNT)
    return str(value) if value > 0 else str(PIPELINE_SESSION_COUNT)


@st.cache_data(show_spinner=False)
def pipeline_session_counts() -> dict[str, int]:
    """산출물의 전체 세션 수와 시나리오별 세션 수

    시나리오 선택 화면 문구를 실제 산출물에서 유도하기 위한 값.
    "통합 학습셋 60세션"처럼 숫자를 박아두면 재생성 규모를 바꿀 때 어긋난다
    """
    path = _pipeline_sessions_csv()
    if path is None:
        return {}
    try:
        frame = pd.read_csv(path, usecols=["session_id", "active_scenario"])
    except Exception:
        return {}
    counts: dict[str, int] = {"total": int(frame["session_id"].nunique())}
    grouped = frame.groupby("active_scenario")["session_id"].nunique()
    for scenario_id, value in grouped.items():
        counts[str(scenario_id).upper()] = int(value)
    return counts


def scenario_session_note(scenario_id: str) -> str:
    """시나리오 카드에 넣을 세션 규모 문구 (산출물에서 유도)"""
    counts = pipeline_session_counts()
    total = counts.get("total")
    if not total:
        return "통합 학습셋 연동 대기"
    own = counts.get(scenario_id.upper(), 0)
    control = counts.get("NONE", 0)
    if own:
        return f"통합 학습셋 {total:,}세션 중 {scenario_id.upper()} {own}개 + 정상 대조 {control}개 연동"
    return f"통합 학습셋 {total:,}세션 연동"


def wiring_report() -> dict[str, Any]:
    """배선 상태 보고 (화면 안내용)

    spec_added     스펙에 있으나 부착 기대 집합에 없는 시나리오
    spec_removed   기대 집합에 있으나 스펙에서 사라진 시나리오
    not_attached   기대 집합인데 라벨 CSV에 대표값 컬럼이 없는 시나리오
    column_changed 라벨 컬럼 규약이 기대값과 달라진 시나리오
    전부 비어 있으면 정상. 비어 있지 않으면 기대 집합을 갱신할 시점임
    """
    derived = pipeline_label_columns()
    expected = set(EXPECTED_ATTACHED_SCENARIOS)
    attached = set(pipeline_scenarios())
    return {
        "spec_added": sorted(set(derived) - expected),
        "spec_removed": sorted(expected - set(derived)),
        "not_attached": sorted(expected - attached),
        "column_changed": rulebook.wiring_report()["changed"],
        "attached": sorted(attached),
    }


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


def trainset_root(scenario_id: str) -> Path:
    return REPO_ROOT / "Input" / scenario_id / "synth"


# 세션/윈도우 데이터가 아닌 보조 CSV (Phase 2부터 생성 재료가 같은 폴더에 커밋됨)
_NON_DATA_CSV_PREFIXES = ("dist_summary", "dist_samples", "interp_validation")


@_ttl_memo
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


# 전용 학습셋(Input/<ID>/synth)이 있어도 통합 산출물을 쓰는 시나리오
#   F1  Input 12차에 Input/F1/synth 가 "구세대"로 선언되고 정본이
#       scenario_pipeline 으로 못 박힘(그 폴더 README). 정본 산출물에는
#       F1 라벨(y_e1, y_e2, y_fatigue_state)이 전부 있고, 12차에 위치 좌표
#       (user_lat, user_lon)까지 창에 실려 [6] 지도가 그려짐.
#       전용 학습셋에는 좌표가 없어 지도가 빈 채로 남아 있었음
#   되돌리려면 이 집합을 비우면 됨 (전용 경로가 그대로 복원)
PREFER_PIPELINE_SCENARIOS = frozenset({"F1"})


def sessions_csv(scenario_id: str) -> Path | None:
    if scenario_id.upper() in PREFER_PIPELINE_SCENARIOS:
        return None
    return _first_csv(trainset_root(scenario_id) / "sessions")


def windows_csv(scenario_id: str) -> Path | None:
    if scenario_id.upper() in PREFER_PIPELINE_SCENARIOS:
        return None
    return _first_csv(trainset_root(scenario_id) / "windows")


# ── scenario_pipeline 통합 산출물 경로 탐색 ──

@_ttl_memo
def _pipeline_sessions_csv() -> Path | None:
    out = pipeline_out_dir()
    if not out.is_dir():
        return None
    candidates = sorted(out.glob("all_sessions*.csv"))
    return candidates[0] if candidates else None


# 라벨 CSV 파일명은 export_dashboard_trainset.py 의 --windows 값이 정함
#     --windows dashboard  →  all_windows_w1.csv   (분 단위만)
#     --windows all        →  train_ready.csv      (창 1/3/5/10/13 전체)
#   build_anchor_sets.py 는 정본 세트를 "--windows all" 로 만들므로 정본
#   폴더에는 train_ready.csv 만 있음. 종전에는 all_windows*.csv 만 찾아
#   정본을 읽고도 라벨이 비었고, F1 DTO-5 가 통째로 안 만들어졌음
#   (train_ready.csv 는 창이 섞여 있으나 _read_minute_labels 가
#    window_size == 1 만 남기므로 분 단위 라벨로 쓰는 데 문제 없음)
_LABEL_CSV_NAMES = ("all_windows_w1.csv", "train_ready.csv")


@_ttl_memo
def _pipeline_labels_csv() -> Path | None:
    out = pipeline_out_dir()
    if not out.is_dir():
        return None
    for name in _LABEL_CSV_NAMES:
        path = out / name
        if path.is_file():
            return path
    # 이름이 또 바뀌는 경우의 폭넓은 폴백
    for pattern in ("all_windows*.csv", "train_*.csv"):
        candidates = sorted(out.glob(pattern))
        if candidates:
            return candidates[0]
    return None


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


def _newest_input_mtime() -> float:
    """파이프라인 코드와 정박점 파일 중 가장 나중에 바뀐 시각

    검사 대상 두 갈래
      scenario_pipeline/*.py   라벨과 신호 산출 규칙 (값을 바꾸는 수정이 여기 들어옴)
      scenario_pipeline/data/  정박점 파일 (세트 교체가 여기서 일어남)

    data/ 는 하위 폴더까지 훑음. 정박점 세트를 data_bukhan 처럼 나눠 두고
    data/ 로 복사해 쓰는 구성이라 복사 시각이 곧 세트 교체 시각임
    """
    newest = 0.0
    pipeline_dir = REPO_ROOT / "Input" / "scenario_pipeline"
    if not pipeline_dir.is_dir():
        return newest
    for path in pipeline_dir.glob("*.py"):
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:
            continue
    # 정박점 폴더는 세트별로 나뉘어 있음 (data_bukhan 정본, data 공용).
    #   14차부터 build_anchor_sets 가 세트 폴더에 직접 쓰므로 data/ 만 보면
    #   정박점 교체 시각을 놓침
    #   배포 스냅샷(ANCHOR_SNAPSHOT_DIR)은 Input 입력이 아니므로 검사하지 않음
    for name in ("data", *_ANCHOR_DIR_NAMES):
        anchor_dir = pipeline_dir / name
        if not anchor_dir.is_dir():
            continue
        for path in anchor_dir.rglob("*"):
            if not path.is_file():
                continue
            try:
                newest = max(newest, path.stat().st_mtime)
            except OSError:
                continue
    return newest


def _pipeline_outputs_fresh() -> bool:
    """산출물이 지금 파이프라인의 결과인지 확인. 아니면 False로 재생성을 유도

    검사 두 갈래
      ① 필수 컬럼 존재 — 신호나 라벨이 늘어난 경우를 잡음
      ② 산출 시각 — 파이프라인 코드나 정박점 파일이 CSV보다 새로우면 낡은 것

    ②가 필요한 이유
      컬럼 검사만 두었을 때 **값만 바뀌는 수정을 놓쳤음.** Input 11차의 F3
      들머리 기준점 수정이 컬럼을 늘리지 않고 값만 바꿨는데, out/ CSV를 이미
      갖고 있던 환경에서는 검사가 통과해 재생성이 발동하지 않았음.
      그 결과 '즉시 하산' 34.8%라는 잘못된 분포가 화면에 계속 남았음.
      정박점 세트 교체(청계산 → 북한산)도 같은 이유로 조용히 무시됨
    """
    session_header = _csv_header(_pipeline_sessions_csv())
    label_header = _csv_header(_pipeline_labels_csv())
    if not session_header or not label_header:
        return False
    if not all(column in session_header for column in _required_session_columns()):
        return False
    if not all(column in label_header for column in _required_label_columns()):
        return False
    # 스냅샷은 정본을 고정 복사한 것이라 재생성 대상이 아님. clone 직후에는
    #   파일 시각이 모두 checkout 시각이 되어 시각 비교가 무의미하고, 재생성이
    #   돌면 기동마다 수 분이 걸리므로 시각 검사를 건너뜀
    if using_snapshot():
        return True
    return not _pipeline_outputs_stale_by_time()


def _pipeline_outputs_stale_by_time() -> bool:
    """산출 CSV가 파이프라인 코드나 정박점 파일보다 낡았는지

    산출물 쪽은 두 CSV 중 **이른** 시각을 씀. 한쪽만 다시 만들어진 상태를
    최신으로 보면 세션과 라벨이 어긋난 채로 화면에 뜸.
    입력 쪽 시각을 못 구하면(폴더 부재 등) 낡음 판정을 하지 않음 —
    시각을 모르는 것과 낡은 것은 다르며, 근거 없이 재생성을 돌리지 않음
    """
    newest_input = _newest_input_mtime()
    if newest_input <= 0.0:
        return False
    stamps = []
    for path in (_pipeline_sessions_csv(), _pipeline_labels_csv()):
        if path is None:
            return True
        try:
            stamps.append(path.stat().st_mtime)
        except OSError:
            return True
    if not stamps:
        return True
    return min(stamps) < newest_input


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
            [sys.executable, str(_PIPELINE_EXPORT_SCRIPT),
             "--sessions", _session_count_arg(),
             "--minutes", str(PIPELINE_SESSION_MINUTES)],
            cwd=str(_PIPELINE_EXPORT_SCRIPT.parent),
            capture_output=True,
            timeout=600,
        )
        del result
    except Exception:
        pass
    # 방금 파일을 만들었으므로 TTL 안에 남은 "산출물 없음" 메모를 버리고 다시 찾음
    _clear_path_memos()
    # 재생성 실패 시에도 기존 산출물이 있으면 구버전인 채로 계속 사용 (표시 우선)
    return _pipeline_sessions_csv() is not None


def uses_pipeline(scenario_id: str) -> bool:
    """전용 synth가 없고 통합 산출물로 잘라 읽는 시나리오 여부"""
    sid = scenario_id.upper()
    # F1은 label_columns()에서 제외되어 pipeline_scenarios()에 없음
    #   (rep_col이 없고 등급 체계가 달라 전용 투영 경로를 씀).
    #   읽는 곳만 통합으로 돌리는 것이라 그 게이트를 지나가게 함
    if sid not in pipeline_scenarios() and sid not in PREFER_PIPELINE_SCENARIOS:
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


def all_pipeline_sessions() -> pd.DataFrame:
    """통합 세션 CSV 전량 (시나리오 구분 없음)

    기준 분포 대조 카드의 "같은 연령대 및 성별 집단" 모집단으로 씀.
    시나리오별 조각(sessions_frame)은 세션이 20건 남짓이라 연령대와 성별로
    다시 나누면 표본이 너무 얇아지므로 전량을 모집단으로 삼는다.

    이 모집단은 합성 세션이므로 실측 참조와 대조 성격이 다름.
    화면에서 반드시 "합성 집단"으로 구분해 표기할 것
    """
    path = _pipeline_sessions_csv()
    if path is None or not path.exists():
        return pd.DataFrame()
    return _derive_age_band(_read_csv(str(path), _fingerprint(path)))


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
    if path is None and uses_pipeline(scenario_id):
        path = _pipeline_labels_csv()   # 통합 산출물로 읽는 시나리오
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
    if path is None and uses_pipeline(scenario_id):
        path = _pipeline_sessions_csv()   # 통합 산출물로 읽는 시나리오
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


def session_minute_coords(scenario_id: str, session_id: int) -> dict[int, tuple[float, float]]:
    """분 인덱스 → (위도, 경도)

    좌표는 신호 CSV(all_sessions)에 있고 라벨 CSV에는 205컬럼 정본부터 들어옴.
    203컬럼 산출물을 쓰는 환경에서도 지도와 nearest_shelter가 같은 좌표를 보게
    신호 쪽에서 끌어옴 — 라벨에 좌표가 생기면 그쪽이 우선함
    """
    frame = session_frame(scenario_id, session_id)
    if frame.empty or not {"user_lat", "user_lon"} <= set(frame.columns):
        return {}
    minute_col = "minute_idx" if "minute_idx" in frame.columns else None
    coords: dict[int, tuple[float, float]] = {}
    for index, row in frame.iterrows():
        lat, lon = row.get("user_lat"), row.get("user_lon")
        if pd.isna(lat) or pd.isna(lon):
            continue
        minute = int(row[minute_col]) if minute_col is not None else int(index)
        coords[minute] = (float(lat), float(lon))
    return coords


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


def _maybe_dnn_sequence(scenario_id: str, rows: pd.DataFrame,
                        rule_sequence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """ENGINE_MODE=dnn이고 학습 산출물 시나리오면 risk 값을 DNN 실추론으로 교체.

    rows(분 단위 라벨 행)에는 97종 window 집계 피처가 함께 실려 있어
    엔진 입력으로 그대로 쓴다. rule 모드이거나 엔진 로드가 실패하면
    규칙 시퀀스를 변경 없이 반환한다 (긴급 롤백 경로).
    """
    from core.engine_bridge import dnn_serving_enabled, dto5_sequence_from_windows

    if not rule_sequence or not dnn_serving_enabled(scenario_id):
        return rule_sequence
    dnn_sequence = dto5_sequence_from_windows(scenario_id, rows, rule_sequence)
    return dnn_sequence if dnn_sequence is not None else rule_sequence


def _generic_session_dto5(scenario_id: str, rows: pd.DataFrame) -> list[dict[str, Any]]:
    """F1 외 시나리오의 분 단위 정답 라벨을 DTO-5 유사 구조로 투영한다.

    risk 블록에 시나리오 점수 dict(scores), 대표값, level, label을 싣고
    E1은 trigger(T-1/T-2/T-3)를 함께 실어 패널에서 그대로 표시한다.
    """
    spec = pipeline_label_columns()[scenario_id]
    sequence: list[dict[str, Any]] = []
    # 규격 5.6 쉼터를 실을 시나리오는 좌표가 필요함. 라벨 CSV에 좌표가 없는
    #   산출물(203컬럼)에서도 신호 쪽에서 끌어옴 — F1 경로와 같은 처리
    coords: dict[int, tuple[float, float]] = {}
    if scenario_id.upper() == "F2" and not ({"user_lat", "user_lon"} <= set(rows.columns)):
        session_ids = rows["session_id"].dropna().unique() if "session_id" in rows.columns else []
        if len(session_ids):
            coords = session_minute_coords(scenario_id, int(session_ids[0]))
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
        # 규격 5.6 — F2 응답은 risk 와 nearest_shelter 로 구성됨.
        #   좌표와 쉼터 정박점이 다 있을 때만 채우고, 없으면 필드를 만들지 않음
        #   (null 을 넣으면 화면이 "받았는데 비었다"로 읽음)
        if scenario_id.upper() == "F2":
            lat, lon = row.get("user_lat"), row.get("user_lon")
            if (lat is None or pd.isna(lat)) and coords:
                key = item["minute"]
                lat, lon = coords.get(key if key is not None else -1, (None, None))
            shelter = nearest_shelter(lat, lon)
            if shelter is not None:
                item["nearest_shelter"] = shelter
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
    derived = pipeline_label_columns()
    if sid in derived and derived[sid]["rep"] in rows.columns:
        return _maybe_dnn_sequence(sid, rows, _generic_session_dto5(sid, rows))

    sequence: list[dict[str, Any]] = []
    prev_alert_level = 0
    # 라벨에 좌표가 없는 산출물(203컬럼)에서도 쉼터를 채우기 위한 보조 조회표
    coords = ({} if {"user_lat", "user_lon"} <= set(rows.columns)
              else session_minute_coords(scenario_id, session_id))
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
        # 규격 5.6 nearest_shelter — 정박점(shelter_poi.json)과 좌표가 다 있을 때만 채움
        lat, lon = row.get("user_lat"), row.get("user_lon")
        if (lat is None or pd.isna(lat)) and coords:
            lat, lon = coords.get(int(minute) if not pd.isna(minute) else -1, (None, None))
        shelter = nearest_shelter(lat, lon)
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
                    "nearest_shelter": shelter,
                },
                "descent_warning": {
                    "required": False,
                    "reason": None,
                    "remaining_daylight_min": None,
                },
                "alerts": alerts,
            }
        )
    return _maybe_dnn_sequence(sid, rows, sequence)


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


# 읽는 산출 폴더 이름을 문구에 넣음 — 세트가 여러 벌이라 어느 것을 보고 있는지가
#   화면에서 구분되어야 함 (out_bukhan 정본, out 단독 실행분)
PIPELINE_TRAINSET_NOTE = (
    "통합 학습셋(Input/scenario_pipeline/{set_name})을 {scenario_id} 시나리오 기준으로 "
    "잘라 관찰 중: 위험도와 상태는 규칙 오라클 정답(y) 기준이며 모델 추론 결과가 아닙니다."
)

# ENGINE_MODE=dnn에서 위험도가 실추론으로 바뀌었을 때의 안내 (규칙 문구를 그대로 두면
# 화면이 "모델 추론이 아니다"라고 거짓 안내를 하게 됨 — 시연 표기 정합)
PIPELINE_TRAINSET_NOTE_DNN = (
    "통합 학습셋(Input/scenario_pipeline/{set_name})을 {scenario_id} 시나리오 기준으로 "
    "잘라 관찰 중: 위험도(e1/e2)는 학습 DNN 엔진(dnn-v1) 실추론 결과이며, "
    "상태와 알림은 규칙 기준을 따릅니다."
)


def trainset_note(scenario_id: str) -> str:
    from core.engine_bridge import dnn_serving_enabled

    if not uses_pipeline(scenario_id):
        return TRAINSET_NOTE.format(scenario_id=scenario_id)
    template = (PIPELINE_TRAINSET_NOTE_DNN if dnn_serving_enabled(scenario_id)
                else PIPELINE_TRAINSET_NOTE)
    note = template.format(scenario_id=scenario_id, set_name=pipeline_set_name())
    stale = pipeline_stale_note()
    return f"{note} {stale}" if stale else note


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
    # 정답 라벨이 없을 때의 안내 박스는 두지 않음 — 신호 시계열만 뜨는 것으로
    #   상태가 드러나고, 화면마다 안내가 쌓임 (2026-08-25 방침)
    if payload.dto5_sequence and not payload.features.empty and \
            len(payload.features) != len(payload.dto5_sequence):
        payload.warnings.append(
            f"신호 행 수({len(payload.features)})와 정답 라벨 개수({len(payload.dto5_sequence)})가 다릅니다. 공통 범위까지만 표시합니다."
        )
    return payload