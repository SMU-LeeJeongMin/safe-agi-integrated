# DTO-6 (산행 시작 시 코스 추천) 규격 상수와 적합도 산출 공식
# 출처: DTO v1.5 6장 및 이메일 확정 사항
#   요청: user_id + 설문 3문항(등산 경력, 체력, 선호 난이도) + mountain_id, mountain_name
#         설문 3문항은 아이나비 회신(2026-08-19)으로 확정. 현재 위치는 요청에 없음
#   응답: code, msg, type="inference_course", timestamp, 추천 코스 배열
#   배열 항목: course_id, name, score, distance_m, est_min, difficulty
#   반환 건수는 Top-2 (RETURN_TOP_N). 아이나비 확인 회신 2026-08-19 기준
# 용도: DTO-6 화면과 F4 [6] course_recommendation 표시 공용
#
# 적합도 가중치는 실선택 이력 학습값(choice_v1, 2026-08-24)이 기본.
# 항목 공식의 형태는 여전히 자체 정의이며 근거 상태는 [4] 패널 툴팁 참조

from __future__ import annotations

import math
from typing import Any

from dto6.profile import UserProfile

# ── 규격 표기 ─────────────────────────────────────────────

# 난이도 표기 (규격 difficulty 1~5)
DIFFICULTY_LABELS = {1: "쉬움", 2: "보통", 3: "다소 어려움", 4: "어려움", 5: "매우 어려움"}

# 응답 최상위 필드. code, msg는 문서 6.5 예시 값 기준
RESPONSE_CODE_OK = "0"
RESPONSE_MSG_OK = "성공적으로 처리되었습니다"
RESPONSE_TYPE = "inference_course"

# 응답 구조 표기 방식
#   문서 6.5 예시는 course_recommendation.top3_courses[] 중첩 구조,
#   기존 코드 주석의 이메일 확정 사항은 top3_courses 최상위 구조로 서로 다름
#   화면은 문서 구조를 기본으로 표시하고, 확정되면 이 상수만 바꿔 전환
NEST_UNDER_COURSE_RECOMMENDATION = True

# 사용자 유형 두 갈래 (아이나비 회신 2026-08-19)
#   기존 유저  산행 기록과 패턴이 쌓여 있어 여러 값을 종합해 추천
#   신규 유저  최소값(user_id + 설문 3문항)으로 추천
# 현재 화면은 DTO-4 이력 미연동이라 신규 유저 경로를 재현하고 있다
USER_TRACKS = {
    "new": ("신규 유저", "user_id와 설문 3문항만으로 추천. 현재 화면이 재현하는 경로"),
    "existing": ("기존 유저", "산행 기록과 패턴을 종합해 추천. DTO-4 이력 연동 후 활성"),
}
CURRENT_USER_TRACK = "new"

# 반환 건수 (아이나비 확인 회신 2026-08-19)
#   "1순위와 2순위, 즉 Top-2까지 반환. 산 입구에 따라 선택 가능한 코스 수가
#    많지 않은 경우도 있어 추천 가능한 코스가 1개면 1개만 반환"
#   → 상한만 2로 두고 코스 수가 부족하면 있는 만큼 반환하는 구조
RETURN_TOP_N = 2

# 응답 배열 필드명
#   규격 6.5 표기는 top3_courses[]이나 반환 건수는 2건으로 확정됨
#   필드명 유지 여부가 미확정이라 상수로 분리 (변경 시 이 값만 교체)
RESPONSE_COURSES_KEY = "top3_courses"

# 대안 흐름 (규격 6.3). 정책 미확정 항목이라 화면에서 상태만 시연
TIMEOUT_SEC = 3.0
FALLBACK_NOTICE = "3초 초과 또는 서버 오류 시 추천 코스 미표출 (정책 추후 논의 필요)"

# ── 적합도 산출 ───────────────────────────────────────────

# 누적 상승 100m를 평지 1km로 환산 (등산 부하 환산 관례)
ASCENT_TO_KM = 100.0

# est_min 산출 방식
#   Naismith 규칙(상승 600m당 1시간)을 쓰다가 safe_db 실측으로 교체 (2026-08-17)
#   등산 세션 2,457건의 "평지 환산 거리 1km당 실제 소요 분" 분위수
#     하위 25% 9.2분 / 중앙값 11.4분 / 상위 25% 15.5분
#   이 계수는 휴식과 등반 지연이 이미 포함된 실측값이므로
#   상승 시간을 따로 더하지 않는다 (더하면 등반 시간을 이중 계상)
EST_MIN_SOURCE = "safe_db 등산 세션 2,457건 실측 (평지 환산 거리 1km당 소요 분)"

