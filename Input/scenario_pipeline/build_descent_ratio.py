# -*- coding: utf-8 -*-
"""
build_descent_ratio.py — 하산 속도비를 **실측에서** 정박한다
==============================================================
`f3_params.DESCENT_SPEED_FACTOR` 는 지금까지 **1.0** 이었다. 하산이 더 빠른 것이
통례이지만 근거 없이 배수를 쓰지 않는다는 이유로 1.0 에 두고, 주석이
"GIS FLINK 방향별 소요시간 확인 후 교체" 라고 적어 두었다.

산림빅데이터거래소 등산로 표준데이터에 그 값이 있다.

    PMNTN_UPPL   구간 상행 소요시간(분)
    PMNTN_GODN   구간 하행 소요시간(분)
    PMNTN_LT     구간 길이(km)

같은 구간을 오를 때와 내려올 때의 시간이 **나란히** 있으므로 속도비가 바로 나온다.

        DESCENT_SPEED_FACTOR = median( 상행시간 ÷ 하행시간 )

## 왜 시간비가 곧 속도비인가

같은 구간이라 거리가 같다. 거리가 같으면 시간의 비가 속도의 역비다.
`LT` 를 쓰지 않아도 되고, 그래서 `LT` 결측 구간도 쓸 수 있다.

## 🔴 이 정박점의 한계 — 숨기지 않는다

  · `PMNTN_GODN = 0` 인 구간은 **쓰지 않는다.** 0분이 '아주 짧다' 인지 '미기입'
    인지 데이터가 말해 주지 않는다. 나눗셈이 발산하므로 제외하고, **몇 건을
    제외했는지 적는다.**
  · 분 단위 정수라 짧은 구간(중위 175m)의 비는 거칠다. 1분 vs 2분이 2.0 이 된다.
    그래서 평균이 아니라 **중위수**를 쓰고 p25·p75 를 함께 남긴다.
  · 기준일 2016-12-31. 노선 정비가 있었으면 반영되지 않는다.
  · 대상 산의 값과 전국 값을 **둘 다** 계산해 함께 적는다. 둘이 크게 다르면
    그 사실 자체가 판단 재료다.

## 사용

    python build_descent_ratio.py --src "<대시보드 폴더>" --mountain 북한산
"""
from __future__ import annotations
import sys
import argparse, json, os, statistics

import probe_forest_trail as PF

_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(_HERE, "data")

UP_COL, DN_COL = "PMNTN_UPPL", "PMNTN_GODN"
DESCENT_GRADE = "OFFICIAL_DERIVED"
DESCENT_SOURCE = ("산림빅데이터거래소 등산로 표준데이터 TB_FGDI_WG_MT_WAY_ALL "
          "(PMNTN_UPPL 상행 · PMNTN_GODN 하행 소요시간(분) · 기준일 2016-12-31)")
DESCENT_URL = "https://www.forestdata.kr/"


def ratios(rows):
    """(비 목록, 쓴 행, 버린 행). 0분 하행은 버리고 **몇 건인지 남긴다.**"""
    out, dropped = [], 0
    for r in rows:
        u, g = PF._num(r.get(UP_COL)), PF._num(r.get(DN_COL))
        if u is None or g is None or u <= 0:
            dropped += 1
            continue
        if g <= 0:                      # 0분 — '짧다' 인지 '미기입' 인지 모른다
            dropped += 1
            continue
        out.append(u / g)
    return sorted(out), len(out), dropped


def summarize(rs, used, dropped):
    if not rs:
        return None
    return {"n_used": used, "n_dropped": dropped,
            "p25": round(rs[len(rs) // 4], 4),
            "median": round(statistics.median(rs), 4),
            "p75": round(rs[3 * len(rs) // 4], 4),
            "mean": round(sum(rs) / len(rs), 4)}


def build_payload(target_stats, all_stats, mountain):
    factor = target_stats["median"]
    origin = (f"{DESCENT_GRADE}:하산 속도비 = median(상행분 ÷ 하행분) = {factor:.3f} "
              f"({mountain} {target_stats['n_used']}구간 · "
              f"p25 {target_stats['p25']:.2f}~p75 {target_stats['p75']:.2f}). "
              f"{DESCENT_SOURCE}. "
              f"⚠️ 하행 0분 {target_stats['n_dropped']}구간 제외 — 0 이 '짧다' 인지 "
              "'미기입' 인지 데이터가 말하지 않는다. "
              "⚠️ 분 단위 정수라 짧은 구간의 비는 거칠다(그래서 중위수)")
    return {"descent_speed_factor": factor, "grade": DESCENT_GRADE,
            "anchor_origin": origin, "mountain": mountain,
            "target": target_stats, "nationwide": all_stats,
            "source": DESCENT_SOURCE, "url": DESCENT_URL,
            "columns": [UP_COL, DN_COL]}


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
    ap.add_argument("--src", required=True, help="등산로 dbf 가 있는 폴더(zip 포함)")
    ap.add_argument("--mountain", default="북한산")
    ap.add_argument("--out", default=DATA_DIR)
    a = ap.parse_args()

    raw, where = PF.find_dbf(a.src)
    if raw is None:
        raise SystemExit(f"등산로 dbf 를 찾지 못했습니다: {a.src}")

    cols, tgt, total, enc = PF.read_rows(raw, a.mountain)
    if not tgt:
        raise SystemExit(f"{a.mountain} 행이 0 입니다 — 이 표로는 못 붙습니다.")
    for c in (UP_COL, DN_COL):
        if c not in cols:
            raise SystemExit(f"{c} 컬럼이 없습니다 — 스키마가 바뀌었습니다: {cols}")

    t_stats = summarize(*ratios(tgt))
    _, allrows, _, _ = PF.read_rows(raw, None)
    a_stats = summarize(*ratios(allrows))
    if t_stats is None:
        raise SystemExit(f"{a.mountain} 에서 쓸 수 있는 구간이 0 입니다.")

    payload = build_payload(t_stats, a_stats, a.mountain)
    os.makedirs(a.out, exist_ok=True)
    p = os.path.join(a.out, "descent_ratio.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=True)

    print(f"■ {where} [{enc}]  전국 {total:,}행 → {a.mountain} {len(tgt):,}행")
    for name, st in ((a.mountain, t_stats), ("전국", a_stats)):
        if not st:
            continue
        print(f"  {name:<8} 구간 {st['n_used']:,} (제외 {st['n_dropped']:,}) · "
              f"p25 {st['p25']:.3f} · 중위 {st['median']:.3f} · p75 {st['p75']:.3f}")
    if a_stats and abs(a_stats["median"] - t_stats["median"]) > 0.15:
        print("  ⚠️ 대상 산과 전국의 중위가 크게 다릅니다 — 어느 쪽을 쓸지 "
              "판단하십시오(현재는 대상 산 값을 씁니다).")
    print(f"\nwrote data → {p}")
    print(f"  DESCENT_SPEED_FACTOR = {payload['descent_speed_factor']:.3f} "
          f"({DESCENT_GRADE})   종전 1.000 (근거 없음)")
    print("  ⚠️ F3 라벨이 바뀝니다 — 하산이 빨라지면 일몰 여유가 늘고 "
          "'즉시 하산' 이 줄어듭니다. 학습셋 재생성 필요.")


if __name__ == "__main__":
    main()
