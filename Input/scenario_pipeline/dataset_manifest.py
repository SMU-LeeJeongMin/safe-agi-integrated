# -*- coding: utf-8 -*-
"""
dataset_manifest.py — 학습셋이 **어느 정박점 위에서** 만들어졌는지 각인한다
====================================================================
왜 필요한가 (11차에 실제로 벌어진 일)
------------------------------------
같은 커밋·같은 시드로 `scenario_synth.py --sessions 484` 를 돌렸는데
두 환경의 결과가 달랐다.

    컨테이너 : 94,147행   {정상 7,523 · 주의 55,570 · 경고 28,963 · 위험 2,091}
    작업 PC  : 94,007행   {정상 9,176 · 주의 54,319 · 경고 28,104 · 위험 2,408}

코드가 비결정적이어서가 아니다. `data/*.json` 이 **.gitignore 대상**이기
때문이다(실측 원본 재배포 방지). 즉 정박점 파일은 환경마다 다르고,
컨테이너는 10차의 청계산 shapefile 대리 POI 43점을,
작업 PC 는 `build_anchor_poi_db.py` 가 safe_db `pois` 에서 뽑은 실측 코드
POI 를 싣고 있었다. **다른 정박점 → 다른 학습셋. 이건 정상이다.**

정상인데도 사고가 된 이유는 하나다 — 산출물이 자기가 어느 정박점 위에서
나왔는지 말하지 않았다. 그래서 커밋 메시지에 컨테이너의 md5 가 박혔고,
모델 담당(B)이 그 값으로 자기 환경을 검증하면 **영문 모를 불일치**를 본다.

이 모듈이 하는 일
-----------------
산출물 옆에 `out/dataset_manifest.json` 을 남긴다. 거기에는

  anchors.synth  : 세션 CSV 의 바이트를 실제로 좌우하는 정박점 5종의 md5
                   (a1_session_synth.load_geo_context 가 읽는 파일 그대로)
  anchors.db     : DB 경로(SessionSource)만 쓰는 격자·GPX 정박점 요약
  outputs        : 각 CSV 의 행·열·md5
  labels         : y_risk_level 등급 분포

가 들어간다. `--verify` 로 두 매니페스트를 맞대면 질문이 정확해진다.

  synth 정박점 md5 가 같은데 행 수가 다르다  → **코드/환경 결함이다. 잡아야 한다.**
  synth 정박점 md5가 다른데 행 수가 다르다   → **당연하다. 비교 자체가 무효다.**

⚠️ 이 매니페스트는 '같다/다르다'만 말한다. '어느 쪽이 옳다'는 말하지 않는다.
   옳은 쪽은 실측 정박점을 실은 환경이고, 그 판정은 anchor_origin 이 한다.
"""
from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import json
import os
import sys

import grade_labels as _GL      # 등급 한글 표시명 정본

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

# ── 세션 CSV 의 바이트를 좌우하는 정박점 (load_geo_context 가 읽는 것 전부) ──
# ⚠️ a1_session_synth.load_geo_context 에 os.path.join(data_dir, ...) 를 추가하면
#    여기도 추가해야 한다. test_dataset_manifest 가 소스에서 실제 목록을 뽑아
#    이 튜플과 대조한다 — 목록을 적어 두기만 하고 안 지키는 사고를 막는다.
SYNTH_ANCHORS = (
    "trail_network.json",
    "hazard_poi.json",
    "accident_points.json",
    "accident_cluster_anchor.json",
    "age_risk_table.json",
    # [14차] 능선 기복 파장. 고도값을 바꾸므로 재현성 감시 범위 안이다.
    "relief_wave.json",
    # [14차] 하산 속도비. F3 라벨을 바꾸므로 감시 범위 안이다.
    "descent_ratio.json",
)

# ── DB 경로(SessionSource)만 쓰는 정박점 ──
DB_ANCHOR_FILES = ("hazard_poi_all.json", "trail_grid_all.json", "trail_gpx_all.json")
DB_ANCHOR_GROUPS = ("trail_grid_*.json", "trail_gpx_*.json")

