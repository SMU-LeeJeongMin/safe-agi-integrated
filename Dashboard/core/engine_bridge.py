# Model/engines (Rule, DNN) 연결 다리
# 용도: [3] 패널의 점수와 등급을 DNN 출력으로 표시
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

import copy
import logging
import os
from typing import Any

import pandas as pd
import streamlit as st

from core.registry import REPO_ROOT

_ARTIFACT_DIR = REPO_ROOT / "Model" / "engines" / "artifacts"

_LOG = logging.getLogger(__name__)

# 서빙 모드 스위치 (시연 당일 긴급 롤백용 — 앱 기동 전 환경변수로 지정)
#   "dnn"  모니터 DTO-5의 risk 값을 학습 DNN 엔진 실추론으로 생성 (기본)
#   "rule" 기존 규칙 오라클 경로 그대로 (아래 dnn 배선 전부 비활성)
ENGINE_MODE = os.getenv("SAFE_ENGINE_MODE", "dnn")

# DNN 학습 산출물이 있는 정박점 6종 (Model/engines ENGINE_REGISTRY의 dnn 등록과 동일 집합)
DNN_SCENARIOS = frozenset({"F1", "F2", "F3", "F4", "A1", "A5"})


def dnn_serving_enabled(scenario: str) -> bool:
    """모니터 DTO-5 생성에 DNN 실추론을 쓸지 여부 (rule 모드면 항상 False)"""
    return ENGINE_MODE == "dnn" and scenario.upper() in DNN_SCENARIOS

# window 집계 통계 규약: 분 단위 값 v에서 유도되는 w1 집계값
#   mean, max, min, last = v / std, slope = 0 (창 길이 1이라 변화량 없음)
_STATS_FROM_VALUE = ("mean", "max", "min", "last")
_STATS_ZERO = ("std", "slope")


def _silence_torch_watcher_warning(torch) -> None:
    """streamlit 파일 감시기가 torch.classes 를 훑다가 내는 경고를 없앰

    증상
      터미널에 "Examining the path of torch.classes raised: RuntimeError:
      Tried to instantiate class '__path__._path'" 가 뜸. 앱은 정상 동작하나
      매 실행마다 트레이스백이 찍혀 실제 오류를 가림

    원인 (streamlit 1.45.1 watcher/local_sources_watcher.py get_module_paths)
      감시기가 적재된 모듈마다 경로를 뽑으려고 list(m.__path__._path) 를 시도함.
      torch.classes 는 __getattr__ 로 사용자 정의 클래스를 찾는 프록시 모듈이라
      __path__ 조회가 RuntimeError 를 던짐. 감시기는 AttributeError 만 조용히
      넘기고 그 밖의 예외는 경고로 남기므로 로그가 쌓임

    조치
      __path__ 를 빈 목록으로 심어 __getattr__ 를 타지 않게 함. 그러면
      list([]._path) 가 AttributeError 가 되어 감시기가 조용히 넘어감.
      torch.classes 는 사용자 정의 연산자 등록용이고 우리는 쓰지 않으므로
      추론 동작에는 영향이 없음
    """
    try:
        if not isinstance(torch.classes.__dict__.get("__path__"), list):
            torch.classes.__path__ = []
    except Exception:
        pass


def dnn_ready(scenario: str = "F1") -> tuple[bool, str]:
    """DNN 엔진 사용 가능 여부와 사유 (화면 안내용)"""
    try:
        import torch  # noqa: F401
    except ImportError:
        return False, "torch 미설치 (pip install torch 후 재기동 필요)"
    _silence_torch_watcher_warning(torch)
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
    except Exception as exc:
        _LOG.warning("DNN 분 단위 추론 실패(%s) — 호출부 규칙 경로 유지: %s", scenario, exc)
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


def _scenario_reg_cols(scenario: str) -> tuple[str, ...]:
    """엔진 회귀 헤드 순서 → 라벨 점수 컬럼 매핑 (학습 정의와 단일 출처)

    Model/training/dataset.py SCENARIO_LABELS의 reg_cols를 그대로 읽는다.
    복사해 두면 재학습에서 헤드 구성이 바뀔 때 조용히 어긋난다
    """
    from Model.training.dataset import SCENARIO_LABELS
    return tuple(SCENARIO_LABELS[scenario.upper()]["reg_cols"])


# 분류 헤드가 문자열 등급을 낼 때의 level 환산 (trainset.RISK_LABEL_TO_LEVEL과 동일 —
# trainset을 import하면 순환이 생겨 값 복사, 동치는 smoke_dnn_serving이 검사)
_RISK_LABEL_TO_LEVEL = {"정상": 0, "주의": 1, "경고": 2, "위험": 3}

# F4 서빙 특례: F4의 등급 체계는 위험 4등급이 아니라 코스 추천 액션 코드다.
# 임계 매핑을 쓰면 라벨 어휘가 바뀌므로(0% 일치 실측), F4만 분류 헤드 출력을
# 액션 코드로 그대로 쓰고 기존 규칙 경로와 같은 라벨 체계로 조립한다.
# 코드↔문자열 대응은 정본 train_ready.csv의 (y_f4_action_code, y_f4_action)
# 실측쌍과 일치해야 하며, smoke_dnn_serving이 대조한다.
_F4_ACTION_LABELS = {0: "유지", 1: "완화 코스 추천", 2: "하산 코스 추천"}