# ── 적합도 가중치 (합 1.0) ──────────────────────────────────────
# 두 벌을 두고 WEIGHT_BASIS로 선택. 기본은 실선택 이력 학습값
#
# 규격이 정한 것과 우리가 정한 것의 경계
#   DTO v1.5 6.5가 score에 대해 규정하는 것은 "적합도 0~1, 높을수록 추천"과
#   응답 배열의 필드 이름뿐임. 어떤 항목을 몇 개 넣어 어떻게 합칠지는 규격에
#   없으며 전부 숙명여대 설계임. 따라서 항목 구성 변경은 규격 변경이 아님
#
# choice_v1 — DTO-4 실사용 등산 세션의 궤적을 코스 참조표에 기하 매칭해
#   복원한 코스 선택 로그(선택 사건 184건, 사용자 113명, 2026-08-24)로
#   조건부 로짓 추정한 값. 사용자 단위 부트스트랩 500회 95% CI
#   (순서통계량 13번째와 488번째. 문서와 같은 규약을 씀):
#     인기도 3.37 [2.30, 5.16] 유의 (500회 전부 양수)
#     시간 적합 1.47 [-0.08, 3.22] 경계 (음수 14/500)
#     체력 적합 -0.01 [-1.65, 1.67] 무신호 (음수 270/500)
#   가중치는 두 계수의 비율 그대로임 (1.47 : 3.37 = 0.304 : 0.696,
#   소수 둘째 자리 반올림으로 0.30, 0.70). 화면 표기값과 실제 계산이 같음
#
# 체력 적합과 지형 적합을 score에서 뺀 이유 (2026-08-25)
#   체력 적합  선택 행동에서 신호가 검출되지 않았고(계수 -0.01), 체력은
#     안전 선행 판정의 체력 허용 범위가 이미 통과 여부로 강제함. 0을 곱해
#     식에 남겨 두면 판단에 쓰이는 것처럼 읽혀 오해만 늘어남
#   지형 적합  코스 난이도 자체가 국립공원공단 경사도 기준으로 재산출한
#     값이라 경사가 이미 난이도에 들어가 있음. 난이도와 평균 경사의 상관이
#     +0.884(스피어만 +0.919)로 같은 경사를 두 번 세게 됨. 선호 난이도와의
#     대조는 순위 3축(선호 근접)이 담당하므로 점수에서는 제외
#   두 항목의 항목 점수 자체는 score_items가 계속 산출함 (rule_v0 대비 보관용)
# rule_v0 — 종전 규칙 기반 초기값 (되돌림용 보존)
#   주의: 지형 적합에서 경사 여유 항이 빠졌으므로(허용 경사 입력 삭제, 2026-08-25)
#   이 벌로 되돌려도 2026-08-24 이전 화면 값과 완전히 같지는 않음
SCORE_WEIGHTS_CHOICE_V1: dict[str, float] = {
    "fit_time": 0.30,
    "popularity": 0.70,
}
SCORE_WEIGHTS_RULE_V0: dict[str, float] = {
    "fit_load": 0.35,
    "fit_terrain": 0.25,
    "fit_time": 0.20,
    "popularity": 0.20,
}
WEIGHT_BASIS = "choice_v1"
SCORE_WEIGHTS: dict[str, float] = (
    SCORE_WEIGHTS_CHOICE_V1 if WEIGHT_BASIS == "choice_v1" else SCORE_WEIGHTS_RULE_V0
)

SCORE_ITEM_LABELS = {
    "fit_load": "체력 적합",
    "fit_terrain": "지형 적합",
    "fit_time": "시간 적합",
    "popularity": "코스 인기도",
}

# 기여도 막대 색 (model-contrib-fill 클래스, 빈 문자열은 기본 진초록)
SCORE_ITEM_COLORS = {
    "fit_load": "",
    "fit_terrain": "green",
    "fit_time": "amber",
    "popularity": "gray",
}

SCORE_ITEM_NOTES = {
    "fit_load": "코스 평지 환산 거리가 개인 감당 가능 거리의 85% 근처일 때 최대",
    "fit_terrain": "선호 난이도와 코스 난이도의 근접도. 코스 난이도는 국립공원공단 등급구분표의 경사도 기준(계곡 및 사면부 8, 12, 25, 32%)을 코스 고도 데이터에 적용한 점수를 전체 코스 5분위로 나눈 값",
    "fit_time": "예상 소요 시간이 확보 시간을 넘지 않으면서 충분히 쓸 때 최대",
    "popularity": "DTO-2 링크 popular 가중 평균을 전체 코스 5~95 분위로 정규화",
}

# 체력 적합 곡선 형태 (목표 비율과 폭). 현재 score에는 쓰이지 않음
LOAD_TARGET_RATIO = 0.85
LOAD_SIGMA = 0.45


def _clip01(value: float) -> float:
    return max(0.0, min(1.0, value))


