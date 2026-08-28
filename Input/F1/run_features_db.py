"""
실 DB 기반 feature 러너 (Phase 2)
==================================
run_features.py(삼성헬스 zip 데모)를 실 DB read 기반으로 교체.

경로: safe_db read → db_adapter(표준 중간형식) → build_from_series(20컬럼) → CSV

라이브 무변경: read-only 엔진만 사용, DB에 아무것도 쓰지 않음.
services/result.py 교체(Phase 3)는 이 러너가 아니라 서버 측에서 build_from_series를
동일 경로로 호출하는 방식 — 여기서는 검증·CSV 재생성까지만.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd

from features.schema import COLUMNS, PERSONA, validate_columns
from features.build_features import build_from_series
from data_adapters.db_adapter import (make_engine, load_session,
                                       resolve_baseline, resolve_profile)
from data_adapters.weather import OpenMeteoArchiveProvider, StatVirtualWeatherProvider
from data_adapters.accident import accident_prior_summer

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs")
os.makedirs(OUT, exist_ok=True)


def run(engine, session_id, *, heatwave_date="2023-08-04", weather_hour=14,
        use_session_time=False):
    """세션 하나 → F1 피처 행 + 진단 리포트.

    use_session_time: True 면 **그 세션의 실제 날짜·시각**으로 기상을 조회한다.

      기본값 False 는 데모 경로다 — 폭염 서사를 보이려고 2023-08-04 14시를 고정
      주입한다. 실측 세션에 그대로 쓰면 **2026년 산행에 2023년 폭염 기상이 붙는다.**
      실측 확인(2026-08-23): heat_index 중위 35.6℃ 가 주입돼 env 항이 0.58 로
      올라갔고, F1 분단위 rep 분포가 정상 32% / 주의 55% 로 밀렸다.
      이 축을 중립화하면 정상 41.7% 로 돌아온다(민감도 분석).

      실서비스·실데이터 경로는 반드시 True 를 쓴다.
    """
    hr, spo2, step, gps, meta = load_session(engine, session_id)

    # 환경 보정: 폭염일 실측 API → 실패 시 통계가상 폴백 (기존과 동일)
    anchor_lat = gps[0][1] if gps else 37.4212
    anchor_lon = gps[0][2] if gps else 127.0421
    acc = accident_prior_summer()
    # 기상 조회 시각 — 실측 경로는 그 세션의 실제 날짜·시각을 쓴다.
    if use_session_time and meta.get("start_time") is not None:
        _t = meta["start_time"]
        wx_date, wx_hour = _t.strftime("%Y-%m-%d"), _t.hour
        _require_hot = False        # 실제 날씨를 그대로 받는다(고온 강제 금지)
    else:
        wx_date, wx_hour = heatwave_date, weather_hour
        _require_hot = True         # 데모: 폭염 서사가 아니면 폴백
    try:
        wx = OpenMeteoArchiveProvider(date=wx_date, hour=wx_hour)\
            .get_weather(anchor_lat, anchor_lon)
        if wx.get("temperature") is None:
            raise RuntimeError("기온 없음, 폴백")
        if _require_hot and wx["temperature"] < 26:
            raise RuntimeError("고온 아님, 폴백")
    except Exception:
        from datetime import datetime
        wx = StatVirtualWeatherProvider().get_weather(
            anchor_lat, anchor_lon, meta["start_time"])

    bl = resolve_baseline(meta)
    age_group, gender = resolve_profile(meta)

    rows = build_from_series(
        session_id, hr, spo2, step, gps,
        hr_rest=bl["resting_hr"], hr_std=bl["hr_std"], max_hr=bl["max_hr"],
        is_fallback=bl["is_fallback"],
        heat_index=wx["heat_index"], accident_prior=acc["prior"],
        age_group=age_group, gender=gender)

    report = {
        "session_id": session_id,
        "signal_counts": {"hr": len(hr), "spo2": len(spo2),
                          "step": len(step), "gps": len(gps)},
        "session_start": str(meta["start_time"]),
        "session_end_resolved": str(meta.get("end_time")),
        "baseline_source": bl["source"],
        "baseline": {"hr_rest": bl["resting_hr"], "hr_std": bl["hr_std"],
                     "max_hr": bl["max_hr"], "is_fallback": bl["is_fallback"]},
        "profile": {"age_group": age_group, "gender": gender},
        "weather": wx,
        "weather_query": {"date": wx_date, "hour": wx_hour,
                          "mode": "session_time" if use_session_time else "demo_heatwave"},
        "accident_prior": acc["prior"],
        "n_feature_rows": len(rows),
    }
    return rows, report


if __name__ == "__main__":
    from data_adapters.db_adapter import make_engine
    import json
    eng = make_engine()
    SESSION_ID = "97d67527cd4562da24c276c5e571cfc1"
    rows, report = run(eng, SESSION_ID)
    df = pd.DataFrame(rows, columns=COLUMNS)
    validate_columns(df)
    path = os.path.join(OUT, "fatigue_minute_features_db.csv")
    df.to_csv(path, index=False)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    print(f"\n생성: {len(df)}행 × {len(df.columns)}컬럼 → {path}")
