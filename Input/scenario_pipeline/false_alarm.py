# -*- coding: utf-8 -*-
"""
false_alarm.py — 오경보율의 **정의를 한 곳에 못 박는다**
=========================================================
왜 이 파일이 생겼는가
--------------------
연구원 피드백: *"오 경보율 기준 자체가 무엇인지, 근거가 있어야 함.
설정 기준을 convince 할 수 있어야 함."*

저장소를 전수 검색한 결과 **오경보율을 계산하는 함수가 없었다.**

    Model/f1_model.py:39                  주석  "on_trail 아키타입 오경보가 0.2% → 71.9%"
    test_f1_axis_consistency.py:89        주석  "on_trail 오경보가 71.9% 였다"
    docs/F1컷오프_실측정렬_11차.md         표    아키타입별 오경보
    → 계산 함수: 없음. 그때그때 재서 문서에 적었다.

검증도 **율이 아니라 점**을 봤다 — `test_normal_hiking_stays_below_the_caution_cut`
이 117·120·125·130bpm 네 점에서 `e1 < 0.50` 을 볼 뿐이고, '율' 은 아무도 지키지 않았다.
그래서 "0.08%" 라는 문장은 재현 절차가 없는 숫자였다.

🔴 **그리고 그 숫자는 환경에 매인다.** 12차에 실측으로 확인했다 —
   폴백 정박점 환경 1분 0.081% / 실 정박점 환경 1분 **2.061%** (25배).
   세션율은 3.6% 대 **29.1%** 였다. `dataset_manifest` 의 규약("정박점이 다르면
   비교 무효")이 여기에도 그대로 적용된다 — **수치를 적지 말고 돌려서 재라.**

그리고 **목표 5% 의 출처가 저장소·문서 어디에도 없었다.** 우리가 정한 값이다.

## 정의 — 셋을 함께 낸다

하나만 말하면 "윈도우율은 알겠는데 세션율은?" 에 답이 없다.

    윈도우율   분모 = on_trail 아키타입의 전 윈도우      분자 = 등급 ≥ 주의
               → 종전 수치(71.9% → …)와 이어진다. **정본**
    세션율     분모 = on_trail 세션                    분자 = 1회라도 ≥ 주의
               → "사용자가 산행 한 번에 헛알림을 보나" 에 답한다
    사건율     분모 = on_trail 세션                    분자 = **연속 구간 수**
               → "산행 한 번에 몇 번 울리나" 에 답한다. 운영 기준의 단위

⚠️ **분모는 `on_trail` 하나가 전부다.** `active_scenario == "none"` 인 아키타입이
   `on_trail` 뿐임을 실측으로 확인했다(55세션). '위험 요소 없는 다른 아키타입도
   함께 보자' 는 안은 대상이 없어서 성립하지 않는다.

⚠️ **윈도우 크기를 섞지 않는다.** 학습셋에는 window_size 1·3·5·10·13 이 함께
   들어 있어 그대로 세면 같은 분을 다섯 번 센다. 크기별로 내고 합계도 크기별 평균이다.
   사건율은 **분 단위(window_size=1)** 에서만 정의된다 — 연속성이 분 축에서만 뜻이 있다.

## 기준 — 근거를 어디서 가져오나

문헌을 먼저 찾되(도메인이 산악이 아니라 '왜 그 숫자냐' 가 또 나온다),
없으면 **운영 요구에서 역산한다.** 역산은 계산이 투명해서 슬라이드에 그대로 쓸 수 있다.

    운영 요구 : 산행 1회당 헛알림 **1회 이하**
    → 사건율 기준 = 1.0 건/세션
    → 윈도우율 기준 = (1회 × 평균 사건 길이) ÷ 세션 평균 윈도우 수

평균 사건 길이는 **재서** 넣는다. 적어 두면 축이 바뀔 때 거짓말이 된다.
`ALLOWED_EVENTS_PER_SESSION` 만 규격이고 나머지는 데이터에서 나온다.
"""
from __future__ import annotations

import os
import sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import grade_labels as GL

