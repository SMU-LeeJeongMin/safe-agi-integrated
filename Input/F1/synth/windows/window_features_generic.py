# -*- coding: utf-8 -*-
"""
window_features_generic.py — 시나리오 범용 window 학습셋 엔진
==============================================================
window_features_fast 의 F1 하드코딩을 걷어내고, ScenarioSpec 목록을 순회하는
범용 엔진. 공통부(_sliding_stats·세션로드·윈도우구성)는 그대로,
시나리오부(정답 teacher·rep·grade)는 스펙에서 주입.

  build_windows_to_csv(csv_in, csv_out, specs=[F1, A1, ...])

F1 스펙만 주면 기존 엔진과 출력 100% 동일(동치 테스트로 검증).
새 시나리오는 스펙 추가만 하면 되고 이 파일은 수정 불필요.
"""
import csv, os, sys
from collections import Counter
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_PARENT = os.path.dirname(_HERE)
for _p in (_HERE, _PARENT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from scenario_spec import DYNAMIC_SIGNALS, CONTEXT_SIGNALS, F1

WINDOW_SIZES = [1, 3, 5, 10, 13]


def _sliding_stats(arr, w):
    """window_features_fast 와 동일한 통계(mean/max/min/std/slope)."""
    n = len(arr); m = n - w + 1
    idx = np.arange(m)[:, None] + np.arange(w)[None, :]
    win = arr[idx]
    mean = win.mean(axis=1); mx = win.max(axis=1); mn = win.min(axis=1); std = win.std(axis=1)
    if w < 2:
        slope = np.zeros(m)
    else:
        x = np.arange(w); xc = x - x.mean(); varx = (xc**2).sum()
        slope = ((win - mean[:, None]) * xc[None, :]).sum(axis=1) / varx
    return mean, mx, mn, std, slope


def _load_sessions(csv_path):
    sessions, order, meta_of = {}, [], {}
    with open(csv_path, encoding="utf-8") as fp:
        for r in csv.DictReader(fp):
            sid = int(r["session_id"])
            if sid not in sessions:
                sessions[sid] = {k: [] for k in DYNAMIC_SIGNALS + CONTEXT_SIGNALS}
                sessions[sid]["_minute"] = []
                order.append(sid); meta_of[sid] = r
            for k in DYNAMIC_SIGNALS + CONTEXT_SIGNALS:
                sessions[sid][k].append(float(r[k]))
            sessions[sid]["_minute"].append(int(r["minute_idx"]))
    return sessions, order, meta_of


def build_windows_to_csv(csv_path, out_path, specs=(F1,)):
    """세션별 스트리밍 저장(대규모 OOM 회피). 여러 시나리오 동시 부착."""
    sessions, order, meta_of = _load_sessions(csv_path)
    # 모든 스펙의 점수·출력·등급 컬럼 수집 (컬럼 순서 고정)
    score_out_cols, grade_cols = [], []
    for sp in specs:
        score_out_cols += list(sp.score_output_cols)
        grade_cols += [g[0] for g in sp.grades]

    fp_out = open(out_path, "w", newline="", encoding="utf-8")
    writer = None; wid = 0; dist = Counter()

    for sid in order:
        s = sessions[sid]; meta = meta_of[sid]
        ordr = np.argsort(s["_minute"])
        sig = {k: np.asarray(s[k])[ordr] for k in DYNAMIC_SIGNALS + CONTEXT_SIGNALS}
        n = len(sig["hr_mean_bpm"])
        # 분단위 점수 (모든 스펙)
        minute_scores = {}
        for sp in specs:
            minute_scores.update(sp.score_fn(sig))

        rows = []
        for w in WINDOW_SIZES:
            m = n - w + 1
            if m <= 0:
                continue
            feats = {}
            for k in DYNAMIC_SIGNALS:
                me, mx, mn, sd, sl = _sliding_stats(sig[k], w)
                feats[f"{k}__mean"]=np.round(me,4); feats[f"{k}__max"]=np.round(mx,4)
                feats[f"{k}__min"]=np.round(mn,4); feats[f"{k}__std"]=np.round(sd,4)
                feats[f"{k}__slope"]=np.round(sl,4)
            for k in CONTEXT_SIGNALS:
                feats[f"{k}__last"] = np.round(sig[k][np.arange(m)+(w-1)], 4)
            idx = np.arange(m)[:, None] + np.arange(w)[None, :]
            # 윈도우 max 대표 (각 점수)
            win_scores = {c: minute_scores[c][idx].max(axis=1) for c in minute_scores}
            # 스펙별 rep·grade
            reps = {sp.id: sp.rep_fn(win_scores) for sp in specs}
            grade_vals = {}
            for sp in specs:
                for gcol, gfn in sp.grades:
                    grade_vals[gcol] = gfn(reps[sp.id])

            for j in range(m):
                rec = {"window_id": wid, "session_id": sid,
                       "persona_name": meta["persona_name"], "age": meta["age"],
                       "situation": meta["situation"], "window_size": w, "start_min": j}
                for fk, fv in feats.items():
                    rec[fk] = float(fv[j])
                for c in score_out_cols:
                    rec[c] = round(float(win_scores[c][j]), 4)
                for gc in grade_cols:
                    rec[gc] = grade_vals[gc][j]
                rec["y_outcome"] = ""
                rec["label_disagreement_flag"] = ""
                rows.append(rec)
                if "y_risk_level" in grade_vals:
                    dist[grade_vals["y_risk_level"][j]] += 1
                wid += 1
        if writer is None and rows:
            writer = csv.DictWriter(fp_out, fieldnames=list(rows[0].keys()))
            writer.writeheader()
        if rows:
            writer.writerows(rows)
    fp_out.close()
    return wid, dist

