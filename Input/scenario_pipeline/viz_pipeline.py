# -*- coding: utf-8 -*-
"""
viz_pipeline.py — 정박점 지도 · 데이터 계보 · 윈도우 피처를 **생성한다**
==========================================================================
연구원 피드백 3건에 대응한다.

    "가시화 가능한 방법…산에 점찍힌거라던가,, 뭐든 찾아보기"
    "raw data(테이블) -> feature(합성) -> input(시나리오별) 과정을 보여주는 것도..?"
    "윈도우 피처가 뭔지도 이해 못하실수도 있어서 이 부분도 가시화 하면 이해도가 높아질 수도?"

## 그림을 손으로 그리지 않는다

정박점 파일과 산출물에서 **읽어서** 그린다. 정박점이 바뀌면 그림도 바뀐다.
그림에 세트명·정박점 등급·행수를 각인해 **어느 환경의 그림인지**가 남는다.

⚠️ 정박점 실파일이 없는 환경에서는 폴백 좌표가 그려진다. 그 사실을 그림 안에
   적는다 — 발표에 쓸 그림은 정박점이 있는 환경에서 다시 만들어야 한다.

## 산출

    docs/viz/pipeline.html   자립 HTML (외부 요청 없음 · 라이트/다크 대응)

## 사용

    python viz_pipeline.py
    python viz_pipeline.py --out docs/viz/pipeline.html --session-situation on_trail
"""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import anchor_map as AM
import grade_labels as GL

OUT_DEFAULT = os.path.join(_HERE, "docs", "viz", "pipeline.html")

# ── 팔레트 (dataviz 기준 인스턴스 · validator 통과) ─────────
# 증거 등급은 **순서가 있는** 3단이라 단일 색조 ordinal 램프를 쓴다.
EVID_RAMP_LIGHT = {"EXPLICIT": "#1c5cab", "PROXY": "#3987e5", "WEAK_PROXY": "#86b6ef"}
EVID_RAMP_DARK = {"EXPLICIT": "#b7d3f6", "PROXY": "#5598e7", "WEAK_PROXY": "#184f95"}
# 등급(정상/주의/경고/위험)은 상태이므로 상태 팔레트를 쓴다 — 계열색을 쓰지 않는다.
STATUS = {"정상": "#0ca30c", "주의": "#fab219", "경고": "#ec835a", "위험": "#d03b3b"}


# ══════════════════════════════════════════════════════════
#  자료 읽기
# ══════════════════════════════════════════════════════════

def _load_json(name, data_dir):
    p = os.path.join(data_dir, name)
    if not os.path.exists(p):
        return None
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def read_anchors(data_dir):
    """지도가 쓰는 정박점 + 등급. 없는 것은 **없다고 적는다.**"""
    import a1_session_synth as A1S
    ctx = A1S.load_geo_context(data_dir)
    ao = dict(ctx.get("anchor_origin") or {})
    poi = _load_json("hazard_poi.json", data_dir) or []
    clu = _load_json("accident_cluster_anchor.json", data_dir) or {}
    return {
        "poi": [p for p in poi if isinstance(p, dict)],
        "clusters": [c for c in (clu.get("joint") or []) if isinstance(c, dict)],
        # ⚠️ numpy 배열이 올 수 있으므로 `or []` 를 쓰면 진리값 판정에서 터진다.
        "trail_lat": [float(v) for v in (ctx.get("trail_lat") if
                                         ctx.get("trail_lat") is not None else [])],
        "trail_lon": [float(v) for v in (ctx.get("trail_lon") if
                                         ctx.get("trail_lon") is not None else [])],
        "origin": {k: {"raw": str(v), "grade": AM.grade_of(v),
                       "ko": GL.anchor_grade_ko(AM.grade_of(v))}
                   for k, v in ao.items()},
        "data_dir": os.path.basename(os.path.abspath(data_dir)),
    }


