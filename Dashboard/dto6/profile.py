# DTO-6 코스 추천에 쓰는 사용자 프로필
# 규격상 요청은 mountain_id, mountain_name과 헤더 userId만 담고,
# 개인 프로필은 AI 서버가 userId로 DTO-4(등반 이력)에서 조회하는 구조
#
# 프리셋 값 출처 (2026-08-17 safe_db 조회)
#   hiking_sessions에서 exercise_type = 22(등산) 세션만 필터,
#   총 이동 거리 500m 초과, 종료가 시작보다 뒤인 행만 사용
#   사용자 단위로 먼저 집계한 뒤(2회 이상 산행한 432명) 분위수를 산출
#
#   구분        소화 부하(환산 km)   확보 시간(분)   환산 1km당 소요(분)
#   하위 25%          7.9                96              15.5
#   중앙값           11.1               137              11.4
#   상위 25%         15.6               222               9.2
#
#   소화 부하는 사용자별 p75(감당해 본 상단), 시간은 사용자별 중앙값 기준
#   환산 1km당 소요(k)는 세션 2,457건에서 산출 (누적 상승 보유 세션만)
#
# 주의
#   exercise_type 필터가 없으면 자전거 세션 16,152건이 섞여 값이 크게 왜곡됨
#   (필터 전 보행 속도 중앙값 4.57 km/h → 등산만 거르면 2.82 km/h)
#
# 요청값으로 확정된 항목 (아이나비 회신 2026-08-19)
#   요청에 user_id와 함께 설문 3문항이 함께 전달됨 — 등산 경력, 체력, 선호 난이도
#   따라서 pref_difficulty는 임의값이 아니라 앱에서 받은 입력값이 됨
#   화면의 프리셋은 그 설문 응답을 대신하는 시연용 조합으로 성격이 바뀜
#
#   설문 3문항과 프로필 필드 대응
#     등산 경력   → experience         (신설. 프리셋 라벨과 함께 표기)
#     체력        → load_capacity_km   (safe_db 실측 분위수와 대응)
#     선호 난이도 → pref_difficulty    (규격 difficulty 1~5 척도)
#
#   산 난이도와의 대조
#     DTO-2 산 데이터 자체에 difficulty가 있어 선호 난이도와 대조하는 구조가 맞음을 확인함
#     현재 화면은 링크 difficulty를 코스 단위로 가중 평균해 대조하고 있음
#
# 아직 실데이터가 없는 값
#   slope_tolerance  구간 경사 이력이 없어 임의. 설문 3문항에 포함되지 않음

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class UserProfile:
    """코스 추천 입력 개인 프로필

    load_capacity_km      소화 가능 환산 거리 (거리 km + 누적 상승 m / 100)
    pref_difficulty       선호 난이도 (규격 difficulty 1~5 척도)
    slope_tolerance       허용 평균 경사 (도)
    available_min         확보 가능 산행 시간 (분)
    minutes_per_load_km   환산 부하 1km당 소요 시간 (분). 값이 작을수록 빠름
    experience            설문 1문항 등산 경력 표기 (요청값)
    """

    key: str
    label: str
    description: str
    load_capacity_km: float
    pref_difficulty: float
    slope_tolerance: float
    available_min: int
    minutes_per_load_km: float
    experience: str = "-"
    # 요청 시각부터 일몰까지 남은 분 (page에서 산 좌표와 요청 시각으로 산출해 주입.
    #   None이면 일몰 판정 미적용)
    sunset_remain_min: float | None = None


# safe_db 실측 분위수 기반 프리셋
PRESETS: dict[str, UserProfile] = {
    "beginner": UserProfile(
        key="beginner",
        label="입문 (하위 25%)",
        description="등산 이력 하위 25% 수준. 짧고 완만한 코스 선호",
        load_capacity_km=7.9,
        pref_difficulty=2.0,
        slope_tolerance=15.0,
        available_min=96,
        minutes_per_load_km=15.5,
        experience="이제 막 시작했어요",
    ),
    "weekend": UserProfile(
        key="weekend",
        label="주말 등산 (중앙값)",
        description="등산 이력 중앙값 수준. 실사용자 표준 프로필",
        load_capacity_km=11.1,
        pref_difficulty=3.0,
        slope_tolerance=22.0,
        available_min=137,
        minutes_per_load_km=11.4,
        experience="1~2년 됐어요",
    ),
    "advanced": UserProfile(
        key="advanced",
        label="숙련 (상위 25%)",
        description="등산 이력 상위 25% 수준. 긴 거리와 누적 상승 감당",
        load_capacity_km=15.6,
        pref_difficulty=4.0,
        slope_tolerance=32.0,
        available_min=222,
        minutes_per_load_km=9.2,
        experience="6~10년 됐어요",
    ),
}

DEFAULT_PRESET = "weekend"

# ── 설문 3문항 개별 응답 보기 (아이나비 실문항, 2026-08-24 수신) ──────
#   앱 설문 화면의 실제 문항과 보기 원문. 각 보기의 대응값은 safe_db 실측
#   분위수에서 유도한 것 (임의 발명값 없음)

# 문항 1. "등산을 얼마나 하셨나요?" — spec.EXPERIENCE_SAFETY의 키와 일치해야 함
EXPERIENCE_OPTIONS: tuple[str, ...] = (
    "이제 막 시작했어요",
    "1~2년 됐어요",
    "3~5년 됐어요",
    "6~10년 됐어요",
    "10년 넘었어요",
)
DEFAULT_EXPERIENCE = "1~2년 됐어요"

