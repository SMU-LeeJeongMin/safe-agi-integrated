# -*- coding: utf-8 -*-
"""모니터 DTO-5 DNN 실추론 서빙 스모크 테스트 (2026-08-26 아이나비 시연 전 점검).

검증 항목
  - 6종 시나리오(F1/F2/F3/F4/A1/A5) 각 1세션: rule/dnn 양쪽 모드로 DTO-5 생성
  - 윈도우 수, level 분포(양쪽), 등급 일치율, rule_fallback 수(0이어야 정상),
    윈도우당 평균 추론 시간(ms)
  - assert: 예외 0건 / 모든 e1·e2·representative ∈ [0,1] /
    모든 alert title이 dto5_spec.ALERT_PHRASES(v1.5) 원문과 일치 /
    dnn 모드 시퀀스 길이 == rule 모드 시퀀스 길이
  - 학습 산출물 6종이 정상 경로({sid}_*.pt 등, 레거시 폴백 아님)로 로드되는지

실행
  python tests/smoke_dnn_serving.py                 # 양쪽 모드 비교 (기본)
  SAFE_ENGINE_MODE=rule python tests/smoke_dnn_serving.py   # 롤백 스위치 검증
"""
import os
import sys
import time
from collections import Counter

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)                          # Model 패키지
sys.path.insert(0, os.path.join(REPO_ROOT, "Dashboard"))  # core/utils 등 대시보드 모듈

from core import engine_bridge  # noqa: E402
from core import trainset  # noqa: E402
from core.dto5_spec import ALERT_PHRASES  # noqa: E402

SCENARIOS = ("F1", "F2", "F3", "F4", "A1", "A5")
VALID_ALERT_TITLES = {title for title, _msg in ALERT_PHRASES.values()}


def pick_session(sid: str) -> int:
    """세션 최대 대표 위험도가 가장 큰 세션 선택 (등급 변화가 보이는 세션)"""
    labels = trainset.minute_labels_frame(sid)
    assert not labels.empty, f"{sid}: 분 단위 라벨 없음 (통합 산출물 미생성?)"
    derived = trainset.pipeline_label_columns()
    if sid in derived and derived[sid]["rep"] in labels.columns:
        rep = labels[derived[sid]["rep"]]
    else:  # F1: y_e1/y_e2 최댓값
        rep = labels[["y_e1", "y_e2"]].max(axis=1)
    work = labels[["session_id"]].copy()
    work["rep"] = rep
    best = work.groupby("session_id")["rep"].max().idxmax()
    return int(best)


def item_scores(item: dict) -> list[float]:
    """항목의 위험 점수 값 나열 (F1 구조와 통합 투영 구조 공용)"""
    risk = item.get("risk") or {}
    values = []
    if "scores" in risk:
        values += [v for v in (risk.get("scores") or {}).values() if v is not None]
    for key in ("e1_biometric", "e2_combined"):
        if risk.get(key) is not None:
            values.append(risk[key])
    if risk.get("representative") is not None:
        values.append(risk["representative"])
    return [float(v) for v in values]


def check_common(sid: str, sequence: list, mode: str) -> None:
    for i, item in enumerate(sequence):
        for v in item_scores(item):
            assert 0.0 <= v <= 1.0, f"{sid}[{mode}] window {i}: 점수 범위 밖 {v}"
        for alert in item.get("alerts") or []:
            assert alert.get("title") in VALID_ALERT_TITLES, \
                f"{sid}[{mode}] window {i}: ALERT_PHRASES에 없는 title {alert.get('title')!r}"


def check_artifacts() -> None:
    """6종 산출물이 정상 경로(시나리오별 파일명)로 로드되는지 확인"""
    artifact_dir = str(engine_bridge._ARTIFACT_DIR)
    for sid in SCENARIOS:
        s = sid.lower()
        for name in (f"{s}_dnn_v1.pt", f"{s}_scaler.joblib", f"{s}_feature_columns.json"):
            path = os.path.join(artifact_dir, name)
            assert os.path.exists(path), f"산출물 없음: {path}"
        engine = engine_bridge._engine(sid)
        assert engine.version == "dnn-v1", f"{sid}: 엔진 버전 {engine.version}"
        n = len(engine.feature_columns)
        # [14차] X 149종 = dynamic 26×5 + context 14(__last) + window_size 원핫 5
        assert n == 149, f"{sid}: feature_columns {n}종 (기대 149 — 14차 규약)"
        print(f"[artifacts] {sid}: {s}_dnn_v1.pt + {s}_scaler.joblib + "
              f"{s}_feature_columns.json 정상 경로 로드 (피처 {n}종, "
              f"클래스 {list(engine.classes)})")