# 표기 난이도 1~5 배정 기준 (험한 구간 비중 5분위 경계)
#
# 참조표 meta의 difficulty_cuts를 우선 쓰고, 없을 때만 이 값으로 되돌아간다.
# 참조표를 다시 생성하면 컷도 함께 갱신되므로 이 상수는 안전장치임
#
# 왜 길이 가중 평균이 아니라 험한 구간 비중인가 (측정 2026-08-21)
#   DTO-2 difficulty는 links[] 안의 구간 난이도이며 산 단위 난이도가 아니다.
#   링크 62,848개는 1~5에 고르게 퍼져 있으나(19 / 18 / 27 / 23 / 13%)
#   코스당 수백 개를 길이 가중 평균하면 398코스가 정수 4종(2,3,4,5)으로 붕괴하고
#   92.5%가 3 또는 4에 몰려 선호 난이도 대조가 순위를 거의 못 바꿨다.
#   상위 분위수나 최댓값은 모든 산이 난이도 5 구간을 갖고 있어 전부 5로 포화된다.
#   "난이도 4 이상 구간이 코스 길이의 몇 할인가"로 보면 0.00~1.00에 360종이 남고
#   5분위로 나누면 80 / 80 / 80 / 81 / 78건으로 고르게 배정된다.
#   선호 난이도 1~5를 훑을 때 Top-2가 바뀌는 산이 27개에서 45개(110개 중)로 늘었다
DIFFICULTY_CUTS_FALLBACK = (0.3052, 0.4035, 0.5114, 0.6373)

# 난이도 산출 기준 전환 상수
#   "hard4_frac"   험한 구간 비중(DTO-2 링크 난이도 4 이상 구간의 길이 비중)의 5분위
#   "knps_slope"   국립공원공단 등급구분표 경사도 기준(8 / 12 / 25 / 32%, 2018-10-01 문서)을
#                  DTO-2 고도 프로파일에 적용한 원점수의 5분위
#                  (tools/build_official_scale.py 산출 knps_slope_score)
#
#   knps_slope의 근거: 기준 자체가 국가기관 공식 규격이고, 국립공원공단 탐방로 실측 점수와의
#   스피어만 상관이 +0.664로 기존 hard4_frac(+0.496)보다 높음 (53건, 2026-08-23)
#   국립공원공단 실측 + 교정 추정 합성 점수(scale_score)는 교정 오차(MAE 0.21점)가
#   5분위 컷 간격(0.13점)보다 커서 순위 기준으로 쓰지 않고 검증 표기로만 씀
#
#   표기 등급과 선호 난이도 대조가 difficulty_int 하나를 쓰므로
#   이 상수 하나로 화면과 순위가 함께 전환됨
#   2026-08-23 3안 채택으로 기본값을 knps_slope로 전환 (hard4_frac은 대비 보관)
DIFFICULTY_BASIS = "knps_slope"


def difficulty_cuts() -> tuple[float, ...]:
    """표기 난이도 배정에 쓰는 험한 구간 비중 경계 4개"""
    try:
        from dto6 import course_ref
        cuts = course_ref.meta().get("difficulty_cuts")
    except Exception:
        cuts = None
    if isinstance(cuts, (list, tuple)) and len(cuts) == 4:
        try:
            return tuple(float(v) for v in cuts)
        except (TypeError, ValueError):
            pass
    return DIFFICULTY_CUTS_FALLBACK


def difficulty_int(course: dict[str, Any]) -> int:
    """규격 difficulty(1~5 정수) 표기값이며 선호 난이도 대조의 입력값

    기준은 DIFFICULTY_BASIS를 따름. hard4_frac이면 험한 구간 비중을 전체 코스
    5분위로 배정하고, knps_slope이면 국립공원공단 경사 기준 원점수를 5분위로 배정.
    표기값과 대조 기준을 같은 값으로 두어 [3] 판단 설명과 순위가 어긋나지 않게 함.
    척도 자산이나 hard4_frac이 없으면 기존 가중 평균 반올림으로 되돌아간다
    """
    if DIFFICULTY_BASIS == "knps_slope":
        try:
            from dto6 import course_ref
            scale = course_ref.scale_of(course)
            cuts = course_ref.scale_meta().get("slope_cuts")
        except Exception:
            scale, cuts = None, None
        if scale and isinstance(cuts, (list, tuple)) and len(cuts) == 4:
            value = float(scale["knps_slope_score"])
            return sum(value > float(cut) for cut in cuts) + 1
        # 척도 자산이 없으면 hard4_frac 기준으로 되돌아감
    frac = course.get("hard4_frac")
    if frac is not None:
        try:
            value = float(frac)
        except (TypeError, ValueError):
            value = None
        if value is not None:
            return sum(value > cut for cut in difficulty_cuts()) + 1
    raw = course.get("difficulty_raw", course.get("difficulty", 3))
    try:
        return max(1, min(5, int(round(float(raw)))))
    except (TypeError, ValueError):
        return 3


