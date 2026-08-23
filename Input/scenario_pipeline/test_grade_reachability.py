# -*- coding: utf-8 -*-
"""
test_grade_reachability.py — 전 시나리오 등급 도달성 검사
==========================================================
F3 는 컷오프를 6회 조정하는 과정에서 '도달 불가 등급'을 뒤늦게 발견했다.
`test_f2_reachability` 는 그 재발을 막으려고 F2 한 종에 대해 산술 역산
검사를 넣은 것이다. 이 파일은 같은 검사를 **전 시나리오·전 등급**으로
일반화한다. 방식은 역산이 아니라 실측이다 — 세션을 생성해 윈도우를
만들고, 각 등급이 실제로 관측되는지 센다.

찾으려는 것은 두 종류다.

  ① 사문화 등급   — 중간 level 이 한 번도 관측되지 않음.
                    컷오프 간격이 좁거나 하드 룰이 덮어써서 발생한다.
  ② 등급 소멸     — 종전에 관측됐던 등급이 컷오프 변경으로 사라짐.

②를 잡으려면 기준선이 필요하므로, 현재 관측 분포를 아래에 박아둔다.
컷오프나 가중치를 바꿀 때 이 테스트가 먼저 깨져서 알려주는 것이 목적임.

[알려진 사문화 등급 — 신규 발견 아님, 기록용]
  A1 level 3 : 0.02%. rep >= CUT_DANGER(0.70) 를 만들 만큼 위험 POI 에
               접근하면 R_INNER 하드 룰이 level 4 로 덮어쓴다. 구조적으로
               3 이 4 에 잠식된다. label 은 3·4 모두 "위험"이라 DTO-5
               소비 측에는 무영향. 대시보드가 3·4 를 구분해 표시할 경우만
               확인이 필요하다.
  E1 level 1 : 0.10%. 동일 원인(에스컬레이션 하드 룰).
  A5 level 1 : 0.00% — 완전 미관측. 단, 이는 **컷오프 설계 문제가 아니다.**
               A5 클러스터 신호(accident_cluster_density·accident_severity)가
               앵커 부재 시 의도적으로 NaN 을 낸다(sample_cluster_attrs 가
               ctx["cl_joint"] 없으면 nan 반환). 사고 클러스터 결합분포가
               리포에 없는 환경에서는 A5 점수 자체가 무의미하므로 등급
               분포도 판정 근거가 되지 못한다. A5 가 STRUCTURAL_ONLY 인
               이유가 이것이며, 앵커 확보 후 재측정해야 실제 도달성을
               알 수 있다. 지금은 '측정 불가'를 KNOWN_DEAD 로 표기해 둔
               것이며 설계 결함으로 읽지 말 것.

E2 는 제외한다. 세션 생성기가 기상 신호(weather_risk_score 등)를 만들지
않아 윈도우를 붙일 수 없다 — 아이나비 기상 연동 blocked 상태와 일치한다.
연동 후 E2 를 여기에 추가할 것.
"""
from __future__ import annotations

import collections
import csv
import os
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import scenario_spec as S          # noqa: E402
import scenario_synth as SYN       # noqa: E402
import window_features_generic as eng  # noqa: E402

# 기상 신호 미생성으로 윈도우 부착 불가
EXCLUDED = ("E2",)

# ── 정박점 폴더 (절대 경로) ───────────────────────────────
# build_sessions 의 기본값 data_dir="data" 는 **CWD 상대**다. 저장소 루트에서
# pytest 를 돌리면 정박점을 하나도 못 찾고, Input/scenario_pipeline 에서 돌리면
# 다 찾는다. 즉 같은 커밋이 실행 위치에 따라 다른 등급 분포를 낸다 —
# 기준선을 박아 둔 이 파일에서는 그 자체가 결함이다. 절대 경로로 고정한다.
DATA_DIR = os.path.join(_HERE, "data")

