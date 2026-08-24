# -*- coding: utf-8 -*-
"""
test_sunset_gate.py — 일몰을 **추첨**하는 실행에서 F3 가 '학습 가능' 이면 안 된다
============================================================================
11차에 실제로 뚫린 구멍이다. 작업 PC 의 kasi_sunset.py 가 구버전이라
`ACTIVE_PROVIDER` 가 `PlaceholderSunsetProvider`(= 일몰을 대표 범위에서 추첨)
였는데, 파이프라인은 9종 전량을 '학습 가능' 으로 내보냈다.

앵커 게이트가 런타임 `anchor_origin` 만 보는데, 일몰 공급자의 등급은 정적
`ANCHORS` 표에만 있었다 — **게이트의 시야 밖**이었다. 그래서
'컬럼이 나온다'가 '근거가 있다'를 덮었다. 이건 이 프로젝트가 반복해서
잡아 온 오류의 형태 그대로다: **모른다를 안전하다로 바꿔 말하는 것.**
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import pytest

import kasi_sunset as KASI
import scenario_synth as SYN

_DATA = os.path.join(_HERE, "data")


def test_gate_covers_sunset():
    """게이트에 F3 가 실제로 들어 있는가 — 없으면 아래 테스트가 헛돈다.

    ⚠️ SYN.ANCHOR_GATE 를 직접 읽으면 안 된다. 그건 지연 계산 캐시라서,
       앞선 테스트가 먼저 채워 놓았을 때만 통과한다 —
       **실행 순서 덕에 통과하는 테스트는 없는 것보다 나쁘다**(단독 실행 시 실패).
       11차에 실제로 그 상태였고, 단독 실행으로 잡았다."""
    gate = SYN.anchor_gate()
    assert "F3" in gate and "sunset" in gate["F3"]


def test_solar_provider_is_active_by_default():
    """기본 공급자가 계산 공급자인가.

    ⚠️ 이 테스트는 '구버전 kasi_sunset.py 가 섞여 들어온 환경'을 잡는다.
       PlaceholderSunsetProvider 는 일몰을 **추첨**한다 — 계산되는 값을
       추첨하면 F3 의 min_to_sunset·sunset_margin_min 이 정박점 없는 신호가 된다."""
    assert hasattr(KASI, "SolarSunsetProvider"), (
        "kasi_sunset.py 에 SolarSunsetProvider 가 없습니다 — 구버전 파일입니다. "
        "일몰이 계산이 아니라 추첨으로 나옵니다.")
    assert isinstance(KASI.ACTIVE_PROVIDER, KASI.SolarSunsetProvider)
    assert not str(KASI.ACTIVE_PROVIDER.anchor_origin).startswith(
        ("PLACEHOLDER", "PENDING"))


def test_placeholder_provider_drops_f3_from_ready(tmp_path, monkeypatch):
    """결함 주입 — 추첨 공급자를 끼우면 F3 가 ready 에서 빠져야 한다.

    빠지지 않으면, 일몰을 추첨한 학습셋이 '투입 가능' 딱지를 달고 나간다.

    ⚠️ 픽스처는 **실측 지정로 + 들머리**로 만든다. 합성 능선에서는 하산거리
       기준점(descent_ref)이 '폴리라인 index 0 을 들머리로 가정' 이라 F3 가
       애초에 ready 에서 빠진다 — 그러면 이 테스트가 아무것도 증명하지 못한다.
       (11차에 실제로 그 상태가 됐고, 아래 사전 확인이 그것을 잡았다.)"""
    import test_real_trail_switch as TRT
    data_dir = TRT._real_trail_data_dir(tmp_path, name="gate")
    _, meta_ok = SYN.build_sessions(40, 45, str(tmp_path / "ok.csv"), data_dir, 20260804)
    assert "F3" in meta_ok["ready_for_training"], (
        "정상 공급자에서 F3 가 이미 빠져 있습니다 — 이 테스트가 아무것도 증명하지 못합니다.")

    monkeypatch.setattr(KASI, "ACTIVE_PROVIDER", KASI.PlaceholderSunsetProvider())
    _, meta_ph = SYN.build_sessions(40, 45, str(tmp_path / "ph.csv"), data_dir, 20260804)
    assert "F3" not in meta_ph["ready_for_training"], (
        "일몰을 **추첨**하는 실행인데 F3 가 '학습 가능' 으로 남았습니다.\n"
        f"  anchor_gated={meta_ph.get('anchor_gated')}\n"
        "  → 컬럼이 나온다는 것과 근거가 있다는 것은 다릅니다.")
    assert "F3" in meta_ph["structural_only"]
    assert "F3" in (meta_ph.get("anchor_gated") or {})
    assert "sunset" in str(meta_ph["anchor_gated"]["F3"])


@pytest.mark.skipif(not os.path.exists(os.path.join(_DATA, "hazard_poi.json")),
                    reason="정박점 파일이 없는 환경입니다")
def test_meta_records_the_active_provider(tmp_path):
    """meta 가 어느 공급자로 만든 셋인지 말해야 한다 — 말 안 하면 나중에 알 수 없다."""
    _, meta = SYN.build_sessions(40, 45, str(tmp_path / "s.csv"), _DATA, 20260804)
    origin = (meta.get("anchor_runtime") or {}).get("sunset") or \
             (meta.get("anchor_origin") or {}).get("sunset")
    assert origin, "meta 에 일몰 공급자 등급이 없습니다."
    assert "NOAA" in str(origin) or "OFFICIAL_DERIVED" in str(origin)
