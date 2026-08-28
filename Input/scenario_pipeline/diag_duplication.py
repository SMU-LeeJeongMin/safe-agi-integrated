# -*- coding: utf-8 -*-
"""
diag_duplication.py — 같은 값이 **두 곳 이상**에 있는 자리를 찾는다
====================================================================
연구원 피드백: *"내 작업이 뒤에까지 연결이 되려면 소통이 필요…
내가 만든 작업이 댕글링 되지 않도록"*

## 이 지적은 가능성이 아니라 이력이다

| 사건 | 무엇이 갈라졌나 |
|---|---|
| F1 점수 공식 5벌 | 정본만 고치면 대시보드가 모델과 다른 계산을 그리고 학습셋은 구 라벨을 만든다 |
| 라벨 문자열 7벌 | F3 를 고치면 DTO-5 `descent_warning` 이 조용히 어긋난다 |
| 정적 정박점 표 | 정박점이 승격됐는데 표가 낡아 F4 가 계속 `PENDING` 이었다 |
| 135 → 203컬럼 | 종전 기준으로 받으면 157컬럼이 조용히 빠진다 |

세 번은 **테스트로** 막았다. 문제는 **다음 복제를 사람이 찾아야 한다**는 것이다.
이 도구가 그것을 대신한다.

## 무엇을 찾나

모듈 최상위 대입 중 **리터럴 값**을 가진 것만 본다(계산식은 제외 — 유도값은
한 곳에서 나오므로 복제가 아니다).

    같은 이름이 여러 모듈에 정의돼 있으면 네 갈래로 나눈다.

      🔴 값 불일치 · 계층 넘음   같은 이름이 층마다 다른 뜻일 수 있다 — 최우선
      🟡 값 불일치 · 같은 계층   이름이 우연히 겹친 것일 수 있다
      ⚠️ 사본 (값 같음)          한쪽만 고치면 갈라진다
      ·  시나리오별              `*_params.py` 안의 축별 컷오프 — **달라야 정상**

    ⚠️ 시나리오별을 값 불일치로 세면 진짜 불일치가 목록에 묻힌다.
       실제로 그랬다 — A2 의 `CUT_CAUTION`(0.15)과 F3 의 `CUT_CAUTION`(0.25)은
       다른 축의 컷오프이지 드리프트가 아니다.

⚠️ 사본이 전부 잘못은 아니다. `f1_model` 이 Input 을 import 하지 않는 것은
   소관 분리이고, 그래서 값을 복사할 수밖에 없다. **이 도구는 판정하지 않고
   목록을 낸다.** 판정은 "그 사본을 지키는 테스트가 있는가" 로 한다.

## 사용

    python diag_duplication.py                    # 전체
    python diag_duplication.py --min-modules 3    # 3곳 이상만
    python diag_duplication.py --json dup.json
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, "..", ".."))

# 계층 — 이 경계를 넘는 사본이 가장 위험하다.
LAYERS = (("Input", "Input"), ("Model", "Model"), ("Dashboard", "Dashboard"))

# 검사에서 뺀다 — 테스트는 기대값을 적는 자리이고, 사본이 아니다.
SKIP_PARTS = ("/test_", "\\test_", "__pycache__", "/.git", "/docs/")

# 이름만 같고 뜻이 다른 흔한 것들 — 사본으로 셀 가치가 없다.
IGNORE_NAMES = {
    "__all__", "__version__", "PARAM_VERSION", "VERSION",
    "OUT", "OUT_DEFAULT", "DATA_DIR", "OUT_DIR", "MANIFEST_NAME",
    "STATUS", "SKIP_PARTS", "IGNORE_NAMES", "LAYERS",
}

# 사본이 이미 **테스트로 지켜지는** 것. 목록에서 지우지 않고 표식만 붙인다 —
# 지우면 그 테스트가 사라졌을 때 아무도 모른다.
# 🔴 확인된 이름 충돌 — 값이 다르고, **뜻도 다르다.**
#    지금 깨져 있지는 않지만 누가 통일하려 들면 그 순간 버그가 된다.
#    이름을 바꾸는 것은 계층을 넘는 변경(B·C 영역)이라 인터페이스 계약에 적고
#    여기 등재해 둔다. 테스트는 **새 충돌이 생기는 것**을 막는다.
KNOWN_NAME_COLLISIONS = {
    "SPO2_WARN": (
        "세 층이 같은 이름으로 다른 경계를 가리킨다 — "
        "Dashboard/utils/xAI.py 95.0(경고 상한: 미만이면 경고) · "
        "Input/F1/features/schema.py 90(경고 하한: 이상이면 경고) · "
        "Input/F1/synth/sessions/risk_synth.py 94(경고 구간 상단). "
        "규격(정의서 v0.3)은 정상≥95 / 경고 90~94 / 위험<90 이고 "
        "**세 값 모두 자기 자리에서는 맞다.** 이름만 같다. "
        "권고: SPO2_NORMAL_MIN / SPO2_WARN_MIN / SPO2_WARN_MAX 로 분리"),
}

# 이름만 우연히 겹친 것 — 서로 무관한 모듈의 지역 상수다. 위험이 아니다.
# 등재하는 이유는 **목록을 비워 두기 위해서**다. 목록이 시끄러우면 진짜가 묻힌다.
BENIGN_NAME_REUSE = {
    "FIELD_MAP": "각 API 응답의 필드 매핑 — ASOS 와 KASI 는 다른 API 다",
    "GRADE_BINS": "DEM 경사 구간(도) vs A2 위험등급 경계(0~1) — 단위가 다르다",
    "NAME": "어댑터 자기 이름 — 어댑터마다 달라야 한다",
    "PHI_DEFAULT": "AR(1) 자기상관 계수 — 심박과 SpO2 는 다른 신호다",
    "RADIUS_KM": "진단 도구의 조회 반경 — 도구마다 목적이 다르다",
    "SWEEP": "격자 임계 스윕 후보 — 생성기와 진단 도구의 범위가 다르다",
}

GUARDED = {
    # F1 점수 공식·기준점 — test_f1_axis_consistency.py (7건)
    "Z_BASE": "test_f1_axis_consistency",
    "Z_MAX": "test_f1_axis_consistency",
    "RATIO_HIKE_FLOOR": "test_f1_axis_consistency",
    "K_PERSONAL_STD": "test_f1_axis_consistency",
    "SPO2_REF": "test_f1_axis_consistency",
    "STEP_BASELINE": "test_f1_axis_consistency",
    "SPEED_BASELINE": "test_f1_axis_consistency",
    "HEAT_BASE": "test_f1_axis_consistency",
    "HEAT_RANGE": "test_f1_axis_consistency",
    "ACCU_REF_MIN": "test_f1_axis_consistency",
    "SPO2_FLOOR_RANGE": "test_f1_axis_consistency",
}


def _literal(node):
    """리터럴이면 값을, 아니면 None. 계산식·함수호출은 복제가 아니다."""
    try:
        v = ast.literal_eval(node)
    except Exception:
        return None
    if isinstance(v, (int, float, str, bool)):
        return v
    if isinstance(v, (tuple, list)) and len(v) <= 8 and all(
            isinstance(x, (int, float, str, bool)) for x in v):
        return tuple(v)
    if isinstance(v, dict) and len(v) <= 8 and all(
            isinstance(x, (int, float, str, bool)) for x in v.values()):
        return tuple(sorted(v.items()))
    return None


def _layer_of(rel):
    for prefix, name in LAYERS:
        if rel.startswith(prefix + "/") or rel.startswith(prefix + os.sep):
            return name
    return "기타"


def scan(root=_ROOT):
    """{이름: [(rel, layer, value, lineno), ...]}"""
    found = {}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for f in files:
            if not f.endswith(".py"):
                continue
            p = os.path.join(dirpath, f)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            if any(s.strip("/\\") in rel for s in
                   ("test_", "__pycache__", "docs/")):
                continue
            # ⚠️ 파싱 경고를 억누른다. 남의 파일의 잘못된 escape 시퀀스
            #    (예: 윈도우 경로가 문자열에 들어간 docstring)까지 보고할 필요는 없다 —
            #    우리가 찾는 것은 복제이고, 그 경고는 노이즈다.
            try:
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    tree = ast.parse(open(p, encoding="utf-8").read())
            except Exception:
                continue
            for node in tree.body:
                if not isinstance(node, ast.Assign):
                    continue
                val = _literal(node.value)
                if val is None:
                    continue
                for tgt in node.targets:
                    if not isinstance(tgt, ast.Name):
                        continue
                    name = tgt.id
                    if not name.isupper() or name in IGNORE_NAMES:
                        continue
                    found.setdefault(name, []).append(
                        (rel, _layer_of(rel), val, node.lineno))
    return found


def _is_scenario_scoped(sites):
    """시나리오별 상수인가 — `*_params.py` 안에만 있으면 값이 달라야 정상이다.

    A2 의 `CUT_CAUTION` 과 F3 의 `CUT_CAUTION` 은 **다른 축의 컷오프**다.
    이것을 드리프트로 세면 진짜 드리프트가 목록에 묻힌다 — 실제로 그랬다.
    """
    return all(s[0].endswith("_params.py") for s in sites)


def classify(found, min_modules=2):
    dup = []
    for name, sites in sorted(found.items()):
        mods = {s[0] for s in sites}
        if len(mods) < min_modules:
            continue
        vals = {s[2] for s in sites}
        layers = {s[1] for s in sites}
        scoped = _is_scenario_scoped(sites)
        if len(vals) > 1:
            kind = "시나리오별" if scoped else "값 불일치"
        else:
            kind = "사본"
        dup.append({
            "name": name, "n_modules": len(mods),
            "kind": kind, "scenario_scoped": scoped,
            "cross_layer": len(layers) > 1,
            "layers": sorted(layers),
            "guarded_by": GUARDED.get(name),
            "sites": [{"file": r, "layer": l, "value": _pretty(v), "line": n}
                      for r, l, v, n in sorted(sites)],
        })
    # 값 불일치(계층 넘는 것 먼저) → 사본 → 시나리오별
    order = {"값 불일치": 0, "사본": 1, "시나리오별": 2}
    dup.sort(key=lambda d: (order[d["kind"]], not d["cross_layer"],
                            -d["n_modules"], d["name"]))
    return dup


def _pretty(v):
    if isinstance(v, tuple):
        return "(" + ", ".join(map(_pretty, v))[:70] + ")"
    if isinstance(v, float):
        return f"{v:g}"
    return repr(v) if isinstance(v, str) else str(v)


def print_report(dup):
    bad_x = [d for d in dup if d["kind"] == "값 불일치" and d["cross_layer"]]
    bad_s = [d for d in dup if d["kind"] == "값 불일치" and not d["cross_layer"]]
    cross = [d for d in dup if d["kind"] == "사본" and d["cross_layer"]]
    same = [d for d in dup if d["kind"] == "사본" and not d["cross_layer"]]
    scoped = [d for d in dup if d["kind"] == "시나리오별"]
    unguarded = [d for d in (bad_x + bad_s) if not d["guarded_by"]]

    print("■ 복제 상수 진단")
    print(f"  🔴 **계층을 넘어 값이 다르다**  {len(bad_x):>3}건"
          f"   ← 이름이 계층마다 다른 뜻이면 반드시 문서화한다")
    print(f"  🟡 같은 계층 안에서 값이 다르다 {len(bad_s):>3}건")
    print(f"  ⚠️ 계층 넘는 사본(값 같음)      {len(cross):>3}건")
    print(f"  ·  같은 계층 안 사본           {len(same):>3}건")
    print(f"  ·  시나리오별 상수(정상)        {len(scoped):>3}건"
          f"   — *_params.py 안의 축별 컷오프 등")
    print()

    def _block(title, items, limit=None):
        if not items:
            return
        print(f"── {title} ──")
        for d in (items if limit is None else items[:limit]):
            g = f"  [지킴: {d['guarded_by']}]" if d["guarded_by"] else ""
            if d["name"] in KNOWN_NAME_COLLISIONS:
                g += "  [확인된 이름 충돌 — 계약서 기재]"
            xl = "  ⟨계층 넘음: " + "→".join(d["layers"]) + "⟩" if d["cross_layer"] else ""
            print(f"  {d['name']}  ({d['n_modules']}모듈){g}{xl}")
            for s in d["sites"]:
                print(f"      {s['value']:<24} {s['file']}:{s['line']}")
        if limit is not None and len(items) > limit:
            print(f"  … 그 외 {len(items)-limit}건")
        print()

    _block("🔴 계층을 넘어 값이 다르다 — 같은 이름이 층마다 다른 뜻일 수 있다", bad_x)
    _block("🟡 같은 계층 안에서 값이 다르다", bad_s)
    _block("⚠️ 계층을 넘는 사본 — 화면이 모델과 다른 계산을 그릴 수 있다", cross)
    _block("같은 계층 안 사본", same, limit=10)
    _block("시나리오별 상수 (값이 달라야 정상)", scoped, limit=6)

    news = [d for d in (bad_x + bad_s)
            if not d["guarded_by"]
            and d["name"] not in KNOWN_NAME_COLLISIONS
            and d["name"] not in BENIGN_NAME_REUSE]
    if KNOWN_NAME_COLLISIONS:
        print("■ 확인된 이름 충돌 (계약서에 기재됨)")
        for n, why in KNOWN_NAME_COLLISIONS.items():
            print(f"   · {n}: {why}")
        print()
    if news:
        print("🔴 **새로 생긴** 불일치 — 등재되지 않았고 지키는 테스트도 없다:")
        for d in news:
            print(f"   · {d['name']}  "
                  + " / ".join(f"{s['file'].split('/')[-1]}={s['value']}"
                               for s in d["sites"]))
        print("   → 뜻이 다르면 이름을 바꾸거나 KNOWN_NAME_COLLISIONS 에 등재한다.")
    else:
        print("✅ 등재된 것 외에 새 불일치는 없다 "
              f"(이름 충돌 {len(KNOWN_NAME_COLLISIONS)}건 · "
              f"우연한 이름 재사용 {len(BENIGN_NAME_REUSE)}건 등재됨).")


def unregistered_mismatches(dup):
    """등재되지도 않고 테스트로 지켜지지도 않는 값 불일치. 테스트가 이것을 본다."""
    return [d for d in dup
            if d["kind"] == "값 불일치"
            and not d["guarded_by"]
            and d["name"] not in KNOWN_NAME_COLLISIONS
            and d["name"] not in BENIGN_NAME_REUSE]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=_ROOT)
    ap.add_argument("--min-modules", type=int, default=2)
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    dup = classify(scan(a.root), a.min_modules)
    print_report(dup)
    if a.json:
        json.dump(dup, open(a.json, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        print(f"\nwrote {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