# ── 정의 상수 ──────────────────────────────────────────────
# 위험 요소가 없는 아키타입. `active_scenario == "none"` 인 것이 이것뿐임을
# 실측으로 확인했다(484세션 중 on_trail 55세션).
BENIGN_ARCHETYPES = ("on_trail",)

# 오경보로 세는 등급 하한 — '주의' 이상. 사용자에게 알림이 가는 첫 단계다.
ALARM_FROM_LEVEL = 1

# ── 기준 (규격) ────────────────────────────────────────────
# 🔴 이 값만이 우리가 정한 것이다. 나머지는 데이터에서 유도한다.
#    근거: 운영 요구 — "산행 한 번에 헛알림 1회를 넘지 않는다".
#    문헌 정박을 먼저 찾았으나 산악 도메인의 허용 오경보율 기준을 찾지 못했다.
#    (낙상감지·환자 모니터링 문헌은 도메인이 달라 '왜 그 숫자냐' 가 다시 나온다.)
#    따라서 운영 역산으로 두고, **역산 과정을 그대로 보고한다.**
ALLOWED_EVENTS_PER_SESSION = 1.0

# 종전 문서가 쓰던 목표치. 출처가 없어 **기준으로 쓰지 않는다** — 비교용으로만 남긴다.
LEGACY_TARGET_WINDOW_RATE_UNSOURCED = 0.05

CRITERION_ORIGIN = (
    "PROJECT_DERIVED:운영 요구 역산 — 산행 1회당 헛알림 "
    f"{ALLOWED_EVENTS_PER_SESSION:.0f}회 이하. "
    "윈도우율 기준은 평균 사건 길이와 세션 평균 윈도우 수에서 유도(측정값)")


def _level_series(df, level_col):
    """등급 컬럼을 정수 level 로. 라벨 문자열이면 정본 어휘로 되돌린다."""
    s = df[level_col]
    if s.dtype.kind in "iuf":
        return s.astype(float)
    # 라벨 문자열 → level. grade_labels 가 정본이므로 여기서 목록을 적지 않는다.
    order = {lab: i for i, lab in enumerate(GL.RISK4)}
    unknown = sorted(set(s.dropna().unique()) - set(order))
    if unknown:
        raise ValueError(
            f"{level_col} 에 정본 어휘 밖 라벨이 있습니다: {unknown}. "
            "grade_labels.RISK4 를 확인하십시오.")
    return s.map(order).astype(float)


def _benign(df, arche_col, archetypes):
    if arche_col not in df.columns:
        raise KeyError(
            f"아키타입 컬럼 '{arche_col}' 이 없습니다. all_sessions.csv 의 "
            "'situation' 을 session_id 로 조인해서 넣어 주십시오 — "
            "학습셋만으로는 분모를 정의할 수 없습니다.")
    return df[df[arche_col].isin(archetypes)]


def window_rate(df, level_col="y_risk_level", arche_col="situation",
                archetypes=BENIGN_ARCHETYPES):
    """**윈도우율** — 정본. 종전 수치(71.9% → …)와 같은 정의다."""
    b = _benign(df, arche_col, archetypes)
    if not len(b):
        return {"n_windows": 0, "n_alarm": 0, "rate": float("nan")}
    lv = _level_series(b, level_col)
    n_alarm = int((lv >= ALARM_FROM_LEVEL).sum())
    return {"n_windows": int(len(b)), "n_alarm": n_alarm,
            "rate": n_alarm / len(b)}


def session_rate(df, level_col="y_risk_level", arche_col="situation",
                 session_col="session_id", archetypes=BENIGN_ARCHETYPES):
    """**세션율** — 산행 한 번에 헛알림을 **보나** (횟수는 안 본다)."""
    b = _benign(df, arche_col, archetypes)
    if not len(b):
        return {"n_sessions": 0, "n_alarm": 0, "rate": float("nan")}
    lv = _level_series(b, level_col)
    # ⚠️ b.assign(...) 을 쓰면 203컬럼 프레임에 컬럼을 끼워 넣어 조각화 경고가 난다.
    #    두 배열만 들고 groupby 한다.
    import pandas as pd
    hit = pd.Series((lv >= ALARM_FROM_LEVEL).values,
                    index=b[session_col].values).groupby(level=0).any()
    return {"n_sessions": int(len(hit)), "n_alarm": int(hit.sum()),
            "rate": float(hit.mean())}


