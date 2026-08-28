"""
세션 길이 상한 회귀 검사
=====================================================================
목적: `end_time` null 폴백이 만드는 **여러 날짜리 세션**을 고정한다.

## 무엇이 문제였나

`hiking_sessions.end_time` 은 실세션 전량이 null 이라, `db_adapter` 의
'마지막 ts' 폴백이 **상시 경로**다. 그런데 그 폴백은 신호가 며칠 끊겼다
재개돼도 하나의 세션으로 묶는다 — 세션 경계가 데이터에 없기 때문이다.

실측 (2026-08-23 db_probe3 [C2]):

    917b927c…  심박 12,946건  2026-08-12 04:10 → 2026-08-20 02:07
                                              span 11,397분 = **7.9일**

그대로 쓰면 `cumulative_min` = 11,397 이 되고 `rest_due_90min` 이 **126회**
발동한다. 누적·과부하 축이 전부 무의미해져 F1 판정이 붕괴한다.

## 처리 원칙 — 버리지 않고 자른다

세션 앞부분은 정상 산행일 가능성이 높다. 통째로 버리면 귀한 실측이 사라지고,
통째로 쓰면 판정이 깨진다. **시작 시각부터 상한까지만** 취하고 잘라냈다는
사실을 `meta["span_policy"]` 에 남긴다 — 조용한 절단 금지.

사용:  python test_session_span.py
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta

_HERE = os.path.dirname(os.path.abspath(__file__))
# db_adapter 는 features.baseline_reference 를 import 하므로 F1/ 루트가 필요하고,
# db_adapter 자체를 최상위로 잡으려면 data_adapters/ 도 필요하다 (2경로).
_F1 = os.path.abspath(os.path.join(_HERE, ".."))
_DBA = os.path.join(_F1, "data_adapters")
for _p in (_F1, _DBA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import db_adapter as D  # noqa: E402

# 실측 이상치 (db_probe3 [C2])
REAL_OUTLIER = {"session": "917b927c…", "n_hr": 12946, "span_min": 11397.0}
# 정상 대역 실측 span (같은 조사)
REAL_NORMAL_SPANS = [34.5, 52.6, 111.3, 139.5, 179.6, 201.9, 209.9, 302.1, 356.8]

_fails = []


def check(cond, label, detail=""):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    if not cond:
        _fails.append(label)


def _mk(t0, span_min, n):
    """t0 부터 span_min 에 걸쳐 n 개 표본."""
    step = span_min / max(n - 1, 1)
    return [(t0 + timedelta(minutes=i * step), 100.0) for i in range(n)]


def main():
    t0 = datetime(2026, 8, 12, 4, 10)

    print("\n[1] 상한 상수")
    check(D.SESSION_MAX_MIN == 720.0, "상한 12시간", f"{D.SESSION_MAX_MIN}분")
    check(D.SESSION_MIN_MIN == 5.0, "하한 5분", f"{D.SESSION_MIN_MIN}분")
    check(max(REAL_NORMAL_SPANS) < D.SESSION_MAX_MIN,
          "실측 정상 대역이 전부 상한 아래", f"최대 {max(REAL_NORMAL_SPANS)}분 < {D.SESSION_MAX_MIN}분")
    check(REAL_OUTLIER["span_min"] > D.SESSION_MAX_MIN,
          "실측 이상치는 상한 초과", f'{REAL_OUTLIER["span_min"]}분')

    print("\n[2] 실측 이상치 재현 — 7.9일 세션이 잘린다")
    hr = _mk(t0, REAL_OUTLIER["span_min"], REAL_OUTLIER["n_hr"])
    meta = {"start_time": t0, "end_time": hr[-1][0]}
    h, sp, st, g, m = D.apply_session_span_policy(hr, [], [], [], dict(meta))
    pol = m["span_policy"]
    check(pol["action"] == "truncated", "절단 발동", pol.get("reason", ""))
    check(len(h) < len(hr), "표본이 실제로 줄었다",
          f'{len(hr)} → {len(h)} (버림 {pol["dropped"]["hr"]})')
    span_after = (m["end_time"] - m["start_time"]).total_seconds() / 60
    check(abs(span_after - D.SESSION_MAX_MIN) < 1e-6,
          "절단 후 span = 상한", f"{span_after:.1f}분")
    check(all(x[0] <= m["end_time"] for x in h), "남은 표본이 전부 상한 이내")
    check("dropped" in pol and "cut_at" in pol, "절단 사실이 meta 에 기록됨")

    print("\n[3] 정상 세션은 건드리지 않는다")
    for span in REAL_NORMAL_SPANS:
        n = max(int(span), 2)
        s2 = _mk(t0, span, n)
        _, _, _, _, m2 = D.apply_session_span_policy(s2, [], [], [], dict(
            {"start_time": t0, "end_time": s2[-1][0]}))
        if m2["span_policy"]["action"] != "ok":
            check(False, f"정상 span {span}분 무변경", m2["span_policy"]["action"])
            break
    else:
        check(True, "실측 정상 span 9종 전부 무변경", f"{REAL_NORMAL_SPANS}")

    print("\n[4] 하한 미만은 표시만 하고 버리지 않는다")
    s3 = _mk(t0, 2.0, 3)
    h3, _, _, _, m3 = D.apply_session_span_policy(s3, [], [], [], dict(
        {"start_time": t0, "end_time": s3[-1][0]}))
    check(m3["span_policy"]["action"] == "too_short", "하한 미만 표시",
          m3["span_policy"].get("reason", ""))
    check(len(h3) == len(s3), "표본은 그대로 (버리는 판단은 호출부 몫)",
          f"{len(h3)}/{len(s3)}")

    print("\n[5] 결함 주입 — 상한이 없으면 무슨 일이 일어나는가")
    # 상한을 안 걸면 cumulative_min 이 11,397 이 되고 rest_due_90min 이 126회 발동한다.
    raw_cum = int(REAL_OUTLIER["span_min"])
    cut_cum = int(D.SESSION_MAX_MIN)
    check(raw_cum // 90 > 100, "상한 없으면 rest_due_90min 이 100회 이상 발동",
          f"{raw_cum // 90}회 (상한 적용 시 {cut_cum // 90}회)")
    check(cut_cum // 90 <= 8, "상한 적용 시 현실적 범위", f"{cut_cum // 90}회")

    print("\n[6] 시각 미확정이면 조용히 통과하지 않는다")
    _, _, _, _, m4 = D.apply_session_span_policy([], [], [], [], {"start_time": None,
                                                                   "end_time": None})
    check(m4["span_policy"]["action"] == "none", "사유를 남긴다",
          m4["span_policy"].get("reason", ""))

    print("\n" + "=" * 62)
    print(f" 결과: {'전항 PASS' if not _fails else f'{len(_fails)}건 실패 — {_fails}'}")
    print("=" * 62)
    return 1 if _fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
