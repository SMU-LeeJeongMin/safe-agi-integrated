# -*- coding: utf-8 -*-
"""
test_scenario_specs.py — 시나리오 규칙 검증
==============================
1. F1 동치      : 스펙 구조 확장 후에도 F1 학습셋이 F1 단독 구조 때와 바이트 동일한가
2. A1 타임라인  : 회의록 §1 타임라인(T0~T4)의 기대 등급을 재현하는가 (프로필별)
3. 하드 룰      : R_inner 무조건 위험 / approaching=false 1단 하향이 작동하는가
4. 신호 검증    : 세션 CSV에 신호가 없을 때 조용히 죽지 않고 알려주는가

실행:  python test_scenario_specs.py [baseline_f1.csv]
"""
import os, sys, csv, hashlib
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import a1_params as AP
from scenario_spec import F1, A1, _a1_scores, _a1_level, _a1_label_from_level
import window_features_generic as eng

PASS, FAIL, XFAIL = "  [PASS]", "  [FAIL]", " [XFAIL]"
_results = []


def _check(name, ok, detail="", xfail=False):
    """xfail=True: 실패가 '이미 파악된 설계 충돌'이라 스위트를 깨지 않는다."""
    _results.append((name, ok or xfail))
    tag = PASS if ok else (XFAIL if xfail else FAIL)
    print(tag, name, ("— " + detail) if detail else "")


# ══════════════════════════════════════════════════════════
#  회의록 §1 타임라인
# ══════════════════════════════════════════════════════════
TIMELINE = [
    # 이름, dist_m, off_m, slope_deg, approaching, 기대등급
    ("T0 정상 능선 산행",   300.0,  0.0, 15.0, 1, "정상"),
    ("T1 전망대 접근",      150.0,  0.0, 22.0, 1, "주의"),
    ("T2 지정로 이탈 시작",  80.0, 18.0, 34.0, 1, "경고"),
    ("T3 낭떠러지 반경 진입", 25.0, 40.0, 41.0, 1, "위험"),
    ("T4 우회·복귀",        200.0,  0.0, 18.0, 0, "정상"),
]
# 타임라인의 '생체(보조)' 열: 안정 → 안정 → 상승 → 급등 → 안정화
_HR_Z = [0.5, 0.8, 2.5, 6.0, 1.0]


def _timeline_sig(density=0.50, age_w=0.80, heat=26.0):
    return {
        "dist_to_hazard_m": np.array([t[1] for t in TIMELINE], float),
        "off_trail_dist_m": np.array([t[2] for t in TIMELINE], float),
        "slope_deg":        np.array([t[3] for t in TIMELINE], float),
        "approaching_flag": np.array([t[4] for t in TIMELINE], float),
        "accident_density": np.full(len(TIMELINE), density),
        "age_risk_weight":  np.full(len(TIMELINE), age_w),
        "hr_z_personal":    np.array(_HR_Z, float),
        "hr_mean_bpm":      np.array([92, 96, 112, 141, 101], float),
        "heat_index":       np.full(len(TIMELINE), heat),
    }


def _grade_timeline():
    """분단위 점수 → rep → level → 하드룰 적용 순으로 타임라인 등급 산출."""
    sig = _timeline_sig()
    sc = _a1_scores(sig)
    rep = np.maximum(sc["y_a1"], sc["y_a2"])
    lv = _a1_level(rep)
    # 분단위 검산이므로 window=1 과 동일: feats 를 즉석 구성
    feats = {"approaching_flag__max": sig["approaching_flag"],
             "dist_to_hazard_m__min": sig["dist_to_hazard_m"]}
    labels = A1.override_fn({"y_a1_level": lv, "y_a1_label": _a1_label_from_level(lv)},
                            rep, feats, sc)
    return sc["y_a1"], sc["y_a2"], rep, labels["y_a1_label"]