def event_rate(df, level_col="y_risk_level", arche_col="situation",
               session_col="session_id", order_col=None,
               archetypes=BENIGN_ARCHETYPES):
    """**사건율** — 산행 한 번에 **몇 번** 울리나. 연속 구간 하나가 1건이다.

    ⚠️ 분 단위(window_size=1)에서만 부르십시오. 크기가 섞이면 연속성이 깨집니다.
    ⚠️ order_col 이 없으면 입력 순서를 시간 순서로 믿습니다 — 생성기 출력은
       세션·시간 순이지만, 정렬을 거친 데이터라면 반드시 넘기십시오.
    """
    b = _benign(df, arche_col, archetypes)
    if not len(b):
        return {"n_sessions": 0, "n_events": 0, "per_session": float("nan"),
                "mean_event_len": float("nan")}
    if order_col:
        b = b.sort_values([session_col, order_col])
    lv = (_level_series(b, level_col) >= ALARM_FROM_LEVEL).astype(int).values
    sid = b[session_col].values
    # 세션이 바뀌는 자리는 연속으로 이어 붙이지 않는다.
    new_session = np.r_[True, sid[1:] != sid[:-1]]
    starts = (lv == 1) & (np.r_[0, lv[:-1]] == 0)
    starts |= (lv == 1) & new_session
    n_events = int(starts.sum())
    n_alarm_units = int(lv.sum())
    n_sess = int(b[session_col].nunique())
    return {"n_sessions": n_sess, "n_events": n_events,
            "per_session": n_events / n_sess if n_sess else float("nan"),
            "mean_event_len": (n_alarm_units / n_events) if n_events else 0.0}


def derive_window_criterion(mean_event_len, windows_per_session,
                            allowed=ALLOWED_EVENTS_PER_SESSION):
    """운영 요구 → 윈도우율 기준. **계산을 감추지 않는다.**

        기준 = (허용 사건 수 × 평균 사건 길이) ÷ 세션 평균 윈도우 수
    """
    if not windows_per_session:
        return float("nan")
    return (allowed * float(mean_event_len)) / float(windows_per_session)


def report(df, level_col="y_risk_level", arche_col="situation",
           session_col="session_id", size_col="window_size",
           order_col=None, archetypes=BENIGN_ARCHETYPES):
    """세 정의 전부 + 유도된 기준. **크기를 섞지 않는다.**"""
    out = {"archetypes": list(archetypes), "level_col": level_col,
           "alarm_from_level": ALARM_FROM_LEVEL,
           "criterion_origin": CRITERION_ORIGIN, "by_size": {}}

    sizes = sorted(df[size_col].unique()) if size_col in df.columns else [None]
    for sz in sizes:
        d = df if sz is None else df[df[size_col] == sz]
        ent = {"window": window_rate(d, level_col, arche_col, archetypes),
               "session": session_rate(d, level_col, arche_col, session_col,
                                       archetypes)}
        if sz == 1 or sz is None:
            ent["event"] = event_rate(d, level_col, arche_col, session_col,
                                      order_col, archetypes)
            wps = (ent["window"]["n_windows"] / ent["session"]["n_sessions"]
                   if ent["session"]["n_sessions"] else 0.0)
            ent["windows_per_session"] = wps
            ent["criterion_window_rate"] = derive_window_criterion(
                ent["event"]["mean_event_len"], wps)
            ent["passes"] = (
                ent["event"]["per_session"] <= ALLOWED_EVENTS_PER_SESSION)
        out["by_size"][str(sz)] = ent
    return out


