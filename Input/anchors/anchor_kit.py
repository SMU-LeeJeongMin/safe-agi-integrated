"""
anchor_kit — 외부 공개 데이터 → 정박점 분포표 공통 도구
=====================================================================
목적: 앵커를 소스마다 새로 짜지 않고, 하나의 규격·하나의 경로로 뽑는다.
      Phase 1 에서 5종(국건영·PAMAP2·Non-EEG·WristPPG·DEM)에 손으로 했던 것을
      어댑터 교체만으로 되게 만든 것. 신규 앵커는 adapters/ 에 1파일만 추가한다.

출력 (Phase 1 분포표 규격과 완전 동일 — 기존 dist_summary_*.csv 헤더 그대로):
      dist_summary_<name>.csv   요약표 (변수×조건 한 행)
      dist_samples_<name>.csv   샘플 보존 (부트스트랩·커널밀도용)
      <name>_anchor.json        파이프라인이 읽는 결합분포/좌표 (어댑터가 정의)

설계 원칙:
  1. 스키마를 추측하지 않는다 — probe() 로 실파일을 먼저 읽고 컬럼을 확정한다.
  2. 컬럼명 흔들림을 허용한다 — resolve_col() 이 후보 목록에서 찾는다.
     (공공데이터는 연도판마다 컬럼명이 바뀐다. 국건영 HE_DM → HE_DM_HbA1c 가 그 예)
  3. 물리적 타당성 검산을 산출물에 남긴다 — plausibility() 없이 통과시키지 않는다.
     (DEM 때 "급경사 평균고도 302m > 전체 114m" 로 계산이 옳음을 확인한 그 절차)
  4. 라이선스·편향을 반드시 기록한다 — license 컬럼과 anchor.json.notes.

사용:
  python extract_anchor.py --probe <파일>              스키마 조사만
  python extract_anchor.py --source wildlife <경로…>    앵커 산출
  python extract_anchor.py --selftest                  합성 픽스처로 경로 검사
"""
from __future__ import annotations

import json
import os
import unicodedata

import pandas as pd

# ── Phase 1 분포표 규격 (기존 dist_summary_*.csv 와 1:1 동일. 순서 변경 금지) ──
SUMMARY_COLS = [
    "dataset", "variable", "condition_key", "condition_value", "n",
    "mean", "std", "min", "p05", "p25", "p50", "p75", "p95", "max",
    "missing_rate", "unit", "layer", "license",
]

# ── 정박점 계층 (anchor_origin 과 같은 어휘를 쓴다) ──
#   MEASURED           실측 상수 (센서·관측)
#   EXTERNAL_ANCHORED  외부 공개 데이터 정박 합성
#   LITERATURE_ANCHORED 문헌·규격·서버계약 정박
#   PROJECT_DERIVED    규칙 파생
#   OUTCOME_PROXY      실측 대리 라벨
#   STRUCTURAL         구조·식별자
LAYERS = ("MEASURED", "EXTERNAL_ANCHORED", "LITERATURE_ANCHORED",
          "PROJECT_DERIVED", "OUTCOME_PROXY", "STRUCTURAL")

MAX_SAMPLES_PER_CELL = 5000
PCTS = [0.05, 0.25, 0.50, 0.75, 0.95]

# 공공데이터포털 CSV 는 cp949 가 흔하다. 순서대로 시도한다.
ENCODINGS = ("utf-8-sig", "cp949", "euc-kr", "utf-8")


# ─────────────────────────────────────────────────────────── 읽기

def read_any(path: str, **kw) -> pd.DataFrame:
    """인코딩을 순차 시도해서 읽는다. 공공데이터 cp949 대응."""
    last = None
    for enc in ENCODINGS:
        try:
            return pd.read_csv(path, encoding=enc, low_memory=False, **kw)
        except (UnicodeDecodeError, LookupError) as e:
            last = e
    raise RuntimeError(f"인코딩 판별 실패: {path} ({last})")


