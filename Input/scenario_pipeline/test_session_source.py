# -*- coding: utf-8 -*-
"""
test_session_source.py — 세션 소스 이음매 회귀 검사
====================================================
`SessionSource` 도입이 **학습셋을 바꾸지 않았다**는 것과, 부분 방출 소스가
**조용히 READY 로 남지 않는다**는 것을 고정한다.

무엇을 잡는가

  [1] 래핑이 출력을 바꿈        — SynthSessionSource.to_csv 가 기존 경로와 다른 바이트
  [2] stream 경로가 갈라짐      — sink 이음매가 CSV 경로와 다른 행을 냄
  [3] 컬럼 규격 드리프트        — ALL_COLUMNS 가 scenario_spec 요구와 어긋남
  [4] 부분 방출이 게이트를 통과  — 12신호만 내는 소스가 READY 에 남음  ← **핵심**
  [5] derive 층 우회            — scenario_synth 에 계산 사본이 되살아남

[4] 가 이 파일의 존재 이유다. DB 소스가 붙을 때 못 만드는 신호를 0 으로
채우면 게이트가 무력화되고 근거 없는 학습셋이 '투입 가능' 으로 표시된다.
그 경로를 미리 막아 둔다.
"""
from __future__ import annotations

import csv
import hashlib
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import scenario_synth as SYNTH          # noqa: E402
import session_source as SS             # noqa: E402
import scenario_spec as SPEC            # noqa: E402

N_TEST = 12          # 검사용 소표본. 분포 요건이 아니라 동치만 본다.
SEED = 20260804
_fails = []


def check(cond, label, detail=""):
    mark = "PASS" if cond else "FAIL"
    print(f"  [{mark}] {label}" + (f" — {detail}" if detail else ""))
    if not cond:
        _fails.append(label)