def print_report(rep):
    """사람이 읽는 형태. **유도 과정을 함께 찍는다** — 기준만 찍으면 또
    '왜 그 숫자냐' 가 나온다."""
    print(f"■ 오경보율  분모 아키타입 {rep['archetypes']} · "
          f"오경보 = 등급 ≥ {GL.RISK4[rep['alarm_from_level']]}")
    print(f"  기준 근거  {rep['criterion_origin']}")
    print()
    print(f"  {'윈도우크기':<10}{'윈도우율':>12}{'세션율':>12}"
          f"{'사건/세션':>12}{'평균길이':>10}")
    for sz, e in rep["by_size"].items():
        w, s = e["window"], e["session"]
        ev = e.get("event")
        line = (f"  {sz:<10}{w['rate']*100:>11.3f}%{s['rate']*100:>11.1f}%")
        if ev:
            line += f"{ev['per_session']:>12.3f}{ev['mean_event_len']:>10.2f}"
        else:
            line += f"{'—':>12}{'—':>10}"
        print(line)
    one = rep["by_size"].get("1")
    if one and "criterion_window_rate" in one:
        print()
        print("  ── 기준 역산 (분 단위) ──")
        print(f"     허용 사건 {ALLOWED_EVENTS_PER_SESSION:.0f}건/세션 "
              f"× 평균 사건 길이 {one['event']['mean_event_len']:.2f}분 "
              f"÷ 세션 평균 윈도우 {one['windows_per_session']:.1f}")
        print(f"     → 윈도우율 기준 {one['criterion_window_rate']*100:.3f}%"
              f"   측정 {one['window']['rate']*100:.3f}%"
              f"   {'통과' if one['passes'] else '초과'}")
        print(f"     (종전 문서의 목표 5% 는 **출처가 없어** 기준으로 쓰지 않는다)")


# 오경보율 계산에 실제로 필요한 컬럼. 203컬럼을 다 읽으면 94,147행 프레임이
# 수십 배 커지고, 다른 모듈의 프레임과 겹치면 메모리가 터진다(실측: pytest 전체
# 실행이 요약 없이 죽었다). **필요한 것만 읽는다.**
NEEDED_COLS = ("session_id", "window_size", "y_risk_level", "situation", "window_id")


def load_with_archetype(train_csv, sessions_csv=None, usecols=NEEDED_COLS):
    """학습셋을 읽고, 아키타입 컬럼이 없으면 세션 CSV 에서 붙인다.

    ⚠️ 학습셋에는 `situation` 이 **이미 들어 있다**(203컬럼 중 하나). 실측으로
       확인했고, 그래서 기본 경로는 조인하지 않는다 — 조인하면 `situation_x` /
       `situation_y` 가 생기고 어느 쪽이 정본인지 모르게 된다.
       세션 CSV 경로는 그 컬럼이 없는 구버전 산출물을 위한 폴백이다.
    """
    import pandas as pd
    if usecols:
        # 없는 컬럼은 조용히 빼고 읽는다 — 구버전 산출물도 받는다.
        head = pd.read_csv(train_csv, nrows=0)
        cols = [c for c in usecols if c in head.columns]
        t = pd.read_csv(train_csv, usecols=cols, low_memory=False)
    else:
        t = pd.read_csv(train_csv, low_memory=False)
    if "situation" in t.columns:
        return t
    if not sessions_csv or not os.path.exists(sessions_csv):
        raise KeyError(
            "학습셋에 'situation' 이 없고 세션 CSV 도 없습니다 — "
            "아키타입 없이는 오경보율의 분모를 정의할 수 없습니다.")
    s = pd.read_csv(sessions_csv, low_memory=False,
                    usecols=["session_id", "situation"]).drop_duplicates("session_id")
    n_before = len(t)
    t = t.merge(s, on="session_id", how="left")
    assert len(t) == n_before, "조인이 행을 늘렸습니다 — session_id 중복 확인"
    miss = int(t["situation"].isna().sum())
    if miss:
        raise ValueError(f"아키타입을 못 붙인 윈도우 {miss:,}건 — "
                         "두 산출물이 같은 실행에서 나왔는지 확인하십시오")
    return t


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="out")
    ap.add_argument("--level-col", default="y_risk_level")
    a = ap.parse_args()
    df = load_with_archetype(os.path.join(a.out_dir, "train_ready.csv"),
                             os.path.join(a.out_dir, "all_sessions.csv"))
    print_report(report(df, level_col=a.level_col, order_col="window_id"))