# ── 기준선을 측정한 환경 지문 ─────────────────────────────
# KNOWN_DEAD / MIN_SHARE 는 아래 정박점 조합에서 실측한 값이다.
# data/*.json 은 .gitignore 대상(원본 재배포 방지)이라 환경마다 다르고,
# 정박점이 하나라도 다르면 A1 프레임(대상 산·능선 길이·기저고도·경사)이
# 통째로 바뀌어 등급 분포가 달라진다. test_scenario_specs [0] 이
#   "폴백 정박점이 있는 환경입니다. 등급 분포를 다른 환경과 직접 비교하지
#    마십시오."
# 라고 경고하는 그 사유가 이 파일에도 그대로 적용된다.
#
# 지문이 다르면 기준선 검사를 **skip 한다.** 통과시키는 것이 아니라,
# 비교 불가임을 명시하고 무엇을 생성해야 기준 환경이 되는지 안내한다.
# (실측 예: hazard_poi 부재 환경에서는 A1 level 3 이 47건 되살아나고
#  A5 level 1 이 0건이 된다 — 코드 결함이 아니라 프레임 차이다.)
BASELINE_ENV = {
    "mountain": "청계산",
    "anchors": {
        "trail": "PLACEHOLDER",
        "hazard_poi": "MEASURED",
        "accident": "PLACEHOLDER",
        "accident_cluster": "MEASURED",
        "age_risk": "PLACEHOLDER",
    },
}

# 정박점별 생성 방법 — skip 메시지에 그대로 실린다.
GEN_HINT = {
    "hazard_poi": "python build_hazard_poi.py   (../F1/data_raw/poi_1961.shp 필요)",
    "accident_cluster": "python accident_cluster.py",
    "trail": "실측 등산로 미확보 — PLACEHOLDER 가 정상 상태",
    "accident": "실측 사고좌표 미확보 — PLACEHOLDER 가 정상 상태",
    "age_risk": "연령 위험표 미확보 — PLACEHOLDER 가 정상 상태",
}

# 세션 수. 희소 등급(0.1% 수준)을 안정적으로 관측하려면 충분히 커야 한다.
N_SESSIONS = 400

# ── 알려진 사문화 등급 ────────────────────────────────────
# (시나리오, 등급컬럼) → 관측되지 않아도 통과시킬 level 집합.
# 새 항목을 추가할 때는 반드시 사유를 문서 상단에 함께 적을 것.
# [갱신 2026-08] A5 level 1 은 청계산 대상에서 0건이었으나, 박사님 피드백에
# 따라 1차 대상을 북한산으로 전환한 뒤 32건(400세션 기준)이 관측됐다.
# 원인은 심각도 표 수정이 아니라 대상 산 전환이다 — 동일 세션수·동일 코드에서
# 청계산 0건 / 북한산 32건으로 분리 확인했다. 북한산의 기저고도(420m)와
# 종단경사(0.12)가 청계산(380m·0.10)보다 커서 a5 점수가 CUT_CAUTION 구간에
# 실제로 진입한다. 따라서 사문화 목록에서 제거한다.
#
# 주의: 대상 산을 청계산으로 되돌리면 다시 0건이 된다. 이 목록은 대상 산에
# 의존하므로, 산을 바꿀 때 함께 재확인할 것.
#
# [갱신 2026-08-22] A1 y_a1_level 3 을 등록한다. 사유는 **하드룰이 삼킨다**.
#   `_a1_level` 은 점수로 0~3 을 만들고, `_a1_override` 의 R_INNER 규칙이
#   `dist_to_hazard_m__min <= R_INNER(25m)` 인 윈도우를 **level 4** 로 덮는다.
#   `LEVEL_LABEL` 은 3 과 4 를 모두 "위험" 으로 매핑하므로 라벨 분포로는 보이지
#   않는다(위험 0.91% 는 전부 4 다).
#
#   실측(400세션 · 윈도우 77,770): 점수로 level 3 인 윈도우 **424건**,
#   그중 R_INNER 진입으로 4 로 덮인 것 **424건 = 100%**. 우연이 아니라 구조다.
#   A1 점수는 근접이 지배하므로 rep ≥ CUT_DANGER(0.7) 에 도달할 무렵이면 이미
#   25m 안이다.
#
#   ⚠️ 이 항목은 **대상 산에 의존한다.** 이 파일이 처음 작성될 때는 북한산
#      프레임에서 0.02% 로 관측돼 MIN_SHARE 에 있었다. 현재는 위험 POI 가
#      청계산(poi_1961)뿐이라 프레임이 청계산이고, 능선 길이 4.2km·기저고도
#      380m·경사 0.10 에서는 level 3 이 남지 않는다. poi_1787(북한산)이
#      들어오면 이 항목을 **반드시 재확인**할 것.
#
#   ⚠️ 모델 인계 주의: `y_a1_level` 의 실현 값 집합은 {0, 1, 2, 4} 이고 3 이
#      비어 있다. 정수/순서형으로 다루면 등급 간 거리가 왜곡된다. 라벨
#      컬럼(`y_a1_label`)을 쓰거나 4 를 3 으로 접어서 쓸 것.
#      A1 은 컷오프가 [CONFIRMED] 승인 상태라 인코딩 변경은 승인 사안이다.
KNOWN_DEAD: dict[tuple[str, str], set[int]] = {
    ("A1", "y_a1_level"): {3},
}

