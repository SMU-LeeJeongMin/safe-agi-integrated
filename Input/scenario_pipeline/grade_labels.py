# -*- coding: utf-8 -*-
"""
grade_labels.py — 라벨 문자열 **정본 한 벌**
==============================================
왜 이 파일이 생겼는가
--------------------
12차 전수 조사. 출력 라벨 문자열이 **params 모듈 6곳 + scenario_spec 인라인 2곳**에
독립적으로 선언돼 있었다. 실측한 상태가 이렇다.

    {정상, 주의, 경고, 위험}                  **5벌**
        a1_params.LEVEL_LABEL · a2_params.LEVEL_LABEL · a5_params.LEVEL_LABEL
        f2_params.LEVEL_LABEL · scenario_spec._grade_risk (인라인)

    {정상, 하산 준비, 지금 하산, 즉시 하산}      **2벌**
        f3_params.LEVEL_LABEL · e2_params.DESCENT_LABEL
        → e2_params 는 "DTO-5 descent_warning 이 단일 필드이므로 F3 와 스케일을
          맞춘다" 고 **의도적으로** 같게 두었는데, 참조가 아니라 **사본**이다.
          F3 쪽을 고치면 DTO-5 가 조용히 어긋난다.

    F1 은 params 라벨 딕트가 **아예 없다** — 라벨과 컷오프가 모두
    scenario_spec 함수 본문에 박혀 있다. 다른 8종은 컷오프를 params 에 둔다.

이 프로젝트가 반복해 잡아 온 사고가 **'한쪽만 고치는 것'** 이다. F1 점수 공식이
저장소에 5벌 있었던 것과 같은 형태이고, 그때는 테스트로 일치를 지켰다.
라벨은 지킬 테스트조차 없었다 — `test_scenario_specs` 가 기대 라벨을 **세 번째로**
베껴 쓰고 있어서, 정의와 검사가 함께 틀려도 통과한다.

여기서 한 벌만 적는다. params 모듈은 이 파일을 참조한다.

## 무엇을 담고 무엇을 안 담나

담는다   출력 라벨 문자열 · 정박점 등급의 한글 표시명
안 담는다 컷오프 수치 (`CUT_*`) — 그건 시나리오별 규격이고 params 소관이다.
         라벨은 공용이지만 **어느 점수에서 어느 라벨로 넘어가는지는 공용이 아니다.**

## 정박점 등급 한글 표시명

연구원 피드백 *"EXPLICIT 한국말로 바꾸기"* 에 대응한다. **코드 리터럴은 바꾸지 않는다** —
드리프트 검증과 5벌 일치 검사가 리터럴을 보고 있다. 표시만 한글로 한다.
`anchor_map.GRADE_ORDER` 전량에 표시명이 있어야 하고, 테스트가 누락을 잡는다.
"""
from __future__ import annotations

# ══════════════════════════════════════════════════════════
#  출력 라벨 — 정본
# ══════════════════════════════════════════════════════════

# 4단 위험 등급. F1·A1·A2·A5·F2 가 공유한다.
RISK4 = ("정상", "주의", "경고", "위험")

# 하산 권고 4단. F3 가 정의하고 **E2 가 DTO-5 정합을 위해 같은 것을 쓴다.**
# ⚠️ 두 시나리오가 같은 튜플을 **참조**해야 한다. 사본을 만들면 DTO-5 가 어긋난다.
DESCENT4 = ("정상", "하산 준비", "지금 하산", "즉시 하산")

# E1 에스컬레이션 5단 (level 0~4). 프론트 단계와 1:1 이다.
E1_ESCALATION = ("정상", "워치 진동", "앱 팝업", "보호자 문자", "구조 요청")
# 발동 사유 표기. ⚠️ 등급이 아니다 — 순서를 매기면 안 된다.
E1_TRIGGER = ("", "", "T-1", "T-2", "T-3")

# E2 에스컬레이션 4단 — E-Call 경로.
E2_ESCALATION = ("정상", "기상 주의", "하산 권고", "E-Call 발동")
E2_DESCENT_REASON = "기상급변"

# F1 피로 상태 2단 + 정상. ⚠️ 위험 등급과 다른 축이다.
F1_FATIGUE = ("정상", "휴식 권고", "즉시 중단")

# F2 조언 2단.
F2_ADVICE = ("유지", "회복 산행 권고")

# F4 코스 행동 3단.
F4_ACTION = ("유지", "완화 코스 추천", "하산 코스 추천")

# A2 야생동물 위험 등급 — **입력 피처**(animal_risk_grade)이고 출력 라벨이 아니다.
# 여기 두는 이유는 라벨 어휘 검사에서 제외 대상임을 명시하기 위해서다.
A2_INPUT_GRADES = ("저", "중", "고")