def course_load_km(course: dict[str, Any]) -> float:
    """코스 평지 환산 거리 (거리 km + 누적 상승 m / 100)

    상승 100m를 평지 1km로 세는 등산 관례. 화면 표기는 "평지 환산 거리"
    """
    distance_km = float(course.get("distance_m", 0) or 0) / 1000.0
    ascent_km = float(course.get("ascent_m", 0) or 0) / ASCENT_TO_KM
    return distance_km + ascent_km


def est_min(course: dict[str, Any], user: UserProfile) -> int:
    """예상 소요 시간 (분).

    평지 환산 거리 × 개인 소요 계수. 계수는 safe_db 등산 세션 실측 분위수이며
    휴식과 등반 지연이 포함된 값이라 상승 시간을 따로 더하지 않는다
    """
    per_km = max(1.0, float(user.minutes_per_load_km))
    return int(round(course_load_km(course) * per_km))


def score_items(course: dict[str, Any], user: UserProfile,
                popular_low: float, popular_high: float) -> dict[str, float]:
    """적합도 항목별 점수 (각 0~1)

    네 항목을 모두 산출하나 score에 들어가는 것은 SCORE_WEIGHTS에 있는 항목뿐임.
    체력 적합과 지형 적합은 rule_v0 대비를 위해 값만 보관함
    """
    # 체력 적합: 부하 비율이 목표(85%) 근처일 때 최대, 과부하와 과소 모두 감점
    capacity = max(1.0, float(user.load_capacity_km))
    ratio = course_load_km(course) / capacity
    fit_load = math.exp(-((ratio - LOAD_TARGET_RATIO) ** 2) / (2 * LOAD_SIGMA ** 2))

    # 지형 적합: 난이도 근접도
    #   종전에는 여기에 "경사 여유"(평균 경사 대 허용 경사) 항을 절반 섞었으나,
    #   허용 경사(slope_tolerance) 입력을 삭제하면서 함께 내림 (2026-08-25).
    #   삭제 근거: 설문 3문항에 없는 자체 발명 입력이었고, 지형 적합이 score에서
    #   빠진 뒤로는 8도에서 40도까지 훑어도 112개 산 전부 순위 변동이 0건이었음
    difficulty_gap = abs(difficulty_int(course) - float(user.pref_difficulty))
    fit_terrain = _clip01(1.0 - difficulty_gap / 4.0)

    # 시간 적합: 확보 시간 안에서 충분히 쓰면 높고, 초과하면 급감
    available = max(1.0, float(user.available_min))
    time_ratio = est_min(course, user) / available
    if time_ratio <= 1.0:
        fit_time = _clip01(0.55 + 0.45 * time_ratio)
    else:
        fit_time = _clip01(1.0 - 2.0 * (time_ratio - 1.0))

    # 인기도: 전체 코스 5~95 분위 정규화
    span = max(1.0, float(popular_high) - float(popular_low))
    popularity = _clip01((float(course.get("popular_mean", 0) or 0) - float(popular_low)) / span)

    return {
        "fit_load": _clip01(fit_load),
        "fit_terrain": _clip01(fit_terrain),
        "fit_time": fit_time,
        "popularity": popularity,
    }


def score_course(course: dict[str, Any], user: UserProfile,
                 popular_low: float, popular_high: float) -> dict[str, Any]:
    """코스 1건의 적합도와 규격 필드를 함께 산출

    반환: 참조표 필드 + {"items", "score", "est_min", "difficulty", "load_km"}
    """
    items = score_items(course, user, popular_low, popular_high)
    # 가중합은 SCORE_WEIGHTS에 있는 항목만 대상임 — items는 대비 보관용
    #   항목(체력 적합, 지형 적합)을 함께 담고 있어 items 전체를 돌면 안 됨
    total = sum(weight * items[key] for key, weight in SCORE_WEIGHTS.items())
    result = dict(course)
    result["items"] = items
    result["score"] = round(_clip01(total), 2)
    result["est_min"] = est_min(course, user)
    result["difficulty"] = difficulty_int(course)
    result["load_km"] = round(course_load_km(course), 1)
    return result