# ── 최소 관측 하한 ────────────────────────────────────────
# 사문화는 아니지만 매우 희소한 등급. 아래로 더 떨어지면 알림.
# 값은 현재 관측치의 대략 1/3 로 잡아 노이즈에는 반응하지 않게 한다.
MIN_SHARE = {
    # ("A1", "y_a1_level", 3) 는 KNOWN_DEAD 로 이동 — 위 사유 참조(하드룰 잠식).
    ("E1", "y_e1_level", 1): 0.0003,    # 관측 0.10%
}


@pytest.fixture(scope="module")
def windows(tmp_path_factory):
    """세션 → 윈도우 생성. 모듈 단위 1회만 수행(비용 큼)."""
    d = tmp_path_factory.mktemp("reach")
    sess = str(d / "sessions.csv")
    wins = str(d / "windows.csv")
    SYN.build_sessions(n_sessions=N_SESSIONS, out_csv=sess,
                       data_dir=DATA_DIR)
    keys = [k for k in S.REGISTRY if k not in EXCLUDED]
    eng.build_windows_to_csv(sess, wins,
                             specs=tuple(S.REGISTRY[k] for k in keys))
    with open(wins, encoding="utf-8") as fp:
        rows = list(csv.DictReader(fp))
    assert rows, "윈도우가 생성되지 않음"
    return rows, keys


def _env_fingerprint():
    """현재 환경의 정박점 등급 조합 + 유효 대상 산."""
    import a1_session_synth as A1S
    ctx = A1S.load_geo_context(DATA_DIR)
    origin = ctx.get("anchor_origin", {})
    grades = {k: str(v).split(":", 1)[0]
              for k, v in origin.items() if k in BASELINE_ENV["anchors"]}
    # _apply_mountain 이 모듈 전역을 갈아치우므로 load 후에 읽어야 유효값이다.
    return {"mountain": str(getattr(A1S, "TARGET_MOUNTAIN", "")),
            "anchors": grades}


@pytest.fixture(scope="module")
def env_diff():
    """기준 환경과의 차이 목록. 비어 있으면 기준선 비교가 유효하다."""
    fp = _env_fingerprint()
    diff = []
    for k, want in BASELINE_ENV["anchors"].items():
        got = fp["anchors"].get(k, "없음")
        if got != want:
            diff.append(f"{k}: 기준 {want} / 현재 {got}"
                        + (f"  → {GEN_HINT[k]}" if k in GEN_HINT else ""))
    if fp["mountain"] != BASELINE_ENV["mountain"]:
        diff.append(f"대상 산: 기준 {BASELINE_ENV['mountain']} / "
                    f"현재 {fp['mountain']}  (위험 POI 가 대상 산을 정한다)")
    return diff


def _require_baseline_env(env_diff):
    """기준 환경이 아니면 skip. 붉은 실패로 위장하지 않는다."""
    if env_diff:
        pytest.skip(
            "정박점 조합이 기준선 측정 환경과 다릅니다 — 등급 분포는 "
            "환경 간 비교 대상이 아닙니다(test_scenario_specs [0] 경고와 동일 사유).\n"
            + "\n".join("  · " + d for d in env_diff)
            + "\n  기준 환경을 만들면 이 검사가 자동으로 살아납니다."
        )