def _norm(s: str) -> str:
    """컬럼명 정규화 — 공백·괄호·밑줄·전각 제거 후 소문자."""
    s = unicodedata.normalize("NFKC", str(s))
    for ch in " \t\n()[]{}-_./":
        s = s.replace(ch, "")
    return s.lower()


def resolve_col(header, candidates, required=True):
    """후보 목록에서 실제 컬럼명을 찾는다. 완전일치 → 정규화일치 → 부분포함 순.

    공공데이터는 연도판마다 컬럼명이 바뀌므로 하드코딩하면 조용히 깨진다.
    """
    cols = list(header)
    for c in candidates:                       # 1) 완전일치
        if c in cols:
            return c
    nmap = {_norm(c): c for c in cols}
    for c in candidates:                       # 2) 정규화 일치
        if _norm(c) in nmap:
            return nmap[_norm(c)]
    for c in candidates:                       # 3) 부분 포함
        n = _norm(c)
        for k, orig in nmap.items():
            if n and (n in k or k in n):
                return orig
    if required:
        raise KeyError(
            f"컬럼을 찾지 못했습니다. 후보={candidates}\n"
            f"  실제 컬럼={cols}\n"
            f"  → --probe 로 확인하고 어댑터의 후보 목록에 추가하세요."
        )
    return None


# ─────────────────────────────────────────────────────────── 조사

def probe(path: str, n_head: int = 3) -> dict:
    """스키마를 추측하지 않기 위한 사전 조사. 컬럼·타입·결측률·표본값을 낸다."""
    df = read_any(path, nrows=20000)
    rep = {"file": os.path.basename(path), "rows_sampled": int(len(df)),
           "columns": []}
    for c in df.columns:
        s = df[c]
        nn = s.dropna()
        info = {
            "name": str(c),
            "dtype": str(s.dtype),
            "null_rate": round(float(s.isna().mean()), 4),
            "n_unique": int(nn.nunique()) if len(nn) else 0,
            "head": [str(v) for v in nn.head(n_head).tolist()],
        }
        # 문자열 "null"/"" 처럼 SQL NULL 이 아닌 결측을 따로 센다.
        if s.dtype == object:
            fake = nn.astype(str).str.strip().str.lower()
            info["pseudo_null_rate"] = round(
                float(fake.isin(["null", "none", "nan", "", "-", "n/a"]).mean()), 4)
        if pd.api.types.is_numeric_dtype(s) and len(nn):
            info["min"], info["max"] = float(nn.min()), float(nn.max())
        rep["columns"].append(info)
    return rep


def print_probe(rep: dict) -> None:
    print(f"\n[probe] {rep['file']}  (표본 {rep['rows_sampled']:,}행)")
    print(f"{'컬럼':<28}{'타입':<10}{'결측':>7}{'고유':>9}  표본값")
    print("-" * 96)
    for c in rep["columns"]:
        extra = ""
        if c.get("pseudo_null_rate", 0) > 0:
            extra = f"  ⚠️ 문자열결측 {c['pseudo_null_rate']:.1%}"
        if "min" in c:
            extra += f"  범위 {c['min']:g}~{c['max']:g}"
        print(f"{c['name'][:27]:<28}{c['dtype']:<10}"
              f"{c['null_rate']:>6.1%}{c['n_unique']:>9,}  "
              f"{', '.join(c['head'])[:34]}{extra}")


# ─────────────────────────────────────────────────────────── 요약