def _pick_session_id(out_dir, sessions, situation):
    """등급이 **변하는** 세션을 고른다.

    ⚠️ 종전에 `on_trail` 첫 세션을 그렸더니 등급 띠가 전부 '정상' 이었다.
       정상 산행이니 맞는 결과지만, 그림의 논지가 "같은 분이 윈도우 크기마다
       다르게 읽힌다" 인데 그걸 보여 주지 못한다. **논지를 보여 주는 세션을
       고르되, 고른 기준을 그림에 적는다** — 유리한 사례를 몰래 고르지 않는다.
    """
    import pandas as pd
    cand = sessions[sessions["situation"] == situation]["session_id"].unique() \
        if situation else []
    p = os.path.join(out_dir, "train_ready.csv")
    if os.path.exists(p):
        t = pd.read_csv(p, low_memory=False,
                        usecols=["session_id", "window_size", "y_risk_level"])
        var = (t.groupby("session_id")["y_risk_level"].nunique()
               .sort_values(ascending=False))
        # 요청한 아키타입 안에서 등급이 가장 많이 변하는 세션
        if len(cand):
            inside = var[var.index.isin(cand)]
            if len(inside) and int(inside.iloc[0]) >= 2:
                return int(inside.index[0]), f"{situation} 중 등급 변화 최다"
        if len(var) and int(var.iloc[0]) >= 2:
            sid = int(var.index[0])
            sit = sessions[sessions["session_id"] == sid]["situation"].iloc[0]
            return sid, f"등급 변화 최다 (아키타입 {sit})"
    if len(cand):
        return int(cand[0]), f"{situation} 첫 세션"
    return int(sessions["session_id"].iloc[0]), "첫 세션"


def read_session(out_dir, situation):
    """예시 세션 1건 — 궤적·심박·등급."""
    import pandas as pd
    p = os.path.join(out_dir, "all_sessions.csv")
    if not os.path.exists(p):
        return None
    s = pd.read_csv(p, low_memory=False)
    sid, why = _pick_session_id(out_dir, s, situation)
    d = s[s["session_id"] == sid].sort_values("minute_idx")
    if not len(d):
        return None
    return {
        "session_id": int(sid), "why": why,
        "situation": str(d["situation"].iloc[0]),
        "persona": str(d["persona_name"].iloc[0]),
        "age": int(d["age"].iloc[0]), "gender": str(d["gender"].iloc[0]),
        "minute": [int(v) for v in d["minute_idx"]],
        "lat": [float(v) for v in d["user_lat"]],
        "lon": [float(v) for v in d["user_lon"]],
        "hr": [float(v) for v in d["hr_mean_bpm"]],
        "hr_ratio": [float(v) for v in d["hr_ratio_maxhr"]],
        "hr_z": [float(v) for v in d["hr_z_personal"]],
        "alt": [float(v) for v in d["altitude_m"]],
    }


def read_windows(out_dir, session_id):
    """그 세션의 윈도우 — 크기별 등급 띠."""
    import pandas as pd
    p = os.path.join(out_dir, "train_ready.csv")
    if not os.path.exists(p):
        return None
    # 필요한 컬럼만 읽는다 — 203컬럼 전량을 읽으면 다른 모듈 프레임과 겹쳐 터진다.
    want = ["session_id", "window_size", "window_id", "y_risk_level", "y_f1_rep",
            "hr_mean_bpm__mean", "hr_mean_bpm__max"]
    head = pd.read_csv(p, nrows=0)
    t = pd.read_csv(p, usecols=[c for c in want if c in head.columns],
                    low_memory=False)
    d = t[t["session_id"] == session_id]
    if not len(d):
        return None
    out = {"sizes": sorted(int(v) for v in d["window_size"].unique()), "by_size": {}}
    for sz in out["sizes"]:
        g = d[d["window_size"] == sz].sort_values("window_id")
        out["by_size"][sz] = {
            "n": int(len(g)),
            "label": [str(v) for v in g["y_risk_level"]],
            "rep": [float(v) for v in g["y_f1_rep"]] if "y_f1_rep" in g else [],
            "hr_mean": [float(v) for v in g["hr_mean_bpm__mean"]]
                       if "hr_mean_bpm__mean" in g else [],
            "hr_max": [float(v) for v in g["hr_mean_bpm__max"]]
                      if "hr_mean_bpm__max" in g else [],
        }
    return out


def read_lineage(out_dir):
    """계보에 각인할 **실제 수치**."""
    import csv
    import scenario_spec as SS
    import external_sources as ES

    def _shape(name):
        p = os.path.join(out_dir, name)
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8", newline="") as fp:
            rd = csv.reader(fp)
            header = next(rd, [])
            rows = sum(1 for _ in rd)
        y = [c for c in header if c.startswith("y_")]
        return {"rows": rows, "cols": len(header),
                "x": len(header) - len(y), "y": len(y)}

    sess = _shape("all_sessions.csv")
    train = _shape("train_ready.csv")
    ready = list(getattr(SS, "READY", []) or [])
    struct = list(getattr(SS, "STRUCTURAL_ONLY", []) or [])
    return {
        "sessions": sess, "train": train,
        "n_scenarios": len(SS.REGISTRY),
        "ready": ready, "structural_only": struct,
        "n_sources": len(ES.SOURCES),
        "n_loaded": len(ES.by_status("적재됨")),
        "n_rejected": len(ES.by_status("기각")),
        "db_tables": ("heart_rate_intervals", "spo2_intervals", "step_intervals",
                      "activity_samples", "hiking_sessions",
                      "session_biometric_summary", "environment_logs",
                      "users", "pois", "trail_links"),
        "gated": {k: v for k, v in AM.GATED_BY_ANCHOR.items() if v},
    }


