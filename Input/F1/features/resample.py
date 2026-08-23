"""
실측 집계 엔진 (계층 1)
========================
원천 시계열 → 1분 feature. 실서비스/데모 공용 경로.
우회 없이 실제 집계·보간·GPS속도·UTC변환 수행.
"""
from datetime import datetime, timedelta, timezone
import math
import os

KST = timezone(timedelta(hours=9))
UTC = timezone.utc

# ── 원천 timestamp 시간대 ─────────────────────────────────────────
# safe_db 는 timestamp without time zone 이라 저장 형태만으로는 판별되지 않는다.
# env='real' 기준 시(hour) 분포로 역판정했다 — 산행이 주간 활동이라는 사실을 이용해
# 겹치지 않는 두 대역(09~17 = KST 주간 / 00~08 = 그것을 UTC 로 적재한 경우)을 비교.
#
#   heart_rate_intervals.start_time   n=44,118    09~17시  2.2%   00~08시 81.5%  ← 결정적
#   hiking_sessions.start_time        n=45,983    09~17시 21.9%   00~08시 40.3%
#   session_gps_tracks.ts             n=89.4M     09~17시 10.5%   00~08시 46.3%
#
# 산행 심박이 새벽 0~8시에 81.5% 몰릴 수 없고, +9시간 하면 09~17시가 되어 정상
# 산행 시간대가 된다. 세 축 모두 판정 방향이 일치한다. → **원천은 UTC**.
#
# 종전 코드는 naive 를 KST 로 단정했고(그것도 틀린 쪽으로), 결과적으로 모든 시각이
# 9시간 앞당겨 해석됐다. 파급은 시각에 걸리는 축에 한정된다 —
#   F3 min_to_sunset · A2 박명 판정 · E2 기상 시각  (F1·F2·F4 는 무영향)
# 합성 세션은 clock_min 을 자체 생성하므로 이 버그를 타지 않았고, 실측을 붙이는
# 순간 터지는 구조였다.
#
# 백엔드 확인 회신이 오면 SAFE_TS_TZ 값만 바꾼다. 코드 경로는 그대로 둔다.
SAFE_TS_TZ = os.environ.get("SAFE_TS_TZ", "utc").strip().lower()   # "utc"(확정) | "kst"(롤백)
_SRC_TZ = {"utc": UTC, "kst": KST}
if SAFE_TS_TZ not in _SRC_TZ:
    raise ValueError(f"SAFE_TS_TZ 는 {tuple(_SRC_TZ)} 중 하나여야 합니다: {SAFE_TS_TZ!r}")
SOURCE_TZ = _SRC_TZ[SAFE_TS_TZ]