def summarize(df: pd.DataFrame, *, dataset: str, variable: str, value_col: str,
              condition_key: str = "all", condition_col: str | None = None,
              unit: str, layer: str, license: str) -> list[dict]:
    """조건별로 한 행씩 요약표를 만든다. condition_col 이 없으면 전체 1행."""
    if layer not in LAYERS:
        raise ValueError(f"layer 는 {LAYERS} 중 하나여야 합니다: {layer}")

    def one(sub, cond_value):
        v = pd.to_numeric(sub[value_col], errors="coerce")
        nn = v.dropna()
        if not len(nn):
            return None
        q = nn.quantile(PCTS)
        return {
            "dataset": dataset, "variable": variable,
            "condition_key": condition_key, "condition_value": cond_value,
            "n": int(len(nn)),
            "mean": round(float(nn.mean()), 4),
            "std": round(float(nn.std()), 4) if len(nn) > 1 else "",
            "min": round(float(nn.min()), 4),
            "p05": round(float(q.iloc[0]), 4), "p25": round(float(q.iloc[1]), 4),
            "p50": round(float(q.iloc[2]), 4), "p75": round(float(q.iloc[3]), 4),
            "p95": round(float(q.iloc[4]), 4),
            "max": round(float(nn.max()), 4),
            "missing_rate": round(float(v.isna().mean()), 4),
            "unit": unit, "layer": layer, "license": license,
        }

    rows = []
    if condition_col is None:
        r = one(df, "all")
        if r:
            rows.append(r)
    else:
        for cv, sub in df.groupby(condition_col, dropna=True):
            r = one(sub, str(cv))
            if r:
                rows.append(r)
    return rows


# ─────────────────────────────────────────────────────────── 검산

class Plausibility:
    """물리적 타당성 검산 기록. 통과하지 못한 앵커는 산출물로 인정하지 않는다."""

    def __init__(self, name: str):
        self.name, self.checks = name, []

    def check(self, label: str, ok: bool, detail: str = "") -> bool:
        self.checks.append({"label": label, "ok": bool(ok), "detail": detail})
        return bool(ok)

    @property
    def passed(self) -> bool:
        return all(c["ok"] for c in self.checks)

    def report(self) -> None:
        print(f"\n[검산] {self.name}")
        for c in self.checks:
            print(f"  {'OK' if c['ok'] else '!!'}  {c['label']}"
                  + (f" — {c['detail']}" if c["detail"] else ""))
        print(f"  → {'통과' if self.passed else '실패 — 앵커로 쓰지 말 것'}")


# ─────────────────────────────────────────────────────────── 저장

def save_anchor(name: str, out_dir: str, *, summary_rows: list[dict],
                samples: pd.DataFrame | None = None,
                anchor: dict | None = None,
                plaus: Plausibility | None = None,
                notes: dict | None = None) -> dict:
    """dist_summary / dist_samples / <name>_anchor.json 3종을 규격대로 쓴다."""
    os.makedirs(out_dir, exist_ok=True)
    written = {}

    sp = os.path.join(out_dir, f"dist_summary_{name}.csv")
    pd.DataFrame(summary_rows, columns=SUMMARY_COLS).to_csv(
        sp, index=False, encoding="utf-8-sig")
    written["summary"] = sp

    if samples is not None and len(samples):
        if len(samples) > MAX_SAMPLES_PER_CELL * 40:
            samples = samples.sample(MAX_SAMPLES_PER_CELL * 40, random_state=20260818)
        xp = os.path.join(out_dir, f"dist_samples_{name}.csv")
        samples.to_csv(xp, index=False, encoding="utf-8-sig")
        written["samples"] = xp

    if anchor is not None:
        payload = dict(anchor)
        payload["_meta"] = {
            "name": name,
            "anchor_origin": notes.get("layer") if notes else None,
            "license": notes.get("license") if notes else None,
            "bias": notes.get("bias") if notes else None,
            "plausibility": plaus.checks if plaus else None,
            "plausibility_passed": plaus.passed if plaus else None,
        }
        ap = os.path.join(out_dir, f"{name}_anchor.json")
        with open(ap, "w", encoding="utf-8") as fp:
            json.dump(payload, fp, ensure_ascii=False, indent=2)
        written["anchor"] = ap

    for k, v in written.items():
        print(f"  wrote {k}: {v}")
    return written
