# -*- coding: utf-8 -*-
"""
diag_descent_factor.py — 하산 속도비가 라벨을 **어느 쪽으로** 옮기는지 잰다
===========================================================================
14차에 `DESCENT_SPEED_FACTOR` 를 1.0(근거 없음) → 실측(북한산 중위 1.418)로
바꿨다. 코드상 방향은 명확하다.

    pers = max(causal_speed × factor, floor)
    expected_descent = descent_dist / pers          ← factor↑ → 작아진다
    margin = min_to_sunset − expected_descent       ← factor↑ → 커진다
    m_risk = (SAFETY_BUFFER − margin)/SPAN          ← factor↑ → 작아진다

`slow` 항은 **관측 하산속도**(`descent_speed_mpm`)를 쓰므로 계수의 영향을 받지
않는다. 따라서 F3 점수는 **단조 감소**해야 한다.

## 왜 도구가 필요한가

두 번의 실행을 비교하는 것은 **대조가 아니다.** 그 사이에 다른 것이 바뀌었을 수
있고, 실제로 14차 마지막 실행에서 한 세트는 예상대로 내려갔는데 다른 세트는
올라간 것처럼 보였다. 계수 하나만 바꿔 **같은 데이터로 두 번** 돌려야 답이 나온다.

    python diag_descent_factor.py --data-dir data_cheonggye --sessions 200

⚠️ 이 도구는 `data/descent_ratio.json` 을 임시로 바꿨다가 **원래대로 되돌린다.**
   중간에 죽어도 되돌리도록 finally 로 감쌌다.
"""
from __future__ import annotations
import argparse, json, os, shutil, subprocess, sys, tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
RATIO = os.path.join(_HERE, "data", "descent_ratio.json")
LABEL = "y_f3_action"


def _set_factor(f):
    j = {}
    if os.path.exists(RATIO):
        j = json.load(open(RATIO, encoding="utf-8"))
    j["descent_speed_factor"] = float(f)
    j.setdefault("grade", "OFFICIAL_DERIVED")
    j.setdefault("anchor_origin", f"OFFICIAL_DERIVED:diag 임시값 {f}")
    json.dump(j, open(RATIO, "w", encoding="utf-8"), ensure_ascii=False)


def _run(data_dir, out_dir, sessions, windows):
    r = subprocess.run(
        [sys.executable, "export_dashboard_trainset.py", "--sessions", str(sessions),
         "--windows", windows, "--data-dir", data_dir, "--out-dir", out_dir],
        cwd=_HERE, capture_output=True, text=True, encoding="utf-8",
        errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if r.returncode != 0:
        print(r.stdout[-1500:]); print(r.stderr[-1500:])
        raise SystemExit("산출 실패")
    for line in (r.stdout or "").splitlines():
        if LABEL in line:
            return json.loads(line.split(":", 1)[1].strip().replace("'", '"'))
    raise SystemExit(f"{LABEL} 을 찾지 못했습니다")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data_bukhan")
    ap.add_argument("--sessions", type=int, default=200)
    ap.add_argument("--windows", default="all", choices=("all", "dashboard"))
    ap.add_argument("--a", type=float, default=1.0, help="비교 기준 계수")
    ap.add_argument("--b", type=float, default=None,
                    help="비교 대상 계수 (기본: 현재 정박값)")
    a = ap.parse_args()

    backup = None
    if os.path.exists(RATIO):
        backup = tempfile.mktemp(suffix=".json")
        shutil.copy(RATIO, backup)
        cur = json.load(open(RATIO, encoding="utf-8")).get("descent_speed_factor")
    else:
        cur = None
    b = a.b if a.b is not None else (cur or 1.418)

    try:
        out = {}
        for name, f in (("A", a.a), ("B", b)):
            _set_factor(f)
            d = tempfile.mkdtemp(prefix=f"diag_desc_{name}_")
            out[f] = _run(a.data_dir, d, a.sessions, a.windows)
    finally:
        if backup:
            shutil.copy(backup, RATIO); os.remove(backup)
        elif os.path.exists(RATIO):
            os.remove(RATIO)

    keys = sorted({k for v in out.values() for k in v})
    print(f"\n■ {a.data_dir} · 세션 {a.sessions} · 창 {a.windows}")
    print(f"  같은 데이터 · 같은 시드 · **계수만** 다르다\n")
    print(f"  {'라벨':<10} {'factor '+format(a.a,'g'):>12} {'factor '+format(b,'g'):>12}   차이")
    worse = []
    for k in keys:
        x, y = out[a.a].get(k, 0), out[b].get(k, 0)
        print(f"  {k:<10} {x:>12,} {y:>12,}   {y-x:+,}")
        if k in ("즉시 하산", "지금 하산") and y > x:
            worse.append(k)
    print()
    if worse:
        print(f"  🔴 계수를 올렸는데 {worse} 가 **늘었습니다.**")
        print("     코드상 F3 점수는 단조 감소해야 합니다 — 전제가 깨졌습니다.")
        print("     margin 정의(derive.sunset_signals)와 descent_dist 경로를 보십시오.")
    else:
        print("  🟢 예상대로 긴급도가 내려갔습니다 (단조 감소).")
    print("\n  ⚠️ 두 번의 **다른 실행**을 비교하지 마십시오. 그 사이에 다른 것이")
    print("     바뀌었을 수 있습니다 — 이 도구가 계수만 바꿔 대조합니다.")


if __name__ == "__main__":
    main()
