"""Phase 2 모듈 검증. geo.py 정확도 + REF_LAT 오차 정량 + 프로브 판별력."""

import math

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "..", "scenario_pipeline"))
sys.path.insert(0, _HERE)

from geo_engine import (bearing_deg, haversine_m, point_to_polyline_dist_m,
                        m_per_deg_lat as meters_per_deg_lat,
                        m_per_deg_lon as meters_per_deg_lon)
from slope_unit_probe import (LinkSample, probe, format_report,
                             recorded_to_ratio, planar_distance_m)

FAIL = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {detail}" if detail else ""))
    if not cond:
        FAIL.append(name)


print("=" * 72)
print("2. 축척 함수 — 알려진 값 대조")
print("=" * 72)
# 적도 경도 1도 약 111.32km, 위도 1도 약 110.57km
check("적도 경도1도 ~111.32km", abs(meters_per_deg_lon(0) - 111320) < 60,
      f"{meters_per_deg_lon(0):.1f} m")
check("적도 위도1도 ~110.57km", abs(meters_per_deg_lat(0) - 110574) < 60,
      f"{meters_per_deg_lat(0):.1f} m")
check("극 경도1도 ~0", meters_per_deg_lon(90) < 1e-6,
      f"{meters_per_deg_lon(90):.6f} m")
check("위도1도 단조증가", meters_per_deg_lat(0) < meters_per_deg_lat(45)
      < meters_per_deg_lat(90))
for lat in (33.1, 35.0, 37.44, 38.3):
    print(f"        위도 {lat:5.2f}° : 경도1도 = {meters_per_deg_lon(lat):9.1f} m,"
          f" 위도1도 = {meters_per_deg_lat(lat):9.1f} m")

print()
print("=" * 72)
print("3. REF_LAT 상수 방식의 오차 정량 (2-2 근거)")
print("=" * 72)
REF_LAT = 37.44  # 청계산 기준으로 잡혔던 가정값
print(f"  가정 REF_LAT = {REF_LAT}°, payload 실제 산 위도 범위 33.1~38.3°\n")
print(f"  {'산위도':>8}{'경도1도(참)':>14}{'경도1도(REF)':>14}"
      f"{'오차%':>9}{'300m거리오차':>13}")
worst = 0.0
for lat in (33.1, 34.0, 35.0, 36.0, 37.44, 38.0, 38.3):
    true_m = meters_per_deg_lon(lat)
    ref_m = meters_per_deg_lon(REF_LAT)
    err_pct = (ref_m - true_m) / true_m * 100.0
    worst = max(worst, abs(err_pct))
    print(f"  {lat:>8.2f}{true_m:>14.1f}{ref_m:>14.1f}"
          f"{err_pct:>9.2f}{300 * err_pct / 100:>13.2f} m")
print(f"\n  최대 오차 {worst:.2f}%  →  R_OUTER=300m 판정에서 최대 "
      f"{300 * worst / 100:.1f}m, R_INNER=25m 에서 {25 * worst / 100:.2f}m 편차")
check("REF_LAT 오차가 유의미(>1%)", worst > 1.0,
      f"최대 {worst:.2f}% — 상수 제거 정당")

print()
print("=" * 72)
print("4. 거리 함수 — 타원체 측지선 기준 대조")
print("=" * 72)
print("  기준은 Vincenty 역해(WGS84 타원체). haversine 은 평균반경 구면")
print("  근사라 자체 오차가 0.2% 수준이므로 정확도 기준으로 쓰지 않는다.\n")


def vincenty_m(lat1, lon1, lat2, lon2):
    """WGS84 타원체 측지선 거리. 검증 기준용 고정밀 구현."""
    a, f = 6378137.0, 1 / 298.257223563
    b = a * (1 - f)
    L = math.radians(lon2 - lon1)
    U1, U2 = math.atan((1 - f) * math.tan(math.radians(lat1))), \
             math.atan((1 - f) * math.tan(math.radians(lat2)))
    sU1, cU1, sU2, cU2 = math.sin(U1), math.cos(U1), math.sin(U2), math.cos(U2)
    lam = L
    for _ in range(200):
        sl, cl = math.sin(lam), math.cos(lam)
        ss = math.hypot(cU2 * sl, cU1 * sU2 - sU1 * cU2 * cl)
        if ss == 0:
            return 0.0
        cs = sU1 * sU2 + cU1 * cU2 * cl
        sig = math.atan2(ss, cs)
        sa = cU1 * cU2 * sl / ss
        c2a = 1 - sa * sa
        c2sm = cs - 2 * sU1 * sU2 / c2a if c2a != 0 else 0.0
        C = f / 16 * c2a * (4 + f * (4 - 3 * c2a))
        prev = lam
        lam = L + (1 - C) * f * sa * (
            sig + C * ss * (c2sm + C * cs * (-1 + 2 * c2sm ** 2)))
        if abs(lam - prev) < 1e-12:
            break
    u2 = c2a * (a * a - b * b) / (b * b)
    A = 1 + u2 / 16384 * (4096 + u2 * (-768 + u2 * (320 - 175 * u2)))
    B = u2 / 1024 * (256 + u2 * (-128 + u2 * (74 - 47 * u2)))
    dsig = B * ss * (c2sm + B / 4 * (
        cs * (-1 + 2 * c2sm ** 2)
        - B / 6 * c2sm * (-3 + 4 * ss ** 2) * (-3 + 4 * c2sm ** 2)))
    return b * A * (sig - dsig)