# 순위 구조 전환 상수
#   "weighted"          4항목 가중합 내림차순 (현행 기본값)
#   "difficulty_first"  박사님 "선호 난이도 위주로 추천"의 직역 구조.
#                       ① 안전 여유(부하 1.3배, 확보 시간 1.5배 초과는 뒤로)
#                       ② 선호 난이도와의 등급 차 (0이 우선, 없으면 가까운 등급으로 완화)
#                       ③ 같은 그룹 안에서 난이도를 뺀 나머지 가중합
#                       순으로 정렬. 완화가 내장되어 반환 0건이 생기지 않음
#
#   구조 비교 실측 (2026-08-23, 주말 프리셋, 선호 1~5 스윕 560회)
#     현행 가중합           1위=선호 일치 58.1%, 과부하 1위 9.5%
#     순수 사전식(필터만)    일치 100%이나 과부하 1위 21.2%로 안전 역행 — 채택 안 함
#     difficulty_first     일치 85.7%, 과부하 1위 8.9% (현행보다도 낮음)
#   주의: 이 구조에서는 표시 score(가중합)와 순위 축이 분리되므로
#   score 정렬을 전제하는 쪽(아이나비)과 응답 정렬 기준 협의 필요 (8/26)
#   2026-08-23 채택: 관광 경로 최적화(시간 = 제약)와 운동 추천(체력 맞춤 = 1차)
#   문헌의 표준 구성과 정합해 기본값으로 전환. weighted는 대비 보관
RANKING_MODE = "difficulty_first"

# 계단 감점(stairs_sensitive)은 제거함 (2026-08-23)
#   무릎 부담이라는 사용자 속성이 규격에도 설문 3문항에도 없는 자체 발명
#   입력이었고, 감점 상수(0.06, 0.30)도 근거 없는 임의값이라 축 자체를 내림.
#   국립공원공단 계단, 교량 좌표의 지도 표기([5] 코스 지도)는 데이터 시각화이므로 유지


# 안전 여유 상한 (difficulty_first ① 단계)
SAFETY_LOAD_RATIO = 1.3   # 코스 평지 환산 거리가 감당 가능 거리의 1.3배를 넘으면 뒤로
SAFETY_TIME_RATIO = 1.5   # 예상 소요가 확보 시간의 1.5배 초과면 뒤로
# 강도 가드: 코스 난이도가 선호 난이도보다 이 등급 이상 높으면 뒤로.
# 부하 총량(거리 + 상승)과 시간만으로는 "짧은 급경사"가 안전으로 통과하는
# 구멍이 있음 — 입문(선호 2) 북한산에서 평균 경사 37도 코스(난이도 5)가
# 유일한 부하 안전 코스라 1위가 되던 사례로 확인 (2026-08-23)
SAFETY_DIFF_GAP = 2

# 선호 근접 동급 밴드: 선호와의 등급 차가 이 값 이하면 같은 그룹으로 취급
#   표기 등급 자체의 산출 오차(국립공원공단 실측 등급 대비 MAE 0.21등급, 5분위 경계
#   ±5% 안에 코스 68%)보다 작은 차이는 선호 차이로 보지 않는다는 논리.
#   0으로 두면 기존의 엄격한 등급 차 서열로 복귀.
#   이 밴드가 없으면 등급이 한 칸 다른 고득점 코스가 영구히 밀리는
#   기아(starvation) 문제가 생김 (2026-08-23 확인)
DIFF_GAP_BAND = 1

# 등산 경력(설문 1문항) → 안전 여유 폭
#   경력이 짧을수록 안전 가드를 보수적으로 잡음. 설문 응답이 판단에 직접
#   들어가는 자리이며, 해석은 "경력 = 위험 대처 여유".
#   튜플 = (부하 상한 배수, 시간 상한 배수, 허용 강도 초과 등급)
#   허용 강도 초과 등급: over_grade가 이 값을 넘으면 뒤로.
#     기본값 1은 기존 동작(선호 +2등급 이상 초과 시 뒤로 = SAFETY_DIFF_GAP)과 동일.
#     1년 미만은 0 — 선호보다 조금이라도 어려우면 뒤로 (강도축은 안전 직결이라
#     경력이 길어도 상향 완화하지 않음. 숙련은 부하와 시간 여유만 넓힘)
#   키는 아이나비 실문항("등산을 얼마나 하셨나요?")의 보기 원문 (2026-08-24 수신).
#   폭 3단계(보수, 기본, 숙련)는 유지하고 보기 5개를 구간에 대응시킴
EXPERIENCE_SAFETY: dict[str, tuple[float, float, int]] = {
    "이제 막 시작했어요": (1.15, 1.3, 0),
    "1~2년 됐어요": (SAFETY_LOAD_RATIO, SAFETY_TIME_RATIO, SAFETY_DIFF_GAP - 1),
    "3~5년 됐어요": (1.4, 1.6, SAFETY_DIFF_GAP - 1),
    "6~10년 됐어요": (1.4, 1.6, SAFETY_DIFF_GAP - 1),
    "10년 넘었어요": (1.4, 1.6, SAFETY_DIFF_GAP - 1),
}


