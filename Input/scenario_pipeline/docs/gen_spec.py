# -*- coding: utf-8 -*-
"""
gen_spec.py — 9종 통합 스펙 문서를 **코드에서 생성**한다.

왜 생성하는가
  `docs/SPEC_and_open_decisions.md` 는 손으로 쓴 통합 스펙이었는데, 시나리오가
  5종 → 9종으로 늘고 학습셋이 139 → 203컬럼이 되는 동안 문서가 따라오지 못해
  **"5종 · 139컬럼"으로 굳었다.** 사람이 갱신하는 문서는 코드보다 반드시 느리다.
  그래서 스펙 문서는 손으로 쓰지 않고 REGISTRY 에서 뽑는다.

무엇을 '읽는' 방식으로 뽑는가 (중요)
  컷오프·라벨을 상수 이름(`CUT_CAUTION` / `CUT_L1` / `CUT_EASE` …)으로 읽지 않는다.
  이름 규칙이 시나리오마다 다르고, 무엇보다 **선언됐지만 안 쓰이는 상수**를 걸러낼
  수 없다. 대신 rep 을 0→1 로 촘촘히 스윕해 **등급 함수가 실제로 라벨을 바꾸는
  지점**을 찾는다. 즉 문서에 실리는 컷오프는 선언값이 아니라 *실효값*이다.
  선언값과 실효값이 다르면 그건 문서 문제가 아니라 코드 결함이므로 드러나야 한다.

사용:
  python docs/gen_spec.py                 # docs/SPEC_9scenarios.md 갱신
  python docs/gen_spec.py --check         # 갱신 필요 여부만 판정(종료코드 1=드리프트)
  python docs/gen_spec.py --stdout        # 표준출력으로만
"""
from __future__ import annotations
import argparse, csv, importlib, os, sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, _ROOT)

import scenario_spec as SS
import scenario_synth as SY
import window_features_generic as eng

OUT_MD = os.path.join(_HERE, "SPEC_9scenarios.md")
OUT_DICT = os.path.join(_HERE, "feature_dictionary.csv")
SESSION_CSV = os.path.join(_ROOT, "out", "all_sessions.csv")

# 시나리오 표시 순서 — REGISTRY 는 dict 라 삽입순이지만, 문서는 '탑재 순서'로 읽는
# 편이 낫다. 목록에 없는 id 가 생기면 뒤에 붙여 **조용히 빠지지 않게** 한다.
ORDER = ["F1", "A1", "F4", "A2", "E1", "F2", "F3", "A5", "E2"]

TITLE = {
    "F1": "피로 · 심박 이상", "A1": "낭떠러지 · 낙석 접근",
    "F4": "코스 난이도 · 재추천", "A2": "야생동물 출몰",
    "E1": "낙상 · 무응답 에스컬레이션", "F2": "복합 위험 → 회복",
    "F3": "일몰 → 하산 권고", "A5": "사고 다발 지역 진입",
    "E2": "기상 급변 → E-Call",
}


# ══════════════════════════════════════════════════════════
#  실효 컷오프 · 라벨 계단 — 등급 함수를 직접 스윕해 읽는다
# ══════════════════════════════════════════════════════════
SWEEP_N = 100_001          # rep 0→1, 1e-5 해상도


def ladder(grade_fn):
    """등급 함수를 스윕해 (라벨 계단, 전이 rep 값) 을 뽑는다.

    전이 rep 은 '라벨이 바뀐 첫 지점' 이므로 실효 컷오프와 1e-5 안에서 같다.
    비단조(라벨이 오르내리는) 함수도 그대로 드러난다 — 숨기지 않는다.
    """
    rep = np.linspace(0.0, 1.0, SWEEP_N)
    lab = np.asarray(grade_fn(rep), dtype=object)
    steps, cuts = [str(lab[0])], []
    for i in range(1, len(lab)):
        if lab[i] != lab[i - 1]:
            steps.append(str(lab[i]))
            cuts.append(round(float(rep[i]), 5))
    return steps, cuts


def params_of(sid):
    """시나리오 id → *_params 모듈 (없으면 None). F1 은 rule_ref 를 쓴다."""
    for name in (f"{sid.lower()}_params", "rule_ref"):
        try:
            return importlib.import_module(name)
        except ModuleNotFoundError:
            continue
    return None


def weights_of(mod):
    """W_* 형태의 가중 dict 를 전부 모은다(이름 규칙에 의존하지 않는 유일한 축)."""
    if mod is None:
        return {}
    return {n: getattr(mod, n) for n in dir(mod)
            if n.startswith("W_") and isinstance(getattr(mod, n), dict)}


