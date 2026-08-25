# -*- coding: utf-8 -*-
"""F1 라벨 프레임이 왜 비는가 — Dashboard/ 에서 실행: python diag_labels.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
from core import trainset as T
L = lambda *a: print(*a, flush=True)

out = T.pipeline_out_dir()
L("=" * 66)
L("[1] 산출 폴더:", out)
L("    all_windows*.csv 후보:", [p.name for p in sorted(out.glob("all_windows*.csv"))])
L("    all_sessions*.csv 후보:", [p.name for p in sorted(out.glob("all_sessions*.csv"))])
lp = T._pipeline_labels_csv()
L("    → 고른 라벨 CSV:", lp.name if lp else None)

if lp is None:
    L("[2] 라벨 CSV 를 못 골랐습니다 — 여기서 끊깁니다"); sys.exit(0)

raw = pd.read_csv(lp, nrows=0)
L(f"[2] 라벨 CSV 원본 컬럼 {len(raw.columns)}개")
L("    window_size 컬럼:", "있음" if "window_size" in raw.columns else "없음")
L("    F1 라벨 컬럼:", [c for c in ("y_e1","y_e2","y_risk_level","y_fatigue_state")
                        if c in raw.columns])
L("    좌표 컬럼:", [c for c in ("user_lat","user_lon") if c in raw.columns])

lab = T._read_minute_labels(str(lp), T._fingerprint(lp))
L(f"[3] window_size==1 필터 후 행 {len(lab):,} · 세션 {lab['session_id'].nunique() if 'session_id' in lab.columns else '컬럼없음'}")
if "window_size" in raw.columns:
    ws = pd.read_csv(lp, usecols=["window_size"])["window_size"].value_counts().to_dict()
    L("    window_size 분포:", ws)

sf = T.sessions_frame("F1")
sids = set(sf["session_id"].astype(int).unique()) if "session_id" in sf.columns else set()
L(f"[4] F1 세션 {len(sids)}개 · id 범위 {min(sids) if sids else '-'}~{max(sids) if sids else '-'}")
L("    F1 id 앞 10개:", sorted(sids)[:10])

if "session_id" in lab.columns:
    lids = set(lab["session_id"].astype(int).unique())
    L(f"[5] 라벨 CSV 세션 {len(lids)}개 · id 범위 {min(lids)}~{max(lids)}")
    L("    라벨 id 앞 10개:", sorted(lids)[:10])
    inter = sids & lids
    L(f"[6] 교집합 {len(inter)}개  ← 0 이면 여기가 원인")
    if not inter and sids and lids:
        L("    F1 에만 있는 id 앞 5:", sorted(sids - lids)[:5])
        L("    라벨에만 있는 id 앞 5:", sorted(lids - sids)[:5])

L(f"[7] minute_labels_frame('F1') 행 {len(T.minute_labels_frame('F1')):,}")
L("=" * 66)
