# -*- coding: utf-8 -*-
"""
build_anchor_sets.py — 정박점 **세트 두 벌**을 나란히 만든다
============================================================
왜 두 벌인가
------------
청계산 정박점 위에서 아키타입·컷오프가 맞춰졌고, 그 분포는 검증돼 있다.
북한산으로 옮기자 정박점 넷이 실측으로 올라갔지만(사고 6,664점 · POI 55점
전량 EXPLICIT · 공식 GPX 노선 · 클러스터 94), **A1 하드룰이 실측 POI 배치와
충돌하는 것**이 드러났다.

  R_INNER=25m 진입 → 무조건 level 4. 그런데 실측 절벽·급경사 표지는
  **등산로 옆에** 세워져 있다. 11km 노선에 55점이면 200m 마다 하나다.
  실측: 25m 안에 든 분(分)의 **99.7% 가 지정로 이탈 5m 이내**(중위 1.1m),
  아키타입 최다는 `on_trail`. 즉 **등산로를 얌전히 걷는 것이 위험으로 판정**된다.
  level 3 이 0 건인 것도 같은 이유다(25m 안은 즉시 4, 밖은 근접도가 낮아 2 이하).

F1 이 겪은 것과 같은 부류다 — 룰이 '정상 상태'를 기준점으로 삼지 않았다.
A1 은 승인 대상이므로 여기서 고치지 않고, **두 세트를 나란히 두어 비교
가능하게** 한다. 무엇을 데모에 쓰든, 무엇이 왜 다른지 말할 수 있어야 한다.

  data_cheonggye/  청계산 43점 (대리 38점) — 분포 검증됨. 정박점은 약하다.
  data_bukhan/     북한산 실측 4종 — 정박점은 강하다. A1·F3 분포가 흔들린다.

사용:
  python build_anchor_sets.py                 # 두 세트 + 학습셋 2벌 + 대조
  python build_anchor_sets.py --only bukhan   # 한쪽만
  python build_anchor_sets.py --skip-train    # 정박점만 만들고 학습셋은 생략
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

DATA = os.path.join(_HERE, "data")
SETS = {
    "cheonggye": {"data": "data_cheonggye", "out": "out_cheonggye", "mountain": "청계산"},
    "bukhan": {"data": "data_bukhan", "out": "out_bukhan", "mountain": "북한산"},
}

# ══════════════════════════════════════════════════════════
#  어느 벌이 정본인가 — **적지 않고 유도한다**
# ══════════════════════════════════════════════════════════
# ⚠️ [14차] `docs/INTERFACE_CONTRACT.md` 가 "정박점 세트가 두 벌이다. **대상 산
#    결정 전** 잠정 상태이고, 결정되면 한 벌이 정본이 된다" 라고 적고 있었다.
#    대상 산은 12차에 북한산으로 확정됐고 `mountain_registry.DEFAULT_MOUNTAIN`
#    이 이미 "북한산" 이다 — **문서만 결정 전에 멈춰 있었다.**
#    그 결과 받는 쪽에게 '어느 세트를 주는가' 가 어디에도 없었다.
#
# 정본은 여기서 정하지 않는다. 대상 산이 정한다. 대상 산을 바꾸면 정본도 따라온다.
import mountain_registry as _MR  # noqa: E402


def canonical_set():
    """대상 산에 해당하는 세트 키. 없으면 오류 — 조용히 아무거나 고르지 않는다."""
    tgt = _MR.DEFAULT_MOUNTAIN
    for k, v in SETS.items():
        if v["mountain"] == tgt:
            return k
    raise SystemExit(
        f"대상 산 {tgt!r} 에 해당하는 세트가 없습니다. "
        f"SETS 에 추가하거나 mountain_registry.DEFAULT_MOUNTAIN 을 고치십시오.")


def set_role(name):
    """정본인가 대조군인가.

    대조군을 **버리지 않는다.** 청계산은 검증된 분포가 있어서, 코드를 고쳤을 때
    '건드리면 안 되는 쪽이 안 움직였는가' 를 보는 회귀 감시 자리다.
    실제로 13차에 그 역할을 했다(A1 하드룰 변경 시 청계산 0건 변화 확인).
    """
    return "정본" if name == canonical_set() else "대조(회귀 감시)"
# 두 세트가 **함께 쓰는** 정박점 — 산과 무관하다.
MANIFEST = "dataset_manifest.json"
# 저장소에 커밋되는 **재현 대조 기준선**. 정본 세트의 지문이다.
BASELINE = "manifest_기준_정본.json"

SHARED = ("accident_cluster_anchor.json", "age_risk_table.json",
          # 하산 속도비는 사람의 보행 특성에 가깝다 — 두 세트가 함께 쓴다.
          # ⚠️ 세트 안에 있어야 매니페스트 지문이 이 값을 본다.
          "descent_ratio.json",
          # 기상 극한은 산과 무관한 광역 관측이다 — 두 세트가 함께 쓴다.
          "weather_extremes.json")


def _child_env():
    """자식 프로세스의 표준출력을 UTF-8 로 고정한다.

    ⚠️ Windows 에서 stdout 이 **파이프**면 파이썬이 로케일 인코딩(cp949)을 쓴다.
       이 저장소의 출력에는 em dash(—) 가 흔해서 그대로 두면
         UnicodeEncodeError: 'cp949' codec can't encode character '\u2014'
       로 자식이 죽는다. 사람이 직접 실행할 때는 콘솔이 UTF-8 이라 안 나고,
       **여기서 감싸 실행할 때만** 난다 — 실제로 11차에 그렇게 터졌다.
       내용 문제가 아니라 파이프의 인코딩 문제이므로 환경변수로 고정한다."""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


# 자식 출력 중 **반드시 사람이 봐야 하는** 줄. 여기 없으면 조용히 지나간다.
#
# ⚠️ [14차] 이 상수는 정의만 돼 있고 `_run` 이 자기 안에 ("방향:", "⚠️") 를
#    따로 박아 쓰고 있었다. 그래서 근거 등급 블록이 요약을 통과하지 못했고,
#    E2 등급을 확인하는 데 한 번에 안 됐다. **상수가 거짓말을 하고 있었다** —
#    '무엇을 남기는가' 를 읽으려면 코드를 봐야 했다. 이제 한 곳에서 정한다.
KEEP_LINES = ("방향:", "⚠️", "wrote data", "점 ",
              # 근거 장부 — '학습 가능' 과 '근거 있음' 은 다른 말이다.
              "근거 등급", "근거없음", "실측 근거", "신호 미방출",
              # 🔴 [14차] 요건이라고 적어만 두고 아무도 재지 않던 자리
              "단조감소", "요건 면제",
              # 학습셋 산출물과 라벨 분포
              "train_ready.csv", "all_sessions.csv",
              "y_risk_level", "y_a1_label", "y_f3_action")

# 근거 등급 표의 **행**은 고정 문구가 없다(`- F1  OUTCOME_PROXY  실측 대리 …`).
# 등급 리터럴로 알아본다 — 등급이 늘면 여기도 자동으로 따라온다.
#
# ⚠️ [14차, 두 번째] 처음에는 `parts[1]` 만 봤다. 그런데 실제 출력은
#    `   - A1  MEASURED  실측` 이라 두 번째 토큰이 시나리오 id 다.
#    그래서 **북한산의 근거 등급 블록이 헤더만 찍히고 비었다** — 청계산은
#    행에 '근거없음' 이 들어 있어 우연히 통과했다. 근거가 다 있는 쪽만
#    사라지는, 가장 나쁜 방향의 침묵이었다.
#    토큰 위치를 가정하지 않는다. 등급 리터럴이 어디에 있든 그 줄은 등급 얘기다.
def _keep(line):
    import anchor_map as _AM
    t = line.strip()
    if not t:
        return False
    if any(k in line for k in KEEP_LINES):
        return True
    return any(tok in _AM.GRADE_ORDER for tok in t.split())


def _run(args, why):
    print(f"  $ {' '.join(args)}")
    r = subprocess.run([sys.executable] + args, cwd=_HERE,
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=_child_env())
    for line in (r.stdout or "").splitlines():
        if _keep(line):
            print("     " + line.strip())
    if r.returncode != 0:
        print((r.stdout or "")[-1500:])
        print((r.stderr or "")[-1500:])
        raise SystemExit(f"실패: {why}")
    return r.stdout or ""


def _run_optional(args, why, fallback_note):
    """실패해도 **멈추지 않는** 단계. 대신 실패를 크게 말한다.

    ⚠️ 조용히 넘어가면 폴백이 실측인 척한다. 그래서 사유를 그대로 찍는다.
    """
    print(f"  $ {' '.join(args)}")
    r = subprocess.run([sys.executable] + args, cwd=_HERE,
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=_child_env())
    for line in (r.stdout or "").splitlines():
        if _keep(line):
            print("     " + line.strip())
    if r.returncode != 0:
        print(f"     ⚠️ 건너뜀: {why}")
        for line in ((r.stdout or "") + (r.stderr or "")).splitlines():
            if line.strip():
                print("       " + line.rstrip())
        print(f"     → {fallback_note}")
    return r.returncode == 0


def _copy_shared(dst):
    for name in SHARED:
        src = os.path.join(DATA, name)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(dst, name))


def build_shared(data_dir=DATA):
    """산과 무관한 공용 정박점. **두 세트보다 먼저** 만든다.

    연령 위험표는 외부 입력이 필요 없다(공표 통계가 빌더 안에 있다). 그래서
    매번 만든다 — 있으면 쓰고 없으면 폴백, 이 구조가 '있는 줄 알았는데
    없었다' 를 만든다. 사고 클러스터·기상 극한은 원본 데이터가 로컬에만
    있으므로 여기서 만들지 않는다(있으면 복사해 쓴다).
    """
    _run(["build_age_risk_table.py", "--out", data_dir], "연령 위험표")


def build_cheonggye(d):
    """청계산 shapefile 판. 사고점·지정로는 **일부러 넣지 않는다** — 그게 종전 상태다."""
    _run(["build_hazard_poi.py", "--out", d], "청계산 POI 생성")
    _copy_shared(d)
    for gone in ("accident_points.json", "trail_network.json"):
        p = os.path.join(d, gone)
        if os.path.exists(p):
            os.remove(p)


def build_bukhan(d):
    """북한산 실측 4종. DB 접속(.env)과 공식 GPX 가 있어야 한다."""
    _run(["build_anchor_poi_db.py", "--mountain", "북한산", "--out", d], "북한산 POI(DB)")
    _run(["build_accident_points.py", "--mountain", "북한산", "--out", d], "사고 실좌표")
    # ⚠️ 들머리 정박점을 **지정로보다 먼저** 만든다. 지정로의 방향(어느 끝이
    #    들머리인가)을 그것으로 정하기 때문이다 — 순서를 바꾸면 고도 대리로 떨어진다.
    _run(["build_trailhead_poi.py", "--mountain", "북한산", "--out", d], "들머리·정상 POI")
    # F1 DTO-5 의 nearest_shelter. 11차에 위험 POI 만 DB 로 옮기고 쉼터는 두고 갔다 —
    # 대상 산을 바꾼 뒤에도 쉼터만 청계산 shapefile 을 보고 있었다.
    _run(["build_shelter_poi.py", "--mountain", "북한산", "--out", d], "쉼터 POI")
    _run(["build_trail_network.py", "--mountain", "북한산",
          "--data-dir", "data", "--out", d], "공식 GPX 지정로")
    # ⚠️ 지정로 **뒤에** 잰다 — 능선 기복 파장은 그 폴리라인의 고도에서 나온다.
    #    순서를 바꾸면 파일이 없어 국내 일반론(800m)으로 폴백한다.
    # ⚠️ 파장을 **못 재는 것**과 학습셋을 **못 만드는 것**은 다르다.
    #    못 재면 국내 일반론 800m 로 폴백하고 그 사실을 말한다 —
    #    파이프라인을 세우지 않는다. (14차: 폴리라인 순서 결함으로 여기서
    #    전체가 멈췄다. 가드는 옳았지만 범위가 과했다.)
    _run_optional(["build_relief_wave.py", "--data-dir", os.path.basename(d)],
                  "능선 기복 파장",
                  "파장을 재지 못했습니다 — a1_session_synth 의 폴백(800m · "
                  "PROJECT_DERIVED)을 씁니다. A5 등급이 실측으로 올라가지 않습니다.")
    _copy_shared(d)


def summarize(name, cfg):
    """생성된 세트의 정박점 등급을 **재서** 찍는다. 적어 둔 값을 믿지 않는다."""
    import a1_session_synth as A1S
    import anchor_map as AM
    ctx = A1S.load_geo_context(os.path.join(_HERE, cfg["data"]))
    ao = ctx.get("anchor_origin") or {}
    print(f"\n■ {name} ({cfg['mountain']}) [{set_role(name)}]  data={cfg['data']}")
    for k in ("hazard_poi", "accident", "trail", "accident_cluster", "age_risk"):
        v = ao.get(k)
        print(f"   {k:<18} {AM.grade_of(v):<16} {str(v)[:64]}")
    return ao


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=tuple(SETS))
    ap.add_argument("--skip-train", action="store_true")
    ap.add_argument("--sessions", type=int, default=484)
    a = ap.parse_args()

    todo = [a.only] if a.only else list(SETS)
    print("\n══ 공용 정박점 ══")
    build_shared()
    for name in todo:
        cfg = SETS[name]
        d = os.path.join(_HERE, cfg["data"])
        os.makedirs(d, exist_ok=True)
        print(f"\n══ {name} ({cfg['mountain']}) ══")
        (build_cheonggye if name == "cheonggye" else build_bukhan)(d)

    for name in todo:
        summarize(name, SETS[name])

    if a.skip_train:
        print("\n(--skip-train — 학습셋은 만들지 않았습니다)")
        return

    for name in todo:
        cfg = SETS[name]
        print(f"\n══ 학습셋 {name} [{set_role(name)}] ══")
        out = _run(["export_dashboard_trainset.py", "--sessions", str(a.sessions),
                    "--windows", "all", "--data-dir", cfg["data"],
                    "--out-dir", cfg["out"]], f"{name} 학습셋")
        for line in out.splitlines():
            if _keep(line):
                print("   " + line.strip())

    print("\n■ 두 세트 대조 — 같은 코드·같은 시드, 다른 정박점")
    print("   차이는 결함이 아니라 **정박점의 차이**다. 매니페스트로 확인하십시오:")
    for name in todo:
        print(f"     {SETS[name]['out']}/dataset_manifest.json   [{set_role(name)}]")

    can = canonical_set()
    print(f"\n■ 인계 대상은 **{SETS[can]['out']}** 입니다 "
          f"({SETS[can]['mountain']} · 정본).")
    print("   다른 세트는 회귀 감시용 대조군입니다 — 코드를 고쳤을 때 "
          "'건드리면 안 되는 쪽' 이 안 움직였는지 봅니다.")
    if can in todo:
        _snapshot_baseline(can)


def _snapshot_baseline(name):
    """정본 세트의 매니페스트를 저장소로 복사한다 — **재현 대조의 기준선**.

    ⚠️ [14차] `docs/manifest_컨테이너_11차.json` 이 기준선 자리에 있었는데
       203컬럼짜리였다. 지금은 205컬럼이라 `--verify` 가 성립하지 않는다.
       기준선을 손으로 갱신하게 두면 반드시 낡는다 — 산출할 때마다 자동으로 뜬다.
       (`data/*.json` 은 gitignore 지만 **매니페스트는 지문이라 커밋한다.**)
    """
    src = os.path.join(_HERE, SETS[name]["out"], MANIFEST)
    if not os.path.exists(src):
        return
    dst = os.path.join(_HERE, "docs", BASELINE)
    shutil.copy(src, dst)
    print(f"\n■ 재현 기준선 갱신 → docs/{BASELINE}")
    print("   상대 환경과 비교할 때 이 파일을 주고받습니다:")
    print(f"     python dataset_manifest.py --verify docs/{BASELINE}")
    print("   ⚠️ 커밋하십시오. 커밋하지 않으면 다음 사람이 낡은 기준선을 씁니다.")


if __name__ == "__main__":
    main()
