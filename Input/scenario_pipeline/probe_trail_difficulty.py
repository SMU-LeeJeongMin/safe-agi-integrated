# -*- coding: utf-8 -*-
"""
probe_trail_difficulty.py — 공개 등산로 데이터에 **난이도가 있는가**를 잰다
============================================================================
`F4_trail_difficulty` 는 지금 `PROJECT_DERIVED` 다.

    실측 GPX 링크 경사 x **규격 경계**(SLOPE_LO 10° / SLOPE_HI 35°) → 1~4

재료는 실측이지만 1~4 로 자르는 경계는 우리가 정했다. 그래서 실측이라고
부르지 않는다. 공개 데이터에 **난이도 등급 컬럼**이 있으면 그 자리를 대신하고
등급이 `OFFICIAL_DERIVED` 로 올라간다.

이 프로브는 답을 만들지 않는다. **컬럼이 있는지 세고, 없으면 없다고 말한다.**
'찾아봤고 안 됐다' 도 근거이므로 결과는 등재부에 기각으로 남는다.

## 사용

    python probe_trail_difficulty.py --src "C:\\Users\\user\\Downloads\\대시보드"

--src 아래를 재귀로 훑는다. 다음을 **전부** 읽는다.

  · `.csv` / `.tsv`
  · **확장자 없는 텍스트 파일** — 공공데이터 배포본에 흔하다
    (실제로 `age_band gender` · `poi` · `정상과 입구` 가 그랬다)
  · `.zip` 안의 위 파일들 — **풀지 않고 그대로 읽는다.**
    등산로 3종이 전부 중첩 zip 이었다. "zip 은 미리 푸십시오" 라고 해 놓고
    한 겹만 풀리는 상황을 만들면, 조사하지 못한 것을 '없다' 로 착각한다.
  · `.shp` 동반 `.dbf` 속성표 — 등산로 공간데이터의 난이도는 여기 있다

⚠️ **읽지 못한 파일은 세어서 보고한다.** 못 읽고 '난이도 없음' 이라고 답하면
   조사한 척이 된다.
"""
from __future__ import annotations
import argparse, csv, io, json, os, sys, zipfile

# 난이도로 읽힐 만한 컬럼명 후보. 이름으로 **찾기만** 하고, 값의 해석은
# 사람이 본 뒤에 정한다 — 이름으로 유형을 단정하지 않는다(11차 원칙).
NAME_HINTS = ("난이도", "난도", "등급", "difficulty", "level", "grade",
              "코스구분", "course", "walk", "소요", "길이", "거리")
VALUE_HINTS = ("상", "중", "하", "쉬움", "보통", "어려움", "초급", "중급", "고급")

ENCODINGS = ("utf-8-sig", "cp949", "euc-kr", "utf-8")


def _decode(raw):
    for enc in ENCODINGS:
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8(replace)"


def _looks_like_delimited(raw):
    """확장자가 없어도 표처럼 생겼으면 읽는다."""
    head, _ = _decode(raw[:8192])
    first = head.splitlines()[0] if head.splitlines() else ""
    return first.count(",") >= 2 or first.count("\t") >= 2


def scan_bytes(raw, label, max_rows=4000):
    text, enc = _decode(raw)
    rd = csv.reader(io.StringIO(text))
    try:
        header = next(rd)
    except StopIteration:
        return None
    header = [h.strip().lstrip("\ufeff") for h in header]
    hits = [h for h in header if any(k in h.lower() or k in h for k in NAME_HINTS)]
    # 후보 컬럼의 값 분포를 센다. 개인정보 후보는 없다(등산로 속성 데이터).
    idx = {h: header.index(h) for h in hits}
    dist = {h: {} for h in hits}
    n = 0
    for row in rd:
        n += 1
        if n > max_rows:
            break
        for h, i in idx.items():
            if i < len(row):
                v = (row[i] or "").strip()
                if v:
                    d = dist[h]
                    d[v] = d.get(v, 0) + 1
    return {"path": label, "encoding": enc, "rows_scanned": n,
            "columns": header, "candidates": hits,
            "distribution": {h: dict(sorted(v.items(), key=lambda kv: -kv[1])[:12])
                             for h, v in dist.items()}}


def scan_dbf(raw, label, max_rows=4000):
    """shapefile 속성표. 등산로 공간데이터의 난이도는 CSV 가 아니라 여기 있다."""
    try:
        import shapefile
    except ImportError:
        return {"path": label, "error": "pyshp 미설치 — pip install pyshp"}
    try:
        r = shapefile.Reader(dbf=io.BytesIO(raw), encoding="utf-8",
                             encodingErrors="replace")
        header = [f[0] for f in r.fields[1:]]
        hits = [h for h in header if any(k in h.lower() or k in h for k in NAME_HINTS)]
        idx = {h: header.index(h) for h in hits}
        dist = {h: {} for h in hits}
        n = 0
        for rec in r.iterRecords():
            n += 1
            if n > max_rows:
                break
            for h, i in idx.items():
                v = str(rec[i]).strip() if i < len(rec) else ""
                if v:
                    dist[h][v] = dist[h].get(v, 0) + 1
    except Exception as e:                    # 못 읽었으면 못 읽었다고 말한다
        return {"path": label, "error": f"{type(e).__name__}: {e}"}
    return {"path": label, "encoding": "dbf", "rows_scanned": n,
            "columns": header, "candidates": hits,
            "distribution": {h: dict(sorted(v.items(), key=lambda kv: -kv[1])[:12])
                             for h, v in dist.items()}}


