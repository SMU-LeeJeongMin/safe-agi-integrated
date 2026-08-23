# -*- coding: utf-8 -*-
"""
test_anchor_order.py — 정박점 **파일 순서**가 학습셋을 바꾸지 못하게 한다
====================================================================
11차 실측. 두 환경의 hazard_poi.json 이 내용 지문(위경도 7자리·순서 무시)까지
같은데 학습셋이 갈렸다 — 컨테이너 21,443행 / 작업 PC 21,415행.
결함 주입으로 좁힌 결과:

    POI 순서만 역순        → all_sessions.csv md5 **바뀜**
    표기만 재직렬화(indent) → 안 바뀜
    좌표 7자리 반올림       → 안 바뀜
    클러스터 joint 만 셔플  → **바뀜**

순서를 타는 자리가 둘이었다.
  ① 사고점 폴백  np.repeat(hz_lat, 18) + rng.normal(...)  ← 난수를 위치로 짝지음
  ② sample_cluster_attrs  ← cl_joint 를 인덱스로 뽑음

**모델이 JSON 줄 순서에 의존할 이유는 없다.** 적재 시점에 정규 순서로 세워
그 의존을 없앴고, 이 테스트가 되돌아오지 못하게 잡는다.

⚠️ 여기서는 분포를 적어 두지 않는다. **돌려서 잰다** — 셔플 전후의 바이트를
   직접 비교한다. 기대 md5 를 적어 두면 정박점이 바뀔 때마다 테스트가 거짓말이 된다.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import a1_session_synth as A1S

_DATA = os.path.join(_HERE, "data")
_POI = os.path.join(_DATA, "hazard_poi.json")
_CLU = os.path.join(_DATA, "accident_cluster_anchor.json")


# ── 순수 함수 — 정박점 파일이 없어도 항상 돈다 ──────────────────

def test_poi_order_is_canonical():
    pts = [{"lat": 37.5, "lon": 127.0, "hazard_type": "cliff", "evidence": "EXPLICIT"},
           {"lat": 37.4, "lon": 127.1, "hazard_type": "fall_barrier", "evidence": "PROXY"},
           {"lat": 37.4, "lon": 127.0, "hazard_type": "rockfall", "evidence": "PROXY"}]
    want = A1S.canonical_poi_order(pts)
    for seed in range(5):
        sh = pts[:]
        random.Random(seed).shuffle(sh)
        assert A1S.canonical_poi_order(sh) == want


def test_poi_order_key_is_total_on_same_coords():
    """좌표가 같은 두 점도 순서가 갈리면 안 된다 — 종류·증거·이름으로 가른다."""
    a = {"lat": 37.4, "lon": 127.0, "hazard_type": "cliff", "evidence": "EXPLICIT"}
    b = {"lat": 37.4, "lon": 127.0, "hazard_type": "rockfall", "evidence": "EXPLICIT"}
    assert A1S.canonical_poi_order([a, b]) == A1S.canonical_poi_order([b, a])


def test_poi_order_survives_float_tail_noise():
    """1cm 아래 부동소수점 끝자리가 순서를 흔들면 정규화한 뜻이 없다."""
    a = {"lat": 37.4039460000000001, "lon": 126.993433, "hazard_type": "x"}
    b = {"lat": 37.403946, "lon": 126.9934330000000002, "hazard_type": "x"}
    assert ([round(p["lat"], 7) for p in A1S.canonical_poi_order([a, b])] ==
            [round(p["lat"], 7) for p in A1S.canonical_poi_order([b, a])])


def test_cluster_order_is_canonical():
    cl = [{"center_lat": 37.68, "center_lon": 127.02, "density": 1.0, "severity": 0.72},
          {"center_lat": 38.16, "center_lon": 128.46, "density": 1.0, "severity": 0.65},
          {"center_lat": 37.68, "center_lon": 127.01, "density": 0.5, "severity": 0.11}]
    want = A1S.canonical_cluster_order(cl)
    for seed in range(5):
        sh = cl[:]
        random.Random(seed).shuffle(sh)
        assert A1S.canonical_cluster_order(sh) == want


# ── 결함 주입 — 실제 파이프라인을 돌려 바이트로 확인한다 ──────────

@pytest.mark.skipif(not (os.path.exists(_POI) and os.path.exists(_CLU)),
                    reason="정박점 파일이 없는 환경입니다 (data/*.json 은 gitignore 대상)")
def test_shuffled_anchor_files_produce_identical_sessions(tmp_path):
    """정박점을 셔플·재직렬화해도 세션 CSV 는 **바이트까지** 같아야 한다.

    이 테스트가 깨지면 학습셋이 '파일을 어떻게 저장했는지'에 달려 있다는 뜻이고,
    그러면 두 사람이 같은 커밋으로 다른 모델을 학습하게 된다."""
    def build(data_dir, out_csv):
        A1S.build_sessions  # 존재 확인 (모듈 재배치 시 조용한 통과 방지)
        from scenario_synth import build_sessions
        build_sessions(60, 45, out_csv, str(data_dir), 20260804)
        return hashlib.md5(open(out_csv, "rb").read()).hexdigest()

    d1 = tmp_path / "a"
    d1.mkdir()
    shutil.copy(_POI, d1 / "hazard_poi.json")
    shutil.copy(_CLU, d1 / "accident_cluster_anchor.json")
    md5_plain = build(d1, str(tmp_path / "a.csv"))

    poi = json.load(open(_POI, encoding="utf-8"))
    clu = json.load(open(_CLU, encoding="utf-8"))
    rnd = random.Random(20260823)
    for trial in range(3):
        d2 = tmp_path / f"b{trial}"
        d2.mkdir()
        p2 = poi[:]
        rnd.shuffle(p2)
        c2 = dict(clu)
        j = list(clu["joint"])
        rnd.shuffle(j)
        c2["joint"] = j
        # 표기까지 바꾼다 — 순서와 직렬화 어느 쪽도 결과를 흔들면 안 된다.
        json.dump(p2, open(d2 / "hazard_poi.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        json.dump(c2, open(d2 / "accident_cluster_anchor.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        got = build(d2, str(tmp_path / f"b{trial}.csv"))
        assert got == md5_plain, (
            f"정박점을 셔플했더니 세션 CSV 가 달라졌습니다 (시도 {trial}).\n"
            f"  원본 {md5_plain}\n  셔플 {got}\n"
            "  → 학습셋이 JSON 줄 순서에 의존합니다. 새로 생긴 인덱스 의존을 찾아\n"
            "    적재 시점에 canonical_*_order 로 세우십시오.")


@pytest.mark.skipif(not os.path.exists(_POI),
                    reason="정박점 파일이 없는 환경입니다")
def test_loader_actually_applies_canonical_order():
    """로더가 정규 순서를 **실제로 적용하는지** — 함수만 있고 안 부르면 소용없다."""
    ctx = A1S.load_geo_context(_DATA)
    lat = [round(float(x), 7) for x in ctx["hz_lat"]]
    assert lat == sorted(lat), (
        "load_geo_context 가 canonical_poi_order 를 적용하지 않았습니다 "
        "(hz_lat 이 위도 오름차순이 아닙니다).")
