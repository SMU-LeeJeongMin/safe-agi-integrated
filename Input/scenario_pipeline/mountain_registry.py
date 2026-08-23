# -*- coding: utf-8 -*-
"""
mountain_registry.py — 산별 지형 파라미터 레지스트리
=====================================================
박사님 피드백(2026-08) 반영.

  "1차적으로 북한산으로 전환하고 추후 전국 다산 확장 권고.
   최소 DTO-2(등산로 네트워크)에 있는 산을 대상으로 확장이 되어야 함."

## 왜 레지스트리인가

종전에는 `a1_session_synth.py` 모듈 상수로 청계산 좌표가 하드코딩돼 있었다.

    REF_LAT, REF_LON = 37.4448, 127.0533
    TRAIL_LEN_M, BASE_ALT_M, ALT_GRADE = 4200.0, 380.0, 0.10

대상 산을 북한산으로 바꾸는 것이 상수 교체로 가능하지만, 그렇게 하면
다음 산에서 또 같은 작업을 해야 한다. 확장 대상이 다수라면 상수 교체는
매번 코드를 고치는 방식이 되므로, 산을 **데이터로 선택**하는 구조로 바꾼다.

전환 방법은 환경변수 또는 인자 하나다.

    SAFE_TARGET_MOUNTAIN=북한산 python scenario_synth.py ...
    또는  get_mountain("북한산")

## 정박점 상태

각 산의 좌표·고도는 실측 `trail_network.json` 이 붙기 전까지
`PLACEHOLDER` 다. 레지스트리는 실측이 있으면 그것을 우선 쓰고, 없을 때만
아래 값으로 합성 능선을 만든다. 즉 이 값들은 대체 앵커이며 판정 근거가
아니다 — `anchor_origin` 에 그대로 기록된다.

`node_count`/`link_count` 는 DTO-2 payload 실사값이다(`MEASURED`).
합성용이 아니라 규모 확인·확장 우선순위 판단에 쓴다.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

# 기본 대상 산. 박사님 피드백에 따라 청계산 → 북한산 전환.
DEFAULT_MOUNTAIN = "북한산"

# 환경변수로 대상 산을 바꿀 수 있게 한다(코드 수정 없이 전환).
ENV_KEY = "SAFE_TARGET_MOUNTAIN"


@dataclass(frozen=True)
class MountainSpec:
    """산 1개의 합성용 지형 파라미터.

    ref_lat/ref_lon  대체 능선 앵커. [PLACEHOLDER]
    trail_len_m      합성 능선 총 연장. [PLACEHOLDER]
    base_alt_m       능선 기저 고도. [PLACEHOLDER]
    alt_grade        능선 평균 종단경사(무차원 기울기). [PLACEHOLDER]
    node_count       DTO-2 payload 실사 노드 수. [MEASURED]
    link_count       DTO-2 payload 실사 링크 수. [MEASURED]
    """

    name: str
    ref_lat: float
    ref_lon: float
    trail_len_m: float
    base_alt_m: float
    alt_grade: float
    node_count: int | None = None
    link_count: int | None = None
    anchor_origin: dict[str, str] = field(default_factory=dict)

    def origin_map(self) -> dict[str, str]:
        """정박점 인벤토리에 병합할 출처 표기."""
        base = {
            f"mountain.{self.name}.ref_latlon": "PLACEHOLDER:approx_ridge_anchor",
            f"mountain.{self.name}.trail_len_m": "PLACEHOLDER:assumed_ridge_length",
            f"mountain.{self.name}.base_alt_m": "PLACEHOLDER:assumed_base_altitude",
            f"mountain.{self.name}.alt_grade": "PLACEHOLDER:assumed_mean_grade",
        }
        if self.node_count is not None:
            base[f"mountain.{self.name}.node_count"] = "MEASURED:DTO-2_payload"
        base.update(self.anchor_origin)
        return base


# ══════════════════════════════════════════════════════════
#  등록된 산
# ══════════════════════════════════════════════════════════
# node/link 수는 DTO-2 payload 전량 실사(117개 산) 결과.
# 확장 시 아래에 항목을 추가하기만 하면 된다 — 코드 수정 불필요.
_REGISTRY: dict[str, MountainSpec] = {
    # ── 1차 대상 (박사님 지정) ─────────────────────────────
    "북한산": MountainSpec(
        name="북한산",
        # 백운대~대남문 주능선 개략. 실측 trail_network.json 으로 대체될 값.
        ref_lat=37.6590, ref_lon=126.9770,
        # 청계산(4.2km)보다 능선이 길다. 노드 수 비(2346/815≈2.9)를 그대로
        # 길이에 곱하지 않고, 주능선 1개 구간 기준으로 보수적으로 잡았다.
        trail_len_m=6500.0,
        base_alt_m=420.0,
        alt_grade=0.12,
        node_count=2346, link_count=2744,
    ),
    # ── 기존 대상 (회귀 비교용으로 보존) ───────────────────
    "청계산": MountainSpec(
        name="청계산",
        ref_lat=37.4448, ref_lon=127.0533,
        trail_len_m=4200.0,
        base_alt_m=380.0,
        alt_grade=0.10,
        node_count=815, link_count=913,
    ),
}


def get_mountain(name: str | None = None) -> MountainSpec:
    """대상 산 파라미터 조회.

    우선순위: 인자 > 환경변수 > DEFAULT_MOUNTAIN.
    미등록 산이면 명시적으로 실패한다 — 조용히 기본값으로 떨어지면
    어떤 산으로 학습셋이 만들어졌는지 알 수 없게 된다.
    """
    target = name or os.environ.get(ENV_KEY) or DEFAULT_MOUNTAIN
    if target not in _REGISTRY:
        raise KeyError(
            f"미등록 산: {target!r}. 등록된 산: {sorted(_REGISTRY)}. "
            "DTO-2 payload 에 있는 산이라면 mountain_registry._REGISTRY 에 "
            "항목을 추가할 것(코드 로직 수정은 불필요)."
        )
    return _REGISTRY[target]


def register(spec: MountainSpec) -> None:
    """산 추가 등록. 확장 스크립트에서 payload 를 읽어 일괄 등록할 때 사용."""
    _REGISTRY[spec.name] = spec


def registered_names() -> list[str]:
    return sorted(_REGISTRY)


def coverage_note() -> str:
    """확장 진행 상황 한 줄 요약. 보고·로그용.

    분모는 DTO-2 payload 실사 결과인 117개 산이다. 박사님 피드백의
    '200개 산'과 수치가 다르므로 확인이 필요하다 — 드라이브 업로드
    파일에 추가 산이 포함된 것으로 추정된다.
    """
    return (f"등록 {len(_REGISTRY)}개 / DTO-2 payload 실사 117개 "
            f"(기본 대상: {DEFAULT_MOUNTAIN})")
