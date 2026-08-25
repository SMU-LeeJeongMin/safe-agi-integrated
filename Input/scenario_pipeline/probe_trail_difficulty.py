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

# ⚠️ [정정] 처음에는 **이름이 맞는 컬럼만** 값을 셌다. 그래서 산림빅데이터거래소
#    등산로 표준데이터의 `PMNTN_DFFL`(= promenation difficulty · 바로 그 난이도)을
#    "난이도 후보 컬럼 없음" 으로 넘겼다. 이름으로 후보를 좁힌 것이 결함이다 —
#    이 저장소가 11차에 세운 원칙이 정확히 그것이었다(이름으로 유형을 붙이지 않는다).
#    이제 **전 컬럼의 값을 세고, 판정은 값이 한다.** 이름은 사람이 읽기 좋게
#    앞에 세우는 데만 쓴다.
NAME_HINTS = ("난이도", "난도", "등급", "difficulty", "dffl", "level", "grade",
              "코스구분", "course", "소요", "mtrq", "길이", "lt", "거리")
VALUE_HINTS = ("상", "중", "하", "쉬움", "보통", "어려움", "초급", "중급", "고급",
               "easy", "hard", "low", "high")

# 한 컬럼이 등급이려면 값이 **소수의 반복되는 범주**여야 한다.
MAX_LEVELS = 12
MIN_ROWS_FOR_A_VERDICT = 10

ENCODINGS = ("utf-8-sig", "cp949", "euc-kr", "utf-8")


def _decode(raw):
    for enc in ENCODINGS:
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8(replace)"


def _report(label, enc, n, header, hits, dist):
    """표시용으로 자른 분포와 **판정용 사실**을 나눠서 담는다.

    ⚠️ 처음에는 분포를 상위 12개로 자른 뒤 **그것으로 판정**했다. 그래서
       고유값 30개짜리 식별자 컬럼이 12단계 범주로 보였고, 등급이 아닌 것을
       등급 후보로 올렸다. 자른 것은 사람이 읽으라고 자른 것이지 사실이 아니다.
       판정은 `n_unique` 를 본다.
    """
    return {"path": label, "encoding": enc, "rows_scanned": n,
            "columns": header, "candidates": hits,
            "n_unique": {h: len(v) for h, v in dist.items()},
            "n_values": {h: sum(v.values()) for h, v in dist.items()},
            "distribution": {h: dict(sorted(v.items(), key=lambda kv: -kv[1])[:12])
                             for h, v in dist.items()}}


def _repair_zip_name(name):
    """zip 내부 한글 파일명 복구.

    윈도우 도구가 만든 zip 은 이름을 cp949 로 넣고 UTF-8 플래그를 안 세운다.
    파이썬은 그걸 cp437 로 읽어 `▒╣╕│░°┐°...` 가 된다 — 사람이 어느 파일인지
    알 수 없다. ⚠️ 플래그를 믿지 않고 **복구 결과로 판정한다.** 되돌린 문자열에
    한글이 나오고 원본에 없었다면 그게 원래 이름이다.
    """
    if all(ord(c) < 128 for c in name):
        return name
    try:
        fixed = name.encode("cp437").decode("cp949")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name
    has_hangul = lambda t: any("\uac00" <= c <= "\ud7a3" for c in t)
    return fixed if has_hangul(fixed) and not has_hangul(name) else name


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
    # **전 컬럼**의 값 분포를 센다. 개인정보 후보는 없다(등산로 속성 데이터).
    dist = {h: {} for h in header}
    n = 0
    for row in rd:
        n += 1
        if n > max_rows:
            break
        for i, h in enumerate(header):
            if i < len(row):
                v = (row[i] or "").strip()
                if v:
                    d = dist[h]
                    if len(d) <= MAX_LEVELS * 4:      # 자유값 컬럼은 일찍 포기
                        d[v] = d.get(v, 0) + 1
    return _report(label, enc, n, header, hits, dist)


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
        dist = {h: {} for h in header}
        n = 0
        for rec in r.iterRecords():
            n += 1
            if n > max_rows:
                break
            for i, h in enumerate(header):
                v = str(rec[i]).strip() if i < len(rec) else ""
                if v and len(dist[h]) <= MAX_LEVELS * 4:
                    dist[h][v] = dist[h].get(v, 0) + 1
    except Exception as e:                    # 못 읽었으면 못 읽었다고 말한다
        return {"path": label, "error": f"{type(e).__name__}: {e}"}
    return _report(label, "dbf", n, header, hits, dist)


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
                            nm = _repair_zip_name(info.filename)
                            inner = f"{rel}!{nm}"
                            ilow = nm.lower()
                            if not (ilow.endswith((".csv", ".tsv", ".dbf"))
                                    or "." not in os.path.basename(nm)):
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