# ══════════════════════════════════════════════════════════
#  SVG 도우미
# ══════════════════════════════════════════════════════════

def _proj(lats, lons, w, h, pad=26):
    """등거리 근사 투영. 경도는 cos(lat) 로 줄인다 — 안 하면 남북으로 눌린다."""
    if not lats:
        return (lambda a, o: (0, 0)), (0, 0, 0, 0)
    la0, la1 = min(lats), max(lats)
    lo0, lo1 = min(lons), max(lons)
    latm = math.radians((la0 + la1) / 2.0)
    kx = math.cos(latm) if abs(math.cos(latm)) > 1e-6 else 1.0
    dx = max((lo1 - lo0) * kx, 1e-9)
    dy = max(la1 - la0, 1e-9)
    sc = min((w - 2 * pad) / dx, (h - 2 * pad) / dy)
    cx, cy = (lo0 + lo1) / 2.0, (la0 + la1) / 2.0

    def f(lat, lon):
        return (w / 2.0 + (lon - cx) * kx * sc, h / 2.0 - (lat - cy) * sc)
    return f, (la0, la1, lo0, lo1)


def _esc(s):
    return html.escape(str(s), quote=True)


def _scalebar(f, la0, lo0, w, h):
    """축척 — 지도에 축척이 없으면 거리를 눈으로 못 읽는다."""
    # 500m 가 화면에서 몇 px 인지 잰다.
    dlat = 500.0 / 111_320.0
    x0, y0 = f(la0, lo0)
    x1, y1 = f(la0 + dlat, lo0)
    px = abs(y0 - y1)
    if px < 8 or px > w * 0.7:
        return ""
    bx, by = 16, h - 16
    return (f'<g class="scale"><line x1="{bx}" y1="{by}" x2="{bx+px:.1f}" y2="{by}"/>'
            f'<line x1="{bx}" y1="{by-4}" x2="{bx}" y2="{by+4}"/>'
            f'<line x1="{bx+px:.1f}" y1="{by-4}" x2="{bx+px:.1f}" y2="{by+4}"/>'
            f'<text x="{bx+px/2:.1f}" y="{by-8}" text-anchor="middle">500 m</text></g>')


# ── 그림 1 — 정박점 지도 ────────────────────────────────────

def fig_anchor_map(A, sess):
    W, H = 620, 420
    poi = A["poi"]
    lats = [p["lat"] for p in poi] + A["trail_lat"]
    lons = [p["lon"] for p in poi] + A["trail_lon"]
    # 세션 궤적은 같은 프레임 안에 있을 때만 그린다 — 다른 산이면 축척이 깨진다.
    in_frame = False
    if sess and lats:
        la0, la1, lo0, lo1 = min(lats), max(lats), min(lons), max(lons)
        m = 0.05
        in_frame = (la0 - m <= min(sess["lat"]) and max(sess["lat"]) <= la1 + m
                    and lo0 - m <= min(sess["lon"]) and max(sess["lon"]) <= lo1 + m)
        if in_frame:
            lats += sess["lat"]
            lons += sess["lon"]
    if not lats:
        return "<p class='empty'>정박점 좌표가 없습니다 — 폴백 환경입니다.</p>", {}

    f, (la0, la1, lo0, lo1) = _proj(lats, lons, W, H)
    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" '
             f'aria-label="정박점 지도 — 위험 POI {len(poi)}점과 지정로">']
    # 지정로
    if len(A["trail_lat"]) > 1:
        pts = " ".join(f"{f(la,lo)[0]:.1f},{f(la,lo)[1]:.1f}"
                       for la, lo in zip(A["trail_lat"], A["trail_lon"]))
        parts.append(f'<polyline class="trail" points="{pts}"/>')
    # 세션 궤적
    if in_frame:
        pts = " ".join(f"{f(la,lo)[0]:.1f},{f(la,lo)[1]:.1f}"
                       for la, lo in zip(sess["lat"], sess["lon"]))
        parts.append(f'<polyline class="track" points="{pts}"/>')
    # POI — 증거 등급 ordinal
    counts = {}
    for p in poi:
        ev = p.get("evidence", "PROXY")
        counts[ev] = counts.get(ev, 0) + 1
        x, y = f(p["lat"], p["lon"])
        tip = (f'{GL.poi_evidence_ko(ev)} · {p.get("poi_name","")} '
               f'({p.get("hazard_type","")})  {p["lat"]:.5f}, {p["lon"]:.5f}')
        parts.append(
            f'<circle class="poi ev-{_esc(ev)}" cx="{x:.1f}" cy="{y:.1f}" r="5.5" '
            f'tabindex="0"><title>{_esc(tip)}</title></circle>')
    parts.append(_scalebar(f, la0, lo0, W, H))
    parts.append("</svg>")
    return "\n".join(parts), counts