def _int_grade_columns(rows, keys):
    """정수 level 컬럼만 골라 (시나리오, 컬럼, Counter) 로 반환."""
    out = []
    for k in keys:
        for gcol, _ in S.REGISTRY[k].grades:
            if gcol not in rows[0]:
                continue
            c = collections.Counter(r[gcol] for r in rows)
            try:
                {int(v) for v in c}
            except ValueError:
                continue          # 라벨 문자열 컬럼은 대상 아님
            out.append((k, gcol, c))
    return out


def test_no_new_dead_grade(windows, env_diff):
    """중간 level 이 미관측인 등급이 새로 생기지 않는다.

    컷오프를 좁히거나 하드 룰을 추가하면 중간 등급이 조용히 사라진다.
    그 상태로 학습셋을 만들면 모델이 해당 등급을 배울 기회가 아예 없다.
    """
    _require_baseline_env(env_diff)
    rows, keys = windows
    total = len(rows)
    unexpected = []
    for k, gcol, c in _int_grade_columns(rows, keys):
        vals = sorted(int(v) for v in c)
        allowed = KNOWN_DEAD.get((k, gcol), set())
        for lv in range(min(vals), max(vals) + 1):
            if lv in vals or lv in allowed:
                continue
            unexpected.append(f"{k}.{gcol} level {lv}")
    assert not unexpected, (
        "미관측 중간 등급이 새로 발생했습니다: " + ", ".join(unexpected)
        + f" (윈도우 {total}개 기준). 컷오프·가중치·하드룰 변경이 "
          "등급을 잠식했는지 확인하고, 의도된 것이면 KNOWN_DEAD 에 "
          "사유와 함께 등록할 것."
    )


def test_known_dead_grades_still_dead(windows, env_diff):
    """알려진 사문화 등급이 되살아나면 알린다.

    되살아나는 것 자체는 개선이지만, 문서와 KNOWN_DEAD 가 낡았다는
    뜻이므로 함께 갱신해야 한다.
    """
    _require_baseline_env(env_diff)
    rows, keys = windows
    revived = []
    for k, gcol, c in _int_grade_columns(rows, keys):
        for lv in KNOWN_DEAD.get((k, gcol), set()):
            n = c.get(str(lv), 0)
            if n:
                revived.append(f"{k}.{gcol} level {lv} = {n}건")
    if revived:
        pytest.fail(
            "사문화로 기록된 등급이 관측됐습니다: " + ", ".join(revived)
            + ". 개선이라면 KNOWN_DEAD 에서 제거하고 문서 상단 기록도 "
              "함께 갱신할 것."
        )


def test_rare_grades_above_floor(windows, env_diff):
    """희소 등급이 하한 아래로 더 떨어지지 않는다."""
    _require_baseline_env(env_diff)
    rows, keys = windows
    total = len(rows)
    low = []
    for k, gcol, c in _int_grade_columns(rows, keys):
        for (kk, gg, lv), floor in MIN_SHARE.items():
            if (kk, gg) != (k, gcol):
                continue
            share = c.get(str(lv), 0) / total
            if share < floor:
                low.append(f"{k}.{gcol} level {lv} = {share*100:.4f}% "
                           f"(하한 {floor*100:.4f}%)")
    assert not low, (
        "희소 등급이 하한 미달입니다: " + ", ".join(low)
        + ". 사실상 사문화 진행 중일 수 있습니다."
    )


def test_all_scenarios_emit_nonzero_grade(windows):
    """모든 시나리오가 최소 하나의 비정상 등급을 방출한다.

    전 윈도우가 level 0 이면 그 시나리오는 신호를 내지 않는 것이고,
    학습셋에 넣어도 양성 표본이 0 이라 학습이 불가능하다.
    """
    rows, keys = windows
    silent = []
    for k, gcol, c in _int_grade_columns(rows, keys):
        if all(int(v) == 0 for v in c):
            silent.append(f"{k}.{gcol}")
    assert not silent, (
        "비정상 등급을 전혀 방출하지 않는 시나리오: " + ", ".join(silent)
    )