def run_rule_only() -> None:
    """SAFE_ENGINE_MODE=rule 롤백 스위치 검증: dnn 배선이 전부 비활성인지"""
    print(f"ENGINE_MODE={engine_bridge.ENGINE_MODE} — 롤백 스위치 검증 모드")
    assert engine_bridge.ENGINE_MODE == "rule"
    for sid in SCENARIOS:
        assert not engine_bridge.dnn_serving_enabled(sid), f"{sid}: rule 모드인데 dnn 활성"
        session = pick_session(sid)
        seq = trainset.session_dto5(sid, session)
        sources = {(item.get("risk") or {}).get("source") for item in seq}
        assert "dnn_v1" not in sources and "rule_fallback" not in sources, \
            f"{sid}: rule 모드인데 dnn 흔적 {sources}"
        check_common(sid, seq, "rule")
        print(f"[rule] {sid} session {session}: {len(seq)} windows, "
              f"source={sorted(s for s in sources if s)}")
    print("\n롤백 스위치(rule 모드) 검증 통과 — 기존 규칙 경로 그대로 동작")


def check_f4_action_mapping() -> None:
    """engine_bridge._F4_ACTION_LABELS가 정본의 (code, action) 실측쌍과 일치하는지"""
    labels = trainset.minute_labels_frame("F4")
    pairs = labels[["y_f4_action_code", "y_f4_action"]].dropna().drop_duplicates()
    assert len(pairs), "F4 라벨 쌍 없음"
    for _, row in pairs.iterrows():
        code, action = int(row["y_f4_action_code"]), str(row["y_f4_action"])
        assert engine_bridge._F4_ACTION_LABELS.get(code) == action, \
            f"F4 매핑 불일치: code {code} → 정본 {action!r}, 코드 {engine_bridge._F4_ACTION_LABELS.get(code)!r}"
    print(f"[F4] 액션 코드 매핑 정본 대조 통과: {engine_bridge._F4_ACTION_LABELS}")


def run_compare() -> None:
    check_artifacts()
    check_f4_action_mapping()
    print()
    rows_fmt = "{:<4} {:>5} {:>7} {:>9} {:>28} {:>28} {:>8} {:>9} {:>10}"
    print(rows_fmt.format("SID", "mode", "session", "windows", "rule level 분포",
                          "dnn모드 level 분포", "일치율", "fallback", "ms/window"))
    failures = []
    for sid in SCENARIOS:
        session = pick_session(sid)

        engine_bridge.ENGINE_MODE = "rule"
        seq_rule = trainset.session_dto5(sid, session)

        engine_bridge.ENGINE_MODE = "dnn"
        mode = engine_bridge._scenario_mode(sid)  # 시나리오 오버라이드 반영 (F3=rule)
        t0 = time.perf_counter()
        seq_dnn = trainset.session_dto5(sid, session)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        assert len(seq_dnn) == len(seq_rule), \
            f"{sid}: 시퀀스 길이 불일치 rule={len(seq_rule)} dnn={len(seq_dnn)}"
        assert seq_dnn, f"{sid}: 빈 시퀀스"
        check_common(sid, seq_rule, "rule")
        check_common(sid, seq_dnn, "dnn")

        sources = Counter((item.get("risk") or {}).get("source") for item in seq_dnn)
        fallback = sources.get("rule_fallback", 0)
        if mode == "dnn":
            assert sources.get("dnn_v1", 0) > 0, \
                f"{sid}: dnn 모드인데 dnn_v1 항목 0건 ({dict(sources)})"
        else:
            assert set(k for k in sources if k) <= {"rule_oracle"}, \
                f"{sid}: {mode} 오버라이드 모드인데 규칙 외 source 존재 ({dict(sources)})"

        if sid == "F4":
            # F4 특례: 분류 헤드 = 액션 코드, 라벨은 규칙 경로와 같은 액션 어휘
            for i, item in enumerate(seq_dnn):
                risk = item.get("risk") or {}
                if risk.get("source") != "dnn_v1":
                    continue
                assert risk.get("label") == engine_bridge._F4_ACTION_LABELS.get(risk.get("level")), \
                    f"F4 window {i}: level {risk.get('level')} ↔ label {risk.get('label')!r} 불일치"

        lv_rule = Counter((item.get("risk") or {}).get("level") for item in seq_rule)
        lv_dnn = Counter((item.get("risk") or {}).get("level") for item in seq_dnn)
        # 일치율은 label 기준 — A1은 규칙 level 4(하드룰)와 헤드 '위험'(3·4 병합)이
        # 같은 등급이므로 level 비교로는 구조적 불일치가 남는다 (라벨이 판정 정본)
        agree = sum(
            1 for a, b in zip(seq_rule, seq_dnn)
            if str((a.get("risk") or {}).get("label")) == str((b.get("risk") or {}).get("label"))
        ) / len(seq_rule)

        per_window = elapsed_ms / len(seq_dnn)
        print(rows_fmt.format(
            sid, mode, session, len(seq_dnn),
            str(dict(sorted(lv_rule.items(), key=lambda kv: str(kv[0])))),
            str(dict(sorted(lv_dnn.items(), key=lambda kv: str(kv[0])))),
            f"{agree * 100:.1f}%", fallback, f"{per_window:.2f}"))
        if fallback:
            failures.append(f"{sid}: rule_fallback {fallback}건")

    assert not failures, " / ".join(failures)
    print("\n스모크 통과: 예외 0건, 점수 전부 [0,1], alert 문구 v1.5 원문 일치, "
          "길이 동일, rule_fallback 0건")


if __name__ == "__main__":
    if engine_bridge.ENGINE_MODE == "rule":
        run_rule_only()
    else:
        run_compare()
