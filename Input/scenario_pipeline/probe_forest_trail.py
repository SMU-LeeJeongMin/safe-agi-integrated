# -*- coding: utf-8 -*-
"""
probe_forest_trail.py — 산림빅데이터거래소 등산로 dbf 를 **대상 산으로 좁혀** 잰다
================================================================================
`probe_trail_difficulty.py` 는 "난이도 컬럼이 있는가" 를 전국 단위로 물었다.
답은 나왔지만 두 가지가 남았다.

  ① `PMNTN_DFFL` 전국 분포가 쉬움 98.5% 다. **북한산 540행 안에서도 그런가?**
     전국이 한쪽으로 쏠려도 대상 산 안에서 갈리면 정박점이 된다.
  ② 같은 표에 `PMNTN_UPPL` · `PMNTN_GODN`(상행·하행)이 있다.
     `f3_params.DESCENT_SPEED_FACTOR` 는 지금 **근거 없이 1.0** 이고,
     주석이 "GIS FLINK 방향별 소요시간 확인 후 교체" 라고 적어 둔 자리다.

이 프로브는 **답을 만들지 않는다.** 대상 산의 행을 그대로 꺼내 세고,
컬럼이 무엇인지(시간인지 거리인지 문자열인지) 값으로 보여 준다.
해석은 사람이 보고 정한다 — 이름으로 유형을 단정하지 않는다.

## 사용

    python probe_forest_trail.py --src "<대시보드 폴더>" --mountain 북한산
"""
from __future__ import annotations
import sys
import argparse, io, json, os, statistics, zipfile

TARGET_DBF = "TB_FGDI_WG_MT_WAY_ALL"


def _repair(name):
    if all(ord(c) < 128 for c in name):
        return name
    try:
        fixed = name.encode("cp437").decode("cp949")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name
    hg = lambda t: any("가" <= c <= "힣" for c in t)
    return fixed if hg(fixed) and not hg(name) else name


def find_dbf(src):
    """--src 아래(중첩 zip 포함)에서 등산로 dbf 를 찾는다."""
    for dp, _, fns in os.walk(src):
        for fn in fns:
            p = os.path.join(dp, fn)
            if fn.lower().endswith(".dbf") and TARGET_DBF in fn.upper():
                return open(p, "rb").read(), fn
            if fn.lower().endswith(".zip"):
                try:
                    with zipfile.ZipFile(p) as z:
                        for i in z.infolist():
                            nm = _repair(i.filename)
                            if nm.lower().endswith(".dbf") and TARGET_DBF in nm.upper():
                                return z.read(i), f"{fn}!{nm}"
                except Exception:
                    continue
    return None, None


def read_rows(raw, mountain=None):
    import shapefile
    r = enc = None
    for e in ("cp949", "euc-kr", "utf-8"):
        try:
            rr = shapefile.Reader(dbf=io.BytesIO(raw), encoding=e, encodingErrors="strict")
            _ = rr.record(0) if len(rr) else None
            r, enc = rr, e
            break
        except Exception:
            continue
    if r is None:
        raise SystemExit("dbf 를 읽지 못했습니다 (cp949/euc-kr/utf-8 전부 실패)")
    cols = [f[0] for f in r.fields[1:]]
    mcol = next((c for c in cols if c.upper() == "MNTN_NM"), None)
    out, total = [], 0
    for rec in r.iterRecords():
        total += 1
        d = dict(zip(cols, list(rec)))
        if mountain and mcol and mountain not in str(d.get(mcol) or ""):
            continue
        out.append(d)
    return cols, out, total, enc


def _num(v):
    try:
        f = float(str(v).strip())
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def describe(col, values):
    """이 컬럼이 무엇인지 **값으로** 보여 준다. 이름으로 단정하지 않는다."""
    vals = [v for v in values if str(v).strip() not in ("", "None")]
    if not vals:
        return {"n": 0, "kind": "전량 결측"}
    nums = [_num(v) for v in vals]
    numeric = [x for x in nums if x is not None]
    uniq = {}
    for v in vals:
        s = str(v).strip()
        uniq[s] = uniq.get(s, 0) + 1
    info = {"n": len(vals), "n_unique": len(uniq),
            "top": dict(sorted(uniq.items(), key=lambda kv: -kv[1])[:8])}
    if len(numeric) == len(vals) and numeric:
        info["kind"] = "수치"
        info["min"] = min(numeric); info["max"] = max(numeric)
        info["p50"] = statistics.median(numeric)
        info["mean"] = sum(numeric) / len(numeric)
    else:
        info["kind"] = "문자"
    return info


# ══════════════════════════════════════════════════════════
#  Windows 파이프 자기방어 — 감싸 실행이 아니어도 죽지 않는다
# ══════════════════════════════════════════════════════════
# 🔴 [14차, 세 번째] 11차에 `build_anchor_sets._child_env()` 로 자식의
#    PYTHONIOENCODING 을 고정했다. 그런데 그건 **부르는 쪽**의 방어라,
#    이 스크립트를 직접 파이프로 돌리면(테스트·리다이렉트) 그대로 죽는다.
#
#      UnicodeEncodeError: 'cp949' codec can't encode character '\u26a0'
#
#    출력이 죽는 것과 계산이 틀린 것은 다르지만, **사람이 결과를 못 본다**는
#    점에서는 같다. 부르는 쪽에 기대지 않고 여기서도 막는다.
def _utf8_stdout():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