def meta_of(mod, sid):
    ver = getattr(mod, f"{sid}_PARAM_VERSION", None) if mod else None
    anc = getattr(mod, f"{sid}_ANCHOR_STATUS", None) if mod else None
    return ver, anc


# ══════════════════════════════════════════════════════════
#  학습셋 규격 — 헤더가 있으면 실측, 없으면 신호 목록에서 계산
# ══════════════════════════════════════════════════════════
AGG = ("mean", "max", "min", "std", "slope")


# 엔진이 윈도우 행에 항상 싣는 비신호 컬럼 (window_features_generic.build_windows_to_csv).
# X 쪽 상수항이라 신호 수와 무관하게 더해진다. 엔진이 바뀌면 여기도 바뀐다 —
# 그래서 아래 cross-check 로 실측 헤더와 대조한다.
WINDOW_META = ("window_id", "session_id", "persona_name", "age", "situation",
               "window_size", "start_min")
EXTRA_X = ("label_disagreement_flag",)     # y_ 로 시작하지 않아 X 로 센다
EXTRA_Y = ("y_outcome",)                   # 실측 라벨 자리(전량 결측이 정상)


def column_spec(specs=None):
    """학습셋 컬럼 규격을 **엔진의 조립 규칙에서 유도**한다.

    종전에는 남아 있는 `out/_joint_check.csv` 헤더를 읽었는데, 그 파일은 테스트가
    끝나며 지우므로(테스트 864행) 문서를 생성할 때 대개 없다. 없으면 신호 수만으로
    계산해 **X 를 8 적게** 냈다(윈도우 메타 7 + 플래그 1 누락) — 문서에 틀린 수치가
    실릴 뻔했다. 그래서 엔진 조립 규칙을 그대로 옮겨 유도하고, 헤더가 있으면 대조한다.

    반환: dict(x, y, total, derived_from, mismatch)
    """
    specs = specs or [SS.REGISTRY[i] for i in order_ids()]
    dyn, ctx = eng.resolve_signals(specs)          # 순서 보존 합집합 — 엔진과 같은 함수
    score = [c for sp in specs for c in sp.score_output_cols]
    reps = [sp.rep_col for sp in specs if sp.rep_col]
    grades = [g[0] for sp in specs for g in sp.grades]
    x = len(WINDOW_META) + len(dyn) * len(AGG) + len(ctx) + len(EXTRA_X)
    y = len(score) + len(reps) + len(grades) + len(EXTRA_Y)
    info = {"x": x, "y": y, "total": x + y, "mismatch": None,
            "dyn": len(dyn), "ctx": len(ctx),
            "score": len(score), "reps": len(reps), "grades": len(grades),
            "derived_from": "엔진 조립 규칙에서 유도"}
    joint = os.path.join(_ROOT, "out", "_joint_check.csv")
    if os.path.exists(joint):
        with open(joint, encoding="utf-8") as f:
            head = next(csv.reader(f))
        ay = [c for c in head if c.startswith("y_")]
        info["derived_from"] = "유도 + 실측 헤더 대조"
        if (len(head) - len(ay), len(ay)) != (x, y):
            info["mismatch"] = (len(head) - len(ay), len(ay))
    return info


def signal_usage():
    """신호 → 그 신호를 요구하는 시나리오 목록."""
    use = {}
    for sid in order_ids():
        spec = SS.REGISTRY[sid]
        d, c = spec.signals()
        for s in d:
            use.setdefault(s, ["dynamic", []])[1].append(sid)
        for s in c:
            use.setdefault(s, ["context", []])[1].append(sid)
    return use


def order_ids():
    ids = [s for s in ORDER if s in SS.REGISTRY]
    return ids + [s for s in SS.REGISTRY if s not in ids]


# ══════════════════════════════════════════════════════════
#  컬럼명 감사 — 과거에 실제로 터진 사고를 생성 시점에 잡는다
# ══════════════════════════════════════════════════════════
def _owned_cols():
    """(컬럼, 소유 시나리오) 전량. 점수·대표값·등급 모두."""
    out = []
    for sid in order_ids():
        sp = SS.REGISTRY[sid]
        for c in sp.score_output_cols:
            out.append((c, sid))
        if sp.rep_col:
            out.append((sp.rep_col, sid))
        for gc, _ in sp.grades:
            out.append((gc, sid))
    return out