def fig_cluster_map(A):
    """전국 사고 클러스터 — 청계산 프레임과 **축척이 다르므로 따로 그린다.**"""
    clu = [c for c in A["clusters"] if c.get("center_lat")]
    if not clu:
        return "<p class='empty'>사고 클러스터 정박점이 없습니다.</p>", 0
    W, H = 300, 420
    lats = [c["center_lat"] for c in clu]
    lons = [c["center_lon"] for c in clu]
    f, (la0, la1, lo0, lo1) = _proj(lats, lons, W, H, pad=20)
    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" '
             f'aria-label="전국 사고 클러스터 {len(clu)}개">']
    for c in sorted(clu, key=lambda c: c.get("density", 0)):
        x, y = f(c["center_lat"], c["center_lon"])
        r = 2.2 + 5.0 * float(c.get("density", 0) or 0)
        tip = (f'{c.get("mountain","")} · 밀도 {c.get("density",0):.2f} · '
               f'심각도 {c.get("severity",0):.2f} · '
               f'실족추락 비 {c.get("fall_ratio",0):.2f}')
        parts.append(f'<circle class="clu" cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" '
                     f'tabindex="0"><title>{_esc(tip)}</title></circle>')
    parts.append("</svg>")
    return "\n".join(parts), len(clu)


# ── 그림 2 — 계보 ──────────────────────────────────────────