def test_timeline():
    print("\n[2] A1 회의록 타임라인 재현")
    for prof in ("meeting_verbatim", "timeline_calibrated"):
        AP.use_profile(prof)
        a1, a2, rep, lab = _grade_timeline()
        hits = 0
        print(f"  ── 프로필: {prof} (R_OUTER={AP.R_OUTER:.0f}m, "
              f"컷 {AP.CUT_CAUTION}/{AP.CUT_WARNING}/{AP.CUT_DANGER})")
        for i, (nm, d, o, s, ap, exp) in enumerate(TIMELINE):
            ok = (lab[i] == exp); hits += ok
            print(f"     {'o' if ok else 'x'} {nm:<22} "
                  f"a1={a1[i]:.4f} a2={a2[i]:.4f} rep={rep[i]:.4f} "
                  f"→ {lab[i]:<4} (기대 {exp})")
        _check(f"타임라인 재현 [{prof}] {hits}/{len(TIMELINE)}",
               hits == len(TIMELINE),
               "" if hits == len(TIMELINE) else
               "회의록 공식·타임라인 상호 모순 — 확정 대기 (a1_params 상단 참조)",
               xfail=(prof == "meeting_verbatim"))
    AP.use_profile("timeline_calibrated")


def test_reachability():
    """지정로 위(off=0)·경사 25° 미만에서 a1 이 도달할 수 있는 최대값."""
    print("\n[2b] 컷오프 도달 가능성")
    max_on_trail = AP.W_A1["proximity"] + AP.W_A1["density"]  # dens*agew 최대 1
    _check(f"지정로 위 a1 최대 {max_on_trail:.2f} ≥ 주의컷 {AP.CUT_CAUTION}",
           max_on_trail >= AP.CUT_CAUTION,
           f"proximity 0.45 + density 0.10 = {max_on_trail:.2f}")


def test_hard_rules():
    print("\n[3] 규격 하드 룰")
    # (a) R_inner 진입 → level 4, 점수가 낮아도 무조건
    rep = np.array([0.01, 0.01])
    feats = {"approaching_flag__max": np.array([1.0, 0.0]),
             "dist_to_hazard_m__min": np.array([20.0, 20.0])}
    lv = _a1_level(rep)
    out = A1.override_fn({"y_a1_level": lv, "y_a1_label": _a1_label_from_level(lv)},
                         rep, feats, {})
    _check("R_inner 진입 → level 4 (접근 여부 무관)",
           list(out["y_a1_level"]) == [4, 4],
           f"level={list(out['y_a1_level'])}")

    # (b) approaching=false → 1단 하향, 단 반경 밖일 때만
    rep = np.array([0.90, 0.90, 0.55])
    feats = {"approaching_flag__max": np.array([0.0, 1.0, 0.0]),
             "dist_to_hazard_m__min": np.array([500.0, 500.0, 500.0])}
    lv = _a1_level(rep)
    out = A1.override_fn({"y_a1_level": lv, "y_a1_label": _a1_label_from_level(lv)},
                         rep, feats, {})
    base = _a1_level(rep)
    ok = (out["y_a1_level"][0] == max(base[0] - 1, 0)
          and out["y_a1_level"][1] == base[1]
          and out["y_a1_level"][2] == max(base[2] - 1, 0))
    _check("approaching=false → 1단 하향", ok,
           f"{list(base)} → {list(out['y_a1_level'])}")

    # (c) level 0 에서 더 내려가지 않음
    rep = np.array([0.0])
    feats = {"approaching_flag__max": np.array([0.0]),
             "dist_to_hazard_m__min": np.array([900.0])}
    lv = _a1_level(rep)
    out = A1.override_fn({"y_a1_level": lv, "y_a1_label": _a1_label_from_level(lv)},
                         rep, feats, {})
    _check("level 0 하향 시 음수 안 됨", int(out["y_a1_level"][0]) == 0)


def test_f1_equivalence(baseline_csv, session_csv):
    print("\n[1] F1 동치 (F1 단독 엔진 대비)")
    if not (baseline_csv and os.path.exists(baseline_csv)):
        _check("F1 md5 동치", False, "baseline CSV 없음 — 스킵")
        return
    tmp = os.path.join(os.path.dirname(baseline_csv), "_f1_equiv_check.csv")
    eng.build_windows_to_csv(session_csv, tmp, specs=(F1,))
    h_new = hashlib.md5(open(tmp, "rb").read()).hexdigest()
    h_old = hashlib.md5(open(baseline_csv, "rb").read()).hexdigest()
    _check("F1 md5 동치", h_new == h_old, f"{h_old[:12]} vs {h_new[:12]}")