_utf8_stdout()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--mountain", default="북한산")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    raw, where = find_dbf(a.src)
    if raw is None:
        raise SystemExit(
            f"{TARGET_DBF} dbf 를 찾지 못했습니다: {a.src}\n"
            "  (zip 은 풀지 않아도 됩니다 — 안까지 봅니다)")
    cols, rows, total, enc = read_rows(raw, a.mountain)
    print(f"■ {where}  [{enc}]  전국 {total:,}행 → {a.mountain} **{len(rows):,}행**\n")
    if not rows:
        raise SystemExit(f"{a.mountain} 행이 0 입니다 — 이 표로는 못 붙습니다.")

    print("── 컬럼별 (대상 산 안에서) " + "─" * 34)
    stats = {}
    for c in cols:
        d = describe(c, [r[c] for r in rows])
        stats[c] = d
        if d["n"] == 0:
            print(f"  {c:<14} 전량 결측")
            continue
        head = ", ".join(f"{k}={v}" for k, v in list(d["top"].items())[:5])
        extra = ""
        if d["kind"] == "수치":
            extra = f"  min {d['min']:g} · p50 {d['p50']:g} · max {d['max']:g}"
        print(f"  {c:<14} {d['kind']} 고유 {d['n_unique']:<5}{extra}")
        print(f"  {'':<14}   {head}")

    # ── ① 난이도가 대상 산 안에서 갈리는가 ───────────────────
    print("\n── ① 난이도 " + "─" * 47)
    dcol = next((c for c in cols if "DFFL" in c.upper()), None)
    if not dcol:
        print("  난이도 컬럼 없음")
    else:
        d = stats[dcol]
        share = max(d["top"].values()) / d["n"] if d["n"] else 1.0
        print(f"  {dcol}  {d['top']}")
        print(f"  최빈값 점유 {share*100:.1f}%")
        if d["n_unique"] < 2:
            print("  🔴 한 값뿐이다 — 이 산에서는 상수다. 라벨을 못 가른다.")
        elif share > 0.95:
            print("  🔴 여전히 쏠려 있다 — 등급이지만 변별력이 거의 없다.")
        else:
            print("  🟢 갈린다 — F4_trail_difficulty 정박 가능.")

    # ── ② 상행/하행 — 하산 속도비 ────────────────────────────
    print("\n── ② 상행·하행 (F3 DESCENT_SPEED_FACTOR) " + "─" * 19)
    up = next((c for c in cols if "UPPL" in c.upper()), None)
    dn = next((c for c in cols if "GODN" in c.upper()), None)
    ratio = None
    if not (up and dn):
        print("  상행/하행 컬럼 없음")
    else:
        print(f"  {up}: {stats[up]['kind']} · 예시 {list(stats[up]['top'])[:4]}")
        print(f"  {dn}: {stats[dn]['kind']} · 예시 {list(stats[dn]['top'])[:4]}")
        pairs = [(u, g) for u, g in ((_num(r[up]), _num(r[dn])) for r in rows)
                 if u and g and u > 0 and g > 0]
        if not pairs:
            print("  ⚠️ 수치로 짝지을 수 있는 행이 없다 — 시간이 아니라 다른 값일 수 있다.")
            print("     위 예시를 보고 무엇인지 먼저 정하십시오.")
        else:
            rs = sorted(u / g for u, g in pairs)
            ratio = statistics.median(rs)
            print(f"  짝 지어진 행 {len(pairs):,} / {len(rows):,}")
            print(f"  상행÷하행  p25 {rs[len(rs)//4]:.3f} · **중위 {ratio:.3f}** · "
                  f"p75 {rs[3*len(rs)//4]:.3f}")
            print("  ⚠️ 두 값이 '소요시간(분)' 일 때만 이것이 속도비다.")
            print("     거리·표고차라면 다른 뜻이다 — 위 예시로 먼저 확인하십시오.")
            if ratio > 1.02:
                print(f"  🟢 하산이 {1/ratio:.2f}배 시간 → 하산이 더 빠르다. "
                      f"DESCENT_SPEED_FACTOR 후보 {ratio:.3f}")
            elif ratio < 0.98:
                print("  🟡 상행이 더 빠르게 나온다 — 통례와 반대다. 컬럼 뜻을 재확인할 것.")
            else:
                print("  ⬜ 1.0 근처 — 현행 고정값과 다르지 않다(그 자체가 근거가 된다).")

    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"source": where, "encoding": enc, "mountain": a.mountain,
                       "n_total": total, "n_target": len(rows), "columns": cols,
                       "stats": stats, "descent_ratio_median": ratio,
                       "sample_rows": rows[:5]}, f, ensure_ascii=False, indent=1)
        print(f"\nwrote data → {a.out}")


if __name__ == "__main__":
    main()