# ── 일몰 연동 (요청 시각 → 시간 상한) ──────────────────────────
#   기준: "일몰 전 하산 완료" — 국립공원공단 입산시간지정제의 취지.
#   임의 여유 상수를 두지 않고 일몰 시각 자체를 하드 컷으로 씀 —
#   예상 소요가 일몰까지 남은 시간을 넘는 코스는 안전 여유 단계에서 뒤로.
#   일몰 시각은 천문 근사식(Almanac for Computers, NOAA 계열)으로 계산 (오차 약 ±2분)


def sunset_minute_kst(lat: float, lon: float, month: int, day: int, year: int) -> float | None:
    """해당 날짜, 좌표의 일몰 시각 (KST 자정 기준 분). 백야, 극야는 None"""
    import math

    n = (275 * month) // 9 - ((month + 9) // 12) * (1 + (year - 4 * (year // 4) + 2) // 3) + day - 30
    lng_hour = lon / 15.0
    t = n + (18.0 - lng_hour) / 24.0
    m = 0.9856 * t - 3.289
    l = (m + 1.916 * math.sin(math.radians(m))
         + 0.020 * math.sin(math.radians(2 * m)) + 282.634) % 360.0
    ra = math.degrees(math.atan(0.91764 * math.tan(math.radians(l)))) % 360.0
    # 적경을 황경과 같은 사분면으로 보정
    ra += (math.floor(l / 90.0) * 90.0) - (math.floor(ra / 90.0) * 90.0)
    ra /= 15.0
    sin_dec = 0.39782 * math.sin(math.radians(l))
    cos_dec = math.cos(math.asin(sin_dec))
    # 공식 일몰 정의: 태양 천정각 90.833도 (대기 굴절 포함)
    cos_h = (math.cos(math.radians(90.833))
             - sin_dec * math.sin(math.radians(lat))) / (cos_dec * math.cos(math.radians(lat)))
    if cos_h < -1.0 or cos_h > 1.0:
        return None
    h = math.degrees(math.acos(cos_h)) / 15.0
    ut = (h + ra - 0.06571 * t - 6.622 - lng_hour) % 24.0
    return ((ut + 9.0) % 24.0) * 60.0


def sunset_remain_min(lat: float, lon: float, now_kst) -> float | None:
    """요청 시각(KST datetime)부터 그날 일몰까지 남은 분. 일몰 이후면 음수"""
    sunset = sunset_minute_kst(lat, lon, now_kst.month, now_kst.day, now_kst.year)
    if sunset is None:
        return None
    now_min = now_kst.hour * 60.0 + now_kst.minute + now_kst.second / 60.0
    return sunset - now_min


def safety_bounds(user: UserProfile) -> tuple[float, float, int]:
    """프로필의 경력 응답에 따른 (거리 여유 배수, 시간 여유 배수, 허용 난이도 폭)"""
    return EXPERIENCE_SAFETY.get(
        str(getattr(user, "experience", "") or ""),
        (SAFETY_LOAD_RATIO, SAFETY_TIME_RATIO, SAFETY_DIFF_GAP - 1),
    )


# ── 안전 선행 판정 (difficulty_first ① 단계) ────────────────────
#   점수를 매기기 전에 먼저 거르는 판정이라 "선행"으로 부름.
#   정렬, 표 열, 순위 사유, 판정 카드가 모두 아래 함수 하나를 읽게 해
#   화면에 적힌 사유와 실제 순위가 어긋나지 않게 함

#   화면 용어는 쉬운 말로 통일함 (2026-08-25)
#     환산 부하 → 평지 환산 거리, 상한 → 허용 범위, 일몰 컷 → 하산 시각,
#     초과 → 벗어남, 배수(1.3배) → 실제 값(13.8 km까지)과 여유 비율(30% 넉넉하게)
SAFETY_CHECK_LABELS: dict[str, str] = {
    "load": "체력 허용 범위",
    "time": "시간 허용 범위",
    "grade": "난이도 허용 범위",
    "sunset": "하산 시각",
}

# 표와 순위 사유에 쓰는 축약 표기 (통과하지 못한 기준)
SAFETY_CHECK_SHORT: dict[str, str] = {
    "load": "체력 벗어남",
    "time": "시간 벗어남",
    "grade": "난이도 벗어남",
    "sunset": "하산 시각 벗어남",
}


def safety_checks(course: dict[str, Any], user: UserProfile) -> dict[str, bool]:
    """코스 1건의 선행 판정. 값이 True면 그 기준을 넘어 뒤로 밀린 것

    입력 course는 score_course를 거친 것이어야 함 (load_km, est_min, difficulty 필요)
    """
    capacity = max(1.0, float(user.load_capacity_km))
    available = max(1.0, float(user.available_min))
    load_lim, time_lim, gap_allow = safety_bounds(user)
    over_grade = int(course["difficulty"]) - float(user.pref_difficulty)
    remain = getattr(user, "sunset_remain_min", None)
    return {
        "load": float(course["load_km"]) > load_lim * capacity,
        "time": float(course["est_min"]) > time_lim * available,
        "grade": over_grade > gap_allow,
        "sunset": remain is not None and float(course["est_min"]) > float(remain),
    }


