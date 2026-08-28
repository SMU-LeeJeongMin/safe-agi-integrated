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

# ── 창에 그대로 실어 보내는 위치 컬럼 ────────────────────────────
# ⚠️ **집계하지 않는다.** 평균 좌표는 실재하지 않는 지점이다(굽은 능선의
#    두 끝을 평균하면 계곡 한가운데가 나온다). 창의 **마지막 분**, 즉
#    경보가 난 시점의 좌표를 그대로 싣는다.
#    종전에는 META_COLS 에 위치가 없어 창 산출물에 좌표가 아예 없었고,
#    대시보드 지도(dto5_panel._render_map 이 row["user_lat"] 을 읽는다)가
#    그려지지 않았다 — 세션 CSV 에는 있는데 창으로 넘어오지 않았다.
POS_COLS = ["user_lat", "user_lon"]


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


def _blank_to_nan(v):
    """빈 문자열 → NaN. **채우지 않는다.**

    합성 소스는 빈칸을 내지 않아 종전에는 float() 로 충분했다. 실 DB 소스는
    낸다 — 예: spo2_min_pct 는 env='real' SpO2 가 **0건**이라 전 행이 빈칸이다
    (2026-08-23 스키마 조사).

    빈칸을 0 이나 기준값으로 채우면 '미측정'이 '측정했는데 그 값'으로 둔갑한다.
    test_missing_representation 이 금지하는 형태다. NaN 으로 올려 하류가
    결측임을 알게 한다 — 점수 함수는 f1_model 의 기존 규약(미측정 → 기여 0)을
    따르고, X 피처는 NaN 으로 남아 학습기가 결측을 볼 수 있다.
    """
    if v is None:
        return float("nan")
    v = v.strip() if isinstance(v, str) else v
    if v == "" or (isinstance(v, str) and v.lower() in ("null", "none", "nan")):
        return float("nan")
    return float(v)


def _load_sessions(csv_path, dyn, ctx, specs):
    keys = list(dyn) + list(ctx)
    sessions, order, meta_of = {}, [], {}
    blanks = {k: 0 for k in keys}
    with open(csv_path, encoding="utf-8") as fp:
        rd = csv.DictReader(fp)
        _check_columns(rd.fieldnames or [], dyn, ctx, specs)
        for r in rd:
            # session_id 는 **불투명 식별자**로 다룬다.
            # 종전에는 int() 로 변환했다 — 합성이 range(n) 을 쓰기 때문이다.
            # 실 safe_db 세션 id 는 32자 hex 문자열이라 그대로 죽었다
            # (ValueError: invalid literal for int()). 실데이터를 붙이는 순간
            # 드러난 결함이고, sid 는 dict 키와 출력 컬럼으로만 쓰이므로
            # 문자열로 두어도 합성 출력은 바이트 동일하다("0" → "0").
            sid = r["session_id"]
            if sid not in sessions:
                sessions[sid] = {k: [] for k in keys}
                sessions[sid]["_minute"] = []
                sessions[sid]["_pos"] = {c: [] for c in POS_COLS}
                order.append(sid); meta_of[sid] = r
            for c in POS_COLS:                       # 없으면 싣지 않는다
                if c in r:
                    sessions[sid]["_pos"][c].append(_blank_to_nan(r[c]))
            for k in keys:
                v = _blank_to_nan(r[k])
                if v != v:                      # NaN
                    blanks[k] += 1
                sessions[sid][k].append(v)
            sessions[sid]["_minute"].append(int(r["minute_idx"]))
    # 결측을 **조용히 넘기지 않는다.** 어느 신호가 얼마나 비었는지 알린다.
    empty = {k: n for k, n in blanks.items() if n}
    if empty:
        total = sum(len(s["_minute"]) for s in sessions.values())
        print("  ⚠️ 결측 신호 (NaN 으로 올림 · 채우지 않음):")
        for k, n in sorted(empty.items(), key=lambda x: -x[1]):
            print(f"       {k:28s} {n:>7,} / {total:,}  ({n/total:.1%})")
    return sessions, order, meta_of


def build_windows_to_csv(csv_path, out_path, specs=(F1,), warn_default_specs=True):
    """세션별 스트리밍 저장(대규모 OOM 회피). 여러 시나리오 동시 부착.

    ⚠️ specs 기본값은 (F1,) 이다 — **라벨 1종만 붙는다(46컬럼).**
    세션 CSV 가 9종 전량의 신호를 싣고 있어도 조용히 F1 만 붙이고 끝난다.
    11차에 모델 담당이 문서의 '직접 호출' 안내를 따라 인자 없이 부르면
    157컬럼이 말없이 사라지는 상태였다. 기본값을 바꾸면 기존 호출부의
    산출 바이트가 달라지므로 그대로 두되, **말은 하게 만든다** —
    세션 CSV 가 더 많은 스펙을 감당할 수 있는데 기본값으로 불렸으면 경고한다.

    전체 라벨이 필요하면 스크립트를 쓰십시오(정박점 각인까지 남는다):
        python export_dashboard_trainset.py --sessions 484 --windows all
    """
    specs = list(specs)
    if warn_default_specs and len(specs) == 1 and specs[0] is F1:
        try:
            import csv as _csv
            with open(csv_path, encoding="utf-8") as _fp:
                _hdr = set(_csv.DictReader(_fp).fieldnames or [])
            from scenario_spec import REGISTRY as _REG
            _more = []
            for _sid, _sp in _REG.items():
                if _sid == "F1":
                    continue
                _d, _c = _sp.signals()
                if all(nm in _hdr for nm in list(_d) + list(_c)):
                    _more.append(_sid)
            if _more:
                print(f"⚠️ specs 기본값(F1 단독)으로 호출됐습니다. 이 세션 CSV 는 "
                      f"{_more} 라벨도 붙일 수 있는데 **빠집니다.**\n"
                      f"   전체가 필요하면: python export_dashboard_trainset.py "
                      f"--sessions <N> --windows all")
        except Exception:
            pass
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
        # 위치는 신호가 아니라 **표시용**이다 — 분단위 점수 계산에 넣지 않는다.
        pos = {c: np.asarray(v)[ordr] for c, v in s["_pos"].items() if len(v)}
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
                # 창의 **마지막 분** 좌표. 평균이 아니다(위 POS_COLS 주석 참조).
                for c, v in pos.items():
                    rec[c] = float(v[j + w - 1])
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