def _classify(values, n_unique=None, n_values=None):
    """이 값 묶음은 **등급**인가, 연속 **지수**인가, 아무것도 아닌가.

    ⚠️ 처음 판정은 '고유값 6개 이하 + 전부 숫자' 면 등급이라고 했다. 그래서
       국립공원공단 탐방로의 `난이도` 2.15 · 2.88 · 1.61 을 등급이라고 불렀다.
       그건 등급이 아니라 **계산된 난이도 지수**이고, 고유값이 6개인 것은
       그 파일에 탐방로가 6개뿐이기 때문이었다(같은 노선의 좌표점이 펼쳐진 표).
       **소수점 두 자리 값은 등급이 아니다.**

    지수는 버리지 않는다 — 등급 경계를 우리가 정하지 않아도 되므로 재료로는
    오히려 낫다. 다만 '등급을 찾았다' 고 말하지는 않는다.
    """
    vals = list(values)
    # 표시용으로 잘린 dict 이 아니라 **원래 고유값 수**로 판정한다.
    nu = len(vals) if n_unique is None else int(n_unique)
    nv = sum(values.values()) if n_values is None else int(n_values)
    if not vals or nu > MAX_LEVELS or nv < MIN_ROWS_FOR_A_VERDICT:
        return None
    if any(any(v in str(x) for v in VALUE_HINTS) for x in vals):
        return "grade"                      # 상/중/하 · 쉬움/보통/어려움
    nums = []
    for x in vals:
        try:
            nums.append(float(x))
        except ValueError:
            return None                     # 숫자도 등급어도 아니면 범주가 아니다
    # 정수(또는 .0/.5) 로 떨어지는 소수 단계만 등급으로 본다.
    if all(abs(v * 2 - round(v * 2)) < 1e-9 for v in nums) and max(nums) <= 10:
        return "grade"
    return "index"                          # 2.15 · 2.88 — 연속 난이도 지수


def verdict(reports):
    """난이도 **등급** 으로 쓸 수 있는 컬럼. 지수는 따로 돌려준다."""
    grades, indices = [], []
    for r in reports:
        for h, d in (r.get("distribution") or {}).items():
            kind = _classify(d, (r.get("n_unique") or {}).get(h),
                             (r.get("n_values") or {}).get(h))
            if kind is None:
                continue
            item = {"file": os.path.basename(str(r["path"])), "column": h,
                    "values": d}
            (grades if kind == "grade" else indices).append(item)
    # 이름이 난이도를 가리키는 것을 앞에 세운다 — 사람이 읽는 순서일 뿐이다.
    key = lambda it: 0 if any(k in it["column"].lower() or k in it["column"]
                              for k in NAME_HINTS) else 1
    return sorted(grades, key=key), sorted(indices, key=key)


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
    good, idxs = verdict(reports)
    print("=" * 60)
    if good:
        print("🟢 난이도 **등급** 으로 쓸 수 있는 컬럼을 찾았습니다:")
        for g in good:
            print(f"   {g['file']} → {g['column']}  {g['values']}")
        print("\n→ F4_trail_difficulty 를 PROJECT_DERIVED → OFFICIAL_DERIVED 로")
        print("  올릴 수 있습니다. 등산로 식별자로 GPX 링크와 접합이 되는지가 남습니다.")
    if idxs:
        print("\n🟡 연속 **난이도 지수** (등급이 아니라 계산된 값):")
        for g in idxs:
            head = ", ".join(f"{k}={v}" for k, v in list(g["values"].items())[:6])
            print(f"   {g['file']} → {g['column']}  고유값 {len(g['values'])}  {head}")
        print("   등급 경계를 우리가 정하지 않아도 되므로 재료로는 낫다.")
        print("   ⚠️ 고유값이 적은 것이 '단계' 라서인지 '노선이 몇 개뿐' 이라서인지 확인할 것.")
    if not good and not idxs:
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
            json.dump({"reports": reports, "usable": good, "indices": idxs,
                       "skipped": [str(s_) for s_ in skipped]},
                      f, ensure_ascii=False, indent=1)
        print(f"\nwrote data → {a.out}")


if __name__ == "__main__":
    main()
