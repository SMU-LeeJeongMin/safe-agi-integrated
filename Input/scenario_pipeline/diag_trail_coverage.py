# -*- coding: utf-8 -*-
"""
diag_trail_coverage.py — off_trail 이 큰 이유를 가른다 (읽기 전용)
====================================================================
실 세션에서 `off_trail_dist_m` 이 수백 m~수 km 로 나왔다.

    광교산 aa4c907e   p50     5.0m   격자 9,603칸 · 점잔존 93.5%
    관악산 917b927c   p50   578.8m
    관악산 048fd82c   p50 1,136.7m   min 996.4m  ← 104분 전 구간이 1km 밖

관악산 세션은 near-POI 148m 로 **산 위에 있다**. 1km 를 벗어나 104분을
헤맸다면 조난이다. 격자 결손이 더 그럴듯하지만, **추정으로 결론 내리지
않는다.** 원인이 둘이고 처방이 정반대다.

    임계 1(버리지 않은 전체 궤적)에서 거리가 확 줄면
        → 임계가 그 코스를 버렸다. **임계 문제.**
    임계 1 에서도 크면
        → 반경 3km 상자가 그 구간을 놓쳤다. **프레임 문제.**

전자는 임계·신뢰도 처리로, 후자는 반경 확대나 중심 재산정으로 푼다.

세션 궤적은 `run_db_sessions` 와 같은 원천(activity_samples)을 쓴다.
격자는 `build_trail_grid.fetch_cells` 를 그대로 부른다 — 두 곳에서 따로
만들면 진단이 진단하려는 대상과 달라진다.

실행:
    python diag_trail_coverage.py
"""
from __future__ import annotations

import os
import sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_F1 = os.path.abspath(os.path.join(_HERE, "..", "F1"))
_DBA = os.path.join(_F1, "data_adapters")
for _p in (_HERE, _F1, _DBA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sqlalchemy import text            # noqa: E402
import derive as D                     # noqa: E402
from build_trail_grid import (_make_engine, mountain_center,  # noqa: E402
                              fetch_cells)
from run_db_sessions import pick_sessions                     # noqa: E402

# build_trail_grid 의 기본값과 맞춘다. 진단이 프로덕션과 다른 반경을 쓰면
# 진단이 진단 대상을 안 본다.
RADIUS_KM = 6.0
CELL_M = 10.0
SWEEP = [1, 2, 3, 5]
# 더 넓히면 달라지는지 (프레임 문제가 남았는지)
WIDE_KM = 10.0

# 자기참조 방어 — **현재는 무동작이다.**
#
# 격자를 만든 궤적에 채점 대상이 들어 있으면 자기 자신까지의 거리를 재게 된다.
# 그래서 넣었는데, 실측 확인 결과 **두 집합이 서로소다.**
#
#     격자 재료   session_gps_tracks   46,132세션
#     채점 대상   심박 있는 activity_samples 세션   31개
#     교집합      **0** (db_probe3 [C3]: hr_with_tracks = 0 / 31)
#
# 빼도 뺄 것이 없다. leave-one-out 적용 전후 진단 출력이 **자릿수까지 동일**한
# 것이 그 확인이다. 1회차 수치는 낙관 편향이 아니었다.
#
# 코드는 남긴다 — 두 집합이 겹치는 날(심박 세션이 tracks 로 옮겨오면) 필요하다.
LEAVE_ONE_OUT = True


def session_track(conn, sid):
    rs = conn.execute(text("""
        SELECT gps_lat, gps_lon FROM activity_samples
         WHERE session_id = :s AND gps_lat IS NOT NULL
         ORDER BY ts"""), {"s": sid}).all()
    if not rs:
        return None, None
    return (np.array([float(r[0]) for r in rs]),
            np.array([float(r[1]) for r in rs]))


def p50_to_cells(lat, lon, cells):
    if not cells:
        return None
    cl = np.array([c[0] for c in cells])
    co = np.array([c[1] for c in cells])
    d = D.nearest_cell_dist_m(lat, lon, cl, co)
    return float(np.percentile(d, 50))


def main():
    eng = _make_engine()
    kept, _ = pick_sessions(eng, limit=20, min_hr=250, near_poi_m=500.0)
    print(f"산행 세션 {len(kept)}건\n")

    with eng.connect() as conn:
        for sid, n_hr, mtn, poi_d in kept:
            lat, lon = session_track(conn, sid)
            if lat is None:
                print(f"{sid[:8]}  {mtn}  GPS 없음")
                continue

            # 세션마다 자기를 뺀 격자를 새로 만든다 (캐시 불가 — 그게 요점이다)
            cen = mountain_center(conn, mtn)
            if cen is None:
                continue
            mlat, mlon, _ = cen
            ex = sid if LEAVE_ONE_OUT else None
            c3, _, _ = fetch_cells(conn, mlat, mlon, RADIUS_KM, CELL_M, ex)
            c6, _, _ = fetch_cells(conn, mlat, mlon, WIDE_KM, CELL_M, ex)

            # 세션 중심이 산 중심에서 얼마나 떨어져 있나 (프레임 판별 보조)
            d_cen = float(D.nearest_cell_dist_m(
                np.array([lat.mean()]), np.array([lon.mean()]),
                np.array([mlat]), np.array([mlon]))[0])

            row = [f"{sid[:8]}  {mtn:4s} POI {poi_d:>5.0f}m  중심거리 {d_cen/1000:5.2f}km  분{len(lat):>6d}"]
            for k in SWEEP:
                v = p50_to_cells(lat, lon, [c for c in c3 if c[2] >= k])
                row.append(f"k{k}={'—' if v is None else f'{v:7.1f}'}")
            v6 = p50_to_cells(lat, lon, [c for c in c6 if c[2] >= 3])
            row.append(f"| 반경10km k3={'—' if v6 is None else f'{v6:7.1f}'}")
            print("  ".join(row))

    print("\n" + ("자기 세션을 격자에서 **뺐다** (leave-one-out) — 실서비스와 같은 조건"
                   if LEAVE_ONE_OUT else "⚠️ 자기참조 포함 — 낙관 편향"))
    print("\n읽는 법")
    print("  k1 이 작다        → 궤적은 상자 안에 있다. 임계가 코스를 버렸다.")
    print("  k1 도 크다        → 상자가 그 구간을 놓쳤다. 반경10km 열을 볼 것.")
    print("  반경10km 에서 작아짐 → 반경이 아직 좁다. RADIUS_KM 을 더 올린다.")
    print("  둘 다 크다        → 그 세션이 실제로 통행 없는 곳을 지났다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
