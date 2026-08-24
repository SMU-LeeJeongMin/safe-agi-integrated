# -*- coding: utf-8 -*-
"""
anchor_map.py — **어느 신호가 어느 정박점에 기대고 있는가**, 한 벌로
==================================================================
왜 이 파일이 생겼는가
--------------------
"모든 시나리오 학습 가능"이 무엇을 뜻하느냐는 질문에 답하려면, 시나리오마다
어떤 정박점에 기대는지를 알아야 한다. 그 지식이 여태 **두 군데에 흩어져** 있었다.

  · `session_source.DbSessionSource._GATED`  — DB 경로의 정박점 → 신호 목록
  · `scenario_synth.ANCHOR_GATE`             — 합성 경로의 시나리오 → 정박점 3개

그리고 후자는 20개 앵커 중 3개만 덮고 있었다(A1·A5·F3). 나머지 6종은 정박점이
`PENDING` 이어도 검사조차 되지 않은 채 '학습 가능' 으로 나갔다.

여기서 신호↔정박점 대응을 **한 번만** 적는다. `_GATED` 는 이 표에서 유도하고,
시나리오별 근거 등급도 이 표로 계산한다. 사본을 하나 더 만들지 않는다 —
이 프로젝트가 반복해 잡아 온 사고가 '한쪽만 고치는 것'이었다.

⚠️ 한 신호가 두 정박점에 동시에 기대는 경우가 있다. `min_to_sunset` 은
   **일몰 시각**(언제 어두워지는가)과 **코스**(얼마나 남았는가) 둘 다 있어야
   나온다. 하나로 줄여 적으면 그 신호의 약한 쪽 근거가 숨는다.
"""
from __future__ import annotations

# ── 신호 → 그 신호가 기대는 정박점(들) ─────────────────────
SIGNAL_ANCHORS = {
    # A1 — 위험 지점
    "dist_to_hazard_m":            ("hazard_poi",),
    "approaching_flag":            ("hazard_poi",),
    "accident_density":            ("accident",),
    "age_risk_weight":             ("age_risk",),
    # 등산로 기하
    "off_trail_dist_m":            ("trail",),
    # 고도·경사 (공식 GPX 만이 준다 — 궤적은 고도를 못 준다)
    "slope_deg":                   ("elevation",),
    "altitude_m":                  ("elevation",),
    # 사고 클러스터 (A5)
    "dist_to_accident_cluster_m":  ("accident_cluster",),
    "accident_cluster_density":    ("accident_cluster",),
    "accident_severity":           ("accident_cluster",),
    # 코스 (F3·F4)
    "remaining_dist_m":            ("trail_route", "descent_ref"),
    "trail_difficulty":            ("trail_route",),
    # ⚠️ 하산 예상시간은 '남은 거리 ÷ 속도' 다. 남은 거리의 **기준점**(어디를
    #    들머리로 보는가)이 정박점이다 — 11차에 그 기준점이 틀려 F3 가 무너졌다.
    "expected_descent_min":        ("trail_route", "descent_ref"),
    "descent_speed_mpm":           ("descent_ref",),
    # ⚠️ 일몰 신호는 **두 정박점**에 동시에 기댄다 (모듈 docstring 참조)
    "min_to_sunset":               ("trail_route", "sunset", "descent_ref"),
    "sunset_margin_min":           ("trail_route", "sunset", "descent_ref"),
    # 사용자 체력 (F4)
    "fitness_level":               ("user_fitness",),
    "past_load":                   ("user_fitness",),
}

# DB 경로(SessionSource)가 커버리지 게이팅에 쓰는 정박점 집합.
# ⚠️ 이 목록에 없는 정박점(sunset 등)은 DB 경로의 컬럼 게이팅 대상이 아니다 —
#    합성 경로에서만 의미가 있다. 여기 섞으면 _GATED 의 동작이 바뀐다.
DB_PATH_ANCHORS = ("hazard_poi", "accident_cluster", "trail", "elevation",
                   "user_fitness", "trail_route", "accident", "age_risk")


def _gated_by_anchor():
    """정박점 → 그 정박점이 없으면 못 내보내는 신호 목록.

    선언 순서를 보존한다 — meta 출력이 실행마다 흔들리면 진단이 어렵다."""
    out = {k: [] for k in DB_PATH_ANCHORS}
    for sig, anchors in SIGNAL_ANCHORS.items():
        for a in anchors:
            if a in out:
                out[a].append(sig)
    return out


GATED_BY_ANCHOR = _gated_by_anchor()


# ── 정적 표 항목 중 **런타임이 진실인** 것 ──────────────────
# ⚠️ [11차] 정적 ANCHORS 표에는 런타임 정박점과 같은 것을 가리키는 항목이 있다.
#    예: "A1_accident": "PLACEHOLDER (사고데이터 좌표 로딩 대기)".
#    실제로 사고 좌표를 적재하면 런타임 anchor_origin["accident"] 는 MEASURED 가
#    되는데 **정적 표는 그대로 남아** A1 을 계속 근거없음이라고 말한다.
#    (북한산 이설 직후 실제로 이 상태가 나왔다.)
#    같은 것을 두 곳이 말하면 늘 한쪽이 낡는다 — 런타임이 있으면 그쪽이 정본이다.
STATIC_SUPERSEDED_BY_RUNTIME = {
    "A1_hazard_poi": "hazard_poi",
    "A1_accident": "accident",
    "A1_age_risk": "age_risk",
    "A5_cluster_attr": "accident_cluster",
    "A5_cluster_coord": "accident_cluster",
    "A5_cluster_radius": "accident_cluster",
    "F3_sunset": "sunset",
    "F3_descent_dist": "descent_ref",
}


def anchors_for_signals(signals):
    """신호 목록 → 그것들이 기대는 정박점 집합(정렬)."""
    out = set()
    for s in signals:
        out.update(SIGNAL_ANCHORS.get(s, ()))
    return sorted(out)


# ── 정박점 등급 순서 ────────────────────────────────────────
# 위가 강하다. 시나리오의 근거 등급은 **가장 약한 정박점**이 정한다 —
# 강한 것 하나로 약한 것을 가릴 수 없다.
GRADE_ORDER = ("MEASURED", "OFFICIAL_DERIVED", "EXTERNAL_ANCHORED",
               "OUTCOME_PROXY", "MODELED", "PROJECT_DERIVED",
               "PLACEHOLDER", "PENDING", "STRUCTURAL")
GRADE_RANK = {g: i for i, g in enumerate(GRADE_ORDER)}
UNGROUNDED = ("PLACEHOLDER", "PENDING", "STRUCTURAL")


def grade_of(text):
    """정박점 문자열에서 **가장 약한** 등급을 뽑는다.

    ⚠️ 맨 앞 토큰만 보면 안 된다. 실제 문자열은 등급이 섞여 있다 —
         "MEASURED:pois.cate_cd=700930 ... + MODELED:sighting_recency_h = 상시"
       앞만 읽으면 MEASURED 라고 말하게 되고, 그게 바로 강한 것으로 약한 것을
       가리는 일이다. 문자열에 등장하는 등급 중 **가장 약한 것**을 등급으로 삼는다.
    """
    s = str(text or "")
    found = [g for g in GRADE_ORDER if g in s]
    if not found:
        return "STRUCTURAL"
    return max(found, key=lambda g: GRADE_RANK[g])


def is_grounded(text):
    """근거가 있다고 말할 수 있는가 — PLACEHOLDER·PENDING·STRUCTURAL 이면 아니다."""
    return grade_of(text) not in UNGROUNDED
