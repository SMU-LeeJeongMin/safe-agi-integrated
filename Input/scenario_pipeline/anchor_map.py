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
    # 고도값은 실측 고도 + **능선 기복 파장**으로 만든다. 파장은 그 산의
    # 고도 프로파일에서 잰다(build_relief_wave.py). ⚠️ 국소 경사는 파장에
    # 무관하므로 slope_deg 에는 relief_wave 가 들어가지 않는다.
    "altitude_m":                  ("elevation", "relief_wave"),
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
    # 하산 속도 = 관측 속도 × 하산 속도비. 비는 실측 등산로의 상행/하행
    # 소요시간에서 잰다(build_descent_ratio.py).
    "descent_speed_mpm":           ("descent_ref", "descent_ratio"),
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
#
#    🔴 [12차] 이 맵 자체가 손으로 적힌 목록이라 **또 뒤처졌다.** F4 세 항목이
#    빠져 있어서, 공식 GPX(101개 산 · 링크 148,451)와 `users.fitness_level`
#    (널률 0%)이 둘 다 실측으로 붙은 환경에서도 F4 가 계속 `PENDING` 으로
#    보고됐다. **데이터가 없어서가 아니라 표가 낡아서** 마지막 미정박
#    시나리오로 남아 있었다.
#    → 아래 `STATIC_ONLY` 를 함께 두고, 두 목록의 합이 ANCHORS 전량을 덮는지
#      테스트가 확인한다. 새 정박점을 추가하면 **분류를 강제**당한다.
STATIC_SUPERSEDED_BY_RUNTIME = {
    # 하산 속도비를 실측하면 f3_params 의 정적 문장이 낡는다.
    "F3_descent_speed": "descent_ratio",
    # 능선 기복 파장을 실측하면 A5 지형 항의 정적 문장이 낡는다.
    "A5_terrain": "relief_wave",
    "A1_hazard_poi": "hazard_poi",
    "A1_accident": "accident",
    "A1_age_risk": "age_risk",
    "A5_cluster_attr": "accident_cluster",
    "A5_cluster_coord": "accident_cluster",
    "A5_cluster_radius": "accident_cluster",
    "F3_sunset": "sunset",
    "F3_descent_dist": "descent_ref",
    # ── [12차 추가] ──────────────────────────────────────────
    # slope_deg 는 `elevation` 정박점에서 나온다(SIGNAL_ANCHORS 선언 그대로).
    # 정적 표는 "Copernicus DEM 연결 시 교체" 라고 적혀 있었는데, 실제로는
    # 공식 GPX 고도가 적재돼 `elevation` 이 MEASURED 다. DEM 은 대안이었고
    # 채택된 경로가 아니다.
    "F4_slope": "elevation",
    # users.fitness_level 널률 0% 로 실측 확인(db_probe1). 정적 표의
    # "국민체력100 체력분포 확인 대기" 는 그 확인 **이전**의 문장이다.
    "F4_fitness_level": "user_fitness",
    # 시민박명은 일몰과 **같은 공급자**(NOAA 태양고도 계산)가 낸다. 정적으로만
    # 두면 일몰이 추첨으로 폴백한 실행에서도 OFFICIAL_DERIVED 로 남아 샌다 —
    # 11차에 F3 일몰에서 실제로 뚫렸던 그 경로다.
    "F3_civil_twilight": "sunset",
}

# ── 런타임 짝이 **없는** 정적 항목 ──────────────────────────
# 여기 있는 것은 "런타임에서 확인할 수 없으니 정적 선언이 정본"이라는 뜻이다.
# 값은 그렇게 판단한 **이유**다 — 나중에 짝이 생기면 위 맵으로 옮긴다.
STATIC_ONLY = {
    # ⚠️ [14차] A5_terrain 이 여기 있었다 — "능선 기복 파장은 실측이 아니라
    #    구조 선택" 이라는 이유였다. 그런데 재료가 이미 있었다(실측 GPX 고도).
    #    STATIC_SUPERSEDED_BY_RUNTIME 으로 옮겼다.
    "A2_sighting_grade": "a2_params 상수가 정본 (POI 표지는 시각을 주지 않는다)",
    "E1_impact": "e1_params 임계 — 외부 낙상셋 수령 전까지 런타임 짝이 없다",
    "E1_no_response": "T-1/T-2 경계는 회의 합의값 — 규격 결정 사안",
    "F1_fatigue": "규격 등급 경계 (컷오프는 회의 확정값)",
    "F3_terrain_shade": "DEM 음영 계산 별건 — 데이터가 아니라 미구현",

    "F4_trail_difficulty": "공식 GPX 링크 경사 × 규격 경계(SLOPE_LO/HI)로 유도 — "
                           "런타임 trail_route 의 등급을 그대로 물려받으면 "
                           "규칙파생분이 가려진다",
    "F2_stress": "f2_params 상수 — 기기 산출 지표라 원천 자체가 없다",
    "E2_weather": "e2_params 가 정본 (관측분·가정분을 갈라서 계산해 낸다)",
    "E2_lightning": "e2_params 가 정본 (낙뢰연보 + 동반 모델)",
    "max_hr": "baseline_reference.MAX_HR_METHOD 가 정본",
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