def test_signal_validation(tmpdir="."):
    print("\n[4] 신호 검증 (누락 시 명확한 에러)")
    p = os.path.join(tmpdir, "_only_f1_signals.csv")
    with open(p, "w", newline="", encoding="utf-8") as fp:
        cols = ["session_id", "minute_idx", "persona_name", "age", "situation"] + \
               list(F1.signals()[0]) + list(F1.signals()[1])
        w = csv.DictWriter(fp, fieldnames=cols); w.writeheader()
        for t in range(5):
            w.writerow({**{c: 0 for c in cols}, "session_id": 0, "minute_idx": t,
                        "persona_name": "p", "age": 50, "situation": "n"})
    try:
        eng.build_windows_to_csv(p, os.path.join(tmpdir, "_x.csv"), specs=(F1, A1))
        _check("A1 신호 누락 시 KeyError", False, "에러가 안 났음")
    except KeyError as e:
        msg = str(e)
        ok = "dist_to_hazard_m" in msg and "A1" in msg
        _check("A1 신호 누락 시 요구 시나리오까지 알려줌", ok, msg.split("\\n")[0][:90])
    finally:
        for f in (p, os.path.join(tmpdir, "_x.csv")):
            if os.path.exists(f):
                os.remove(f)


def _grade_dist_check(name, dists, col, order, xfail=False, note=""):
    d = dists[col]; tot = sum(d.values()) or 1
    mono = all(d.get(order[i], 0) >= d.get(order[i + 1], 0)
               for i in range(len(order) - 1))
    detail = " ".join(f"{k}={d.get(k,0)/tot*100:.2f}%" for k in order)
    _check(f"{name} 등급 단조감소", mono, detail + (" | " + note if note else ""),
           xfail=xfail)


# ══════════════════════════════════════════════════════════
#  F4 수용 시나리오 (Role A 제안 — 회의록에 F4 공식 없음)
# ══════════════════════════════════════════════════════════
F4_CASES = [
    # 이름, slope, remaining_m, difficulty, fitness, past_load, hr_ratio, spo2, cum_min, 기대
    ("저부하 완경사 짧은 잔여", 10.0, 1000.0, 0.30, 0.80, 0.20, 0.55, 97.0, 30.0, "유지"),
    ("중부하 급경사 중잔여",   25.0, 2500.0, 0.60, 0.50, 0.40, 0.72, 95.0, 70.0, "완화 코스 추천"),
    ("고부하 저체력 장잔여",   33.0, 3500.0, 0.85, 0.25, 0.70, 0.86, 92.0, 110.0, "하산 코스 추천"),
    ("SpO2 위험 하드룰",       10.0, 1000.0, 0.30, 0.80, 0.20, 0.55, 88.0, 30.0, "하산 코스 추천"),
]
_F4_KEYS = ["slope_deg", "remaining_dist_m", "trail_difficulty", "fitness_level",
            "past_load", "hr_ratio_maxhr", "spo2_min_pct", "cumulative_min"]


def test_f4():
    from scenario_spec import F4, _f4_scores, _f4_action_code
    import f4_params as FP
    print("\n[5] F4 수용 시나리오 (코스 재추천)")
    sig = {k: np.array([c[i + 1] for c in F4_CASES], float)
           for i, k in enumerate(_F4_KEYS)}
    sc = _f4_scores(sig)
    rep = np.maximum(sc["y_f4_course"], sc["y_f4_combined"])
    code = _f4_action_code(rep)
    feats = {"spo2_min_pct__min": sig["spo2_min_pct"]}
    labels = F4.override_fn(
        {"y_f4_action_code": code,
         "y_f4_action": np.vectorize(lambda v: FP.ACTION_LABEL[int(v)],
                                     otypes=[object])(code)}, rep, feats, sc)
    hits = 0
    for i, c in enumerate(F4_CASES):
        got = labels["y_f4_action"][i]; exp = c[-1]; ok = got == exp; hits += ok
        print(f"     {'o' if ok else 'x'} {c[0]:<22} rep={rep[i]:.4f} → {got} (기대 {exp})")
    _check(f"F4 수용 시나리오 {hits}/{len(F4_CASES)}", hits == len(F4_CASES))