def to_utc(dt):
    """naive datetime → UTC aware. naive 는 SOURCE_TZ 로 해석한다(기본 UTC).

    tz-aware 입력은 그대로 변환한다 — stg_dto2_raw 처럼 timestamptz 컬럼이
    섞여 있으므로(적재 규약이 두 개) aware 를 재해석하면 안 된다.
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=SOURCE_TZ)
    return dt.astimezone(UTC)


def haversine_m(lat1, lon1, lat2, lon2):
    R = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1); dl = math.radians(lon2 - lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * R * math.asin(math.sqrt(a))


def _floor_min(dt):
    """분 단위 내림 (초 절삭)."""
    return dt.replace(second=0, microsecond=0)


def resample_1min(series, agg="mean"):
    """
    [(datetime, value)] → {분버킷datetime: 집계값}.
    agg: mean(가중평균 대신 단순평균) / min / max / sum
    """
    buckets = {}
    for dt, v in series:
        if v is None:
            continue
        key = _floor_min(dt)
        buckets.setdefault(key, []).append(v)
    out = {}
    for k, vs in buckets.items():
        if agg == "mean":
            out[k] = sum(vs) / len(vs)
        elif agg == "min":
            out[k] = min(vs)
        elif agg == "max":
            out[k] = max(vs)
        elif agg == "sum":
            out[k] = sum(vs)
    return out


def interpolate_minute(bucket, minute_keys):
    """
    분버킷 dict를 연속 분(minute_keys)으로 채움.
    빈 분은 앞뒤 값 시간가중 선형보간. 반환: (값dict, 보간된분set)
    """
    filled, interp = {}, set()
    known = sorted(bucket.keys())
    if not known:
        return filled, interp
    for m in minute_keys:
        if m in bucket:
            filled[m] = bucket[m]
            continue
        # 앞뒤 known 찾기
        prev = [k for k in known if k <= m]
        nxt = [k for k in known if k >= m]
        if prev and nxt:
            a, b = prev[-1], nxt[0]
            if a == b:
                filled[m] = bucket[a]
            else:
                span = (b - a).total_seconds()
                w = (m - a).total_seconds() / span
                filled[m] = bucket[a] * (1 - w) + bucket[b] * w
            interp.add(m)
        elif prev:                    # 뒤가 없음 → 마지막값 유지
            filled[m] = bucket[prev[-1]]; interp.add(m)
        elif nxt:                     # 앞이 없음 → 첫값 유지
            filled[m] = bucket[nxt[0]]; interp.add(m)
    return filled, interp


# GPS 속도 판정의 최소 시간 간격(초). 표본 주기가 이보다 촘촘하면 묶어서 잰다.
#
# 근거 — 잡음 대비 실이동 비율. 소비자 GPS 수평 정밀도는 통상 3~5m 이고,
# 구간 거리를 더하면 **잡음이 항상 양의 방향으로 누적**된다(랜덤워크 편향).
# 실이동이 잡음보다 충분히 커지는 간격을 골라야 한다.
#
#   보행 1.2 m/s · 잡음 ±4m 모사에서 참값 72 m/min 대비 최대오차:
#     MIN_SEG  1s → 67%    3s → 39%    5s → 16%    8s → 10%    10s → 5%
#
# 10초를 채택한다. 더 키우면 짧은 정지·재출발이 뭉개진다.
#
# 🔴 **남는 한계 (해소되지 않음)** — 완전 정지 상태에서도 잡음이 새어
#    약 20 m/min 이 측정된다(1초 판정에서는 120 m/min 이었다). 구간 합산 방식
#    자체의 편향이라 간격 조정으로는 0 이 되지 않는다.
#    F1 의 speed_drop = clip((52 − speed)/52) 이므로 정지가 1.0 이 아니라 약 0.62
#    로 읽힌다 — **부동(不動)을 과소평가하는 방향**이다.
#    제대로 고치려면 강건 추정기(칼만·변위 기반)가 필요하다. 별건으로 남긴다.
#
# [PROJECT_DERIVED] 실측 낙상·보행 라벨이 오면 재검토 대상.
MIN_SEG_SEC = 10.0


def gps_speed_1min(gps, minute_keys):
    """
    GPS [(datetime,lat,lon,alt)] → {분: (대표lat, 대표lon, 분당이동m, 속도mpm)}.
    각 분 버킷 내 좌표들의 누적 이동거리로 분당 이동량 실계산.
    """
    buckets = {}
    for dt, lat, lon, *_ in gps:
        buckets.setdefault(_floor_min(dt), []).append((dt, lat, lon))
    out = {}
    for m in minute_keys:
        pts = sorted(buckets.get(m, []))
        if not pts:
            out[m] = None
            continue
        # 분내 누적 이동거리 (GPS 노이즈 클리핑)
        # 실데이터 검증서 발견: 산속 워치 GPS가 위성 재획득 순간 좌표 점프(최대 400m/초).
        # 사람 보행 최대 ~8m/s → 초당 이동이 이를 넘으면 노이즈로 보고 해당 구간 제외.
        #
        # 🔴 [수정 2026-08-23] **최소 시간 간격을 두고 판정한다.**
        #    종전 구현은 인접 두 점을 그대로 비교했는데, 실 safe_db 의
        #    activity_samples 는 표본 간격이 **0.09~1.46초**다(데모는 5초 간격이었다).
        #    dt=0.09초면 GPS 정밀도 잡음 1m 만으로도 11 m/s 가 되어 8 m/s 판정에
        #    걸린다 — 정상 보행 구간이 **거의 전부 제외**된다.
        #    실측 확인: 16세션 3,422행 중 speed_mean_mpm > 0 인 행이 **9행**뿐이었고
        #    좌표는 실제로 수 km 이동했다. F1 의 이동 축이 통째로 죽어 있었다.
        #
        #    잡음은 시간에 비례해 커지지 않지만 실제 이동은 비례한다. 그래서
        #    **최소 MIN_SEG_SEC 이상 벌어진 점끼리** 비교하면 같은 8 m/s 기준이
        #    표본 주기와 무관하게 동작한다. 5초 간격 데모는 이미 조건을 만족하므로
        #    기존 산출물이 바뀌지 않는다.
        dist = 0.0
        i = 0
        n = len(pts)
        while i < n - 1:
            j = i + 1
            # 최소 간격까지 앞으로 감는다 (0.09초 표본을 1초 단위로 묶는 효과)
            while j < n - 1 and (pts[j][0] - pts[i][0]).total_seconds() < MIN_SEG_SEC:
                j += 1
            dt_sec = (pts[j][0] - pts[i][0]).total_seconds()
            if dt_sec <= 0:
                i = j
                continue
            seg = haversine_m(pts[i][1], pts[i][2], pts[j][1], pts[j][2])
            if seg / dt_sec <= 8.0:     # 8m/s 초과 = 비현실적 점프 → 제외
                dist += seg
            i = j
        dist = min(dist, 120.0)          # 이중 방어: 분당 120m 상한 클리핑
        rep_lat = sum(p[1] for p in pts) / len(pts)
        rep_lon = sum(p[2] for p in pts) / len(pts)
        out[m] = (round(rep_lat, 6), round(rep_lon, 6),
                  round(dist, 1), round(dist, 1))   # 1분이므로 이동량=분당속도
    return out


def sustained_overload(minute_rows, ratio_key, lo=0.60, hi=0.80, minutes=5):
    """
    시간 기반 5분 지속 판정. minute_rows: [(ts, {..ratio..})] 시간순.
    각 행에 hr_overload_5min bool 부여 반환.
    """
    flags = []
    streak_start = None
    for ts, r in minute_rows:
        val = r[ratio_key]
        if val >= lo:                     # 과부하 진입: 하한(0.6) 이상 (심박↑=위험↑, 단조)
            if streak_start is None:      # hi(0.80)는 스키마상 밴드 상단 '표기'용 — 판정엔 미사용
                streak_start = ts
            elapsed = (ts - streak_start).total_seconds() / 60
            flags.append(elapsed >= minutes)
        else:
            streak_start = None
            flags.append(False)
    return flags


if __name__ == "__main__":
    # 자가검증: 8분 간격 심박 → 1분 보간
    base = datetime(2025, 8, 21, 14, 0, tzinfo=KST)
    series = [(base + timedelta(minutes=i), 80 + i) for i in range(0, 20, 8)]
    bucket = resample_1min(series)
    keys = [_floor_min(base) + timedelta(minutes=i) for i in range(0, 17)]
    filled, interp = interpolate_minute(bucket, keys)
    print(f"원천 {len(series)}점 → 1분 {len(filled)}개, 보간 {len(interp)}개")
    print(f"  예: {keys[0].strftime('%H:%M')}={filled[keys[0]]:.1f}, "
          f"{keys[4].strftime('%H:%M')}={filled[keys[4]]:.1f}(보간)")
    print(f"UTC 변환: {base} → {to_utc(base)}")