# 문항 2. "평소 체력이 어느 정도인가요?" — 보기 5개가 각각의 실측 분위에 대응.
#   소화 가능 부하는 safe_db 등산 세션(exercise_type=22, env=real)에서
#   2회 이상 산행 사용자의 사용자 단위 p75 부하 분포의 5분위 실측값
#   (p10, p25, p50, p75, p90 — 2026-08-24 조회: 4.80, 7.57, 10.58, 15.32, 21.92).
#   확보 시간도 같은 사용자 단위 5분위 실측 (세션 경과 시간의 사용자 p75 분포,
#   2026-08-24 조회: 86, 122, 208, 279, 380분).
#   페이스(환산 1km당 소요)는 기존 3단계 값을 유지 — 새 조회의 페이스는 휴식을
#   포함한 총 경과 기준이라, 이동 기준으로 검증된 예상 소요 산출(Scarf 실측
#   12.44분/환산km, Naismith 정합)과 정의가 달라 혼용하지 않음. 양 끝 보기는
#   인접 단계 페이스를 준용. 허용 경사는 여전히 설정값(대응 이력 부재)
FITNESS_OPTIONS: dict[str, dict] = {
    "조금만 걸어도 힘들어요": dict(load_capacity_km=4.8, available_min=86,
                                  minutes_per_load_km=15.5, slope_tolerance=15.0),
    "가벼운 운동은 할 수 있어요": dict(load_capacity_km=7.6, available_min=122,
                                      minutes_per_load_km=15.5, slope_tolerance=15.0),
    "보통이에요": dict(load_capacity_km=10.6, available_min=208,
                      minutes_per_load_km=11.4, slope_tolerance=22.0),
    "운동을 즐겨 해요": dict(load_capacity_km=15.3, available_min=279,
                            minutes_per_load_km=9.2, slope_tolerance=32.0),
    "체력에 자신 있어요": dict(load_capacity_km=21.9, available_min=380,
                              minutes_per_load_km=9.2, slope_tolerance=32.0),
}
DEFAULT_FITNESS = "보통이에요"

# 문항 3. "어떤 코스를 즐겨 가시나요?" — 보기 5개가 규격 difficulty 1~5와 순서 대응
PREF_OPTIONS: tuple[float, ...] = (1.0, 2.0, 3.0, 4.0, 5.0)
PREF_LABELS: dict[float, str] = {
    1.0: "완만하고 편한 코스가 좋아요 (1)",
    2.0: "약간의 오르막도 괜찮아요 (2)",
    3.0: "적당히 힘든 코스를 좋아해요 (3)",
    4.0: "도전적인 코스를 즐겨요 (4)",
    5.0: "험한 코스도 거뜬해요 (5)",
}


def from_survey(experience: str, fitness_label: str, pref: float) -> UserProfile:
    """설문 3문항 응답 조합으로 프로필 생성 (사이드바 드롭다운용)"""
    fit = FITNESS_OPTIONS.get(fitness_label, FITNESS_OPTIONS[DEFAULT_FITNESS])
    return UserProfile(
        key="survey",
        label=f"경력 {experience}, 체력 {fitness_label.split()[0]}, 선호 {pref:.0f}",
        description="설문 3문항 응답 조합 (문항별 직접 선택)",
        load_capacity_km=fit["load_capacity_km"],
        pref_difficulty=float(pref),
        slope_tolerance=fit["slope_tolerance"],
        available_min=fit["available_min"],
        minutes_per_load_km=fit["minutes_per_load_km"],
        experience=experience,
    )

# 프리셋 근거 표기 (화면 안내 문구 공용)
SOURCE_NOTE = (
    "safe_db 등산 세션(exercise_type=22) 4,472건, 2회 이상 산행한 432명의 "
    "사용자 단위 분위수에서 산출한 값입니다. "
    "등산 경력, 체력, 선호 난이도는 요청에 함께 오는 설문 3문항이며 "
    "여기서는 문항별 응답을 직접 선택해 재현합니다 (보기 구성은 실문항 확정 전 임시). "
    "허용 평균 경사는 설문에 없고 대응 이력도 없어 아직 설정값입니다."
)

# 설문 3문항 표기 (요청 스키마 확인 회신 2026-08-19)
SURVEY_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("experience", "등산 경력", "설문 1문항. 안전 여유 폭(부하, 시간, 강도 상한)을 정함 — 경력이 짧을수록 보수적 판정"),
    ("fitness", "체력", "설문 2문항. 소화 가능 환산 부하로 해석"),
    ("preferred_difficulty", "선호 난이도", "설문 3문항. DTO-2 산 difficulty와 대조"),
)


def preset(key: str) -> UserProfile:
    """프리셋 조회 (미정의 키는 기본 프리셋)"""
    return PRESETS.get(key, PRESETS[DEFAULT_PRESET])


def adjusted(base: UserProfile, **overrides) -> UserProfile:
    """What-If 조정값을 반영한 프로필 사본 생성"""
    clean = {k: v for k, v in overrides.items() if v is not None}
    return replace(base, **clean) if clean else base


def profile_rows(item: UserProfile) -> list[tuple[str, str]]:
    """[1] 패널 표시용 (라벨, 값) 목록"""
    return [
        ("등산 경력", item.experience),
        ("소화 가능 부하", f"환산 {item.load_capacity_km:.1f} km"),
        ("선호 난이도", f"{item.pref_difficulty:.1f} / 5"),
        ("허용 평균 경사", f"{item.slope_tolerance:.0f} 도"),
        ("확보 산행 시간", f"{item.available_min}분"),
        ("환산 1km당 소요", f"{item.minutes_per_load_km:.1f} 분"),
    ]