def collisions():
    """같은 컬럼명을 두 시나리오가 쓰면 뒤에 쓴 쪽이 앞을 덮는다 — 치명적."""
    seen, dup = {}, []
    for c, sid in _owned_cols():
        if c in seen and seen[c] != sid:
            dup.append((c, f"{seen[c]} ↔ {sid}"))
        seen.setdefault(c, sid)
    return dup


def near_collisions():
    """`y_<다른 시나리오 id>` 로 시작하는 컬럼을 다른 시나리오가 소유한 경우.

    F1 의 점수 컬럼이 `y_e1`/`y_e2` 라서 E1·E2 시나리오와 겹쳐 읽힌다. 실제로
    한 번 충돌했고 E1 을 `y_er1`/`y_e1_level` 로 분리해 해결했다. 동작 문제는
    없지만 **다음 사람이 같은 실수를 하는 자리**이므로 문서에 계속 노출한다.
    """
    ids = {s.lower() for s in order_ids()}
    out = []
    for c, sid in _owned_cols():
        body = c[2:] if c.startswith("y_") else c
        head = body.split("_")[0].lower()
        if head in ids and head != sid.lower():
            out.append((c, sid, head.upper()))
    return out


# ══════════════════════════════════════════════════════════
#  본문 생성
# ══════════════════════════════════════════════════════════
def build():
    ids = order_ids()
    ready = [s for s in ids if s in SS.READY]
    struct = [s for s in ids if s in SS.STRUCTURAL_ONLY]
    unclassified = [s for s in ids if s not in SS.READY and s not in SS.STRUCTURAL_ONLY]
    cs = column_spec()

    L = []
    w = L.append
    w("# 9종 시나리오 통합 스펙")
    w("")
    w("> ⚠️ **이 파일은 `docs/gen_spec.py` 가 생성한다. 직접 고치지 마세요.**")
    w("> 컷오프·라벨은 선언 상수가 아니라 **등급 함수를 rep 0→1 로 스윕해 읽은 실효값**")
    w("> 이다(해상도 1e-5). 선언값과 다르면 코드 결함이므로 그대로 드러난다.")
    w("> 갱신: `python docs/gen_spec.py` · 드리프트 검사: `--check`")
    w("")
    w(f"**탑재 {len(ids)}종** — " + " · ".join(ids))
    w(f"**학습 투입(READY) {len(ready)}종** — " + " · ".join(ready))
    w(f"**구조 검증만 {len(struct)}종** — " + " · ".join(struct))
    if unclassified:
        w("")
        w(f"🔴 **미분류 {len(unclassified)}종 — " + " · ".join(unclassified) +
          "** : READY 도 STRUCTURAL_ONLY 도 아니다. 분류 누락이다.")
    w("")
    w(f"**학습셋 {cs['total']}컬럼** = X {cs['x']} + y {cs['y']}  ({cs['derived_from']})")
    w("")
    w(f"> X = 윈도우 메타 {len(WINDOW_META)} + dynamic {cs['dyn']}×{len(AGG)}집계 "
      f"+ context {cs['ctx']} + 플래그 {len(EXTRA_X)}")
    w(f"> y = 점수 {cs['score']} + 대표값 {cs['reps']} + 등급 {cs['grades']} "
      f"+ 실측 라벨 자리 {len(EXTRA_Y)}")
    w("")
    w("READY 와 STRUCTURAL_ONLY 는 **부착 여부가 아니다.** 9종 전부 정답 컬럼을 만들고,")
    w("그중 정박점이 확보된 것만 학습에 넣는다. 근거 없는 값을 학습에 투입하지 않는다는")
    w("원칙의 실행 장치다 — 자세한 등급 정의는 `ANCHOR_LEDGER.md`.")
    w("")
    if cs["mismatch"]:
        w(f"🔴 **유도값과 실측 헤더 불일치** — 실측 X {cs['mismatch'][0]} · y "
          f"{cs['mismatch'][1]}. 엔진 조립 규칙이 바뀌었다면 `gen_spec.WINDOW_META` /"
          " `EXTRA_X` / `EXTRA_Y` 를 맞춰야 한다.")
        w("")
    # 컬럼명 충돌 감사 — F1 점수 컬럼이 `y_e1`/`y_e2` 라서 E1·E2 시나리오 컬럼과
    # 접두가 겹친다(과거에 실제로 충돌했고 y_er1/y_e1_level 로 분리해 해결했다).
    # 같은 사고가 새 시나리오에서 되풀이되지 않도록 생성 시점에 감사한다.
    dup = collisions()
    if dup:
        w("🔴 **컬럼명 중복** — " + " · ".join(f"`{c}` ({o})" for c, o in dup))
        w("")
    near = near_collisions()
    if near:
        w("⚠️ **접두 충돌 주의** (동작에는 문제 없으나 읽을 때 혼동된다)")
        w("")
        for col, owner, other in near:
            w(f"- `{col}` 은 **{owner}** 소유인데 이름이 `{other}` 시나리오처럼 읽힌다")
        w("")
    w("---")
    w("")

    # ── 요약표 ──
    w("## 요약")
    w("")
    w("| 시나리오 | 이름 | 투입 | 등급 계단 | 실효 컷오프 | 하드룰 | 파라미터 버전 |")
    w("|---|---|---|---|---|---|---|")
    for sid in ids:
        spec = SS.REGISTRY[sid]
        mod = params_of(sid)
        ver, _ = meta_of(mod, sid)
        state = "**READY**" if sid in SS.READY else (
            "격리" if sid in SS.STRUCTURAL_ONLY else "🔴 미분류")
        # 등급 컬럼이 여러 개인 시나리오(F1·F2·E2 …)가 있다. 마지막 하나만 읽으면
        # F2 가 "2단 · 컷 0.29" 로 나온다(그건 조언 라벨이다). **계단이 가장 많은
        # 등급 함수**를 주 등급으로 보고 싣고, 나머지는 시나리오별 절에서 전부 싣는다.
        steps, cuts = ([], [])
        for _gc, _gf in spec.grades:
            st, cu = ladder(_gf)
            if len(st) > len(steps):
                steps, cuts = st, cu
        w(f"| `{sid}` | {TITLE.get(sid,'')} | {state} | {len(steps)}단 | "
          + (" / ".join(f"{c:g}" for c in cuts) if cuts else "—")
          + f" | {'있음' if spec.override_fn else '—'} "
          + f"| {'`'+ver+'`' if ver else '—'} |")
    w("")
    w("**하드룰**(`override_fn`)은 점수와 무관하게 등급을 끌어올린다. 컷오프와 정렬되지")
    w("않으면 중간 등급을 삼켜 단조감소가 깨진다 — 역산 4요건 중 하나가 이것이다.")
    w("")
    w("---")
    w("")

    # ── 시나리오별 ──
    w("## 시나리오별 규격")
    w("")
    for sid in ids:
        spec = SS.REGISTRY[sid]
        mod = params_of(sid)
        ver, anc = meta_of(mod, sid)
        dyn, ctx = spec.signals()
        state = "READY" if sid in SS.READY else (
            "STRUCTURAL_ONLY" if sid in SS.STRUCTURAL_ONLY else "🔴 미분류")
        w(f"### {sid} — {TITLE.get(sid,'')} · `{state}`")
        w("")
        if spec.note:
            w("> " + " ".join(spec.note.split()))
            w("")
        w("| 항목 | 값 |")
        w("|---|---|")
        w(f"| 점수 컬럼 | " + " · ".join(f"`{c}`" for c in spec.score_output_cols) + " |")
        w(f"| 대표값 | " + (f"`{spec.rep_col}`" if spec.rep_col else "—") + " |")
        w(f"| 등급 컬럼 | " + " · ".join(f"`{g[0]}`" for g in spec.grades) + " |")
        w(f"| 하드룰 | {'`'+spec.override_fn.__name__+'`' if spec.override_fn else '—'} |")
        w(f"| dynamic 신호 ({len(dyn)}) | "
          + " · ".join(f"`{s}`" for s in dyn) + " |")
        w(f"| context 신호 ({len(ctx)}) | "
          + " · ".join(f"`{s}`" for s in ctx) + " |")
        if ver:
            w(f"| 파라미터 버전 | `{ver}` |")
        w("")
        for gcol, gfn in spec.grades:
            steps, cuts = ladder(gfn)
            w(f"**등급 계단** `{gcol}` (rep 스윕 실측)")
            w("")
            w("| rep 구간 | 라벨 |")
            w("|---|---|")
            bounds = [0.0] + cuts + [1.0]
            for i, lab in enumerate(steps):
                lo, hi = bounds[i], bounds[i + 1]
                w(f"| `{lo:g} ≤ rep < {hi:g}` | {lab} |"
                  if i < len(steps) - 1 else
                  f"| `{lo:g} ≤ rep ≤ {hi:g}` | {lab} |")
            w("")
            if len(steps) != len(cuts) + 1:
                w("🔴 라벨 수와 전이 수가 어긋난다 — 등급 함수가 비단조다.")
                w("")
        if spec.override_fn:
            w(f"> ⚠️ 위 계단은 점수만 본 것이다. 하드룰 `{spec.override_fn.__name__}` 이")
            w("> 조건 충족 시 등급을 끌어올리므로 **실제 라벨은 이 표보다 높을 수 있다.**")
            w("")
        wt = weights_of(mod)
        if wt:
            w("**가중 (선언값)**")
            w("")
            for n, d in sorted(wt.items()):
                if not d or not all(isinstance(v, (int, float)) for v in d.values()):
                    continue
                tot_w = sum(d.values())
                body = " · ".join(f"{k} {v:g}" for k, v in d.items())
                flag = "" if abs(tot_w - 1.0) < 1e-9 else f" ⚠️ 합 {tot_w:g}"
                w(f"- `{n}` — {body}{flag}")
            w("")
        if anc:
            w("**정박점 상태**")
            w("")
            w("> " + " ".join(str(anc).split()))
            w("")
        w("---")
        w("")

    # ── 정박점 인벤토리 ──
    w("## 정박점 인벤토리 (`scenario_synth.ANCHORS`)")
    w("")
    w("신호 축별 근거 상태. 등급 정의와 조달 계획은 `ANCHOR_LEDGER.md`.")
    w("")
    w("| 축 | 상태 |")
    w("|---|---|")
    for k, v in SY.ANCHORS.items():
        w(f"| `{k}` | " + " ".join(str(v).split()) + " |")
    w("")
    w("---")
    w("")

    # ── 신호 사전 ──
    use = signal_usage()
    w(f"## 신호 사전 ({len(use)}종)")
    w("")
    w("`dynamic` 은 윈도우에서 5집계(mean/max/min/std/slope)로 펼쳐지고 `context` 는")
    w("last 하나만 남는다. 그래서 X 컬럼 수 = dynamic×5 + context 다.")
    w("")
    w("| 신호 | 종류 | 학습셋 컬럼 | 사용 시나리오 |")
    w("|---|---|---|---|")
    for s in sorted(use, key=lambda k: (use[k][0] != "dynamic", k)):
        kind, users = use[s]
        n = len(AGG) if kind == "dynamic" else 1
        w(f"| `{s}` | {kind} | {n} | " + " · ".join(users) + " |")
    w("")
    w("---")
    w("")

    # ── 재현 ──
    w("## 재현 절차")
    w("")
    w("```bash")
    w("cd Input/scenario_pipeline")
    w("python accident_cluster.py                      # 0) A5 정박점 — 먼저")
    w("python scenario_synth.py --sessions 400         # 1) 9종 신호 세션")
    w("python test_scenario_specs.py out/all_sessions.csv   # 2) 검증")
    w("python docs/gen_spec.py                         # 3) 이 문서 갱신")
    w("```")
    w("")
    w("시드 고정이라 같은 입력 → 같은 출력이다. 학습셋 생성은 `README.md` 참조.")
    return "\n".join(L) + "\n"


