# -*- coding: utf-8 -*-
"""
window_features_generic.py — 시나리오 범용 window 학습셋 엔진
==============================================================
공통부(_sliding_stats·세션로드·윈도우구성)는 고정, 시나리오부(정답 teacher·
rep·grade·하드룰)는 ScenarioSpec 에서 주입.

  build_windows_to_csv(csv_in, csv_out, specs=[F1, A1, ...])

시나리오 다중화 변경점
  · 입력 신호를 스펙 합집합으로 결정 — 시나리오마다 요구 신호가 달라도 되고,
    세션 CSV에 없는 신호는 사전에 명확한 에러로 알린다(조용한 KeyError 방지).
  · 등급 산출 후 spec.override_fn 으로 규격 하드 룰을 덮어쓴다.
  · spec.rep_col 지정 시 대표값을 학습셋에 남긴다.

호환성
  · specs=(F1,) 출력은 F1 단독 엔진과 바이트 동일(md5 동치 테스트로 검증).
  · ⚠️ 반환값 변경: (wid, dist:Counter) → (wid, dists:dict[등급컬럼, Counter]).
    기존 F1 분포는 dists["y_risk_level"] 로 동일하게 얻는다.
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
META_COLS = ["persona_name", "age", "situation"]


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


def resolve_signals(specs):
    """스펙들이 요구하는 신호의 순서 보존 합집합. F1 단독이면 기존 순서와 동일."""
    dyn, ctx = [], []
    for sp in specs:
        d, c = sp.signals()
        for k in d:
            if k not in dyn:
                dyn.append(k)
        for k in c:
            if k not in ctx:
                ctx.append(k)
    return dyn, ctx


def _check_columns(header, dyn, ctx, specs):
    """세션 CSV에 필요한 신호가 다 있는지 먼저 확인하고, 없으면 누가 요구했는지 알린다."""
    need = ["session_id", "minute_idx"] + dyn + ctx
    missing = [k for k in need if k not in header]
    if not missing:
        return
    who = {}
    for sp in specs:
        d, c = sp.signals()
        for k in missing:
            if k in d or k in c:
                who.setdefault(k, []).append(sp.id)
    detail = ", ".join(f"{k}(요구: {'/'.join(who.get(k, ['-']))})" for k in missing)
    raise KeyError(
        f"세션 CSV에 없는 신호: {detail}\n"
        f"  → 해당 시나리오를 빼거나, 세션 생성 단계에서 신호를 먼저 만들어야 합니다."
    )


def _load_sessions(csv_path, dyn, ctx, specs):
    keys = list(dyn) + list(ctx)
    sessions, order, meta_of = {}, [], {}
    with open(csv_path, encoding="utf-8") as fp:
        rd = csv.DictReader(fp)
        _check_columns(rd.fieldnames or [], dyn, ctx, specs)
        for r in rd:
            sid = int(r["session_id"])
            if sid not in sessions:
                sessions[sid] = {k: [] for k in keys}
                sessions[sid]["_minute"] = []
                order.append(sid); meta_of[sid] = r
            for k in keys:
                sessions[sid][k].append(float(r[k]))
            sessions[sid]["_minute"].append(int(r["minute_idx"]))
    return sessions, order, meta_of


def build_windows_to_csv(csv_path, out_path, specs=(F1,)):
    """세션별 스트리밍 저장(대규모 OOM 회피). 여러 시나리오 동시 부착."""
    specs = list(specs)
    dyn, ctx = resolve_signals(specs)
    sessions, order, meta_of = _load_sessions(csv_path, dyn, ctx, specs)

    # 출력 컬럼 순서 고정
    score_out_cols, rep_cols, grade_cols = [], [], []
    for sp in specs:
        score_out_cols += list(sp.score_output_cols)
        if sp.rep_col:
            rep_cols.append(sp.rep_col)
        grade_cols += [g[0] for g in sp.grades]

    fp_out = open(out_path, "w", newline="", encoding="utf-8")
    writer = None; wid = 0
    dists = {gc: Counter() for gc in grade_cols}

    for sid in order:
        s = sessions[sid]; meta = meta_of[sid]
        ordr = np.argsort(s["_minute"])
        sig = {k: np.asarray(s[k])[ordr] for k in dyn + ctx}
        n = len(sig[dyn[0]])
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
            for k in dyn:
                me, mx, mn, sd, sl = _sliding_stats(sig[k], w)
                feats[f"{k}__mean"]=np.round(me,4); feats[f"{k}__max"]=np.round(mx,4)
                feats[f"{k}__min"]=np.round(mn,4); feats[f"{k}__std"]=np.round(sd,4)
                feats[f"{k}__slope"]=np.round(sl,4)
            for k in ctx:
                feats[f"{k}__last"] = np.round(sig[k][np.arange(m)+(w-1)], 4)
            idx = np.arange(m)[:, None] + np.arange(w)[None, :]
            # 윈도우 max 대표 (각 점수) — 위험 방향 보수적 대표값
            win_scores = {c: minute_scores[c][idx].max(axis=1) for c in minute_scores}
            # 스펙별 rep·grade·하드룰
            reps = {sp.id: sp.rep_fn(win_scores) for sp in specs}
            grade_vals = {}
            for sp in specs:
                labels = {}
                for gcol, gfn in sp.grades:
                    labels[gcol] = gfn(reps[sp.id])
                if sp.override_fn is not None:
                    labels = sp.override_fn(labels, reps[sp.id], feats, win_scores)
                grade_vals.update(labels)

            for j in range(m):
                rec = {"window_id": wid, "session_id": sid,
                       "persona_name": meta["persona_name"], "age": meta["age"],
                       "situation": meta["situation"], "window_size": w, "start_min": j}
                for fk, fv in feats.items():
                    rec[fk] = float(fv[j])
                for c in score_out_cols:
                    rec[c] = round(float(win_scores[c][j]), 4)
                for sp in specs:
                    if sp.rep_col:
                        rec[sp.rep_col] = round(float(reps[sp.id][j]), 4)
                for gc in grade_cols:
                    rec[gc] = grade_vals[gc][j]
                rec["y_outcome"] = ""
                rec["label_disagreement_flag"] = ""
                rows.append(rec)
                for gc in grade_cols:
                    dists[gc][grade_vals[gc][j]] += 1
                wid += 1
        if writer is None and rows:
            writer = csv.DictWriter(fp_out, fieldnames=list(rows[0].keys()))
            writer.writeheader()
        if rows:
            writer.writerows(rows)
    fp_out.close()
    return wid, dists
