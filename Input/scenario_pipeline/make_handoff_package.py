# -*- coding: utf-8 -*-
"""인계 꾸러미를 **만든다** — 손으로 파일을 고르지 않는다.

왜 스크립트인가:

  ① 대용량 산출물은 `.gitignore` 라 저장소에 없다. 받는 쪽은 파일을 따로
     받아야 하고, **손으로 고르면 언젠가 대조군을 보낸다.** 정본은
     `mountain_registry.DEFAULT_MOUNTAIN` 이 정한다 — 여기 적지 않는다.
  ② 보내는 파일이 **기준선과 같은 것인지** 보내기 전에 확인해야 한다.
     md5 가 어긋나면 꾸러미를 만들지 않는다. 어긋난 채 보내면 받는 쪽은
     '재현이 안 된다' 를 코드 결함으로 오해한다.
  ③ 꾸러미 안에 **읽는 순서**가 없으면 아무도 HANDOFF 부터 읽지 않는다.

원칙: 확인되지 않은 것은 넣지 않는다. 없는 것은 없다고 적는다.
"""
import argparse
import json
import os
import shutil
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import build_anchor_sets as BAS          # noqa: E402
import dataset_manifest as DM            # noqa: E402


def _utf8_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


# 보낼 산출물. **대조군은 여기 못 들어온다** — 경로를 정본 세트에서 유도한다.
ARTIFACTS = ("train_ready.csv", "all_sessions.csv", "dataset_manifest.json")

# 저장소에서 함께 복사할 문서. 없으면 없다고 적고 넘어가지 않는다 — 실패한다.
DOCS = ("HANDOFF.md", "INTERFACE_CONTRACT.md", "ANCHOR_LEDGER.md",
        "REFERENCES.md", "DECISIONS.md")

READ_ORDER = """# 읽는 순서

1. `docs/HANDOFF.md`            — 무엇을 믿고 쓰는가 · **class weight 경고**
2. `docs/INTERFACE_CONTRACT.md` — 함정 목록 (컬럼명 충돌 · 진입점)
3. `docs/ANCHOR_LEDGER.md`      — 축별 근거 등급
4. `docs/REFERENCES.md`         — 외부 데이터 출처·라이선스
5. `docs/DECISIONS.md`          — 결정 이력 (왜 그렇게 정했나)
"""


def _verify_against_baseline(out_dir, baseline_path):
    """보내려는 파일이 **커밋된 기준선과 같은 것인가.**

    다르면 만들지 않는다. '아마 맞을 것' 으로 보내지 않는다.
    """
    if not os.path.exists(baseline_path):
        return None, ["재현 기준선이 없습니다 — build_anchor_sets.py 를 먼저 돌리십시오"]
    with open(baseline_path, encoding="utf-8") as f:
        base = json.load(f)
    bout = base.get("outputs") or {}
    problems, checked = [], {}
    for name in ("train_ready.csv", "all_sessions.csv"):
        want = (bout.get(name) or {})
        path = os.path.join(out_dir, name)
        if not os.path.exists(path):
            problems.append(f"{name} 이 없습니다 ({out_dir})")
            continue
        if not want.get("present"):
            problems.append(f"기준선에 {name} 항목이 없습니다")
            continue
        got = DM._md5_file(path)
        checked[name] = (got, want["md5"], want.get("rows"), want.get("cols"))
        if got != want["md5"]:
            problems.append(
                f"{name} 지문 불일치 — 보낼 파일 {got[:8]} vs 기준선 {want['md5'][:8]}. "
                "산출물이 기준선보다 새것이면 기준선을 다시 커밋하고, "
                "기준선이 옳으면 다시 산출하십시오.")
    return checked, problems


def build(dest=None, zip_it=True, force=False, printer=print):
    key = BAS.canonical_set()
    st = BAS.SETS[key]
    out_dir = os.path.join(_HERE, st["out"])
    docs_dir = os.path.join(_HERE, "docs")
    baseline = os.path.join(docs_dir, BAS.BASELINE)

    printer(f"■ 정본 세트  {key} ({st['mountain']}) — {BAS.set_role(key)}")
    for other in BAS.SETS:
        if other != key:
            printer(f"   제외  {BAS.SETS[other]['out']}  [{BAS.set_role(other)}] "
                    "— 회귀 감시용이라 보내지 않습니다")

    checked, problems = _verify_against_baseline(out_dir, baseline)
    for name, (got, want, rows, cols) in (checked or {}).items():
        mark = "✅" if got == want else "🔴"
        printer(f"   {mark} {name:20s} {rows:,}행 · {cols}컬럼 · {got[:8]}")

    missing_docs = [d for d in DOCS if not os.path.exists(os.path.join(docs_dir, d))]
    if missing_docs:
        problems.append(f"인계 문서 없음: {missing_docs}")

    if problems:
        for p in problems:
            printer(f"   🔴 {p}")
        if not force:
            # ⚠️ 사유를 **예외에 담는다.** 처음에는 printer 로만 냈는데,
            #    출력을 삼키는 자리(자동화·리다이렉트)에서 "만들지 않았습니다"
            #    만 남고 무엇이 어긋났는지가 사라졌다. 검증이 잡았다.
            raise SystemExit(
                "꾸러미를 만들지 않았습니다:\n  - "
                + "\n  - ".join(problems)
                + "\n어긋난 채로 보내면 받는 쪽은 '재현이 안 된다' 를 코드 결함으로 "
                  "오해합니다. 그래도 만들려면 --force (권장하지 않습니다).")
        printer("   ⚠️ --force — 위 문제를 안고 만듭니다")

    dest = dest or os.path.join(_HERE, f"handoff_{key}")
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(os.path.join(dest, "docs"))

    for name in ARTIFACTS:
        src = os.path.join(out_dir, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(dest, name))
        else:
            printer(f"   ⚠️ {name} 없음 — 넣지 않았습니다")
    for d in DOCS:
        src = os.path.join(docs_dir, d)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(dest, "docs", d))
    if os.path.exists(baseline):
        shutil.copy2(baseline, os.path.join(dest, "docs", BAS.BASELINE))

    with open(os.path.join(dest, "읽는순서.md"), "w", encoding="utf-8") as f:
        f.write(READ_ORDER)
        f.write(f"\n---\n\n## 이 꾸러미의 지문\n\n```\n")
        for name, (got, want, rows, cols) in (checked or {}).items():
            f.write(f"{name:20s} {rows:>8,}행 · {cols:>3}컬럼  {got}\n")
        f.write("```\n\n")
        f.write(f"정본 세트: **{key}** ({st['mountain']})\n\n"
                "받은 파일이 맞는지 확인하려면 저장소에서:\n\n```\n"
                f"python dataset_manifest.py --verify docs/{BAS.BASELINE}\n```\n")

    printer(f"■ 꾸러미  {dest}")
    if zip_it:
        arc = shutil.make_archive(dest, "zip", dest)
        mb = os.path.getsize(arc) / 1024 / 1024
        printer(f"■ 압축    {arc}  ({mb:,.1f} MB)")
        return arc
    return dest


def main(argv=None):
    _utf8_stdout()
    ap = argparse.ArgumentParser(description="인계 꾸러미 생성")
    ap.add_argument("--dest", default=None)
    ap.add_argument("--no-zip", action="store_true")
    ap.add_argument("--force", action="store_true",
                    help="지문이 어긋나도 만든다 — 권장하지 않는다")
    a = ap.parse_args(argv)
    build(dest=a.dest, zip_it=not a.no_zip, force=a.force)


if __name__ == "__main__":
    main()
