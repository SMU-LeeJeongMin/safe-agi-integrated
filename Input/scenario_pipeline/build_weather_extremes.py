# -*- coding: utf-8 -*-
"""
build_weather_extremes.py — 극한기상 실사례 (E2 정점 PLACEHOLDER 해소)
=====================================================================
E2 의 정점(peak)은 여태 근거가 없었다.

    peak = 0.92 if name == "weather_critical" else 0.78     # 발명값

왜 그랬는가 — **우리가 가진 데이터에 극한기상이 없었다.**
소방청 산악사고 31,526건의 동반 관측은 WS p99 가 6.6 m/s 다(강풍주의보 14 m/s
의 절반도 안 된다). 그 데이터로는 "위험한 날씨" 를 정박할 수 없었다.
그래서 하단(WX_BASE_RANGE)만 실측이고 정점은 PLACEHOLDER 였다.

기상청 ASOS 일자료는 **관측 그 자체**다. 그리고 우리가 쓰는 특보 기준
(e2_params.KMA_THRESHOLDS)의 네 요소가 그대로 들어 있다.

    maxWs / maxInsWs  최대(순간)풍속   → 강풍  14 / 21 m/s
    hr1MaxRn          1시간 최다강수량 → 호우  20 / 30 mm/h
    minTa             최저기온         → 한파  -12 / -15 ℃
    maxTa             최고기온         → 폭염   33 / 35 ℃

⚠️ 인증키는 **환경변수에서 읽는다.** 코드·저장소에 넣지 않는다.
   프로젝트 루트 .env 에 다음 한 줄을 두십시오(.env 는 gitignore 대상).

       KMA_SERVICE_KEY=...

   ⚠️ 키가 대화·문서에 노출됐다면 재발급하십시오.

사용:
  python build_weather_extremes.py --station 108 --years 10
  python build_weather_extremes.py --station 108 --years 3 --dry-run
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

DATA_DIR = os.path.join(_HERE, "data")
BASE_URL = "http://apis.data.go.kr/1360000/AsosDalyInfoService/getWthrDataList"

# 지점 — 기본값 108(서울). 북한산 인접 관측소다.
DEFAULT_STATION = 108
# 특보 요소 ↔ ASOS 필드. **방향**은 e2_params.KMA_THRESHOLDS 가 정한다.
FIELD_MAP = {
    "wind_ms": "maxWs",          # 최대 풍속        → 강풍 14/21
    "wind_inst_ms": "maxInsWs",  # 최대 순간풍속    → 강풍 20/26 (OR 조건)
    "rain_mm_h": "hr1MaxRn",   # 1시간 최다강수량
    "temp_low_c": "minTa",     # 최저기온
    "temp_high_c": "maxTa",    # 최고기온
}


ENV_VAR = "KMA_SERVICE_KEY"


def _env_candidates():
    """.env 후보 경로 — 스크립트 폴더부터 저장소 루트까지 올라간다."""
    out, d = [], _HERE
    for _ in range(4):
        out.append(os.path.join(d, ".env"))
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    return out


def _read_env_file(path):
    """.env 를 직접 읽는다. python-dotenv 유무·탐색 규칙에 기대지 않는다.

    ⚠️ BOM 과 따옴표를 벗긴다. 메모장이 UTF-8 BOM 을 붙이면 첫 키 이름이
       '\ufeffKMA_SERVICE_KEY' 가 되어 조용히 안 잡힌다."""
    try:
        txt = open(path, encoding="utf-8-sig").read()
    except Exception:
        return None
    for line in txt.splitlines():
        # ⚠️ 줄 단위로도 BOM·제로폭 문자를 벗긴다. utf-8-sig 는 **파일 맨 앞**
        #    하나만 벗기는데, 복붙으로 줄 중간에 들어오는 경우가 실제로 있다.
        #    그러면 키 이름이 '\ufeffKMA_SERVICE_KEY' 가 되어 조용히 안 잡힌다.
        line = line.strip().lstrip("\ufeff\u200b")
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip().lstrip("\ufeff\u200b") == ENV_VAR:
            return v.strip().strip('"').strip("'")
    return None


def _key():
    """인증키. **못 찾으면 어디를 봤는지 말한다** — 조용히 죽지 않는다."""
    k = os.environ.get(ENV_VAR)
    if k:
        return k
    cands = _env_candidates()
    for p in cands:
        v = _read_env_file(p)
        if v:
            return v
    # 여기까지 왔으면 실패다. **무엇을 확인했는지 그대로 보여준다.**
    lines = [f"{ENV_VAR} 를 찾지 못했습니다.", "", "확인한 곳:"]
    for p in cands:
        if not os.path.exists(p):
            lines.append(f"  ✗ {p}  (파일 없음)")
        else:
            keys = []
            try:
                for ln in open(p, encoding="utf-8-sig").read().splitlines():
                    if "=" in ln and not ln.strip().startswith("#"):
                        keys.append(ln.split("=", 1)[0].strip())
            except Exception as e:
                lines.append(f"  ✗ {p}  (읽기 실패: {e})")
                continue
            lines.append(f"  ○ {p}  (있음 · 키 {len(keys)}개: {', '.join(keys[:6])}"
                         + (" …" if len(keys) > 6 else "") + ")")
    # 메모장이 .env.txt 로 저장하는 흔한 함정
    stray = [f for f in os.listdir(_HERE)
             if f.lower().startswith(".env") and f.lower() != ".env"]
    if stray:
        lines += ["", f"⚠️ 비슷한 이름의 파일이 있습니다: {stray}",
                  "   메모장은 기본으로 .txt 를 붙입니다 — 저장할 때 파일 형식을"
                  " '모든 파일' 로 두고 이름을 \".env\" 로 하십시오."]
    lines += ["", "넣는 법: 위 '있음' 표시된 .env 맨 아래에 한 줄",
              f"  {ENV_VAR}=발급받은키",
              "⚠️ 키를 명령줄에 적지 마십시오(셸 이력에 남습니다)."]
    raise SystemExit("\n".join(lines))


def fetch_year(key, station, y0101, y1231, pause=0.3):
    """한 해치 일자료. 페이지를 끝까지 받는다."""
    import urllib.parse
    import urllib.request
    rows, page = [], 1
    while True:
        q = {
            "serviceKey": urllib.parse.unquote(key),   # 이미 인코딩된 키도 허용
            "numOfRows": 999, "pageNo": page, "dataType": "JSON",
            "dataCd": "ASOS", "dateCd": "DAY",
            "startDt": y0101, "endDt": y1231, "stnIds": str(station),
        }
        url = BASE_URL + "?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)
        with urllib.request.urlopen(url, timeout=30) as r:
            body = json.loads(r.read().decode("utf-8"))
        resp = (body.get("response") or {})
        head = (resp.get("header") or {})
        if str(head.get("resultCode")) not in ("00", "0"):
            raise SystemExit(f"API 오류 {head.get('resultCode')}: {head.get('resultMsg')}\n"
                             "  (키 미승인·일일 한도 초과가 흔한 원인입니다)")
        items = (((resp.get("body") or {}).get("items") or {}).get("item")) or []
        rows.extend(items)
        total = int((resp.get("body") or {}).get("totalCount") or 0)
        if len(rows) >= total or not items:
            break
        page += 1
        time.sleep(pause)
    return rows


def summarize(rows, n_days=None):
    import e2_params as E2P
    import numpy as np
    out = {}
    for key_name, field in FIELD_MAP.items():
        vals = []
        for r in rows:
            v = str(r.get(field, "")).strip()
            if v in ("", "-", "None"):
                continue
            try:
                vals.append(float(v))
            except ValueError:
                continue
        if not vals:
            out[key_name] = {"n": 0}
            continue
        a = np.array(vals, float)
        ent = {"n": int(a.size),
               "p50": round(float(np.percentile(a, 50)), 2),
               "p90": round(float(np.percentile(a, 90)), 2),
               "p99": round(float(np.percentile(a, 99)), 2),
               "min": round(float(a.min()), 2), "max": round(float(a.max()), 2)}
        th = E2P.KMA_THRESHOLDS.get(key_name)
        if th:
            adv, warn, direction = th
            hit = (a >= adv) if direction > 0 else (a <= adv)
            hit_w = (a >= warn) if direction > 0 else (a <= warn)
            ent["advisory_days"] = int(hit.sum())
            ent["warning_days"] = int(hit_w.sum())
            # ⚠️ 분모는 **관측일 전체**다. 강수는 비 온 날만 값이 있어(1,096일 중
            #    307일) 유효값 수로 나누면 "26일/307일 = 8.5%" 라는 과대 비율이
            #    나온다. 우리가 알고 싶은 것은 '산행일 중 며칠이 특보인가' 다.
            denom = int(n_days or a.size)
            ent["advisory_ratio"] = round(float(hit.sum()) / max(denom, 1), 5)
            ent["warning_ratio"] = round(float(hit_w.sum()) / max(denom, 1), 5)
            ent["ratio_denominator"] = denom
            ent["n_valid"] = int(a.size)
            # 관측 극한을 특보 기준 함수에 넣어 얻는 위험도 — 정점의 정박점
            edge = float(a.max()) if direction > 0 else float(a.min())
            ent["risk_at_observed_edge"] = round(
                float(E2P.kma_element_risk(edge, adv, warn, direction)), 4)
            ent["risk_at_p99"] = round(float(E2P.kma_element_risk(
                float(np.percentile(a, 99 if direction > 0 else 1)),
                adv, warn, direction)), 4)
        out[key_name] = ent
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--station", type=int, default=DEFAULT_STATION)
    ap.add_argument("--years", type=int, default=10)
    ap.add_argument("--out", default=DATA_DIR)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    key = _key()
    this_year = _dt.date.today().year
    rows = []
    for y in range(this_year - a.years, this_year):
        print(f"  {y} …", end="", flush=True)
        got = fetch_year(key, a.station, f"{y}0101", f"{y}1231")
        rows.extend(got)
        print(f" {len(got):,}일")
    print(f"총 {len(rows):,}일 (지점 {a.station})")
    if not rows:
        raise SystemExit("자료가 비었습니다 — 지점번호·기간·키를 확인하십시오.")

    summ = summarize(rows, n_days=len(rows))
    print("\n요소별 관측 분포와 특보 초과")
    for k, v in summ.items():
        if not v.get("n"):
            print(f"  {k:<14} 자료 없음")
            continue
        line = (f"  {k:<14} n={v['n']:<6,} p50 {v['p50']:>7} · p99 {v['p99']:>7} "
                f"· 극값 {v['max'] if k != 'temp_low_c' else v['min']:>7}")
        if "advisory_days" in v:
            line += (f" | 주의보 {v['advisory_days']:>4}일 · 경보 {v['warning_days']:>3}일"
                     f" · 극값 위험도 {v['risk_at_observed_edge']}")
        print(line)

    obj = {"station": a.station, "years": a.years, "n_days": len(rows),
           "elements": summ, "field_map": FIELD_MAP,
           "anchor_origin": (f"MEASURED:기상청 ASOS 일자료 지점 {a.station} "
                             f"{a.years}년 {len(rows):,}일 관측"),
           "note": ("정점(peak)의 정박점이다. 종전에는 소방청 사고 동반 관측에 "
                    "극한기상이 없어(WS p99 6.6 m/s) 정점을 발명값으로 두었다.")}
    if a.dry_run:
        print("\n  (dry-run — 파일을 쓰지 않습니다)")
        return
    os.makedirs(a.out, exist_ok=True)
    p = os.path.join(a.out, "weather_extremes.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    print(f"\nwrote {p}")


if __name__ == "__main__":
    main()
