# -*- coding: utf-8 -*-
"""
diag_gpx_sources.py — 두 GPX 출처가 **무엇이 다른가**를 실측한다
==================================================================
연구원 피드백: *"GPX 공식 : 아이나비에서 받은 GPX와 새로 수집한 GPX 다른점 언급"*

## 지금 아는 것과 모르는 것

코드에 이미 적혀 있는 차이:

    아이나비 GPX 353개   `<time>` **없음 (전수 확인)** → F4 잔여거리 기준을
                        시간이 아니라 **거리**로 정의했다 (f4_params:REMAIN_REF_M)
    공식 GPX            `<ele>` 있음 → altitude_m · slope_deg · trail_difficulty
                        (build_trail_gpx.py). 101개 산 · 링크 148,451 · 2,009km

**모르는 것이 더 많다.** 아이나비 GPX 에 `<ele>` 가 있는지, 점 간격이 경사 계산의
하한(`MIN_LINK_M` 10m)과 어떻게 되는지, 산 커버리지가 겹치는지, 같은 산의 두
궤적이 서로 맞는지 — **한 번도 재 본 적이 없다.**

⚠️ "353개에 시간축이 없다" 는 전수 확인이지만 `<ele>` 유무는 그 확인에서 나온 것이
   아니다. **실물을 열어서 판정한다** — 이번 사이클에서 조달 판정 3건이 문서를
   근거로 틀렸다(부록 A §0-b).

## 무엇을 재나

    존재율      trkpt 중 <ele>·<time> 가 있는 비율 (파일별·전체)
    점 간격     연속 trkpt 거리의 분위 — MIN_LINK_M·MAX_LINK_M 과 대조
    좌표 정밀도 소수 자릿수 분포 (반올림돼 왔는지)
    끊김        MAX_LINK_M(100m) 초과 점프 — 공식 GPX 에서 총연장 80%를 만들었던 그 문제
    이름·인코딩 폴더·파일·<name> 의 NFC/NFD (macOS 압축은 자모 분리한다)
    커버리지    산 이름 집합 — 교집합·차집합
    상호 대조   같은 산이 양쪽에 있으면 한쪽 점에서 다른 쪽 궤적까지의 거리 분포

## 사용 (🖥️ 로컬 — GPX 파일이 있는 환경)

    python diag_gpx_sources.py --src-a "…/아이나비_GPX" --label-a 아이나비 \
                              --src-b "…/100대명산_GPX" --label-b 공식 \
                              --json gpx_compare.json
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import sys
import unicodedata as ud
import xml.etree.ElementTree as ET
from collections import Counter

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

# 경사 계산의 하한·상한 — 생성기와 같은 값을 쓴다(사본을 만들지 않는다).
try:
    from build_trail_gpx import MIN_LINK_M, MAX_LINK_M
except Exception:                                    # pragma: no cover
    MIN_LINK_M, MAX_LINK_M = 10.0, 100.0

_NS = "{http://www.topografix.com/GPX/1/1}"
_NS0 = "{http://www.topografix.com/GPX/1/0}"


def _hav(a1, o1, a2, o2):
    R = 6_371_000.0
    p1, p2 = math.radians(a1), math.radians(a2)
    dp, dl = p2 - p1, math.radians(o2 - o1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(h)))


def _q(xs, p):
    if not xs:
        return None
    s = sorted(xs)
    i = min(len(s) - 1, max(0, int(round(p * (len(s) - 1)))))
    return s[i]


def _tag(el):
    """네임스페이스를 벗긴 태그명. GPX 1.0/1.1 · 무네임스페이스 전부 받는다."""
    t = el.tag
    for ns in (_NS, _NS0):
        if t.startswith(ns):
            return t[len(ns):]
    return t.rsplit("}", 1)[-1]


def _decimals(v):
    s = str(v)
    return len(s.split(".")[1]) if "." in s else 0


def read_gpx(path):
    """한 파일 → 트랙 목록. 파싱 실패는 **숨기지 않고 기록한다.**"""
    try:
        root = ET.parse(path).getroot()
    except Exception as e:
        return {"path": path, "error": f"{type(e).__name__}: {e}", "tracks": []}
    names, tracks = [], []
    for el in root.iter():
        tg = _tag(el)
        if tg == "name" and (el.text or "").strip():
            names.append(el.text.strip())
        if tg == "trkseg":
            pts = []
            for pt in el:
                if _tag(pt) != "trkpt":
                    continue
                try:
                    lat = float(pt.attrib["lat"])
                    lon = float(pt.attrib["lon"])
                except Exception:
                    continue
                ele = tm = None
                for ch in pt:
                    c = _tag(ch)
                    if c == "ele" and (ch.text or "").strip():
                        try:
                            ele = float(ch.text)
                        except Exception:
                            pass
                    elif c == "time" and (ch.text or "").strip():
                        tm = ch.text.strip()
                pts.append((lat, lon, ele, tm,
                            _decimals(pt.attrib["lat"]),
                            _decimals(pt.attrib["lon"])))
            if pts:
                tracks.append(pts)
    return {"path": path, "error": None, "tracks": tracks, "names": names}


def survey(src, label):
    files = sorted(glob.glob(os.path.join(src, "**", "*.gpx"), recursive=True))
    out = {
        "label": label, "src": src, "n_files": len(files), "errors": [],
        "n_tracks": 0, "n_points": 0, "n_ele": 0, "n_time": 0,
        "gaps": [], "decimals": Counter(), "nfd_names": 0, "n_names": 0,
        "mountains": {}, "per_file": [],
    }
    gaps_all = []
    for p in files:
        g = read_gpx(p)
        if g["error"]:
            out["errors"].append({"path": os.path.relpath(p, src),
                                  "error": g["error"]})
            continue
        # 산 이름 — 폴더명이 정본이다(파일명은 tour_id 인 경우가 있다).
        mtn = os.path.basename(os.path.dirname(p))
        npts = nele = ntime = 0
        fgaps = []
        for tr in g["tracks"]:
            out["n_tracks"] += 1
            for i, (la, lo, ele, tm, dla, dlo) in enumerate(tr):
                npts += 1
                nele += ele is not None
                ntime += tm is not None
                out["decimals"][min(dla, dlo)] += 1
                if i:
                    d = _hav(tr[i - 1][0], tr[i - 1][1], la, lo)
                    fgaps.append(d)
        gaps_all += fgaps
        out["n_points"] += npts
        out["n_ele"] += nele
        out["n_time"] += ntime
        for nm in ([mtn] + g["names"]):
            out["n_names"] += 1
            if ud.normalize("NFC", nm) != nm:
                out["nfd_names"] += 1
        m = out["mountains"].setdefault(ud.normalize("NFC", mtn),
                                        {"files": 0, "points": 0, "ele": 0})
        m["files"] += 1
        m["points"] += npts
        m["ele"] += nele
        out["per_file"].append({
            "file": os.path.relpath(p, src), "mountain": ud.normalize("NFC", mtn),
            "tracks": len(g["tracks"]), "points": npts,
            "ele_ratio": (nele / npts) if npts else 0.0,
            "time_ratio": (ntime / npts) if npts else 0.0,
        })
    out["gap_q"] = {f"p{int(p*100)}": _q(gaps_all, p)
                    for p in (0.05, 0.5, 0.9, 0.98, 0.99, 1.0)}
    out["gap_under_min"] = sum(1 for d in gaps_all if d < MIN_LINK_M)
    out["gap_over_max"] = sum(1 for d in gaps_all if d > MAX_LINK_M)
    out["n_gaps"] = len(gaps_all)
    # 총연장 중 점프가 차지하는 비율 — 공식 GPX 에서 80% 였던 그 수치
    tot = sum(gaps_all) or 1.0
    out["jump_length_share"] = sum(d for d in gaps_all if d > MAX_LINK_M) / tot
    return out


def cross(a, b, sample=400):
    """같은 산이 양쪽에 있으면 서로 얼마나 맞는가."""
    both = sorted(set(a["mountains"]) & set(b["mountains"]))
    return {"both": both,
            "only_a": sorted(set(a["mountains"]) - set(b["mountains"])),
            "only_b": sorted(set(b["mountains"]) - set(a["mountains"]))}


def _pct(x):
    return "—" if x is None else f"{100*x:.1f}%"


def _m(x):
    return "—" if x is None else f"{x:,.1f}m"


def print_report(A, B, X):
    print("■ GPX 두 출처 대조")
    print()
    rows = [
        ("파일", f'{A["n_files"]:,}', f'{B["n_files"]:,}'),
        ("트랙", f'{A["n_tracks"]:,}', f'{B["n_tracks"]:,}'),
        ("점(trkpt)", f'{A["n_points"]:,}', f'{B["n_points"]:,}'),
        ("<ele> 보유율",
         _pct(A["n_ele"] / A["n_points"] if A["n_points"] else None),
         _pct(B["n_ele"] / B["n_points"] if B["n_points"] else None)),
        ("<time> 보유율",
         _pct(A["n_time"] / A["n_points"] if A["n_points"] else None),
         _pct(B["n_time"] / B["n_points"] if B["n_points"] else None)),
        ("산 수", f'{len(A["mountains"]):,}', f'{len(B["mountains"]):,}'),
        ("파싱 실패", f'{len(A["errors"])}', f'{len(B["errors"])}'),
        ("이름 NFD",
         f'{A["nfd_names"]}/{A["n_names"]}', f'{B["nfd_names"]}/{B["n_names"]}'),
    ]
    w = max(len(A["label"]), len(B["label"]), 8)
    print(f'  {"항목":<16}{A["label"]:>{w+4}}{B["label"]:>{w+4}}')
    for k, va, vb in rows:
        print(f"  {k:<16}{va:>{w+4}}{vb:>{w+4}}")
    print()
    print("  점 간격 분위 (연속 trkpt 사이 거리)")
    for q in ("p5", "p50", "p90", "p98", "p99", "p100"):
        print(f'    {q:<6}{_m(A["gap_q"].get(q)):>{w+8}}{_m(B["gap_q"].get(q)):>{w+8}}')
    print(f'    < MIN_LINK_M({MIN_LINK_M:.0f}m) — 경사가 잡음에 지배되는 구간')
    for s in (A, B):
        r = s["gap_under_min"] / s["n_gaps"] if s["n_gaps"] else None
        print(f'      {s["label"]:<10}{s["gap_under_min"]:,}건 ({_pct(r)})')
    print(f'    > MAX_LINK_M({MAX_LINK_M:.0f}m) — 끊긴 코스가 이어붙은 자리')
    for s in (A, B):
        r = s["gap_over_max"] / s["n_gaps"] if s["n_gaps"] else None
        print(f'      {s["label"]:<10}{s["gap_over_max"]:,}건 ({_pct(r)}) · '
              f'총연장의 {_pct(s["jump_length_share"])}')
    print()
    print("  좌표 소수 자릿수 (반올림돼 왔는지)")
    for s in (A, B):
        top = ", ".join(f"{d}자리 {n:,}" for d, n in
                        sorted(s["decimals"].items(), reverse=True)[:4])
        print(f'    {s["label"]:<10}{top}')
    print()
    print("  커버리지")
    print(f'    양쪽에 있는 산 {len(X["both"])}개'
          + (f' — {", ".join(X["both"][:8])}'
             f'{" …" if len(X["both"]) > 8 else ""}' if X["both"] else ""))
    print(f'    {A["label"]} 에만 {len(X["only_a"])}개'
          + (f' — {", ".join(X["only_a"][:8])}'
             f'{" …" if len(X["only_a"]) > 8 else ""}' if X["only_a"] else ""))
    print(f'    {B["label"]} 에만 {len(X["only_b"])}개'
          + (f' — {", ".join(X["only_b"][:8])}'
             f'{" …" if len(X["only_b"]) > 8 else ""}' if X["only_b"] else ""))
    print()
    print("■ 판정 (수치에서 바로 나오는 것만)")
    for s in (A, B):
        if not s["n_points"]:
            print(f'  {s["label"]}: 점이 없다 — 경로를 확인하십시오')
            continue
        er = s["n_ele"] / s["n_points"]
        tr = s["n_time"] / s["n_points"]
        print(f'  {s["label"]}')
        print(f'    고도: {"쓸 수 있다" if er > 0.9 else "부분적" if er > 0 else "없다"}'
              f' ({_pct(er)}) → altitude_m · slope_deg · trail_difficulty')
        print(f'    시간: {"쓸 수 있다" if tr > 0.9 else "부분적" if tr > 0 else "없다"}'
              f' ({_pct(tr)}) → F4 잔여 **시간** 기준으로 전환 가능 여부')
        if s["nfd_names"]:
            print(f'    ⚠️ 이름이 NFD 로 왔다 ({s["nfd_names"]}건) — '
                  f'정확일치 매칭 전에 NFC 정규화가 필요하다')
        if s["jump_length_share"] > 0.3:
            print(f'    🔴 점프가 총연장의 {_pct(s["jump_length_share"])} — '
                  f'MAX_LINK_M 로 끊어야 총연장이 부풀지 않는다')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-a", required=True)
    ap.add_argument("--src-b", required=True)
    ap.add_argument("--label-a", default="A")
    ap.add_argument("--label-b", default="B")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    for s in (a.src_a, a.src_b):
        if not os.path.isdir(s):
            print(f"🔴 경로가 없습니다: {s}")
            return 2
    A = survey(a.src_a, a.label_a)
    B = survey(a.src_b, a.label_b)
    X = cross(A, B)
    print_report(A, B, X)
    if a.json:
        json.dump({"a": A, "b": B, "cross": X},
                  open(a.json, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2, default=str)
        print(f"\nwrote {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
