# -*- coding: utf-8 -*-
"""F1 쉼터 미표시 원인 좁히기 — Dashboard/ 에서 실행: python diag_f1_shelter.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
from core import trainset as T
from core.poi_ref import haversine_m

L = lambda *a: print(*a, flush=True)

L("=" * 62)
a = T._shelter_anchor()
if not a:
    L("[1] 쉼터 정박점  ✗ 못 읽음 — shelter_poi.json 을 찾지 못했습니다")
    L("    찾는 곳:", [str(T._PIPELINE_ROOT / n / 'shelter_poi.json')
                      for n in T._SHELTER_DIR_CANDIDATES])
    sys.exit(0)
pts = a["points"]
L(f"[1] 쉼터 정박점  {len(pts)}점 · 폴더 {a['dir']} · 산 {a.get('mountain')!r} · 등급 {a['grade']}")
la = [float(p["lat"]) for p in pts]; lo = [float(p["lon"]) for p in pts]
L(f"    좌표 범위  위도 {min(la):.4f}~{max(la):.4f} · 경도 {min(lo):.4f}~{max(lo):.4f}")

f = T.sessions_frame("F1")
L(f"[2] F1 신호 프레임  행 {len(f)} · 좌표컬럼 {'있음' if 'user_lat' in f.columns else '없음'}")
sid0 = int(f["session_id"].iloc[0])
rows = T.session_minute_labels("F1", sid0)
has = {"user_lat", "user_lon"} <= set(rows.columns)
L(f"[3] F1 라벨 프레임  세션 {sid0} · 행 {len(rows)} · 컬럼 {len(rows.columns)} · "
  f"좌표컬럼 {'있음' if has else '없음 → 신호에서 끌어옴'}")
if not has:
    c = T.session_minute_coords("F1", sid0)
    L(f"    보조 조회표 {len(c)}건 · 라벨 minute 컬럼 "
      f"{'start_min' if 'start_min' in rows.columns else 'minute_idx'}")
    if c:
        mk = sorted(c)[:3]
        rv = rows.get("start_min", rows.get("minute_idx"))
        L(f"    조회표 키 예 {mk} vs 라벨 minute 예 {list(rv[:3]) if rv is not None else '없음'}")

sf = T.session_frame("F1", sid0)
ul, uo = float(sf["user_lat"].median()), float(sf["user_lon"].median())
d = min(haversine_m(ul, uo, float(p["lat"]), float(p["lon"])) for p in pts)
L(f"[4] F1 중앙 좌표 ({ul:.4f}, {uo:.4f}) → 최근접 쉼터 {d:,.0f} m "
  f"(프레임 상한 {T.FRAME_MAX_M:,.0f} m)")
L(f"    프레임 불일치 판정: {T.frame_mismatch_m(ul, uo)}  (None 이면 같은 산)")
L(f"[5] nearest_shelter() 결과: {T.nearest_shelter(ul, uo)}")

seq = T.session_dto5("F1", sid0)
n = sum(1 for s in seq
        if isinstance((s.get("fatigue") or {}).get("nearest_shelter"), dict))
L(f"[6] DTO-5 {len(seq)}분 중 nearest_shelter 채워진 분: {n}")
if seq:
    L(f"    fatigue 블록 존재: {'fatigue' in seq[0]}")
    L(f"    첫 분 nearest_shelter: {(seq[0].get('fatigue') or {}).get('nearest_shelter')}")
L("=" * 62)