def _scan_one(raw, label):
    low = label.lower()
    if low.endswith(".dbf"):
        return scan_dbf(raw, label)
    if low.endswith((".csv", ".tsv")) or _looks_like_delimited(raw):
        return scan_bytes(raw, label)
    return None


def collect(src):
    """`--src` 아래 전부. zip 은 풀지 않고 그대로 읽는다.

    반환: (리포트들, 못 읽은 것들)
    """
    reports, skipped = [], []
    for dp, _, fns in os.walk(src):
        for fn in sorted(fns):
            path = os.path.join(dp, fn)
            rel = os.path.relpath(path, src)
            low = fn.lower()
            if low.endswith(".zip"):
                try:
                    with zipfile.ZipFile(path) as z:
                        for info in z.infolist():
                            if info.is_dir():
                                continue
                            inner = f"{rel}!{info.filename}"
                            ilow = info.filename.lower()
                            if not (ilow.endswith((".csv", ".tsv", ".dbf"))
                                    or "." not in os.path.basename(info.filename)):
                                continue
                            raw = z.read(info)
                            r = _scan_one(raw, inner)
                            (reports if r else skipped).append(r or inner)
                except Exception as e:
                    skipped.append(f"{rel} ({type(e).__name__}: {e})")
                continue
            if low.endswith((".docx", ".xlsx", ".pdf", ".shp", ".shx", ".prj")):
                skipped.append(rel)
                continue
            try:
                raw = open(path, "rb").read()
            except Exception as e:
                skipped.append(f"{rel} ({e})")
                continue
            r = _scan_one(raw, rel)
            (reports if r else skipped).append(r or rel)
    return reports, skipped


def verdict(reports):
    """난이도 **등급** 으로 쓸 수 있는 컬럼이 실제로 있는가."""
    usable = []
    for r in reports:
        for h, d in (r.get("distribution") or {}).items():
            vals = list(d)
            if not vals:
                continue
            # 등급으로 쓰려면 값이 소수의 반복되는 범주여야 한다.
            categorical = len(vals) <= 12 and sum(d.values()) >= 10
            looks_like_grade = any(any(v in str(x) for v in VALUE_HINTS) for x in vals)
            numeric_small = all(str(x).replace(".", "", 1).isdigit() for x in vals) \
                and len(vals) <= 6
            if categorical and (looks_like_grade or numeric_small):
                usable.append({"file": os.path.basename(r["path"]), "column": h,
                               "values": d})
    return usable


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="데이터가 있는 폴더 (재귀 · zip 포함)")
    ap.add_argument("--out", default=None, help="결과 JSON 경로")
    a = ap.parse_args()
    if not os.path.isdir(a.src):
        raise SystemExit(f"폴더가 아닙니다: {a.src}")

    reports, skipped = collect(a.src)
    if not reports and not skipped:
        raise SystemExit(f"파일을 하나도 찾지 못했습니다: {a.src}")
    if not reports:
        raise SystemExit(
            f"읽을 수 있는 표가 없습니다 ({len(skipped)}개 건너뜀). "
            "조사하지 못한 것을 '없다' 로 적지 않습니다:\n  "
            + "\n  ".join(map(str, skipped[:20])))

    print(f"표 {len(reports)}개 조사 · 건너뜀 {len(skipped)}개\n")
    for r in reports:
        if r.get("error"):
            print(f"■ {r['path']}  🔴 읽지 못함 — {r['error']}\n")
            continue
        print(f"■ {r['path']}  [{r['encoding']}] "
              f"{len(r['columns'])}컬럼 · {r['rows_scanned']}행 표본")
        if not r["candidates"]:
            print(f"   난이도 후보 컬럼 없음  (컬럼: {', '.join(r['columns'][:12])})")
        for h in r["candidates"]:
            d = r["distribution"][h]
            head = ", ".join(f"{k}={v}" for k, v in list(d.items())[:6])
            print(f"   · {h:<20} 고유값 {len(d):<5} {head}")
        print()

    unread = [r["path"] for r in reports if r.get("error")]
    good = verdict(reports)
    print("=" * 60)
    if good:
        print("🟢 난이도 **등급** 으로 쓸 수 있는 컬럼을 찾았습니다:")
        for g in good:
            print(f"   {g['file']} → {g['column']}  {g['values']}")
        print("\n→ F4_trail_difficulty 를 PROJECT_DERIVED → OFFICIAL_DERIVED 로")
        print("  올릴 수 있습니다. 등산로 식별자로 GPX 링크와 접합이 되는지가 남습니다.")
    else:
        print("🔴 읽은 표에 난이도 등급 컬럼이 없습니다.")
        print("   → '찾아봤고 없다' 를 external_sources 에 기각으로 등재하십시오.")
        print("   F4_trail_difficulty 는 PROJECT_DERIVED 로 남습니다 —")
        print("   경사는 실측이고 1~4 경계만 규격입니다. 근거없음이 아닙니다.")
    if unread or skipped:
        print(f"\n⚠️ 조사하지 못한 것 {len(unread) + len(skipped)}건 — "
              "'없다' 의 범위가 여기까지는 아닙니다:")
        for x in (unread + [str(s_) for s_ in skipped])[:15]:
            print(f"   · {x}")

    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"reports": reports, "usable": good,
                       "skipped": [str(s_) for s_ in skipped]},
                      f, ensure_ascii=False, indent=1)
        print(f"\nwrote data → {a.out}")


if __name__ == "__main__":
    main()