def safety_failed(course: dict[str, Any], user: UserProfile) -> list[str]:
    """넘은 기준의 키 목록. 빈 목록이면 전부 통과"""
    return [key for key, over in safety_checks(course, user).items() if over]


def _sub_score(course: dict[str, Any]) -> float:
    """난이도 근접(fit_terrain)을 뺀 나머지 가중합 (합 1로 재정규화)

    difficulty_first 구조에서 난이도는 ② 정렬 축으로 이미 쓰이므로
    가중합에 다시 넣으면 이중 계상이 됨.
    choice_v1에서는 fit_terrain이 애초에 score에 없으므로 이 값이 score와 같음
    (제외 후 재정규화라는 왕복이 사라짐). rule_v0로 되돌릴 때만 실제로 걸러짐
    """
    items = course["items"]
    keys = [k for k in SCORE_WEIGHTS if k != "fit_terrain"]
    total_weight = sum(SCORE_WEIGHTS[k] for k in keys)
    return sum(SCORE_WEIGHTS[k] * items[k] for k in keys) / total_weight


def rank_courses(courses: list[dict[str, Any]], user: UserProfile,
                 popular_low: float, popular_high: float) -> list[dict[str, Any]]:
    """산의 전체 코스를 RANKING_MODE 기준으로 정렬 (동점은 course_id 순)"""
    scored = [score_course(course, user, popular_low, popular_high) for course in courses]
    if RANKING_MODE == "difficulty_first":
        sunset_remain = getattr(user, "sunset_remain_min", None)

        def key(c: dict[str, Any]):
            over_grade = int(c["difficulty"]) - float(user.pref_difficulty)
            # 일몰 하드 컷: 예상 소요가 일몰까지 남은 시간을 넘으면 뒤로
            #   (일몰 전 하산 완료 — 국립공원공단 입산시간지정제 취지. 여유 상수 없음)
            sunset_over = (max(0.0, float(c["est_min"]) - sunset_remain)
                           if sunset_remain is not None else 0.0)
            # 선행 판정은 safety_checks 하나만 씀 (화면 표기와 같은 출처)
            unsafe = any(safety_checks(c, user).values())
            # 선호 근접: 등급 차가 밴드(DIFF_GAP_BAND) 이하면 동급 그룹.
            #   그룹 안에서는 종합 점수가 순서를 정하므로, 등급이 한 칸 달라도
            #   체력, 시간, 인기도가 좋은 코스가 올라올 수 있음
            gap = max(0.0, abs(over_grade) - DIFF_GAP_BAND)
            # 일몰 초과분은 안전 다음의 최우선 정렬 축 — 전 코스가 초과인 늦은
            #   요청에서는 초과가 가장 적은(가장 빨리 하산 가능한) 코스가 앞
            return (unsafe, round(sunset_over, 1), gap,
                    -_sub_score(c),
                    str(c["course_id"]))

        scored.sort(key=key)
        # 응답 score 순위 정합 보정
        #   score(항목 가중합)와 정렬 순위(안전, 선호 우선)는 기준이 달라
        #   크기 순서가 어긋날 수 있음. 앱이 배열 순서 대신 score로 재정렬해도
        #   추천 순위가 유지되도록, score가 순위를 따라 단조 감소하게 상한 보정.
        #   보정 전 가중합은 score_raw로 보존 (화면 설명용)
        previous = None
        for course in scored:
            course["score_raw"] = course["score"]
            capped = round(float(course["score"]), 2)
            if previous is not None and capped >= previous:
                capped = max(0.0, round(previous - 0.01, 2))
            course["score"] = capped
            previous = capped
    else:
        scored.sort(key=lambda c: (-c["score"], str(c["course_id"])))
    return scored


