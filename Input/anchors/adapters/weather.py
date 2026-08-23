# -*- coding: utf-8 -*-
"""
weather.py — 사고 시점 기상 관측으로 E2 기상 축을 정박한다 (부분 정박 + 음성 결과)

출처
  `Input/F1/data_raw/현황데이터_필수선택_정제.csv` 의 기상 컬럼.
  소방청 산악사고 원본에 **사고 발생 시점의 기상 관측이 함께 붙어 있다** —
  TA(기온) HM(습도) WS(풍속) RN(강수) SD(적설) VS(시정) WC(체감) WD(풍향)
  TD(이슬점) SS(일조) GST(돌풍). Open-Meteo 없이 쓸 수 있는 실측이다.

  A5 클러스터와 같은 파일이다. accident_cluster.py 가 22행에
  "[미결 · 별건] 기상 컬럼의 -9.0 결측 센티널이 그대로 남아 있다" 로 남겨 둔
  그 별건을 여기서 처리한다.

━━ 결론 먼저: E2 를 열지 못한다 (음성 결과) ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  **이 데이터에는 극한기상이 거의 없다.** 좌표 유효 31,526건에서
      WS  p50 2.1 · p95 4.9 · max 14.3 m/s      ← p95 가 '산들바람'
      TA  p50 19.4 · p05 ~0 · max 37.9 ℃
      RN  유효 2,028건(6.4%) — 나머지는 결측 센티널
  즉 산악사고는 **평범한 날씨에 일어난다.** e2_params 가 요구하는
  "ERA5/AWS 극한기상 분포" 를 이 파일로는 대신할 수 없다.

  사고종별 대조도 평평했다(외부 대조군 없이 위험 기울기를 잡으려는 시도):
      TA p50  실족추락 18.7 / 일반조난 18.9 / 탈진·탈수 21.0 / 조난·수색 21.2
      WS p50  1.9 ~ 2.2 (전 종별)
      HM p50  51 ~ 61
  탈진·탈수가 2.3℃ 높은 것 말고는 기상 변수가 종별을 가르지 않는다.
  → **case-only 표본이고, 그 표본 안에서도 기상 분산이 작다.**

  이 음성 결과를 기록으로 남기는 이유: 같은 시도를 반복하지 않게 하려고.
  "확인 안 함" 과 "확인했고 안 된다" 는 다르다.

━━ 그래도 정박되는 것: weather_risk_score 의 **하단** ━━━━━━━━━━━━━━━━━━━━━━

  scenario_synth._session_weather 는 base 를 0.05~0.20 으로 **발명**했다.
  근거 없는 값이었다. 그 하단을 실측으로 바꾼다 —
  "정상 산행 조건의 기상" 이 무엇인지는 이 데이터가 정확히 말해 준다.
  정점(0.78 / 0.92)은 극한기상 사례가 필요하므로 PENDING 유지.

  등급: OUTCOME_PROXY. 사고가 난 시점만 관측한 표본이므로 '정상 기상' 이 아니라
  '사고 시점 기상' 이다. 다만 위 분산 결과로 보아 사실상 산행 기상 분포에 가깝다.

━━ 센티널 처리 (여기가 함정) ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  결측은 **-9.0 과 -99.0 두 값 정확히** 만이다. 음수 전량을 버리면 안 된다 —
  TA 는 -9.0 이 9건 · -99.0 이 1건인데 **실제 영하가 1,765건**(-20.3~-0.1℃)이다.
  음수를 통째로 지우면 겨울 사고가 사라진다.

  좌표 범위 필터를 먼저 걸어야 한다. 컬럼 밀림 행이 WS=101 m/s 같은 값을 만드는데,
  accident_cluster 의 LON/LAT_RANGE 필터가 그 행을 전량 제거한다(필터 후 max 14.3).

━━ 쓰지 않는 컬럼과 사유 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  SD   유효 25건 — 표본 부족
  RN   유효 2,028건(6.4%) — 조건부 분포만 기록(비가 왔을 때 p95 5.5mm)
  VS   유효 26,508건이나 **단위 미규명**: p50 2000 · max 6453.
       10m 단위면 최대 64.5km(비현실), m 단위면 중위 시정 2km(산지치곤 낮음).
       slope 가 decidegree 였던 것과 같은 유형의 미규명이므로 쓰지 않는다.
  WC   유효 2,652건, 범위 1~97 — ℃ 가 아니다(체감온도가 97℃일 수 없다).
       지수/백분율로 보이나 규명 안 됨.
  GST  **규명 완료 — 돌풍이 아니라 풍향 코드다.** 고유값 16종이 16방위 10°단위와
       정확히 일치하고, corr(GST,WS)=0.082, 96.3% 의 행에서 GST>WS.
       (10차 검토에서 규명. 종전 주석은 "단위 미규명" 이었다 — 규명하면 이 컬럼이
        극한기상 판단을 뒤집을 가능성도 함께 사라진다.)

  ⇒ 사용: TA · HM · WS (+ TD · SS 참고). 미규명 3종은 규명 전까지 배제.

사용:
  python extract_anchor.py --source weather                # 기본 경로
  python extract_anchor.py --source weather csv=<경로>
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))          # Input/anchors
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(_HERE)),
                                "scenario_pipeline"))

from anchor_kit import Plausibility, save_anchor, summarize  # noqa: E402

NAME = "weather"
LICENSE = "소방청 산악사고 현황(공공데이터) — 재배포 조건 원출처 확인 필요"
BIAS = ("case-only: 사고가 발생한 시점만 관측된 표본. 대조군(사고 없는 시점)이 "
        "없으므로 '기상이 위험을 얼마나 올리는가' 는 산출할 수 없다. "
        "관측된 것은 '사고 시점에 어떤 기상이었나' 의 분포다.")

# 결측 센티널 — **정확히 이 두 값만.** 음수 전량 제거 금지(TA 실제 영하 1,765건).
SENTINELS = (-9.0, -99.0)

# ⚠️ [10차 검토 반영] -9.0 은 **컬럼마다 뜻이 다르다.**
#   RN(28,883) · SD(30,886) · WC(28,259) · GST(29,128) · SS(2,144) 은 도수가 압도적인
#   스파이크라 센티널이 분명하다. 그런데 TA(9) · TD(45) 는 다르다:
#     TA  -9.5→7건 · -9.0→9건 · -8.5→2건 · (-10,-9) 구간 평균 4.9건/bin — 스파이크 없음
#     TD  -9.0→45건 vs -9.5→44 · -8.5→32 · -7.0→45 — 국소 평균과 정확히 같음
#   행 내부 정합성도 실측을 지지한다. 예: TA=-9.0 · TD=-26.8 · HM=22 는 T=-9℃,
#   Td=-26.8℃ 의 상대습도 22% 와 정확히 맞는다. 9건 전량이 1~2월이다.
#   ⇒ TA·TD 의 -9.0 은 **진짜 영하 관측**이다. 센티널로 지우면 겨울 냉측 꼬리를
#     잘라 TA_p05 와 겨울 조건부가 편향된다(54행 · 0.17% — 작지만 방향이 있다).
#   그래서 두 컬럼은 -9.0 을 살리고 -99.0 만 제거하며, **행 내부 정합성 검사**로
#   판별한다(TA·TD·HM 이 서로 맞으면 실측).
PHYSICAL_MINUS9 = ("TA", "TD")   # -9.0 이 물리적으로 가능한 컬럼
SENTINEL_HARD = (-99.0,)          # 어느 컬럼에서도 결측

# 기상청 강풍주의보 기준. 정규화 분모이자 '극한기상' 판정 기준선.
WX_ADVISORY_MS = 14.0

# 사용 컬럼 → (표기, 단위). 미규명 3종(VS·WC·GST)과 표본부족(SD)은 제외.
USE = {
    "TA": ("기온", "degC"),
    "HM": ("습도", "pct"),
    "WS": ("풍속", "m/s"),
    "TD": ("이슬점", "degC"),
    "SS": ("일조", "ratio"),
}
CONDITIONAL = {"RN": ("강수", "mm")}          # 유효율 낮음 — 조건부만
EXCLUDED = {
    "SD": "유효 25건 — 표본 부족",
    "VS": "단위 미규명 (p50 2000 · max 6453 — 10m 단위면 64.5km 비현실)",
    "WC": "단위 미규명 (범위 1~97 — ℃ 아님)",
    "GST": ("**풍향 코드로 규명됨** — 고유값 16종 {2,5,7,9,11,14,16,18,20,23,25,"
            "27,29,32,34,36} 이 16방위 10°단위와 정확히 일치, corr(GST,WS)=0.082, "
            "96.3% 의 행에서 GST>WS. 돌풍 속도가 아니다 → 위험 크기로 쓸 수 없다"),
    "WD": "방향은 위험 크기가 아니다 — 정박 대상 아님",
}


def _default_csv():
    return os.path.join(os.path.dirname(os.path.dirname(_HERE)),
                        "F1", "data_raw", "현황데이터_필수선택_정제.csv")


def load(csv_path=None):
    """좌표 범위 필터 + 센티널 → NaN. accident_cluster 와 같은 모집단을 쓴다."""
    import accident_cluster as AC          # 범위 상수를 복제하지 않고 가져온다
    path = csv_path or _default_csv()
    df = pd.read_csv(path, encoding="utf-8-sig", dtype=str,
                     keep_default_na=False, low_memory=False)
    n_all = len(df)
    num = lambda c: pd.to_numeric(df[c].astype(str).str.strip(), errors="coerce")
    lon, lat = num("x_4326"), num("y_4326")
    keep = lon.between(*AC.LON_RANGE) & lat.between(*AC.LAT_RANGE)
    out = pd.DataFrame({
        "label": df["사고원인코드명_사고종별"].astype(str).str.strip()[keep],
        "month": num("신고월")[keep],
    })
    sentinel_counts, rescued = {}, {}
    for c in list(USE) + list(CONDITIONAL):
        v = num(c)[keep]
        if c in PHYSICAL_MINUS9:
            # -9.0 은 살리고 -99.0 만 결측 처리한다(위 주석의 근거).
            sentinel_counts[c] = int(v.isin(SENTINEL_HARD).sum())
            rescued[c] = int((v == -9.0).sum())
            out[c] = v.mask(v.isin(SENTINEL_HARD))
        else:
            sentinel_counts[c] = int(v.isin(SENTINELS).sum())
            out[c] = v.mask(v.isin(SENTINELS))
    out.attrs["n_all"] = n_all
    out.attrs["n_kr"] = int(keep.sum())
    out.attrs["sentinels"] = sentinel_counts
    out.attrs["rescued_minus9"] = rescued
    # 겨울 사고가 살아 있는지 — 음수 전량 제거 사고의 회귀 감시
    ta = out["TA"]
    out.attrs["ta_real_negative"] = int((ta < 0).sum())
    return out.reset_index(drop=True)


def _season(m):
    if m in (12, 1, 2):
        return "winter"
    if m in (3, 4, 5):
        return "spring"
    if m in (6, 7, 8):
        return "summer"
    if m in (9, 10, 11):
        return "autumn"
    return None


def build(paths: dict, out_dir: str):
    df = load(paths.get("csv"))
    n = len(df)
    rows = []
    for c, (ko, unit) in USE.items():
        rows += summarize(df, dataset="fire_agency_mountain_accident_weather",
                          variable=f"{c}_{ko}", value_col=c, unit=unit,
                          layer="OUTCOME_PROXY", license=LICENSE)
    # 계절 조건부 — 겨울이 실제로 추운지 보여 센티널 처리가 옳음을 입증한다
    df = df.copy()
    df["season"] = df["month"].map(lambda m: _season(m) if pd.notna(m) else None)
    for c in ("TA", "WS"):
        rows += summarize(df.dropna(subset=["season"]),
                          dataset="fire_agency_mountain_accident_weather",
                          variable=f"{c}_{USE[c][0]}", value_col=c,
                          condition_key="season", condition_col="season",
                          unit=USE[c][1], layer="OUTCOME_PROXY", license=LICENSE)
    for c, (ko, unit) in CONDITIONAL.items():
        rows += summarize(df, dataset="fire_agency_mountain_accident_weather",
                          variable=f"{c}_{ko}_조건부", value_col=c, unit=unit,
                          layer="OUTCOME_PROXY", license=LICENSE)

    q = lambda c, p: float(df[c].quantile(p))
    baseline = {
        "WS_p50": round(q("WS", .50), 2), "WS_p95": round(q("WS", .95), 2),
        "WS_p99": round(q("WS", .99), 2), "WS_max": round(float(df.WS.max()), 2),
        "TA_p05": round(q("TA", .05), 2), "TA_p50": round(q("TA", .50), 2),
        "TA_p95": round(q("TA", .95), 2),
        "HM_p50": round(q("HM", .50), 2), "HM_p95": round(q("HM", .95), 2),
        "RN_p95_conditional": round(q("RN", .95), 2),
        "RN_valid_ratio": round(float(df.RN.notna().mean()), 4),
    }
    win = df[df.season == "winter"]["TA"]
    summ = df[df.season == "summer"]["TA"]

    p = Plausibility(f"{NAME} (사고 시점 기상)")
    p.check("좌표 범위 필터 후 모집단 = accident_cluster 와 동일",
            df.attrs["n_kr"] == 31526, f"{df.attrs['n_kr']}건")
    p.check("센티널 제거 후에도 실제 영하가 남아 있다 (음수 전량 제거 사고 방지)",
            df.attrs["ta_real_negative"] > 1000,
            f"TA < 0 인 실측 {df.attrs['ta_real_negative']}건")
    p.check("컬럼 밀림 행 제거로 풍속이 물리 범위",
            float(df.WS.max()) <= 40.0,
            f"WS max {df.WS.max():.1f} m/s (필터 전 101.0)")
    p.check("겨울이 여름보다 춥다 (계절 조건부가 물리와 맞다)",
            float(win.median()) < float(summ.median()) - 10.0,
            f"겨울 중위 {win.median():.1f}℃ < 여름 {summ.median():.1f}℃")
    p.check("습도가 백분율 범위", 0 <= float(df.HM.min()) and float(df.HM.max()) <= 100,
            f"{df.HM.min():.0f}~{df.HM.max():.0f}%")
    # 음성 결과 자체를 검산으로 남긴다 — 극한기상이 없다는 사실을 산출물에 못 박는다
    # 강풍주의보 기준은 14.0 m/s (WX_ADVISORY_MS). 최대값 14.3 은 한 관측이 기준에
    # 닿는다는 뜻이므로 "도달 불가" 가 아니라 "p99 도 못 미친다" 로 말해야 정확하다.
    p.check("⚠️ 극한기상 부재 확인 — E2 정점은 이 데이터로 정박 불가",
            float(q("WS", .99)) < WX_ADVISORY_MS,
            f"WS p95 {q('WS', .95):.1f} · p99 {q('WS', .99):.1f} m/s < 강풍주의보 "
            f"{WX_ADVISORY_MS:g} m/s (최대 {df.WS.max():.1f} 로 단 1건만 기준에 닿는다)")

    anchor = {
        "anchor_origin": ("OUTCOME_PROXY:소방청 산악사고 31,526건의 사고 시점 기상 관측 "
                          "(TA·HM·WS·TD·SS). 하단(정상 기상)만 정박 — 극한기상 부재로 "
                          "정점은 PENDING"),
        "n": int(df.attrs["n_kr"]),
        "usable": {c: f"{ko} [{u}]" for c, (ko, u) in USE.items()},
        "conditional": {c: f"{ko} [{u}] 유효율 {baseline['RN_valid_ratio']:.1%}"
                        for c, (ko, u) in CONDITIONAL.items()},
        "excluded": EXCLUDED,
        "sentinels_removed": df.attrs["sentinels"],
        "baseline": baseline,
        "negative_result": {
            "extreme_weather_absent": (
                f"WS p95 {baseline['WS_p95']} m/s · p99 {baseline['WS_p99']} · "
                f"max {baseline['WS_max']}. 기상청 강풍주의보 기준 14 m/s 에 "
                "p99 도 못 미친다. 산악사고는 평범한 날씨에 일어난다."),
            "no_type_gradient": (
                "사고종별 TA p50 18.7~21.2℃ · WS p50 1.9~2.2 m/s — 기상 변수가 "
                "종별을 가르지 않는다. case-only 표본 안에서 위험 기울기를 "
                "추출하려는 시도는 실패했다."),
            "implication": ("E2 의 weather_risk_score 정점(0.78/0.92)과 "
                            "WX_RISK_THRESHOLD 는 여전히 ERA5/AWS 극한기상 사례가 "
                            "필요하다. 하단(base)만 이 데이터로 교체할 수 있다."),
        },
    }
    p.report()
    keep_cols = ["label", "month", "season"] + list(USE) + list(CONDITIONAL)
    save_anchor(NAME, out_dir, summary_rows=rows,
                samples=df[keep_cols], anchor=anchor, plaus=p,
                notes={"layer": "OUTCOME_PROXY", "license": LICENSE, "bias": BIAS})
    # 레지스트리 규격: passed · n · clusters. 기상은 군집 개념이 없어 0.
    return {"passed": p.passed, "n": int(df.attrs["n_kr"]), "clusters": 0,
            "anchor": anchor}


def selftest():
    """실파일로 경로를 확인한다(합성 픽스처로는 센티널 함정이 재현되지 않는다)."""
    path = _default_csv()
    if not os.path.exists(path):
        print(f"  원천 없음 — 생략: {path}")
        return True
    df = load(path)
    print(f"  좌표 유효 {df.attrs['n_kr']}행 / 파일 전체 {df.attrs['n_all']}행")
    print(f"  센티널 제거: " + " · ".join(
        f"{k} {v}" for k, v in df.attrs["sentinels"].items()))
    print(f"  TA 실제 영하 {df.attrs['ta_real_negative']}건 보존 "
          f"(음수 전량 제거하면 여기가 0 이 된다)")
    print(f"  WS max {df.WS.max():.1f} m/s · TA p50 {df.TA.median():.1f}℃ · "
          f"HM p50 {df.HM.median():.0f}%")
    ok = df.attrs["ta_real_negative"] > 1000 and float(df.WS.max()) <= 40.0
    print(f"  → {'통과' if ok else '실패'}")
    return ok
