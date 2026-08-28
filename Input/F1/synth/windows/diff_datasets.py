# -*- coding: utf-8 -*-
"""
diff_datasets.py — 두 window_dataset CSV 를 데이터 단위로 비교
  · 헤더·행수 일치 확인
  · 컬럼별 불일치 셀 수 (숫자는 허용오차, 문자는 정확 일치)
  · 숫자 컬럼 최대 절대차
  · 등급 컬럼(y_risk_level·y_fatigue_state) 정확 일치율
스트리밍 비교라 메모리 부담 없음.
"""
import csv, sys
from collections import defaultdict

OLD = "window_dataset.csv"
NEW = "window_dataset_generic.csv"
TOL = 1e-9

def main():
    fo = open(OLD, encoding="utf-8"); fn = open(NEW, encoding="utf-8")
    ro = csv.reader(fo); rn = csv.reader(fn)
    ho = next(ro); hn = next(rn)
    print("헤더 동일:", ho == hn)
    if ho != hn:
        print(" old:", ho[:8], "...")
        print(" new:", hn[:8], "...")
        # 순서/이름 차이 위치
        for i,(a,b) in enumerate(zip(ho,hn)):
            if a!=b: print(f"  컬럼 {i} 다름: old={a} new={b}"); break
    cols = ho

    n=0; row_mismatch=0
    diff_cells = defaultdict(int)       # 컬럼별 불일치 셀 수
    max_abs = defaultdict(float)        # 숫자 컬럼 최대 절대차
    examples = []
    grade_cols = [c for c in ("y_risk_level","y_fatigue_state") if c in cols]
    grade_match = {c:0 for c in grade_cols}

    for a,b in zip(ro, rn):
        n += 1
        if len(a)!=len(cols) or len(b)!=len(cols):
            row_mismatch+=1; continue
        row_has_diff=False
        for i,c in enumerate(cols):
            av, bv = a[i], b[i]
            if av==bv:
                if c in grade_match: grade_match[c]+=1
                continue
            # 숫자 비교 시도
            try:
                d=abs(float(av)-float(bv))
                if d>TOL:
                    diff_cells[c]+=1; max_abs[c]=max(max_abs[c],d); row_has_diff=True
                # 오차 이내면 일치로 간주
                if c in grade_match: grade_match[c]+=1
            except ValueError:
                diff_cells[c]+=1; row_has_diff=True
        if row_has_diff and len(examples)<5:
            examples.append((n, {c:(a[i],b[i]) for i,c in enumerate(cols)
                                 if a[i]!=b[i]}))
    # 남은 행 확인(행수 다름)
    extra_o=sum(1 for _ in ro); extra_n=sum(1 for _ in rn)
    fo.close(); fn.close()

    print(f"\n공통 비교 행수: {n:,}")
    if extra_o or extra_n: print(f"⚠ 행수 다름 — old 잔여 {extra_o}, new 잔여 {extra_n}")
    if row_mismatch: print(f"⚠ 컬럼수 안 맞는 행 {row_mismatch}")

    print(f"\n불일치 있는 컬럼: {len(diff_cells)}개")
    for c in cols:
        if diff_cells[c]:
            extra = f" (최대 절대차 {max_abs[c]:.6g})" if c in max_abs and max_abs[c] else ""
            print(f"  {c:22s} 불일치 {diff_cells[c]:>8,d} / {n:,} ({diff_cells[c]/n*100:.4f}%){extra}")
    if not diff_cells: print("  없음 — 완전 동일")

    print("\n등급 컬럼 일치율(오차 이내 포함):")
    for c in grade_cols:
        print(f"  {c:18s} {grade_match[c]/n*100:.4f}%")

    if examples:
        print("\n불일치 예시(최대 5행):")
        for ln, d in examples:
            print(f"  행 {ln}: {d}")

if __name__=="__main__":
    main()
