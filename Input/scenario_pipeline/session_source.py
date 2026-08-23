# -*- coding: utf-8 -*-
"""
session_source.py — 세션 행 생산자 추상 (합성 · DB)
====================================================
`out/all_sessions.csv`(57컬럼 분단위 세션)를 만드는 주체를 인터페이스 뒤로 옮긴다.

## 왜 필요한가

이 파이프라인의 세션 생산자는 `scenario_synth.build_sessions()` 하나뿐이었고,
그건 100% 합성 생성기다. 실측 DB 세션이 도착해도 **넣을 자리가 없다.**
DB 경로를 따로 만들면 파생 계산이 두 벌이 되고, 검증 스위트 104항은
합성 쪽에만 걸린 채 남는다.

같은 인터페이스 뒤에 두면:
  · 검증 스위트가 실측 세션에도 그대로 적용된다
  · 파생 계산(derive.py)을 두 소스가 공유한다
  · 부분 방출 시 `_scenario_status` 가 자동으로 READY 를 강등한다

## 부분 방출 규약 — 이 파일의 핵심

**만들지 못하는 신호는 0 이나 빈칸으로 채우지 않는다. 키 자체를 뺀다.**

`scenario_synth._scenario_status(emitted_cols, geo_ctx)` 가 이미
방출되지 않은 신호를 가진 시나리오를 `signals_not_emitted` 로 분리하고,
`ANCHOR_GATE` 가 폴백 앵커 시나리오를 READY 에서 강등한다.
빈칸을 채우면 이 장치가 통째로 무력화되고, 근거 없는 학습셋이
"투입 가능" 으로 표시된다 — 10차 검토가 잡은 바로 그 사고다.

`test_missing_representation.py` 가 고정한 규약도 같은 방향이다:
NULL·"null"·센서 0 값은 유효값으로 새면 안 되고, 특히 0 bpm 유입은
심박 경고를 죽이는 **false negative** 방향이라 가장 위험하다.

## 구현체

| 소스 | 상태 | 방출 |
|---|---|---|
| `SynthSessionSource` | 가동 | 57컬럼 전량 |
| `DbSessionSource` | **미구현** | 그룹 A+B 12신호 예정 (P2) |
"""
from __future__ import annotations

import csv
import os
from typing import Callable, Iterable

import scenario_synth as SYNTH


# 세션 CSV 의 컬럼 규격 — 단일 출처는 scenario_synth
ALL_COLUMNS = SYNTH.META + SYNTH.DYN + SYNTH.CTX


class SessionSource:
    """57컬럼 분단위 세션 행의 생산자.

    구현체는 `stream()` 또는 `to_csv()` 중 하나만 재정의해도 되지만,
    `emitted_cols()` 는 **반드시** 실제로 채우는 컬럼만 반환해야 한다.
    선언과 실제가 어긋나면 게이트가 거짓 통과한다.
    """

    source_id = "abstract"

    def emitted_cols(self) -> list[str]:
        """이 소스가 실제로 값을 채우는 컬럼. `_scenario_status` 의 입력."""
        raise NotImplementedError

    def stream(self, emit: Callable[[dict], None]) -> dict:
        """행을 하나씩 `emit` 으로 흘리고 meta dict 를 반환한다."""
        raise NotImplementedError

    def to_csv(self, out_csv: str) -> tuple[str, dict]:
        """행 스트림을 CSV 로 떨군다. 기본 구현은 `stream()` 위에 얹는다."""
        os.makedirs(os.path.dirname(out_csv) or ".", exist_ok=True)
        cols = self.emitted_cols()
        with open(out_csv, "w", newline="", encoding="utf-8") as fp:
            w = csv.DictWriter(fp, fieldnames=cols)
            w.writeheader()
            meta = self.stream(w.writerow)
        return out_csv, meta

    def status(self, meta: dict) -> dict:
        """방출 컬럼 + 앵커 런타임 상태로 READY / 격리 / 미방출을 판정한다.

        판정 로직은 `scenario_synth._scenario_status` 하나뿐이다 — 소스가
        늘어도 게이트는 한 곳이다.
        """
        geo_ctx = {"anchor_origin": meta.get("anchor_runtime") or {}}
        return SYNTH._scenario_status(self.emitted_cols(), geo_ctx)


