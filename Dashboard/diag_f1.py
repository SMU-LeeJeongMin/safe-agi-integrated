# -*- coding: utf-8 -*-
"""F1 좌표 진단 — Dashboard/ 에서 실행: python diag_f1.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core import trainset as T

print("① 대시보드가 읽는 산출 폴더 :", T.pipeline_out_dir())
print("   세션 CSV                 :", T._pipeline_sessions_csv())
print("② F1 전용 학습셋 우회 여부   :", "F1" in T.PREFER_PIPELINE_SCENARIOS,
      "(True 여야 통합을 읽음)")
print("   sessions_csv('F1')       :", T.sessions_csv("F1"), "(None 이어야 정상)")
print("   uses_pipeline('F1')      :", T.uses_pipeline("F1"))
print("③ 쉼터 정박점 폴더           :", (T._shelter_anchor() or {}).get("dir"))

for sid in ("F1", "A1", "F3", "F4"):
    f = T.sessions_frame(sid)
    if f.empty or "user_lat" not in f.columns:
        print(f"④ {sid:3s} 좌표 컬럼 없음 (행 {len(f)})")
        continue
    la, lo = f["user_lat"], f["user_lon"]
    print(f"④ {sid:3s} 세션 {f['session_id'].nunique():3d} · "
          f"위도 {la.min():.4f}~{la.max():.4f} · 경도 {lo.min():.4f}~{lo.max():.4f}")

# 북한산과 청계산 중 어디에 가까운가
BUK, CHG = (37.659, 126.977), (37.444, 127.052)
from core.poi_ref import haversine_m
for sid in ("F1", "A1", "F3", "F4"):
    f = T.sessions_frame(sid)
    if f.empty or "user_lat" not in f.columns:
        continue
    la, lo = float(f["user_lat"].median()), float(f["user_lon"].median())
    db = haversine_m(la, lo, *BUK) / 1000.0
    dc = haversine_m(la, lo, *CHG) / 1000.0
    print(f"⑤ {sid:3s} 중앙 좌표 → 북한산 {db:6.1f} km · 청계산 {dc:6.1f} km  "
          f"→ {'북한산' if db < dc else '청계산'}")
