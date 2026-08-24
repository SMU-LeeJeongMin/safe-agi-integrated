# -*- coding: utf-8 -*-
"""
gen_references.py — `docs/REFERENCES.md` 를 **생성한다**
=========================================================
연구원 피드백: *"따로 수집한 데이터 및 정보는 레퍼런스(링크) 한 페이지에 정리
⇒ 근거 제시!"*

손으로 쓰지 않는다. `external_sources.SOURCES` 를 읽고, 저장소에 있는 산출 파일은
**실제로 열어서** 크기·해시·라이선스를 확인해 적는다.

    "설명 페이지에 있다" 가 아니라 **"실물을 열어서 그 컬럼에 값이 있다"** 로 판정한다
    — 이번 사이클에서 조달 판정 3건이 그 반대로 틀렸다(부록 A §0-b).

## 라이선스는 어디서 오나

`dist_summary_*.csv` 는 `license` 컬럼을 갖고 있다. **그 값이 정본이다.**
등재부의 `license=None` 은 "파일에서 읽어라" 는 뜻이고, 파일과 등재부가 둘 다
값을 가지면 어긋날 수 있으므로 테스트가 대조한다.

## 사용

    python gen_references.py                    # docs/REFERENCES.md 생성
    python gen_references.py --check            # 생성 없이 무결성만 확인
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, "..", ".."))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import external_sources as ES
import grade_labels as GL

OUT = os.path.join(_HERE, "docs", "REFERENCES.md")

STATUS_MARK = {"적재됨": "✅", "경로개통": "🟡", "미적재": "⬜", "기각": "🔴"}


# 🔴 [정정] 텍스트 파일은 **줄바꿈을 정규화한 뒤** 지문을 낸다.
#    Windows 체크아웃은 LF 를 CRLF 로 바꾼다(git autocrlf). 원바이트를 그대로
#    해싱하면 같은 파일이 플랫폼마다 다른 md5·크기로 기록되고, 그러면
#    "생성물이 등재부와 일치한다" 는 검사가 **줄바꿈 때문에** 실패한다.
#    실측: dist_summary_knhanes.csv 가 Linux 21,094 bytes / Windows 21,271 bytes.
#    지문은 **내용의 지문**이어야 한다 — dataset_manifest 가 좌표 정규화로
#    같은 문제를 이미 푼 것과 같은 처리다.
_TEXT_EXT = (".csv", ".json", ".md", ".txt", ".tsv", ".prj", ".cpg", ".sql", ".py")


def _is_text(path):
    return path.lower().endswith(_TEXT_EXT)


def _md5(path, limit=None):
    """텍스트는 CRLF→LF 정규화 후, 바이너리는 원바이트로 해싱한다."""
    data = open(path, "rb").read()
    if _is_text(path):
        data = data.replace(b"\r\n", b"\n")
    return hashlib.md5(data).hexdigest()


def _size(path):
    """지문과 같은 기준의 크기 — 정규화 후 바이트 수."""
    data = open(path, "rb").read()
    if _is_text(path):
        data = data.replace(b"\r\n", b"\n")
    return len(data)


def _license_from_file(path):
    """`license` 컬럼이 있으면 그 값(들)을 돌려준다. 정본은 파일이다."""
    if not path.lower().endswith(".csv"):
        return None
    try:
        import csv
        with open(path, encoding="utf-8-sig", newline="") as fp:
            rd = csv.DictReader(fp)
            if "license" not in (rd.fieldnames or []):
                return None
            vals = {(r.get("license") or "").strip() for r in rd}
        vals.discard("")
        return " · ".join(sorted(vals)) or None
    except Exception:
        return None


def artifact_rows(src):
    """등재부의 artifacts 를 실물로 확인한다."""
    rows = []
    for rel in src["artifacts"]:
        p = os.path.join(_ROOT, rel)
        if not os.path.exists(p):
            rows.append({"path": rel, "present": False, "bytes": None,
                         "md5": None, "license_in_file": None})
            continue
        rows.append({"path": rel, "present": True,
                     "bytes": _size(p), "md5": _md5(p),
                     "text": _is_text(p),
                     "license_in_file": _license_from_file(p)})
    return rows


def resolved_license(src, rows):
    """파일이 말하는 라이선스를 우선한다. 없으면 등재부 값."""
    from_file = [r["license_in_file"] for r in rows if r.get("license_in_file")]
    if from_file:
        return from_file[0], "파일"
    return (src["license"] or "—"), "등재부"


def integrity(check_only=False):
    """등재부와 실물의 어긋남을 모은다. 반환: 문제 목록."""
    problems = []
    for s in ES.SOURCES:
        if s["status"] not in ES.STATUS:
            problems.append(f"{s['id']}: 미등록 status {s['status']!r}")
        if s["grade"] not in GL.ANCHOR_GRADE_KO:
            problems.append(f"{s['id']}: 미등록 등급 {s['grade']!r}")
        rows = artifact_rows(s)
        missing = [r["path"] for r in rows if not r["present"]]
        if s["status"] == "적재됨" and missing:
            problems.append(
                f"{s['id']}: '적재됨' 인데 파일이 없습니다 → {missing}")
        if s["status"] in ("미적재", "기각") and s["artifacts"]:
            present = [r["path"] for r in rows if r["present"]]
            if present:
                problems.append(
                    f"{s['id']}: '{s['status']}' 인데 파일이 있습니다 → {present}")
        # 파일과 등재부가 둘 다 라이선스를 말하면 어긋날 수 있다.
        for r in rows:
            lf = r.get("license_in_file")
            if lf and s["license"] and lf != s["license"]:
                problems.append(
                    f"{s['id']}: 라이선스 불일치 — 파일 {lf!r} vs 등재부 {s['license']!r}")
    return problems


def render():
    L = []
    A = L.append
    A("# 외부 데이터·근거 레퍼런스")
    A("")
    A("> 🤖 **이 문서는 생성물이다.** `python gen_references.py` 로 다시 만든다.")
    A("> 손으로 고치면 다음 생성에서 사라진다. 내용을 바꾸려면 "
      "`external_sources.py` 를 고친다.")
    A("")
    A("우리가 만들지 않은 것 전량이다. 실측 데이터셋·공공 통계·공식 기준·"
      "계산 알고리즘·문헌.")
    A("**기각된 것도 함께 적는다** — \"찾아봤고 안 됐다\" 가 근거의 일부다.")
    A("")

    counts = {k: len(ES.by_status(k)) for k in ES.STATUS}
    A("| 상태 | 건수 | 뜻 |")
    A("|---|---|---|")
    A(f"| ✅ 적재됨 | {counts['적재됨']} | 저장소에 산출물이 있고 정박에 쓰인다 |")
    A(f"| 🟡 경로개통 | {counts['경로개통']} | 코드는 완성, 데이터만 없다 |")
    A(f"| ⬜ 미적재 | {counts['미적재']} | 쓸 수 있는데 아직 안 받았다 |")
    A(f"| 🔴 기각 | {counts['기각']} | 받아 보니 못 쓴다 — **사유가 근거다** |")
    A("")
    A(f"등재 총 **{len(ES.SOURCES)}건** · 정박하는 축 {len(ES.all_axes())}종")
    A("")
    A("---")
    A("")

    for status in ES.STATUS:
        group = ES.by_status(status)
        if not group:
            continue
        A(f"## {STATUS_MARK[status]} {status} ({len(group)}건)")
        A("")
        for s in group:
            rows = artifact_rows(s)
            lic, lic_src = resolved_license(s, rows)
            A(f"### {s['name']}")
            A("")
            A("| | |")
            A("|---|---|")
            A(f"| 제공 기관 | {s['org']} |")
            if s["url"]:
                A(f"| 주소 | <{s['url']}> |")
            else:
                A("| 주소 | — (알고리즘·문헌) |")
            A(f"| 이용 조건 | {lic}  *(출처: {lic_src})* |")
            A(f"| 확인 시점 | {s['obtained']} |")
            A(f"| 정박하는 축 | {' · '.join(s['axes'])} |")
            ko = GL.anchor_grade_ko(s["grade"])
            A(f"| 결과 등급 | `{s['grade']}` — {ko} |")
            if rows:
                for r in rows:
                    if r["present"]:
                        norm = " (줄바꿈 정규화)" if r.get("text") else ""
                        A(f"| 산출 파일 | `{r['path']}` · "
                          f"{r['bytes']:,} bytes · md5 `{r['md5']}`{norm} |")
                    else:
                        A(f"| 산출 파일 | `{r['path']}` · **없음** |")
            A("")
            A(s["note"])
            A("")
        A("---")
        A("")

    A("## 등급이 무엇을 뜻하나")
    A("")
    A("| 등급 | 한글 | 뜻 |")
    A("|---|---|---|")
    for g, ko in GL.ANCHOR_GRADE_KO.items():
        A(f"| `{g}` | {ko} | {GL.ANCHOR_GRADE_DESC[g]} |")
    A("")
    A("> 시나리오의 등급은 **가장 약한 정박점**이 정한다. 강한 것 하나로 "
      "약한 것을 가릴 수 없다.")
    A("> 자료가 강해도 그것을 세션에 붙이는 방식이 모델이면 등급이 내려간다 "
      "— E2 낙뢰가 그 예다.")
    A("")

    probs = integrity()
    A("## 무결성 확인")
    A("")
    if probs:
        A("🔴 **어긋남이 있다.**")
        A("")
        for p in probs:
            A(f"- {p}")
    else:
        A("✅ 등재부와 실물이 일치한다 "
          "(상태 · 등급 리터럴 · 파일 존재 · 라이선스 표기).")
    A("")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="생성 없이 무결성만")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)

    probs = integrity()
    for p in probs:
        print(f"🔴 {p}")
    if a.check:
        print("무결성 문제 없음" if not probs else f"문제 {len(probs)}건")
        return 1 if probs else 0

    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fp:
        fp.write(render())
    print(f"wrote {os.path.relpath(a.out, _HERE)}  "
          f"({len(ES.SOURCES)}건 · 적재 {len(ES.by_status('적재됨'))} · "
          f"기각 {len(ES.by_status('기각'))})")
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