def build_dict():
    use = signal_usage()
    rows = [["신호", "종류", "집계", "학습셋_컬럼수", "사용_시나리오"]]
    for s in sorted(use, key=lambda k: (use[k][0] != "dynamic", k)):
        kind, users = use[s]
        rows.append([s, kind,
                     "/".join(AGG) if kind == "dynamic" else "last",
                     len(AGG) if kind == "dynamic" else 1,
                     "·".join(users)])
    out = []
    for r in rows:
        out.append(",".join(str(c) for c in r))
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true",
                    help="갱신 필요 여부만 판정(드리프트 시 종료코드 1)")
    ap.add_argument("--stdout", action="store_true")
    a = ap.parse_args()
    md, dic = build(), build_dict()
    if a.stdout:
        print(md, end="")
        return 0
    if a.check:
        bad = []
        for path, new in ((OUT_MD, md), (OUT_DICT, dic)):
            old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
            if old != new:
                bad.append(os.path.basename(path))
        if bad:
            print("드리프트: " + ", ".join(bad) + "  → python docs/gen_spec.py")
            return 1
        print("최신 상태 (SPEC_9scenarios.md · feature_dictionary.csv)")
        return 0
    for path, new in ((OUT_MD, md), (OUT_DICT, dic)):
        open(path, "w", encoding="utf-8").write(new)
        print(f"wrote {os.path.relpath(path, _ROOT)}  ({len(new.splitlines())}행)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
