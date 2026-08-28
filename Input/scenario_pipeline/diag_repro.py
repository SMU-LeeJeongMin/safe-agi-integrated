# -*- coding: utf-8 -*-
"""
diag_repro.py — 두 환경의 세션 CSV 가 **어디서 처음 갈리는지** 찾는다
==================================================================
행 수가 다르다는 사실만으로는 원인을 못 좁힌다. 484세션 중 **첫 번째로**
어긋나는 세션과, 그 세션 안에서 **첫 번째로** 어긋나는 칸을 찾으면
원인 후보가 한 자리로 줄어든다.

  · 0번 세션부터 다르다        → 세션 생성 이전(정박점 로딩·전역 상수)의 차이
  · k번째부터 다르다           → 그 세션이 소비하는 무엇 — 아키타입·난수 흐름
  · 값은 같은데 길이만 다르다   → 세션 절단(E1 n_eff) 쪽

사용:
  python diag_repro.py                       # out/repro_fingerprint.json 생성
  python diag_repro.py --verify 상대.json     # 첫 어긋남을 찍는다
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys

DEFAULT_CSV = os.path.join("out", "all_sessions.csv")


def fingerprint(csv_path: str) -> dict:
    """세션 순서를 보존한 채 세션별 지문을 만든다.

    ⚠️ session_id 로 정렬하지 않는다. **파일에 나온 순서**가 곧 생성 순서이고,
       난수 흐름의 어긋남은 그 순서에서만 보인다."""
    with open(csv_path, encoding="utf-8", newline="") as fp:
        rd = csv.reader(fp)
        header = next(rd)
        i_sid = header.index("session_id")
        order, rows_of = [], {}
        for row in rd:
            sid = row[i_sid]
            if sid not in rows_of:
                rows_of[sid] = []
                order.append(sid)
            rows_of[sid].append(row)
    sessions = []
    for sid in order:
        rows = rows_of[sid]
        h = hashlib.md5()
        for r in rows:
            h.update(("\x1f".join(r) + "\x1e").encode("utf-8"))
        sessions.append({"session_id": sid, "n_rows": len(rows),
                         "md5": h.hexdigest(),
                         "row0": rows[0]})
    return {"csv": os.path.basename(csv_path), "header": header,
            "n_sessions": len(sessions), "n_rows": sum(s["n_rows"] for s in sessions),
            "sessions": sessions}


def _first_cell_diff(header, a_row, b_row):
    for i, (x, y) in enumerate(zip(a_row, b_row)):
        if x != y:
            return header[i] if i < len(header) else f"col{i}", x, y
    return None, None, None


def verify(mine: dict, ref: dict) -> int:
    ms, rs = mine["sessions"], ref["sessions"]
    print(f"세션 수  이쪽 {len(ms)}  저쪽 {len(rs)}")
    print(f"행 수    이쪽 {mine['n_rows']:,}  저쪽 {ref['n_rows']:,}")
    if mine["header"] != ref["header"]:
        only_a = [c for c in mine["header"] if c not in ref["header"]]
        only_b = [c for c in ref["header"] if c not in mine["header"]]
        print(f"⚠️ 컬럼이 다릅니다. 이쪽만 {only_a} · 저쪽만 {only_b}")
        return 1

    n = min(len(ms), len(rs))
    first = None
    for i in range(n):
        if ms[i]["md5"] != rs[i]["md5"]:
            first = i
            break
    if first is None and len(ms) == len(rs):
        print("→ 모든 세션이 일치합니다. 재현됨.")
        return 0
    if first is None:
        print(f"→ 앞 {n}세션은 같고 세션 수만 다릅니다.")
        return 1

    same_len = sum(1 for i in range(n) if ms[i]["n_rows"] == rs[i]["n_rows"])
    print(f"→ **{first}번째 세션**에서 처음 갈립니다 "
          f"(앞 {first}세션은 바이트까지 동일).")
    print(f"   길이가 같은 세션 {same_len}/{n} — 길이만 다른 세션 {n - same_len}건")
    a, b = ms[first], rs[first]
    print(f"   이쪽 {a['session_id']}  {a['n_rows']}행  {a['md5']}")
    print(f"   저쪽 {b['session_id']}  {b['n_rows']}행  {b['md5']}")
    col, x, y = _first_cell_diff(mine["header"], a["row0"], b["row0"])
    if col is None:
        print("   첫 행은 동일 — 세션 도중부터 갈립니다(절단 또는 중간 신호).")
    else:
        print(f"   첫 행에서 처음 다른 칸: **{col}**  이쪽={x}  저쪽={y}")
        # 그 칸 앞의 칸들은 같다는 뜻 — 어디까지 같은지 함께 찍어 준다
        idx = mine["header"].index(col)
        print(f"     (앞의 {idx}개 컬럼 {mine['header'][:idx]} 은 동일)")

    # 길이가 다른 세션이 어느 아키타입인지
    i_sit = mine["header"].index("situation") if "situation" in mine["header"] else None
    if i_sit is not None:
        diff_len = {}
        for i in range(n):
            if ms[i]["n_rows"] != rs[i]["n_rows"]:
                s = ms[i]["row0"][i_sit]
                diff_len[s] = diff_len.get(s, 0) + 1
        if diff_len:
            print(f"   길이가 다른 세션의 아키타입: {diff_len}")
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=DEFAULT_CSV)
    ap.add_argument("--out", default=os.path.join("out", "repro_fingerprint.json"))
    ap.add_argument("--verify")
    a = ap.parse_args()

    mine = fingerprint(a.csv)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    json.dump(mine, open(a.out, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"wrote {a.out}  ({mine['n_sessions']}세션 · {mine['n_rows']:,}행)")
    if a.verify:
        print()
        sys.exit(verify(mine, json.load(open(a.verify, encoding="utf-8"))))


if __name__ == "__main__":
    main()