MANIFEST_NAME = "dataset_manifest.json"


def _md5_file(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fp:
        for chunk in iter(lambda: fp.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _md5_text(s: str) -> str:
    return hashlib.md5(s.encode("utf-8")).hexdigest()


# ── 내용 지문 ────────────────────────────────────────────────────
# 왜 바이트 md5 만으로 부족한가 (11차 2차 발견)
#   두 환경의 hazard_poi.json 이 **둘 다 43점 · origin 문자열까지 동일**한데
#   바이트 md5 는 달랐다. 이 상태에서 매니페스트가 할 수 있는 말은
#   "다르다" 뿐인데, 그건 두 가지 전혀 다른 사실을 한 단어로 덮는다 —
#     (a) 좌표가 실제로 다르다        → 정박점이 다른 것. 재생성해야 한다.
#     (b) 정렬 순서·소수 표기만 다르다 → 같은 정박점. 생성기를 고치면 된다.
#   (b)를 (a)로 오인하면 멀쩡한 환경을 계속 의심하게 되고,
#   (a)를 (b)로 오인하면 다른 데이터로 학습한 걸 못 잡는다. 그래서 가른다.
CANON_NDIGITS = 7   # 위경도 7자리 ≈ 1cm. 이보다 작은 차이는 좌표의 차이가 아니다.


def _canon(obj, nd: int = CANON_NDIGITS):
    """순서·부동소수점 표기에 둔감한 정규형.

    ⚠️ **딕셔너리의 리스트만 정렬한다.** 점 집합(POI·클러스터)은 순서가 뜻을
       담지 않지만, 스칼라 리스트는 순서가 곧 뜻이다(trail_network 의 lat/lon
       은 폴리라인이라 순서를 섞으면 다른 등산로가 된다). 섞어서 정규화하면
       '다른 등산로'가 '같다'고 보고된다."""
    if isinstance(obj, float):
        v = round(obj, nd)
        return 0.0 if v == 0 else v
    if isinstance(obj, dict):
        return {k: _canon(obj[k], nd) for k in sorted(obj)}
    if isinstance(obj, (list, tuple)):
        items = [_canon(v, nd) for v in obj]
        if items and all(isinstance(v, dict) for v in items):
            items.sort(key=lambda v: json.dumps(v, sort_keys=True, ensure_ascii=False))
        return items
    return obj


# 🔴 [12차] 종전에는 **JSON 만** 내용 지문을 냈다. CSV·shapefile 은 None 이었다.
#    그래서 위 (a)/(b) 구분이 **JSON 에만 있었다** — CSV 는 "다르다" 밖에 못 말했다.
#    실제로 그 구멍으로 하나 지나갔다: Windows 체크아웃이 LF 를 CRLF 로 바꿔
#    같은 KNHANES 요약표가 Linux 21,094 / Windows 21,271 bytes 가 됐는데,
#    이 파일이 감시 목록에도 없었고 CSV 정규화도 없어서 **장치가 침묵했다.**
_TEXT_EXT = (".csv", ".tsv", ".md", ".txt", ".sql", ".prj", ".cpg")


def _content_md5(path: str):
    """정규형 지문. 못 재면 None — '못 쟀다'와 '같다'를 구별한다.

    JSON  키 순서·좌표 표기에 둔감한 정규형 (_canon)
    텍스트 줄바꿈(CRLF→LF)·후행 공백에 둔감한 정규형
    그 외  None (바이너리는 바이트가 곧 내용이다 — md5 가 이미 그것을 잰다)
    """
    try:
        obj = json.load(open(path, encoding="utf-8"))
    except Exception:
        pass
    else:
        return _md5_text(json.dumps(_canon(obj), sort_keys=True, ensure_ascii=False))
    if not path.lower().endswith(_TEXT_EXT):
        return None
    try:
        data = open(path, "rb").read()
    except Exception:
        return None
    # 줄바꿈을 LF 로 통일하고 각 줄의 후행 공백을 떼어 낸다. BOM 도 벗긴다.
    data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    lines = [ln.rstrip() for ln in data.split(b"\n")]
    while lines and not lines[-1]:
        lines.pop()
    return _md5_text("\n".join(ln.decode("utf-8", "replace") for ln in lines))


def _origin_of(data_dir: str, name: str):
    """같은 이름의 _meta.json 이 있으면 anchor_origin 을 읽어 온다.

    md5 는 '다르다'만 말한다. 어느 쪽이 실측인지는 origin 이 말한다."""
    stem = name[:-5] if name.endswith(".json") else name
    for cand in (stem + "_meta.json", stem.replace("_all", "") + "_meta.json"):
        p = os.path.join(data_dir, cand)
        if os.path.exists(p):
            try:
                m = json.load(open(p, encoding="utf-8"))
            except Exception:
                return None
            o = m.get("anchor_origin")
            if isinstance(o, dict):          # {키: 등급} 형태면 통째로
                return o
            if o:
                return str(o)
    return None


def _file_entry(data_dir: str, name: str):
    p = os.path.join(data_dir, name)
    if not os.path.exists(p):
        # ⚠️ 없는 파일을 빈칸으로 남기면 '없음'과 '안 봄'이 구별되지 않는다.
        return {"present": False, "md5": None, "bytes": 0, "n": None, "origin": None}
    n = None
    try:
        obj = json.load(open(p, encoding="utf-8"))
        if isinstance(obj, (list, dict)):
            n = len(obj)
    except Exception:
        pass
    return {"present": True, "md5": _md5_file(p), "content_md5": _content_md5(p),
            "bytes": os.path.getsize(p), "n": n, "origin": _origin_of(data_dir, name)}


def _group_entry(data_dir: str, pattern: str):
    """산별로 쪼개진 정박점 묶음 — 파일 101개를 그대로 적으면 매니페스트가 안 읽힌다.

    파일명 정렬 후 (이름, md5) 를 이어 붙여 묶음 md5 하나로 접는다.
    묶음 md5 가 같으면 101개가 전부 같다는 뜻이고, 다르면 어느 산이 다른지는
    --verify 가 이름 단위로 다시 펼쳐 보여 준다."""
    paths = sorted(glob.glob(os.path.join(data_dir, pattern)))
    paths = [p for p in paths if not os.path.basename(p).endswith("_all.json")]
    per = {os.path.basename(p): _md5_file(p) for p in paths}
    joined = "\n".join(f"{k}:{v}" for k, v in sorted(per.items()))
    return {"n_files": len(per), "group_md5": _md5_text(joined) if per else None,
            "per_file": per}


# 매니페스트가 세던 등급 분포는 `y_risk_level` **한 줄뿐**이었다.
# 그래서 인계 문서의 A1 분포표가 13차 숫자인 채로 14차를 넘겼는데도
# 아무 검사도 걸리지 않았다 — 받는 쪽은 그 표로 class weight 를 잡는다.
# 표를 지키려면 표가 가리키는 숫자를 **매니페스트가 재고 있어야** 한다.
DIST_COLS = ("y_risk_level", "y_a1_label", "y_f2_label", "y_f3_action")


def _csv_entry(path: str, label_col: str = "y_risk_level",
               dist_cols=DIST_COLS):
    if not os.path.exists(path):
        return {"present": False}
    cols = tuple(dict.fromkeys((label_col,) + tuple(dist_cols)))
    with open(path, encoding="utf-8", newline="") as fp:
        rd = csv.reader(fp)
        try:
            header = next(rd)
        except StopIteration:
            return {"present": True, "rows": 0, "cols": 0, "md5": _md5_file(path)}
        idxs = {c: header.index(c) for c in cols if c in header}
        rows = 0
        dists = {c: {} for c in idxs}
        for row in rd:
            rows += 1
            for c, i in idxs.items():
                if i < len(row):
                    d = dists[c]
                    d[row[i]] = d.get(row[i], 0) + 1
    y = [c for c in header if c.startswith("y_")]
    ent = {"present": True, "rows": rows, "cols": len(header),
           "x_cols": len(header) - len(y), "y_cols": len(y),
           "md5": _md5_file(path)}
    dists = {c: dict(sorted(d.items(), key=lambda kv: -kv[1]))
             for c, d in dists.items() if d}
    if dists:
        ent["label_dists"] = dists
        if label_col in dists:
            ent["label_dist"] = dists[label_col]   # 종전 키 — --verify 표시가 쓴다
    return ent


def _raw_inputs():
    """정박점의 **원재료** 지문. 목록은 external_sources 등재부에서 읽는다.

    ⚠️ 손으로 적지 않는다. 등재부가 정본이고, 자료가 추가되면 자동으로 감시된다 —
       목록을 두 벌 만들면 한쪽이 낡는다(이 프로젝트가 반복해 잡은 사고).
    ⚠️ 여기 지문은 **내용 정규형**이다. 원바이트 md5 를 쓰면 git autocrlf 가
       플랫폼마다 다른 값을 만들어 '데이터가 다르다' 는 오보가 난다.
    """
    try:
        import external_sources as _ES
    except Exception:
        return {}, None
    out = {}
    for src in _ES.SOURCES:
        for rel in src.get("artifacts", ()):
            p = os.path.abspath(os.path.join(_HERE, "..", "..", rel))
            if not os.path.exists(p):
                continue
            out[rel] = {"present": True, "source_id": src["id"],
                        "content_md5": _content_md5(p),
                        "md5": _md5_file(p), "bytes": os.path.getsize(p)}
    joined = "\n".join(f"{k}:{v['content_md5']}" for k, v in sorted(out.items()))
    return out, (_md5_text(joined) if out else None)


def anchor_synth_md5(data_dir: str = "data") -> str:
    """세션 CSV 재현성을 좌우하는 정박점 지문.

    산출물 meta 에 **생성 시점의 이 값**을 각인해 두면, 나중에 매니페스트를
    만들 때 '그때의 정박점' 과 '지금의 정박점' 을 대조할 수 있다.
    """
    synth = {n: _file_entry(data_dir, n) for n in SYNTH_ANCHORS}
    return _md5_text("\n".join(f"{k}:{v['md5']}" for k, v in sorted(synth.items())))


def build_manifest(data_dir: str = "data", out_dir: str = "out",
                   outputs=("all_sessions.csv", "all_windows.csv", "train_ready.csv",
                            "db_sessions.csv", "db_windows.csv")) -> dict:
    synth = {n: _file_entry(data_dir, n) for n in SYNTH_ANCHORS}
    # 세션 CSV 재현성을 좌우하는 유일한 지문 — 이 값이 같아야 행 수 비교가 성립한다.
    synth_md5 = _md5_text("\n".join(f"{k}:{v['md5']}" for k, v in sorted(synth.items())))
    # 내용 지문 — 이게 같으면 '정박점은 같고 직렬화만 다르다'가 확정된다.
    synth_content_md5 = _md5_text(
        "\n".join(f"{k}:{v.get('content_md5')}" for k, v in sorted(synth.items())))

    db = {n: _file_entry(data_dir, n) for n in DB_ANCHOR_FILES}
    groups = {pat: _group_entry(data_dir, pat) for pat in DB_ANCHOR_GROUPS}
    raw, raw_md5 = _raw_inputs()

    man = {
        "manifest_version": 1,
        "note": ("정박점 파일(data/*.json)은 .gitignore 대상이라 환경마다 다르다. "
                 "anchors.synth_md5 가 다르면 행 수·등급 분포 비교는 무효다."),
        "anchors": {"synth": synth, "synth_md5": synth_md5,
                    "synth_content_md5": synth_content_md5,
                    "db": db, "db_groups": groups,
                    # 🔴 [12차 신설] 정박점의 **원재료**. 종전에는 감시 밖이었다 —
                    #    data/*.json 만 보고 그것을 만든 KNHANES·소방청 CSV 는 안 봤다.
                    "raw": raw, "raw_content_md5": raw_md5},
        "outputs": {name: _csv_entry(os.path.join(out_dir, name)) for name in outputs},
    }
    # 세션 meta 가 있으면 생성 파라미터를 함께 각인 (시드·세션수가 다르면 당연히 다르다)
    p_meta = os.path.join(out_dir, "all_sessions_meta.json")
    if os.path.exists(p_meta):
        try:
            m = json.load(open(p_meta, encoding="utf-8"))
            man["build"] = {k: m[k] for k in ("n_sessions", "n_min", "seed",
                                              "session_date", "label_evidence",
                                              "evidence_grounded", "evidence_caveated",
                                              "param_versions", "ready_for_training",
                                              "structural_only", "anchor_fallback")
                            if k in m}
            # ── 두 시각을 한 문서에 섞지 않는다 ──────────────────
            # ⚠️ [14차] `anchors` 는 **지금** 의 data/ 를 읽고 `build` 는
            #    **그때** 산출물이 남긴 meta 다. 그 사이에 정박점이 바뀌면
            #    매니페스트가 서로 어긋난 두 시각을 한 문서에 적으면서
            #    아무 말도 하지 않았다. 실제로 그렇게 걸렸다 —
            #    age_risk 를 정박한 뒤 옛 out/ 의 meta 는 여전히
            #    anchor_fallback=['age_risk'] 라고 적고 있었다.
            #    '낡았다' 와 '거짓말이다' 는 다른 말이고, 구별해서 말한다.
            was = m.get("anchor_synth_md5")
            if not was:
                man["stale"] = {
                    "comparable": False,
                    "why": ("산출물 meta 에 anchor_synth_md5 가 없다(구버전). "
                            "그때의 정박점과 지금의 정박점을 대조할 수 없다 — "
                            "scenario_synth 를 다시 돌리면 각인된다"),
                }
            elif was != synth_md5:
                man["stale"] = {
                    "comparable": True, "stale": True,
                    "anchor_synth_md5_at_build": was,
                    "anchor_synth_md5_now": synth_md5,
                    "why": ("산출물이 만들어진 뒤 정박점이 바뀌었다. "
                            "이 매니페스트의 build 절과 anchors 절은 서로 다른 "
                            "시점이다 — 산출물을 다시 만드십시오"),
                }
            else:
                man["stale"] = {"comparable": True, "stale": False,
                                "anchor_synth_md5_at_build": was}
        except Exception:
            pass
    return man


def write_manifest(data_dir: str = "data", out_dir: str = "out", **kw) -> str:
    man = build_manifest(data_dir=data_dir, out_dir=out_dir, **kw)
    os.makedirs(out_dir, exist_ok=True)
    p = os.path.join(out_dir, MANIFEST_NAME)
    with open(p, "w", encoding="utf-8") as fp:
        json.dump(man, fp, ensure_ascii=False, indent=2)
    return p


# ────────────────────────────────────────────────────────────────
def _fmt_origin(o):
    if isinstance(o, dict):
        return "; ".join(f"{k}={v}" for k, v in list(o.items())[:3])
    return str(o) if o else "—"


def print_manifest(man: dict) -> None:
    a = man["anchors"]
    print(f"■ synth 정박점 지문  바이트 {a['synth_md5']}")
    print(f"                     내용 {a.get('synth_content_md5')}")
    for name, e in a["synth"].items():
        if not e["present"]:
            print(f"   - {name:<32} 없음 (폴백 생성값을 씀)")
        else:
            n = f"n={e['n']}" if e["n"] is not None else ""
            print(f"   - {name:<32} {e['md5']}  {n}")
            print(f"       내용지문: {e.get('content_md5')}")
            if e["origin"]:
                print(f"       origin: {_fmt_origin(e['origin'])}")
    print("■ DB 경로 정박점")
    for name, e in a["db"].items():
        print(f"   - {name:<32} {'없음' if not e['present'] else e['md5']}")
    for pat, g in a["db_groups"].items():
        print(f"   - {pat:<32} {g['n_files']}개  묶음={g['group_md5'] or '—'}")
    print("■ 산출물")
    for name, e in man["outputs"].items():
        if not e.get("present"):
            continue
        print(f"   - {name:<22} {e['rows']:>7,}행 · {e['cols']}컬럼"
              f"(X {e['x_cols']} + y {e['y_cols']})  {e['md5']}")
        if e.get("label_dist"):
            print(f"       {e['label_dist']}")
    if man.get("build"):
        b = dict(man["build"])
        ev = b.pop("label_evidence", None)
        print(f"■ 생성 파라미터  {b}")
        if ev:
            print("■ 근거 등급 (가장 약한 정박점이 정한다)")
            for sid, e in ev.items():
                mark = "" if not e.get("ungrounded") else f"  ← 근거없음 {e['ungrounded']}"
                # 리터럴 + 한글을 함께. 리터럴만이면 비전공자가 못 읽고,
                # 한글만이면 코드·검증과 대조할 수 없다.
                ko = _GL.anchor_grade_ko(e["grade"])
                print(f"   - {sid:<3} {e['grade']:<17} {ko:<14}{mark}")
            # ⚠️ 아무 표시도 없이 끝나면 '근거없음이 없다' 와 '출력이 잘렸다' 가
            #    구별되지 않는다. 없으면 없다고 말한다.
            _ung = sorted(s for s, e in ev.items() if e.get("ungrounded"))
            if _ung:
                print(f"   ⚠️ 근거없음 {len(_ung)}종: {_ung}")
            else:
                print(f"   ✅ 근거없음 0 — {len(ev)}종 전량이 근거 위에 있다")


def _diff_raw(a: dict, b: dict):
    """원재료가 어긋난 지점을 파일 단위로 펼친다."""
    for k in sorted(set(a) | set(b)):
        x, y = a.get(k), b.get(k)
        if x is None:
            print(f"   + 저쪽에만 {k}")
        elif y is None:
            print(f"   - 이쪽에만 {k}")
        elif x.get("content_md5") != y.get("content_md5"):
            print(f"   ✗ {k}  (등재 {x.get('source_id')})")
        elif x.get("md5") != y.get("md5"):
            print(f"   ~ {k}  내용은 같고 바이트만 다름 "
                  f"({x.get('bytes'):,} vs {y.get('bytes'):,}) — "
                  f"줄바꿈·표기 차이입니다")


def verify(man: dict, ref: dict) -> int:
    """두 매니페스트를 맞댄다. 반환값은 프로세스 종료 코드.

    0 = 정박점이 같고 산출물도 같다 (재현됨)
    1 = **정박점이 같은데 산출물이 다르다 — 코드 비결정성이다**
    2 = 정박점 내용이 다르다 (산출물 비교 무효. 결함 아님 — 다른 데이터다)
    3 = 내용은 같은데 바이트가 다르다 (**생성기의 직렬화 문제**. 데이터는 같다)

    2 와 3 을 한 단어로 덮으면 안 된다. 2 는 '다른 정박점으로 학습했다'이고
    3 은 '같은 정박점인데 파일이 안 맞다'다. 조치가 정반대다.
    """
    a, b = man["anchors"], ref["anchors"]

    # ── 원재료부터 본다. 원재료가 다르면 정박점이 같아도 우연이다. ──
    ar, br = a.get("raw_content_md5"), b.get("raw_content_md5")
    if ar and br:
        if ar == br:
            print(f"입력 원재료   내용 동일  {ar}")
        else:
            print(f"입력 원재료   🔴 **내용이 다릅니다**\n"
                  f"              이쪽 {ar}\n              저쪽 {br}")
            _diff_raw(a.get("raw") or {}, b.get("raw") or {})
    elif ar or br:
        print("입력 원재료   한쪽만 재고 있습니다 — 매니페스트 판이 다릅니다")

    same_bytes = a["synth_md5"] == b["synth_md5"]
    ac, bc = a.get("synth_content_md5"), b.get("synth_content_md5")
    same_content = ac is not None and ac == bc

    print(f"synth 정박점  바이트  이쪽 {a['synth_md5']}\n                     저쪽 {b['synth_md5']}")
    print(f"              내용    이쪽 {ac}\n                     저쪽 {bc}")

    if not same_bytes and not same_content:
        print("→ 정박점 **내용이 다릅니다**. 행 수·등급 분포를 비교하면 안 됩니다.")
        _diff_files(a, b)
        print("→ 실측 정박점을 실은 쪽이 정본입니다(origin 으로 판정). "
              "그쪽에서 다시 생성해 매니페스트를 갱신하십시오.")
        return 2

    if not same_bytes and same_content:
        print(f"→ 정박점 **내용은 같습니다**(위경도 {CANON_NDIGITS}자리 · 순서 무시). "
              "바이트만 다릅니다.")
        _diff_files(a, b)
        print("→ 같은 데이터입니다. 학습셋이 갈린 원인은 정박점 생성기의 "
              "직렬화(키 순서·소수 표기·정렬)입니다. 데이터를 의심하지 마십시오.")
        return 3

    print("→ 정박점 동일. 산출물은 바이트까지 같아야 합니다.")
    bad = []
    for name, x in man["outputs"].items():
        y = ref["outputs"].get(name, {})
        if not x.get("present") or not y.get("present"):
            continue
        if x["md5"] != y["md5"]:
            bad.append((name, x, y))
    if not bad:
        print("   전부 일치 — 재현됨.")
        return 0
    for name, x, y in bad:
        print(f"   ✗ {name}: {x['rows']:,}행/{x['cols']}컬럼 ≠ {y['rows']:,}행/{y['cols']}컬럼")
        if x.get("label_dist") and y.get("label_dist"):
            print(f"       이쪽 {x['label_dist']}")
            print(f"       저쪽 {y['label_dist']}")
    print("→ 정박점이 같은데 결과가 다릅니다. **코드 비결정성입니다 — 넘기지 마십시오.**")
    return 1


def _diff_files(a: dict, b: dict) -> None:
    """어느 정박점이, 바이트만 다른지 내용까지 다른지 파일 단위로 펼친다."""
    for name in SYNTH_ANCHORS:
        x, y = a["synth"].get(name, {}), b["synth"].get(name, {})
        if x.get("md5") == y.get("md5"):
            continue
        xc, yc = x.get("content_md5"), y.get("content_md5")
        tag = "내용 동일 · 바이트만 다름" if (xc and xc == yc) else "내용부터 다름"
        print(f"   · {name} — {tag}")
        print(f"       이쪽 bytes={x.get('md5') or '없음'} content={xc} n={x.get('n')}")
        print(f"       저쪽 bytes={y.get('md5') or '없음'} content={yc} n={y.get('n')}")
        if xc != yc and (x.get("origin") or y.get("origin")):
            print(f"       이쪽 origin: {_fmt_origin(x.get('origin'))}")
            print(f"       저쪽 origin: {_fmt_origin(y.get('origin'))}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--out-dir", default="out")
    ap.add_argument("--verify", metavar="REF.json",
                    help="기준 매니페스트와 대조한다")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    man = build_manifest(data_dir=a.data_dir, out_dir=a.out_dir)
    p = write_manifest(data_dir=a.data_dir, out_dir=a.out_dir)
    if not a.quiet:
        print_manifest(man)
        print(f"\nwrote {p}")
    if a.verify:
        print()
        ref = json.load(open(a.verify, encoding="utf-8"))
        sys.exit(verify(man, ref))


if __name__ == "__main__":
    main()
