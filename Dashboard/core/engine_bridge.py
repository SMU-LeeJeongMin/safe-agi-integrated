# Model/engines (Rule, DNN) 연결 다리
# 용도: [3] 패널에서 현재 분의 규칙 판정 옆에 DNN v1 판정을 대조 표시
#
# 입력 형식 주의
#   DNN 엔진의 입력은 window 집계 피처({센서}__{통계} 102종)이고
#   대시보드 [3] 패널의 row는 분 단위 피처임. 1분 창(w1)의 집계는
#   그 분의 값과 같으므로 (mean = max = min = last = 값, std = slope = 0)
#   분 단위 row를 w1 window 형태로 변환해 전달함. 이 변환은
#   Input/scenario_pipeline의 w1 window 생성 규약과 동일함
#
# 의존성 격리
#   torch, joblib, 학습 산출물(artifacts)이 없는 환경에서도 대시보드가
#   죽지 않도록 모든 실패를 상태 문자열로 바꿔 화면에 안내함

from __future__ import annotations

import os
from typing import Any

import pandas as pd
import streamlit as st

from core.registry import REPO_ROOT

_ARTIFACT_DIR = REPO_ROOT / "Model" / "engines" / "artifacts"

# window 집계 통계 규약: 분 단위 값 v에서 유도되는 w1 집계값
#   mean, max, min, last = v / std, slope = 0 (창 길이 1이라 변화량 없음)
_STATS_FROM_VALUE = ("mean", "max", "min", "last")
_STATS_ZERO = ("std", "slope")


def dnn_ready(scenario: str = "F1") -> tuple[bool, str]:
    """DNN 엔진 사용 가능 여부와 사유 (화면 안내용)"""
    try:
        import torch  # noqa: F401
    except ImportError:
        return False, "torch 미설치 (pip install torch 후 재기동 필요)"
    pt = _ARTIFACT_DIR / f"{scenario.lower()}_dnn_v1.pt"
    if not pt.exists():
        return False, f"학습 산출물 없음 ({pt.name} — feat/model-engine-v1 merge 필요)"
    return True, ""


@st.cache_resource(show_spinner=False)
def _engine(scenario: str):
    """엔진 인스턴스 1회 생성 (모델, 스케일러 로드는 기동당 1번)"""
    from Model.engines import get_engine
    return get_engine(scenario, "dnn")


def minute_row_to_window_features(row: pd.Series | dict,
                                  scenario: str = "F1") -> dict[str, Any]:
    """분 단위 피처 row를 w1 window 집계 형태로 변환

    엔진의 feature_columns 순서 구성과 결측 대치(train median)는
    엔진 predict()가 담당하므로 여기서는 존재하는 값만 변환함
    """
    get = row.get
    out: dict[str, Any] = {"window_size": 1}
    engine = _engine(scenario)
    for col in engine.feature_columns:
        if col.startswith("window_size__"):
            continue
        base, _, stat = col.rpartition("__")
        value = get(base)
        if value is None or (isinstance(value, float) and value != value):
            continue  # 결측은 엔진의 train median 대치에 맡김
        if stat in _STATS_ZERO:
            out[col] = 0.0
        elif stat in _STATS_FROM_VALUE:
            out[col] = float(value)
    return out


def predict_minute(row: pd.Series | dict, scenario: str = "F1") -> dict[str, Any] | None:
    """현재 분에 대한 DNN 판정. 실패 시 None (호출부에서 안내 표시)"""
    ready, _ = dnn_ready(scenario)
    if not ready:
        return None
    try:
        features = minute_row_to_window_features(row, scenario)
        return _engine(scenario).predict(features)
    except Exception:
        return None


@st.cache_data(show_spinner="DNN 엔진이 세션 전체를 추론하는 중")
def predict_session(features: pd.DataFrame,
                    scenario: str = "F1") -> list[dict[str, Any] | None] | None:
    """세션 전체(분 단위 DataFrame)에 대한 DNN 판정 목록

    라이브 중계처럼 분 단위 시계열 전체가 필요한 자리용.
    엔진이 없으면 None, 개별 분이 실패하면 그 분만 None.
    세션당 수백 분 추론이라 같은 입력은 캐시로 재사용함 (rerun마다 재추론 방지)
    """
    ready, _ = dnn_ready(scenario)
    if not ready:
        return None
    try:
        engine = _engine(scenario)
    except Exception:
        return None
    results: list[dict[str, Any] | None] = []
    for _, row in features.iterrows():
        try:
            results.append(engine.predict(minute_row_to_window_features(row, scenario)))
        except Exception:
            results.append(None)
    return results


# Rule/DNN 통합 비교 리포트 요약 (Model/training/report_rule_vs_dnn.md, 2026-08-24)
#   시나리오: (test 건수, DNN 일치율 %, 상향 건수, 하향 건수)
#   라벨이 규칙 오라클 산출이므로 규칙 재현율은 정의상 상한(약 100%)이며
#   DNN 일치율은 그 상한 대비 수치임
RULE_VS_DNN_SUMMARY: dict[str, tuple[int, float, int, int]] = {
    "F2": (14422, 94.88, 499, 239),
    "F3": (13986, 94.20, 776, 35),
    "A5": (14114, 95.50, 541, 94),
    "A1": (13848, 97.93, 156, 131),
    "F4": (14114, 93.13, 751, 219),
}

# F1 DNN v1 test 지표 (Model/training/report_f1_dnn_v1.md, 정본 93,842행)
F1_DNN_METRICS = {
    "macro_f1": 0.8059,
    "e1_mae": 0.0152,
    "e1_corr": 0.980,
    "note": ("4클래스 구조이나 학습셋에 위험 0건이라 위험 등급은 규칙 게이트"
             " (rule e1 0.85 이상 오버라이드)가 담당. 데이터 수급 시 자동 복원"),
}