def fig_lineage(L):
    W, H = 900, 440
    s, t = L["sessions"], L["train"]
    col = [
        ("① 원천 테이블", [f"safe_db {len(L['db_tables'])}종",
                         "heart_rate_intervals", "spo2_intervals",
                         "step_intervals", "activity_samples",
                         "users · pois · trail_links"]),
        ("② 1분 feature", ["F1 규격 20컬럼",
                          "hr_mean · hr_ratio_maxhr",
                          "hr_z_personal · spo2_min",
                          "steps · speed · 누적",
                          f"세션 {s['rows']:,}행 · {s['cols']}컬럼" if s else "—"]),
        ("③ 윈도우 집계", ["1 · 3 · 5 · 10 · 13분",
                         "mean/max/min/std/slope",
                         "context 는 last",
                         "대표값 = 윈도우 max"]),
        ("④ 시나리오 라벨", [f"{L['n_scenarios']}종 시나리오",
                           f"학습 투입 {len(L['ready'])}/{L['n_scenarios']}",
                           f"X {t['x']} + y {t['y']} = {t['cols']}컬럼" if t else "—",
                           f"{t['rows']:,}행" if t else "—"]),
    ]
    bw, gap, x0, y0, bh = 190, 46, 20, 96, 168
    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" '
             f'aria-label="원천 테이블에서 시나리오 라벨까지의 데이터 계보">']
    parts.append(f'<text class="lin-cap" x="{x0}" y="26">'
                 f'외부 정박점 {L["n_sources"]}건 (적재 {L["n_loaded"]} · '
                 f'기각 {L["n_rejected"]}) 이 ②~④ 의 기준값을 준다</text>')
    for i, (title, lines) in enumerate(col):
        x = x0 + i * (bw + gap)
        parts.append(f'<rect class="lin-box" x="{x}" y="{y0}" width="{bw}" '
                     f'height="{bh}" rx="8"/>')
        parts.append(f'<text class="lin-t" x="{x+14}" y="{y0+26}">{_esc(title)}</text>')
        for j, ln in enumerate(lines):
            parts.append(f'<text class="lin-l" x="{x+14}" y="{y0+50+j*22}">'
                         f'{_esc(ln)}</text>')
        if i < len(col) - 1:
            ax = x + bw
            parts.append(f'<path class="lin-arrow" d="M{ax+6} {y0+bh/2} '
                         f'L{ax+gap-10} {y0+bh/2}"/>')
    # 게이팅 — 정박점이 없으면 어느 컬럼이 비는가
    gy = y0 + bh + 46
    parts.append(f'<text class="lin-t" x="{x0}" y="{gy}">'
                 f'정박점 게이팅 — 근거가 없으면 그 컬럼을 내보내지 않는다</text>')
    items = sorted(L["gated"].items(), key=lambda kv: -len(kv[1]))[:6]
    for j, (anchor, sigs) in enumerate(items):
        yy = gy + 26 + j * 20
        parts.append(f'<text class="lin-g" x="{x0}" y="{yy}">'
                     f'{_esc(anchor)}</text>')
        parts.append(f'<text class="lin-l" x="{x0+150}" y="{yy}">'
                     f'{_esc(" · ".join(sigs[:4]))}'
                     f'{" …" if len(sigs) > 4 else ""}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


# ── 그림 3 — 윈도우 피처 ───────────────────────────────────

def fig_window(sess, win):
    if not sess:
        return "<p class='empty'>세션 산출물이 없습니다.</p>"
    W, H = 900, 440
    pl, pr, pt = 56, 18, 24
    plot_h = 210
    n = len(sess["minute"])
    hr = sess["hr"]
    lo, hi = min(hr) - 4, max(hr) + 4
    xw = W - pl - pr

    def X(i):
        return pl + (xw * i / max(n - 1, 1))

    def Y(v):
        return pt + plot_h - (plot_h * (v - lo) / max(hi - lo, 1e-9))

    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" '
             f'aria-label="한 세션의 분 단위 심박과 그 위를 지나가는 윈도우">']
    # 격자·축
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        y = Y(v)
        parts.append(f'<line class="grid" x1="{pl}" y1="{y:.1f}" x2="{W-pr}" y2="{y:.1f}"/>')
        parts.append(f'<text class="ax" x="{pl-8}" y="{y+4:.1f}" text-anchor="end">'
                     f'{v:.0f}</text>')
    parts.append(f'<text class="ax-t" x="{pl-8}" y="{pt-8}" text-anchor="end">bpm</text>')
    # 윈도우 박스 — 가장 큰 크기 하나를 예시로 겹쳐 보여 준다
    if win and win["sizes"]:
        sz = max(win["sizes"])
        step = max(n // 6, 1)
        for st in range(0, max(n - sz, 1), step):
            x1, x2 = X(st), X(min(st + sz - 1, n - 1))
            parts.append(f'<rect class="winbox" x="{x1:.1f}" y="{pt}" '
                         f'width="{max(x2-x1,2):.1f}" height="{plot_h}"/>')
        parts.append(f'<text class="ax-t" x="{W-pr}" y="{pt-8}" text-anchor="end">'
                     f'윈도우 {sz}분 (예시로 겹쳐 표시)</text>')
    # 심박 선
    pts = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(hr))
    parts.append(f'<polyline class="hr" points="{pts}"/>')
    for i, v in enumerate(hr):
        parts.append(f'<circle class="hrpt" cx="{X(i):.1f}" cy="{Y(v):.1f}" r="4" '
                     f'tabindex="0"><title>{sess["minute"][i]}분 · {v:.1f} bpm · '
                     f'%HRmax {sess["hr_ratio"][i]:.3f} · hr_z {sess["hr_z"][i]:.2f}'
                     f'</title></circle>')
    # 등급 띠 — 크기별로 한 줄씩
    by = pt + plot_h + 34
    parts.append(f'<text class="lin-t" x="{pl}" y="{by-10}">'
                 f'윈도우 크기별 F1 등급 띠 — 같은 분이 크기마다 다르게 읽힌다</text>')
    if win:
        for r, sz in enumerate(win["sizes"]):
            labs = win["by_size"][sz]["label"]
            m = len(labs)
            yy = by + r * 26
            parts.append(f'<text class="ax" x="{pl-8}" y="{yy+13}" text-anchor="end">'
                         f'{sz}분</text>')
            for i, lab in enumerate(labs):
                x1 = pl + xw * i / max(m, 1)
                w = xw / max(m, 1)
                c = STATUS.get(lab, "#898781")
                parts.append(f'<rect class="band" x="{x1:.1f}" y="{yy}" '
                             f'width="{max(w-1.5,1):.1f}" height="18" fill="{c}" '
                             f'tabindex="0"><title>{sz}분 윈도우 #{i} · {_esc(lab)}'
                             f'</title></rect>')
    parts.append("</svg>")
    return "\n".join(parts)


# ══════════════════════════════════════════════════════════
#  페이지
# ══════════════════════════════════════════════════════════