class SynthSessionSource(SessionSource):
    """기존 `build_sessions()` 를 인터페이스 뒤로 옮긴 것. 동작 변경 없음.

    ⚠️ `to_csv()` 는 `build_sessions` 의 파일 쓰기 경로를 **그대로** 쓴다.
    기본 구현(stream 위에 CSV 를 얹는 것)으로 우회하지 않는 이유는,
    그 경로가 이미 학습셋을 만들어 온 검증된 경로이기 때문이다.
    래핑이 출력 바이트를 바꾸지 않는다는 것은 `test_session_source.py`
    가 매번 확인한다.
    """

    source_id = "synth"

    def __init__(self, n_sessions=400, n_min=45, data_dir="data",
                 seed=20260804, focus=None, focus_boost=4.0):
        self.kw = dict(n_sessions=n_sessions, n_min=n_min, data_dir=data_dir,
                       seed=seed, focus=focus, focus_boost=focus_boost)

    def emitted_cols(self) -> list[str]:
        return list(ALL_COLUMNS)

    def stream(self, emit):
        _, meta = SYNTH.build_sessions(sink=emit, **self.kw)
        return meta

    def to_csv(self, out_csv="out/all_sessions.csv"):
        return SYNTH.build_sessions(out_csv=out_csv, **self.kw)


class DbSessionSource(SessionSource):
    """safe_db 실측 세션 → 57컬럼 중 산출 가능한 것만 방출. **P2 미구현.**

    구현 시 방출 예정 (설계안 §5 그룹 A+B — 공식·정박점이 모두 확보된 12신호):

      그룹 A (DB read 만 붙이면)
        clock_min · hour_of_day · cumulative_min · past_load
        · altitude_m · descent_speed_mpm
      그룹 B (DB + 확보된 정박점, derive.a1_spatial / a5_cluster 재사용)
        dist_to_hazard_m · approaching_flag · accident_density
        · dist_to_accident_cluster_m · accident_cluster_density
        · accident_severity

    나머지 35 신호는 **방출하지 않는다** — 스키마 미확인(그룹 C) ·
    정박점 파일 부재(D) · 외부 조달 대기(E) · 구조적 불가(F).
    그 결과 `status()` 가 대부분의 시나리오를 `signals_not_emitted` 로
    분리하는 것이 **정상 동작**이다. 억지로 채우지 말 것.

    선결 조건: `python Input/anchors/db_probe.py` 로 스키마를 확정할 것.
    컬럼명을 추측해 쿼리를 쓰면 반드시 틀린다 — `poi_1961.dbf` 의
    `XCRD` 가 위도였던 건이 그 선례다.
    """

    source_id = "db"

    def __init__(self, engine, session_ids):
        self.engine = engine
        self.session_ids = list(session_ids)

    def emitted_cols(self):
        raise NotImplementedError(
            "DbSessionSource 미구현 (P2). 선결: Input/anchors/db_probe.py 로 "
            "activity_samples 가속도·고도 컬럼과 trail_links 구조를 확정할 것.")

    def stream(self, emit):
        raise NotImplementedError(self.emitted_cols.__doc__ or "P2 미구현")


def get_source(kind="synth", **kw) -> SessionSource:
    """소스 팩토리. 호출부가 문자열 하나로 생산자를 고른다."""
    if kind == "synth":
        return SynthSessionSource(**kw)
    if kind == "db":
        return DbSessionSource(**kw)
    raise ValueError(f"알 수 없는 세션 소스: {kind!r} (synth | db)")