# ══════════════════════════════════════════════════════════
#  A2 수용 시나리오 (Role A 제안 — 정박점 미확보 상태)
# ══════════════════════════════════════════════════════════
#  '이상'(at-least) 판정: 프론트 통과 기준이 "출몰 반경 진입 시 알림 발생"이라
#  상한을 못 박지 않는다. 최소 등급 충족으로 검증한다.
A2_CASES = [
    # 이름, dist_m, recency_h, grade, hour, motion, hr_z, 최소기대level, 최대기대level
    ("원거리·오래전·주간", 600.0, 96.0, 0.20, 13, 0.2, 0.5, 0, 0),
    ("중거리·2일전·주간",  350.0, 48.0, 0.40, 13, 0.4, 0.8, 1, 1),
    ("근접·최근·야간",     200.0, 12.0, 0.70, 20, 1.4, 2.0, 2, 3),
    ("출몰 반경 진입",      60.0,  4.0, 0.90, 21, 2.8, 4.0, 2, 3),
]


def test_a2():
    from scenario_spec import A2, _a2_scores, _a2_level
    import a2_params as AP2
    print("\n[6] A2 수용 시나리오 (야생동물 출몰)")
    print(f"     ⚠️ 정박점 상태: {AP2.A2_ANCHOR_STATUS}")
    sig = {"dist_to_sighting_m": np.array([c[1] for c in A2_CASES], float),
           "sighting_recency_h": np.array([c[2] for c in A2_CASES], float),
           "animal_risk_grade": np.array([c[3] for c in A2_CASES], float),
           "hour_of_day": np.array([c[4] for c in A2_CASES]),
           "motion_anomaly": np.array([c[5] for c in A2_CASES], float),
           "hr_z_personal": np.array([c[6] for c in A2_CASES], float)}
    sc = _a2_scores(sig)
    rep = np.maximum(sc["y_a2_zone"], sc["y_a2_combined"])
    lv = _a2_level(rep)
    feats = {"dist_to_sighting_m__min": sig["dist_to_sighting_m"]}
    labels = A2.override_fn(
        {"y_a2_level": lv,
         "y_a2_label": np.vectorize(lambda v: AP2.LEVEL_LABEL[int(v)],
                                    otypes=[object])(lv)}, rep, feats, sc)
    hits = 0
    for i, c in enumerate(A2_CASES):
        g = int(labels["y_a2_level"][i]); lo, hi = c[-2], c[-1]
        ok = lo <= g <= hi; hits += ok
        print(f"     {'o' if ok else 'x'} {c[0]:<20} rep={rep[i]:.4f} → level {g} "
              f"({labels['y_a2_label'][i]}) 기대 {lo}~{hi}")
    _check(f"A2 수용 시나리오 {hits}/{len(A2_CASES)}", hits == len(A2_CASES))