def as_level_map(labels, collapse_tail_to=None):
    """튜플 → `{level: 라벨}`. params 의 `LEVEL_LABEL` 형태를 만든다.

    collapse_tail_to: A1 처럼 level 4 가 level 3 과 같은 라벨을 쓰는 경우
                      추가 키를 그 라벨로 붙인다 (A1 은 하드룰이 4 를 낸다).

    ⚠️ A1 의 3↔4 병합은 **의도된 것이지만 부작용이 있다** —
       level 3 이 라벨 분포에서 보이지 않는다(test_grade_reachability 가 그 사실을 들고 있다).
    """
    out = {i: s for i, s in enumerate(labels)}
    if collapse_tail_to is not None:
        out[len(labels)] = labels[collapse_tail_to]
    return out


# 라벨 어휘 전량 — 검사용. 빈 문자열과 입력 등급은 제외한다.
ALL_OUTPUT_LABELS = frozenset(
    RISK4 + DESCENT4 + E1_ESCALATION + E2_ESCALATION
    + F1_FATIGUE + F2_ADVICE + F4_ACTION + (E2_DESCENT_REASON,)
)


# ══════════════════════════════════════════════════════════
#  정박점 등급 — 한글 표시명
# ══════════════════════════════════════════════════════════
# ⚠️ 키는 `anchor_map.GRADE_ORDER` 와 **정확히 같아야 한다.** 여기서 목록을
#    다시 적지 않고, 테스트가 두 쪽의 집합 일치를 확인한다 — 이 파일이
#    anchor_map 을 import 하면 순환이 되므로 참조가 아니라 검사로 묶는다.
ANCHOR_GRADE_KO = {
    "MEASURED":           "실측",
    "OFFICIAL_DERIVED":   "공식유도",
    "EXTERNAL_ANCHORED":  "외부정박",
    "OUTCOME_PROXY":      "대리라벨",
    "MODELED":            "모델가정",
    "PROJECT_DERIVED":    "규칙파생",
    "PLACEHOLDER":        "근거없음(임시)",
    "PENDING":            "근거없음(대기)",
    "STRUCTURAL":         "구조검증만",
}

# 한 줄 뜻풀이 — 발표·화면에 그대로 쓴다.
ANCHOR_GRADE_DESC = {
    "MEASURED":           "우리 데이터에서 직접 잰 값",
    "OFFICIAL_DERIVED":   "공공기관 공식 기준·관측에서 유도한 값",
    "EXTERNAL_ANCHORED":  "공개 데이터셋·문헌에 정박한 값",
    "OUTCOME_PROXY":      "정답 대신 쓰는 대리지표",
    "MODELED":            "우리가 세운 모델로 채운 값",
    "PROJECT_DERIVED":    "실측 재료에 우리 가정을 더해 만든 값",
    "PLACEHOLDER":        "아직 아무 근거가 없다",
    "PENDING":            "자료를 확보하지 못했다",
    "STRUCTURAL":         "구조만 검증했고 라벨을 학습에 쓸 수 없다",
}

# POI 증거 등급 — build_hazard_poi.RULES / build_anchor_poi_db.HAZARD_CODES 가 쓰는 값.
# ⚠️ 세 단계다. 종전에 두 단계로 적었다가 실측(청계산 43점 = EXPLICIT 5 · PROXY 23
#    · WEAK_PROXY 15)에서 세 번째가 드러났다 — 테스트가 빌더의 실제 표에서
#    값을 뽑아 대조하도록 고쳤다. 목록을 손으로 적으면 또 빠진다.
POI_EVIDENCE_KO = {
    "EXPLICIT":   "명시",       # 원자료에 위험 종류가 적혀 있다
    "PROXY":      "추정",       # 종류를 우리가 유도했다
    "WEAK_PROXY": "약한추정",   # 유도했는데 위험이 아닐 수도 있다(경계석·철조망)
}
POI_EVIDENCE_DESC = {
    "EXPLICIT":   "원자료에 위험 종류가 그대로 적혀 있다",
    "PROXY":      "시설 이름에서 위험 종류를 유도했다",
    "WEAK_PROXY": "유도했으나 위험 시설이 아닐 수 있다 (군사·사유지 경계 등)",
}


def anchor_grade_ko(grade, with_desc=False):
    """등급 리터럴 → 한글 표시명. 모르는 값은 **감추지 않고 그대로 보여준다.**

    ⚠️ 미등록 등급을 '기타' 로 뭉개면 새 등급이 조용히 섞인다.
    """
    ko = ANCHOR_GRADE_KO.get(grade)
    if ko is None:
        return f"미등록등급({grade})"
    return f"{ko} — {ANCHOR_GRADE_DESC[grade]}" if with_desc else ko


def poi_evidence_ko(evidence):
    ko = POI_EVIDENCE_KO.get(evidence)
    return ko if ko else f"미등록증거({evidence})"


if __name__ == "__main__":
    print("■ 정박점 등급 (강한 순)")
    for g, ko in ANCHOR_GRADE_KO.items():
        print(f"  {g:<20} {ko:<14} {ANCHOR_GRADE_DESC[g]}")
    print("\n■ POI 증거")
    for e, ko in POI_EVIDENCE_KO.items():
        print(f"  {e:<20} {ko}")
    print(f"\n■ 출력 라벨 어휘 {len(ALL_OUTPUT_LABELS)}종")
    print("  " + " · ".join(sorted(ALL_OUTPUT_LABELS)))
