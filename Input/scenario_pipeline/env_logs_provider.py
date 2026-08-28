# -*- coding: utf-8 -*-
"""
env_logs_provider.py — environment_logs 기상 공급자 + 낙뢰 이중 입력 정규화
============================================================================
재계획 Phase 6-2 / 6-4 대응.

## 왜 필요한가

E2 기상 신호의 입력 경로가 둘로 갈린다.

  ① Open-Meteo / KMA API   → `weather_code` (WMO 정수). 95·96·99 = 뇌우
  ② `environment_logs`     → `lightning_detected` (boolean)

`weather.py` 의 기존 공급자들은 ①만 처리한다. `environment_logs` 가 적재되면
②가 들어오는데, boolean 을 WMO 코드 자리에 그대로 넣으면 `code in (95,96,99)`
가 `True in (95,96,99)` → False 가 되어 **낙뢰가 조용히 무시된다.**
E2 낙뢰는 하드룰(무조건 하산 권고)이므로 이 무동작은 false negative 다.

그래서 두 입력을 하나의 `lightning_flag` 로 정규화하는 계층을 둔다.

## 낙뢰 판정 우선순위

`lightning_detected` boolean 이 명시적으로 주어지면 그것을 신뢰한다. 없을 때만
`weather_code` 로 유도한다. 관측값이 추론값보다 우선이라는 일반 원칙이다.

## 배치 확인 (Phase 6-4)

`scenario_spec.py` 의 E2 `required_dynamic` 에 `lightning_flag` 가 들어 있고
하드룰이 `lightning_flag__max` 를 참조한다. 확인 완료 — context 로 분류돼
조용히 무동작하는 9차 F3 결함 ①과 같은 문제는 없다.

`풍속` 컬럼이 `environment_logs` 에 없는 것이 유일한 부족분이다.
`weather_risk_score` 가 기온 급강하율·강수·풍속 결합이므로, 풍속이 없으면
해당 축은 결측으로 표기하고 나머지 축으로만 산출한다 — 0 으로 채우면
"바람이 없다"로 읽혀 위험을 과소평가한다.
"""
from __future__ import annotations

# WMO weather_code 뇌우 대역. 95=뇌우, 96=약한 우박 동반, 99=강한 우박 동반.
WMO_THUNDER_CODES = (95, 96, 99)

# environment_logs 결측 센티널. 사고 CSV 와 같은 규약(-9.0)을 쓸 가능성이 있어
# 함께 처리한다. 기온 음수는 실제 영하일 수 있으므로 -9.0 만 골라낸다.
MISSING_SENTINEL = -9.0


def _is_missing(v) -> bool:
    """결측 판정. None / 문자열 결측 / NaN / -9.0 센티널."""
    if v is None:
        return True
    if isinstance(v, str):
        return v.strip().lower() in {"", "null", "none", "nan", "na"}
    try:
        f = float(v)
    except (TypeError, ValueError):
        return True
    if f != f:                      # NaN
        return True
    return f == MISSING_SENTINEL


def _as_bool(v):
    """boolean 계열 정규화. 판정 불가면 None(결측)."""
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        if v != v:                  # NaN
            return None
        if float(v) == MISSING_SENTINEL:
            return None
        return bool(v)
    s = str(v).strip().lower()
    if s in {"true", "t", "1", "y", "yes"}:
        return True
    if s in {"false", "f", "0", "n", "no"}:
        return False
    return None


def lightning_flag(weather_code=None, lightning_detected=None):
    """낙뢰 플래그를 두 입력에서 정규화. 반환 1.0 / 0.0 / None(결측).

    우선순위: 관측 boolean > WMO 코드 추론.

    둘 다 결측이면 None 을 낸다. 0.0 으로 대체하지 않는 이유는 '낙뢰 없음'과
    '기상 미측정'이 구분되어야 하기 때문이다. 하드룰이 __max 를 보므로,
    결측을 0 으로 채우면 미측정 구간이 안전 구간으로 읽힌다.
    """
    obs = _as_bool(lightning_detected)
    if obs is not None:
        return 1.0 if obs else 0.0
    if not _is_missing(weather_code):
        try:
            return 1.0 if int(float(weather_code)) in WMO_THUNDER_CODES else 0.0
        except (TypeError, ValueError):
            pass
    return None


def normalize_weather(raw: dict) -> dict:
    """공급자 응답 → E2 신호 입력 규격.

    풍속 부재를 명시적으로 표기한다. `wind_speed` 가 없으면 결측으로 남기고
    `wind_available=False` 를 세워, weather_risk_score 산출 시 해당 축을
    제외할 수 있게 한다.
    """
    get = raw.get
    temp = get("temperature")
    hum = get("humidity")
    wind = get("wind_speed")
    precip = get("precipitation_mm")

    out = {
        "temperature": None if _is_missing(temp) else float(temp),
        "humidity": None if _is_missing(hum) else float(hum),
        "wind_speed": None if _is_missing(wind) else float(wind),
        "precipitation_mm": None if _is_missing(precip) else float(precip),
        "lightning_flag": lightning_flag(get("weather_code"),
                                         get("lightning_detected")),
        "source": get("source"),
        "observed_at": get("observed_at") or get("recorded_at"),
    }
    out["wind_available"] = out["wind_speed"] is not None
    return out


class EnvironmentLogsProvider:
    """`environment_logs` 행을 기상 공급자 인터페이스로 감싼다.

    적재 전에는 행이 0개이므로 `get_weather` 가 None 을 낸다. 호출부는 None 을
    받으면 폴백 공급자로 넘어가야 한다 — 조용히 0 을 만들지 않는다.

    rows: [{session_id, recorded_at, temperature, humidity,
            precipitation_mm, lightning_detected, cellular_signal, env}, ...]
    env 필터는 호출부 책임이다(real / synthetic 구분).
    """

    def __init__(self, rows=None):
        self.rows = list(rows or [])

    def get_weather(self, lat=None, lon=None, when=None, session_id=None):
        """세션·시각으로 가장 가까운 관측을 찾는다. 없으면 None."""
        cands = self.rows
        if session_id is not None:
            cands = [r for r in cands if r.get("session_id") == session_id]
        if not cands:
            return None
        if when is None:
            row = cands[0]
        else:
            def gap(r):
                t = r.get("recorded_at")
                try:
                    return abs((t - when).total_seconds())
                except (TypeError, AttributeError):
                    return float("inf")
            row = min(cands, key=gap)
        out = normalize_weather(dict(row))
        out["source"] = out["source"] or "environment_logs"
        return out

    def available(self) -> bool:
        """적재 여부. False 면 E2 신호를 방출하지 않는다."""
        return bool(self.rows)