# ══════════════════════════════════════════════════════════
#  E1 에스컬레이션 순서 (분포가 아니라 '순서'가 수용 기준)
# ══════════════════════════════════════════════════════════
def test_e1():
    from scenario_spec import E1, _e1_scores, _e1_level
    import e1_params as EP
    print("\n[7] E1 에스컬레이션 (긴급구조)")
    print(f"     ⚠️ 정박점 상태: {EP.E1_ANCHOR_STATUS}")
    n = 14
    t_fall, lag = 4, 2
    impact = np.zeros(n); impact[t_fall] = 4.2
    impact_peak = np.zeros(n); impact_peak[t_fall:] = 4.2
    impact_recency = np.full(n, 999.0)
    impact_recency[t_fall:] = np.arange(n - t_fall, dtype=float)
    nomot = np.zeros(n); nomot[t_fall:] = np.minimum(np.arange(n - t_fall), 12.0)
    noresp = np.zeros(n)
    noresp[t_fall + lag:] = np.minimum(np.arange(n - t_fall - lag), 12.0)
    hrz = np.full(n, 0.8); hrz[t_fall:] = 4.0
    sig = {"impact_peak_g": impact_peak, "impact_recency_min": impact_recency,
           "no_motion_dur_min": nomot,
           "no_response_dur_min": noresp, "hr_z_personal": hrz,
           "hour_of_day": np.full(n, 14)}
    sc = _e1_scores(sig)
    rep = np.maximum(sc["y_er1"], sc["y_er2"])
    lv = _e1_level(rep)
    feats = {"no_response_dur_min__max": noresp}
    labels = E1.override_fn(
        {"y_e1_level": lv,
         "y_e1_action": np.vectorize(lambda v: EP.ESCALATION_LABEL[int(v)],
                                     otypes=[object])(lv),
         "y_e1_trigger": np.vectorize(lambda v: EP.TRIGGER_TYPE[int(v)],
                                      otypes=[object])(lv)}, rep, feats, sc)
    seq = np.asarray(labels["y_e1_level"], int)
    for t in range(n):
        mark = " ←낙상" if t == t_fall else ""
        print(f"     t={t:>2} nsig={int(sc['y_er_nsig'][t])} 무응답={noresp[t]:.0f}분 "
              f"→ level {seq[t]} {labels['y_e1_action'][t]}"
              f"{('/' + labels['y_e1_trigger'][t]) if labels['y_e1_trigger'][t] else ''}{mark}")
    _check("낙상 전 정상(level 0)", bool((seq[:t_fall] == 0).all()))
    _check("이상신호 2개 → 긴급 단계(level ≥ 2) 진입",
           bool(seq[t_fall] >= EP.MIN_ABNORMAL_FOR_EMERGENCY))
    _check("에스컬레이션 단조 비감소", bool((np.diff(seq) >= 0).all()),
           f"{list(seq)}")
    _check("T-2 → T-3 순서대로 발동",
           "T-2" in list(labels["y_e1_trigger"]) and "T-3" in list(labels["y_e1_trigger"])
           and list(labels["y_e1_trigger"]).index("T-2")
               < list(labels["y_e1_trigger"]).index("T-3"))


def test_joint_distributions(session_csv):
    """5개 시나리오 동시 부착 + 등급 분포 요건 확인."""
    from scenario_spec import REGISTRY
    print("\n[8] 5종 동시 부착 · 등급 분포")
    if not (session_csv and os.path.exists(session_csv)):
        _check("통합 세션 CSV", False, "없음 — 스킵")
        return
    specs = tuple(REGISTRY[k] for k in ("F1", "A1", "F4", "A2", "E1"))
    out = os.path.join(os.path.dirname(session_csv), "_joint_check.csv")
    n, dists = eng.build_windows_to_csv(session_csv, out, specs=specs)
    print(f"     windows={n}")
    _grade_dist_check("F1", dists, "y_risk_level", ["정상", "주의", "경고", "위험"])
    _grade_dist_check("A1", dists, "y_a1_label", ["정상", "주의", "경고", "위험"])
    _grade_dist_check("F4", dists, "y_f4_action",
                      ["유지", "완화 코스 추천", "하산 코스 추천"])
    _grade_dist_check("A2", dists, "y_a2_label", ["정상", "주의", "경고", "위험"])
    _grade_dist_check(
        "E1", dists, "y_e1_action",
        ["정상", "워치 진동", "앱 팝업", "보호자 문자", "구조 요청"],
        xfail=True,
        note="에스컬레이션은 위험등급이 아니라 '단계별 체류시간' — 단조감소 요건 비적용 "
             "(순서는 [7]에서 검증)")
    if os.path.exists(out):
        os.remove(out)


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else None
    sess = sys.argv[2] if len(sys.argv) > 2 else None
    joint = sys.argv[3] if len(sys.argv) > 3 else "out/test_sessions.csv"
    print("=" * 66)
    print(f" 시나리오 규칙 검증  ({AP.A1_PARAM_VERSION})")
    print("=" * 66)
    if base and sess:
        test_f1_equivalence(base, sess)
    test_timeline()
    test_reachability()
    test_hard_rules()
    test_signal_validation(os.path.dirname(base) if base else ".")
    test_f4()
    test_a2()
    test_e1()
    test_joint_distributions(joint)
    ok = sum(1 for _, o in _results if o)
    print("\n" + "=" * 66)
    print(f" 결과: {ok}/{len(_results)} PASS")
    for n, o in _results:
        if not o:
            print(f"   FAIL → {n}")
    print("=" * 66)
    return 0 if ok == len(_results) else 1


if __name__ == "__main__":
    sys.exit(main())