def top_courses(scored: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """반환 대상 상위 N건 (코스 수가 부족하면 있는 만큼)"""
    return scored[:RETURN_TOP_N]


def top_payload(scored: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """규격 응답 배열 형태로 상위 N건 축약 (규격 필드만 남김)"""
    return [
        {
            "course_id": course["course_id"],
            "name": course["name"],
            "score": course["score"],
            "distance_m": int(course["distance_m"]),
            "est_min": int(course["est_min"]),
            "difficulty": int(course["difficulty"]),
        }
        for course in top_courses(scored)
    ]


def build_request(mountain_id: str, mountain_name: str,
                  user: UserProfile | None = None) -> dict[str, Any]:
    """DTO-6 요청 JSON 생성 (규격 6.4.3 + 설문 3문항)

    아이나비 회신 2026-08-19으로 요청 스키마가 확정됨
      user_id와 함께 설문 3문항(등산 경력, 체력, 선호 난이도)이 전달된다
    현재 위치는 요청에 없으며, 규격 6.3의 입구 마커 클릭이 출발 지점 역할을 한다

    user를 주면 설문 3문항을 함께 실어 확정 스키마 형태로 표기한다
    """
    request: dict[str, Any] = {
        "mountain_id": str(mountain_id),
        "mountain_name": mountain_name,
    }
    if user is not None:
        request["survey"] = {
            "experience": user.experience,
            "fitness_load_km": round(float(user.load_capacity_km), 1),
            "preferred_difficulty": round(float(user.pref_difficulty), 1),
        }
    return request


def build_response(scored: list[dict[str, Any]], timestamp: str) -> dict[str, Any]:
    """DTO-6 정상 응답 JSON 생성 (규격 6.5)"""
    courses = top_payload(scored)
    response: dict[str, Any] = {
        "code": RESPONSE_CODE_OK,
        "msg": RESPONSE_MSG_OK,
        "type": RESPONSE_TYPE,
        "timestamp": timestamp,
    }
    if NEST_UNDER_COURSE_RECOMMENDATION:
        response["course_recommendation"] = {RESPONSE_COURSES_KEY: courses}
    else:
        response[RESPONSE_COURSES_KEY] = courses
    return response


def build_error_response(kind: str, timestamp: str) -> dict[str, Any]:
    """대안 흐름 응답 JSON 생성 (규격 6.3, 코드 값은 정책 확정 대기)"""
    if kind == "timeout":
        return {
            "code": "TIMEOUT",
            "msg": f"AI 서버 응답 {TIMEOUT_SEC:.0f}초 초과",
            "type": RESPONSE_TYPE,
            "timestamp": timestamp,
            "course_recommendation": None,
        }
    return {
        "code": "ERROR",
        "msg": "AI 서버 처리 오류",
        "type": RESPONSE_TYPE,
        "timestamp": timestamp,
        "course_recommendation": None,
    }


# ── F4 (산행 중 재추천) 표시용 ────────────────────────────
# DTO-5 course_recommendation은 시작 시 추천과 별개 규격이나 항목 구조는 동일.
# 산행 중 잔여 구간 기준 대안 코스라 코스 참조표로 대체할 수 없어 예시 유지
#
# 반환 건수 주의
#   RETURN_TOP_N = 2는 DTO-6(산행 시작 시 추천)에 대한 확정 사항이며
#   DTO-5 5.4(산행 중 재추천)에는 적용하지 않는다.
#   F4는 규격 표기대로 3건 유지. 5.4 건수도 확정되면 별도 상수로 분리할 자리


def sample_top3_courses(remaining_dist_m: float | None = None,
                        trail_difficulty: float | None = None) -> list[dict[str, Any]]:
    """F4 산행 중 재추천용 top3_courses 예시 생성 (규격 5.4 구조 정합)

    코스 DB 연계 전이므로 현재 시점 값(잔여 거리, 난이도)에서
    결정적으로 파생한 예시 코스 3건을 반환. 값 출처는 화면에 예시로 명시
    """
    base_dist = float(remaining_dist_m) if remaining_dist_m else 4000.0
    base_diff = float(trail_difficulty) if trail_difficulty else 0.5
    easy = 1 if base_diff < 0.66 else 2
    return [
        {
            "course_id": "C-ALT-01",
            "name": "완만한 우회 하산 코스",
            "score": 0.88,
            "distance_m": int(base_dist * 1.15),
            "est_min": int(base_dist * 1.15 / 40.0),
            "difficulty": easy,
        },
        {
            "course_id": "C-ALT-02",
            "name": "현재 코스 단축 경로",
            "score": 0.79,
            "distance_m": int(base_dist * 0.85),
            "est_min": int(base_dist * 0.85 / 35.0),
            "difficulty": min(easy + 1, 5),
        },
        {
            "course_id": "C-ALT-03",
            "name": "최단 하산 경로",
            "score": 0.71,
            "distance_m": int(base_dist * 0.7),
            "est_min": int(base_dist * 0.7 / 30.0),
            "difficulty": min(easy + 1, 5),
        },
    ]


def course_line(course: dict[str, Any]) -> str:
    """코스 1건을 요약 문자열로 표기 (bubble 값 표시용)"""
    difficulty = DIFFICULTY_LABELS.get(int(course.get("difficulty", 0)), "-")
    return (
        f"score {course.get('score', 0):.2f}, "
        f"{course.get('distance_m', 0):,}m, "
        f"약 {course.get('est_min', 0)}분, 난이도 {difficulty}"
    )