@st.cache_data(show_spinner="DNN 엔진이 세션 DTO-5를 추론하는 중", max_entries=64)
def dto5_sequence_from_windows(scenario: str, windows: pd.DataFrame,
                               rule_sequence: list[dict[str, Any]],
                               ) -> list[dict[str, Any]] | None:
    """한 세션의 window 피처 행들을 DNN 엔진으로 실추론해 DTO-5 시퀀스를 만든다.

    구조 계약: 반환 항목의 키 구조는 기존 규칙 경로(rule_sequence)와 완전히
    동일하고, risk 블록의 값과 "source" 표기만 바뀐다.
      - e1/e2: 엔진 회귀 출력(Sigmoid, 0~1 보장), representative = max(e1, e2)
      - level/label: Model.dto5.risk_level (v1.5 임계 0.50/0.65/0.85) 재사용
      - F4 특례: 분류 헤드 출력을 액션 코드(0~2)로 그대로 사용 (임계 매핑 미적용)
      - F1 규칙 게이트(rule e1 ≥ 0.85 → '위험')는 dnn_engine 판정 그대로 신뢰
      - 분류 헤드의 등급이 임계 매핑과 다르면 세어서 로그 1줄 (DTO-5 미반영)
      - fatigue 상태와 알림 발화는 rule_sequence 값 유지 — DNN에 피로 헤드가 없고,
        알림 발화 규칙(레벨 상승 시에만 fired)도 그 라벨 기반 판정을 따른다
    폴백: 윈도우 하나가 실패하면 그 항목만 규칙 결과 유지 + source="rule_fallback".
    엔진 로드 자체가 실패하면 None을 반환하고 호출부가 규칙 시퀀스를 그대로 쓴다.

    캐시: 세션 로드 시점에 일괄 추론하고 rerun에서는 재사용한다 —
    재생 틱 안에서 모델 호출이 일어나지 않게 하는 성능 규칙의 구현 지점
    """
    from Model.dto5 import risk_level as dto5_risk_level

    sid = scenario.upper()
    try:
        engine = _engine(sid)
        reg_cols = _scenario_reg_cols(sid)
    except Exception as exc:
        _LOG.warning("DNN 엔진 로드 실패(%s) — 세션 전체를 규칙 경로로 유지: %s", sid, exc)
        return None

    sequence: list[dict[str, Any]] = []
    head_mismatch = 0
    for idx, (_, row) in enumerate(windows.iterrows()):
        if idx >= len(rule_sequence):
            break
        item = copy.deepcopy(rule_sequence[idx])
        risk = item.get("risk")
        if not isinstance(risk, dict):
            sequence.append(item)
            continue
        try:
            pred = engine.predict(row.to_dict())
            e1, e2 = round(float(pred["e1"]), 4), round(float(pred["e2"]), 4)
            representative = round(max(e1, e2), 4)
            if sid == "F4":
                # F4 특례: 분류 헤드 출력이 곧 액션 코드(0~2) — 위험 4등급
                # 임계 매핑을 쓰지 않고 규칙 경로와 같은 라벨 체계로 조립
                head = pred.get("risk_level")
                level = int(head.item() if hasattr(head, "item") else head)
                label = _F4_ACTION_LABELS.get(level, str(level))
            else:
                level, label = dto5_risk_level(representative)
                if pred.get("rule_override"):
                    level, label = 3, "위험"
            if "scores" in risk:
                # 통합 투영 구조 (F2/F3/F4/A1/A5): 엔진이 낸 점수만 교체하고
                # 엔진에 없는 점수 컬럼(예: A1의 y_a2)은 라벨 값을 유지한다
                scores = dict(risk["scores"])
                if reg_cols:
                    scores[reg_cols[0]] = e1
                if len(reg_cols) > 1:
                    scores[reg_cols[1]] = e2
                risk["scores"] = scores
            else:
                # F1 구조 (e1_biometric / e2_combined)
                risk["e1_biometric"] = e1
                risk["e2_combined"] = e2
            risk["representative"] = representative
            risk["level"] = level
            risk["label"] = label
            risk["source"] = "dnn_v1"
            # 분류 헤드 vs 임계 매핑 대조 (F4는 헤드가 곧 level이라 대조 무의미)
            if sid != "F4" and not pred.get("rule_override"):
                head = pred.get("risk_level")
                head_level = (_RISK_LABEL_TO_LEVEL.get(head) if isinstance(head, str)
                              else (int(head) if head is not None else None))
                if head_level is not None and head_level != level:
                    head_mismatch += 1
        except Exception as exc:
            risk["source"] = "rule_fallback"
            _LOG.warning("DNN 추론 실패(%s, window %d) — 해당 항목만 규칙 결과 유지: %s",
                         sid, idx, exc)
        sequence.append(item)

    if head_mismatch:
        _LOG.info("%s: 분류 헤드와 임계 매핑 level 불일치 %d/%d건 (DTO-5에는 임계 매핑 적용)",
                  sid, head_mismatch, len(sequence))
    return sequence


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

# F1 DNN test 지표 (Model/training/report_f1_dnn_v1.md, 정본 93,842행)
F1_DNN_METRICS = {
    "macro_f1": 0.8059,
    "e1_mae": 0.0152,
    "e1_corr": 0.980,
    "note": ("4등급 구조이나 학습셋에 위험 사례가 0건이라 가장 높은 위험 등급은"
             " 확정 공식(위험 점수 0.85 이상)이 담당. 데이터 수급 시 자동 복원"),
}