CSS = """
:root{--surface:#fcfcfb;--plane:#f9f9f7;--ink:#0b0b0b;--ink2:#52514e;
 --muted:#898781;--grid:#e1e0d9;--axis:#c3c2b7;--brd:#e1e0d9;
 --ev-EXPLICIT:#1c5cab;--ev-PROXY:#3987e5;--ev-WEAK_PROXY:#86b6ef;
 --trail:#52514e;--track:#eb6834;--clu:#2a78d6;--hr:#2a78d6;--win:#e1e0d9;}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
 --surface:#1a1a19;--plane:#0d0d0d;--ink:#fff;--ink2:#c3c2b7;
 --muted:#898781;--grid:#2c2c2a;--axis:#383835;--brd:#2c2c2a;
 --ev-EXPLICIT:#b7d3f6;--ev-PROXY:#5598e7;--ev-WEAK_PROXY:#184f95;
 --trail:#c3c2b7;--track:#d95926;--clu:#3987e5;--hr:#3987e5;--win:#2c2c2a;}}
:root[data-theme="dark"]{
 --surface:#1a1a19;--plane:#0d0d0d;--ink:#fff;--ink2:#c3c2b7;
 --muted:#898781;--grid:#2c2c2a;--axis:#383835;--brd:#2c2c2a;
 --ev-EXPLICIT:#b7d3f6;--ev-PROXY:#5598e7;--ev-WEAK_PROXY:#184f95;
 --trail:#c3c2b7;--track:#d95926;--clu:#3987e5;--hr:#3987e5;--win:#2c2c2a;}
*{box-sizing:border-box}
body{margin:0;background:var(--plane);color:var(--ink);
 font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans KR",sans-serif}
.wrap{max-width:1000px;margin:0 auto;padding:28px 20px 64px}
h1{font-size:26px;margin:0 0 4px}
h2{font-size:19px;margin:40px 0 6px;padding-top:20px;border-top:1px solid var(--brd)}
p{margin:8px 0}.sub{color:var(--ink2);margin:0 0 20px}
.fig{background:var(--surface);border:1px solid var(--brd);border-radius:10px;
 padding:14px;margin:14px 0;overflow-x:auto}
.fig svg{display:block;width:100%;height:auto;min-width:520px}
/* align-items 기본값 stretch 를 쓰면 짧은 그림 상자가 긴 쪽에 맞춰 늘어나
   아래에 빈 공간이 생긴다. 내용 높이로 둔다. */
.row{display:flex;gap:14px;flex-wrap:wrap;align-items:flex-start}
/* svg 의 min-width 를 상속하면 좁은 상자에서 그림이 잘린다(overflow-x 로
   숨는다) — 나란히 놓는 그림은 상자 폭에 맞춘다. */
.row>.fig{flex:1 1 380px;min-width:0}
.row .fig svg{min-width:0;max-height:480px;margin:0 auto}
.legend{display:flex;gap:16px;flex-wrap:wrap;margin:10px 0 0;padding:0;list-style:none;
 font-size:13px;color:var(--ink2)}
.legend li{display:flex;align-items:center;gap:7px}
.sw{width:12px;height:12px;border-radius:50%;flex:none}
.sw.sq{border-radius:2px}
.note{font-size:13px;color:var(--ink2);margin-top:10px}
.warn{border-left:3px solid #d03b3b;padding-left:12px}
table{border-collapse:collapse;width:100%;font-size:13.5px;margin:12px 0}
th,td{border-bottom:1px solid var(--brd);padding:7px 9px;text-align:left}
th{color:var(--ink2);font-weight:600}
td.num{text-align:right;font-variant-numeric:tabular-nums}
code{background:var(--plane);border:1px solid var(--brd);border-radius:4px;padding:1px 5px;
 font-size:12.5px}
/* SVG */
.trail{fill:none;stroke:var(--trail);stroke-width:2;stroke-dasharray:5 4;opacity:.75}
.track{fill:none;stroke:var(--track);stroke-width:2}
.poi{stroke:var(--surface);stroke-width:2}
.ev-EXPLICIT{fill:var(--ev-EXPLICIT)}.ev-PROXY{fill:var(--ev-PROXY)}
.ev-WEAK_PROXY{fill:var(--ev-WEAK_PROXY)}
.clu{fill:var(--clu);fill-opacity:.55;stroke:var(--surface);stroke-width:1.2}
.scale line{stroke:var(--axis);stroke-width:1.5}
.scale text{fill:var(--muted);font-size:11px}
.grid{stroke:var(--grid);stroke-width:1}
.ax{fill:var(--muted);font-size:11px}.ax-t{fill:var(--ink2);font-size:12px}
.hr{fill:none;stroke:var(--hr);stroke-width:2}
.hrpt{fill:var(--hr);stroke:var(--surface);stroke-width:2}
.winbox{fill:var(--win);fill-opacity:.55;stroke:var(--axis);stroke-width:1}
.band{stroke:var(--surface);stroke-width:1}
.lin-box{fill:none;stroke:var(--axis);stroke-width:1.5}
.lin-t{fill:var(--ink);font-size:13.5px;font-weight:600}
.lin-l{fill:var(--ink2);font-size:12.5px}
.lin-g{fill:var(--ink);font-size:12.5px;font-family:ui-monospace,monospace}
.lin-cap{fill:var(--ink2);font-size:12.5px}
.lin-arrow{stroke:var(--axis);stroke-width:1.5;fill:none;
 marker-end:url(#a)}
.empty{color:var(--muted);font-size:13.5px}
circle:focus,rect:focus{outline:2px solid var(--ink);outline-offset:1px}
"""