def _md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def _rows(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    print("\n[1] SynthSessionSource.to_csv 가 기존 경로와 바이트 동일")
    with tempfile.TemporaryDirectory() as td:
        direct = os.path.join(td, "direct.csv")
        viasrc = os.path.join(td, "viasrc.csv")
        SYNTH.build_sessions(n_sessions=N_TEST, out_csv=direct, seed=SEED)
        src = SS.SynthSessionSource(n_sessions=N_TEST, seed=SEED)
        _, meta = src.to_csv(viasrc)
        check(_md5(direct) == _md5(viasrc),
              "래핑 전후 바이트 동일", f"md5 {_md5(direct)[:12]}")

        print("\n[2] stream() 경로가 CSV 경로와 같은 행을 낸다")
        collected = []
        meta2 = src.stream(collected.append)
        csv_rows = _rows(viasrc)
        check(len(collected) == len(csv_rows),
              "행 수 일치", f"{len(collected)} vs {len(csv_rows)}")
        # CSV 는 전부 문자열이므로 str 로 맞춰 비교한다.
        same = all(
            all(str(a[k]) == b[k] for k in a)
            for a, b in zip(collected, csv_rows))
        check(same, "행 내용 일치 (sink 이음매가 값을 바꾸지 않음)")
        check(meta["archetype_counts"] == meta2["archetype_counts"],
              "meta 일치", str(meta2["archetype_counts"])[:60])

        print("\n[3] 컬럼 규격")
        check(len(SS.ALL_COLUMNS) == 57, "57컬럼", str(len(SS.ALL_COLUMNS)))
        check(list(csv_rows[0].keys()) == SS.ALL_COLUMNS,
              "CSV 헤더 = ALL_COLUMNS")
        need = set()
        for spec in SPEC.REGISTRY.values():
            d, c = spec.signals()
            need |= set(d) | set(c)
        miss = sorted(need - set(SS.ALL_COLUMNS))
        check(not miss, "스펙 요구 신호를 전량 포함", f"부족 {miss}" if miss else "")

        print("\n[4] 부분 방출 소스는 READY 에서 자동 강등된다  ← 핵심")
        # 설계안 §5 그룹 A+B — DB 소스가 P2 에 방출할 12신호만 흉내낸다.
        GROUP_AB = ["clock_min", "hour_of_day", "cumulative_min", "past_load",
                    "altitude_m", "descent_speed_mpm",
                    "dist_to_hazard_m", "approaching_flag", "accident_density",
                    "dist_to_accident_cluster_m", "accident_cluster_density",
                    "accident_severity"]

        class _PartialSource(SS.SessionSource):
            source_id = "partial-probe"
            def emitted_cols(self):
                return (["session_id", "minute_idx", "user_lat", "user_lon"]
                        + GROUP_AB)

        st = _PartialSource().status(meta)
        check(st["ready_for_training"] == [],
              "READY 공집합", f"실측 {st['ready_for_training']}")
        check(set(st["signals_not_emitted"]) == set(SPEC.REGISTRY),
              "9종 전부 signals_not_emitted 로 분리",
              f"{len(st['signals_not_emitted'])}종")
        # 방출한 12신호가 '부족 신호' 목록에 섞이면 판정이 거꾸로 도는 것이다.
        leaked = sorted({k for v in st["signals_not_emitted"].values()
                         for k in v} & set(GROUP_AB))
        check(not leaked, "방출한 신호가 부족 목록에 없다",
              f"누수 {leaked}" if leaked else "")

        print("\n[5] 전량 방출 소스는 READY 9종 (11차 — 전 시나리오 개방)")
        # 이 리스트를 고치는 것이 곧 의식적 결정이다. 승격 근거:
        #   A2  MEASURED:pois.cate_cd=700930 + MODELED:상시 최근성
        #   E1  OUTCOME_PROXY:실측 정상 p999 x 1.25 (낙상 라벨은 여전히 0건)
        #   E2  OFFICIAL_DERIVED:기상청 특보 발령 기준
        # scenario_spec.READY 주석에 각각의 한계가 함께 적혀 있다.
        st_full = src.status(meta)
        import scenario_spec as _SP
        check(set(st_full["ready_for_training"]) == set(_SP.READY),
              "READY = scenario_spec.READY 전량",
              str(st_full["ready_for_training"]))
        check(len(_SP.READY) == 9 and not _SP.STRUCTURAL_ONLY,
              "9종 전부 학습 투입 가능 · 구조 검증 전용 없음",
              f"READY {len(_SP.READY)} · STRUCTURAL {len(_SP.STRUCTURAL_ONLY)}")

    print("\n[7] 동일 프로세스 반복 호출 결정론  ← 혼합 프레임 회귀 방지")
    # 잡은 것: load_geo_context 가 _apply_mountain 으로 모듈 전역을 바꾸는데,
    # 대체 지정로는 그보다 **먼저** 옛 산 좌표로 생성됐다. 그래서 첫 호출만
    # '북한산 지정로 + 청계산 POI' 혼합 프레임이 나왔고, CLI 는 항상 1회 호출이라
    # 학습셋 전량이 그 경로에서 만들어졌다(accident_density 0 인 분 26.6%→53.1%,
    # expected_descent_min 중위 41.8→62.6분). 소스가 늘면 한 프로세스에서 여러 번
    # 부르게 되므로 이 불변식이 없으면 같은 사고가 조용히 되돌아온다.
    with tempfile.TemporaryDirectory() as td:
        hs = []
        for i in range(3):
            q = os.path.join(td, f"rep{i}.csv")
            SS.SynthSessionSource(n_sessions=N_TEST, seed=SEED).to_csv(q)
            hs.append(_md5(q))
        check(len(set(hs)) == 1, "3회 반복 호출이 같은 출력",
              " / ".join(h[:8] for h in hs))

    print("\n[6] derive 층 우회 방지")
    body = open(os.path.join(_HERE, "scenario_synth.py"), encoding="utf-8").read()
    # 파생 계산이 scenario_synth 안으로 되돌아오면 두 벌 관리가 시작된다.
    revived = [t for t in ("def _causal_speed_estimate", "def rolling_mean(",
                           "impact_recency = np.full") if t in body]
    check(not revived, "계산 사본이 되살아나지 않음",
          f"발견 {revived}" if revived else "")
    check("import derive as D" in body, "derive 를 실제로 참조")

    print("\n" + "=" * 58)
    if _fails:
        print(f" 결과: {len(_fails)}건 실패 — {_fails}")
    else:
        print(" 결과: 전항 PASS")
    print("=" * 58)
    return 1 if _fails else 0


if __name__ == "__main__":
    sys.exit(main())