cases = [
    ("청계산 근거리 71m", 37.4410, 127.0560, 37.4415, 127.0565),
    ("1km 남북", 37.4410, 127.0560, 37.4500, 127.0560),
    ("5km 동서", 37.4410, 127.0560, 37.4410, 127.1125),
    ("남단 33.1° 근거리", 33.1000, 126.5000, 33.1005, 126.5005),
]
print(f"  {'케이스':<20}{'Vincenty':>12}{'planar':>12}{'오차%':>9}"
      f"{'haversine':>12}{'오차%':>9}")
for name, a, b, c, d in cases:
    vc = vincenty_m(a, b, c, d)
    pl = planar_distance_m(a, b, c, d)
    hv = haversine_m(a, b, c, d)
    print(f"  {name:<20}{vc:>12.3f}{pl:>12.3f}"
          f"{(pl - vc) / vc * 100:>9.4f}{hv:>12.3f}"
          f"{(hv - vc) / vc * 100:>9.4f}")
for name, a, b, c, d in cases:
    vc = vincenty_m(a, b, c, d)
    pl = planar_distance_m(a, b, c, d)
    check(f"{name} planar 오차<0.05%", abs(pl - vc) / vc * 100 < 0.05)

print()
print("=" * 72)
print("6. slope_unit 프로브 판별력 — 합성 정답셋")
print("=" * 72)
print("  각 단위를 정답으로 놓고 링크를 합성해, 프로브가 되찾는지 확인.\n")
import random

for truth in ("PERCENT", "DEGREE", "DECIDEGREE"):
    rng = random.Random(42)
    samples = []
    for i in range(300):
        lat0 = rng.uniform(33.2, 38.2)
        lon0 = rng.uniform(126.5, 129.0)
        run = rng.uniform(40.0, 220.0)
        brg = rng.uniform(0, 360)
        # 기록값을 먼저 뽑고, 그에 맞는 고도차를 만든다
        if truth == "PERCENT":
            rec = rng.uniform(-45, 45)
        elif truth == "DEGREE":
            rec = rng.uniform(-25, 25)
        else:
            rec = rng.uniform(-250, 250)
        ratio = recorded_to_ratio(rec, truth)
        rise = ratio * run
        # run/brg 를 위경도로
        dn = run * math.cos(math.radians(brg))
        de = run * math.sin(math.radians(brg))
        lat1 = lat0 + dn / meters_per_deg_lat(lat0)
        lon1 = lon0 + de / meters_per_deg_lon(lat0)
        alt0 = rng.uniform(50, 900)
        samples.append(LinkSample(
            link_id=f"S{i}", start_lat=lat0, start_lon=lon0, start_alt=alt0,
            end_lat=lat1, end_lon=lon1, end_alt=alt0 + rise,
            recorded_slope=rec, length_m=run * 1.15,
        ))
    rep = probe(samples)
    best = rep.best()
    got = best.unit if best else None
    check(f"정답 {truth} 복원", got == truth,
          f"판정={got}, 기울기={best.slope:.4f}" if best else "판정 실패")

print()
print("  참고: 정답 PERCENT 케이스 상세")
rng = random.Random(42)
samples = []
for i in range(300):
    lat0 = rng.uniform(33.2, 38.2); lon0 = rng.uniform(126.5, 129.0)
    run = rng.uniform(40.0, 220.0); brg = rng.uniform(0, 360)
    rec = rng.uniform(-45, 45)
    rise = recorded_to_ratio(rec, "PERCENT") * run
    dn = run * math.cos(math.radians(brg)); de = run * math.sin(math.radians(brg))
    lat1 = lat0 + dn / meters_per_deg_lat(lat0)
    lon1 = lon0 + de / meters_per_deg_lon(lat0)
    alt0 = rng.uniform(50, 900)
    samples.append(LinkSample(f"S{i}", lat0, lon0, alt0, lat1, lon1,
                              alt0 + rise, rec, run * 1.15))
print()
for line in format_report(probe(samples)).splitlines():
    print("  " + line)

print()
print("=" * 72)
print("7. 더미 레코드 재검 — 판정 근거로 쓸 수 있는지")
print("=" * 72)
dummy = LinkSample("LNK_001", 37.441, 127.056, 312, 37.4415, 127.0565, 320,
                   12.4, 85.3)
run_s = dummy.horizontal_m("straight")
print(f"  직선 수평거리 {run_s:.2f} m, 고도차 {dummy.end_alt - dummy.start_alt:.0f} m")
print(f"  length_m {dummy.length_m} (폴리라인/직선 비 {dummy.length_m / run_s:.3f})")
print(f"  실측 기울기 {dummy.measured_ratio('straight') * 100:.2f}%")
for u in ("DEGREE", "PERCENT", "DECIDEGREE"):
    need = recorded_to_ratio(12.4, u) * run_s
    print(f"    {u:<11} 요구 고도차 {need:7.2f} m  (실제 8 m)")
rep_dummy = probe([dummy])
check("표본 1건은 확정 불가 판정", "CONFIRMED" not in rep_dummy.verdict(),
      rep_dummy.verdict())

print()
print("=" * 72)
print(f"결과: {'전항 통과' if not FAIL else '실패 ' + str(len(FAIL)) + '건 — ' + ', '.join(FAIL)}")
print("=" * 72)