MARKER = ('<svg width="0" height="0" style="position:absolute"><defs>'
          '<marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" '
          'markerHeight="7" orient="auto"><path d="M0 0 L8 4 L0 8 z" '
          'fill="currentColor" style="fill:var(--axis)"/></marker></defs></svg>')


def far_note(far):
    """오경보율을 **이 환경에서 재서** 문장에 넣는다. 못 재면 그렇다고 적는다."""
    if not far:
        return " (오경보율은 <code>python false_alarm.py</code> 로 재십시오)"
    sizes = sorted(far, key=int)
    lo, hi = far[sizes[0]], far[sizes[-1]]
    ratio = (hi / lo) if lo > 0 else None
    r = f" · {ratio:.1f}배" if ratio else ""
    return (f" — <strong>이 환경 실측: {sizes[0]}분 {lo*100:.3f}% → "
            f"{sizes[-1]}분 {hi*100:.3f}%{r}</strong>")


def read_far(out_dir):
    """윈도우 크기별 오경보율. 정의는 false_alarm 이 정본이다(사본을 만들지 않는다)."""
    try:
        import false_alarm as FA
        df = FA.load_with_archetype(os.path.join(out_dir, "train_ready.csv"),
                                    os.path.join(out_dir, "all_sessions.csv"))
        rep = FA.report(df, order_col="window_id")
        return {k: v["window"]["rate"] for k, v in rep["by_size"].items()
                if v["window"]["rate"] == v["window"]["rate"]}
    except Exception:
        return {}


def render(A, sess, win, L, args, FAR=None):
    FAR = FAR or {}
    map_svg, ev_counts = fig_anchor_map(A, sess)
    clu_svg, n_clu = fig_cluster_map(A)
    fallback = [k for k, v in A["origin"].items()
                if v["grade"] in AM.UNGROUNDED]

    P = []
    a = P.append
    a("<title>Input 파이프라인 가시화</title>")
    a(f"<style>{CSS}</style>")
    a(MARKER)
    a('<div class="wrap">')
    a("<h1>Input 파이프라인 가시화</h1>")
    a(f'<p class="sub">정박점 세트 <code>{_esc(A["data_dir"])}</code> · '
      f'그림은 정박점 파일에서 생성된다 — <code>viz_pipeline.py</code></p>')

    if fallback:
        a('<p class="note warn">⚠️ <strong>이 그림은 폴백 정박점을 포함한다</strong> — '
          + ", ".join(f"<code>{_esc(k)}</code>" for k in sorted(fallback))
          + ". 발표에 쓸 그림은 정박점 실파일이 있는 환경에서 다시 생성해야 한다.</p>")

    # ── 그림 1
    a("<h2>그림 1 — 정박점은 실좌표 위에 있다</h2>")
    a("<p>왼쪽은 대상 산 프레임(위험 POI·지정로·예시 세션 궤적), "
      "오른쪽은 전국 사고 클러스터다. <strong>축척이 달라 한 장에 겹치지 않는다.</strong></p>")
    a('<div class="row">')
    a(f'<div class="fig">{map_svg}'
      '<ul class="legend">'
      + "".join(f'<li><span class="sw" style="background:var(--ev-{k})"></span>'
                f'{GL.poi_evidence_ko(k)} {v}점</li>'
                for k, v in sorted(ev_counts.items(),
                                   key=lambda kv: ("EXPLICIT", "PROXY",
                                                   "WEAK_PROXY").index(kv[0])))
      + '<li><span class="sw sq" style="background:var(--trail)"></span>지정로</li>'
      + '<li><span class="sw sq" style="background:var(--track)"></span>세션 궤적</li>'
      + "</ul></div>")
    a(f'<div class="fig">{clu_svg}'
      f'<ul class="legend"><li><span class="sw" style="background:var(--clu)">'
      f'</span>사고 클러스터 {n_clu}개 · 원 크기 = 밀도</li></ul></div>')
    a("</div>")

    a("<table><thead><tr><th>정박점</th><th>등급</th><th>내용</th></tr></thead><tbody>")
    for k in sorted(A["origin"]):
        v = A["origin"][k]
        a(f"<tr><td><code>{_esc(k)}</code></td>"
          f"<td>{_esc(v['grade'])} — {_esc(v['ko'])}</td>"
          f"<td>{_esc(v['raw'][:110])}</td></tr>")
    a("</tbody></table>")
    a('<p class="note">증거 등급은 <strong>순서가 있다</strong>(명시 &gt; 추정 &gt; '
      '약한추정)—그래서 색을 하나의 색조로 진하기만 바꿔 표현한다. '
      '약한추정은 철조망·경계석처럼 <strong>위험 시설이 아닐 수도 있는</strong> 점이다.</p>')

    # ── 그림 2
    a("<h2>그림 2 — 원천 테이블에서 시나리오 라벨까지</h2>")
    a("<p>각 단계의 <strong>실제 행·컬럼 수</strong>를 붙였다. "
      "맨 아래가 이 파이프라인의 핵심 장치다 — 근거가 없으면 그 컬럼을 내보내지 않는다.</p>")
    a(f'<div class="fig">{fig_lineage(L)}</div>')
    if L["train"]:
        a(f'<p class="note">학습셋 {L["train"]["rows"]:,}행 × '
          f'{L["train"]["cols"]}컬럼 (X {L["train"]["x"]} + y {L["train"]["y"]}) · '
          f'학습 투입 {len(L["ready"])}/{L["n_scenarios"]}종'
          + (f' · 구조 검증만 {", ".join(L["structural_only"])}'
             if L["structural_only"] else "") + "</p>")

    # ── 그림 3
    a("<h2>그림 3 — 윈도우 피처가 무엇인가</h2>")
    a("<p>한 시점의 심박만 보면 위험이 안 보인다. <strong>구간</strong>을 봐야 보인다. "
      "그래서 분 단위 신호 위를 윈도우가 지나가고, 윈도우마다 "
      "mean·max·min·std·기울기를 낸다. 대표값은 윈도우 안의 <strong>최댓값</strong>이다.</p>")
    if sess:
        a(f'<p class="note">예시 세션 <code>{sess["session_id"]}</code> · '
          f'아키타입 <code>{_esc(sess["situation"])}</code> · '
          f'{sess["age"]}세 {_esc(sess["gender"])} · {len(sess["minute"])}분 · '
          f'<strong>고른 기준: {_esc(sess.get("why",""))}</strong> — '
          f'등급이 변하지 않는 세션을 그리면 그림의 논지를 보여 줄 수 없어서 '
          f'기준을 두고 골랐고, 그 기준을 여기 적는다</p>')
    a(f'<div class="fig">{fig_window(sess, win)}'
      '<ul class="legend">'
      + "".join(f'<li><span class="sw sq" style="background:{c}"></span>{k}</li>'
                for k, c in STATUS.items())
      + "</ul></div>")
    # 🔴 수치를 문장에 박지 않는다. **이 환경에서 재서** 넣는다.
    #    종전에 "1분 0.081% → 13분 1.433%" 를 박아 뒀는데 그건 폴백 정박점 환경의
    #    값이었고, 실 정박점 환경에서는 2.061% → 13.554% 였다(25배 차이).
    #    정박점이 다르면 수치도 다르다 — 그걸 문장에 적으면 거짓말이 된다.
    a(f'<p class="note">아래 띠에서 <strong>같은 분이 윈도우 크기마다 다르게 읽히는 것'
      f'</strong>을 볼 수 있다. 대표값이 최댓값이라 큰 윈도우는 그 안에 1분이라도 높은 '
      f'값이 있으면 전체가 그 등급이 된다. 오경보율을 말할 때 <strong>어느 윈도우인지 '
      f'함께 말해야 하는 이유</strong>가 이것이다{far_note(FAR)}</p>')

    a("</div>")
    return "\n".join(P)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.path.join(_HERE, "data"))
    ap.add_argument("--out-dir", default=os.path.join(_HERE, "out"))
    ap.add_argument("--out", default=OUT_DEFAULT)
    ap.add_argument("--session-situation", default="on_trail")
    a = ap.parse_args(argv)

    A = read_anchors(a.data_dir)
    sess = read_session(a.out_dir, a.session_situation)
    win = read_windows(a.out_dir, sess["session_id"]) if sess else None
    L = read_lineage(a.out_dir)
    FAR = read_far(a.out_dir)

    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fp:
        fp.write(render(A, sess, win, L, a, FAR))
    print(f"wrote {os.path.relpath(a.out, _HERE)}  "
          f"(POI {len(A['poi'])}점 · 클러스터 {len(A['clusters'])}개"
          + (f" · 예시 세션 {sess['session_id']}" if sess else "") + ")")
    return 0


if __name__ == "__main__":
    sys.exit(main())
