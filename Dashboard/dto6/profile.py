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
    stairs_sensitive      계단 민감 여부. 무릎 부담 프리셋만 True이며
                          공단 계단 좌표가 있는 코스에 한해 순위 감점에 반영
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
    stairs_sensitive: bool = False
    # 요청 시각부터 일몰까지 남은 분 (page에서 산 좌표와 요청 시각으로 산출해 주입.
    #   None이면 일몰 판정 미적용)
    sunset_remain_min: float | None = None


# safe_db 실측 분위수 기반 프리셋 (무릎 부담만 조합 설정)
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
        experience="1년 미만",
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
        experience="1년 이상 3년 미만",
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
        experience="3년 이상",
    ),
    "knee_care": UserProfile(
        key="knee_care",
        label="무릎 부담 (경사 회피)",
        description="부하는 하위 25%와 중앙값 사이, 경사 민감. 이력 파생이 아닌 조합 설정",
        load_capacity_km=9.0,
        pref_difficulty=2.0,
        slope_tolerance=12.0,
        available_min=120,
        minutes_per_load_km=15.5,
        experience="1년 이상 3년 미만",
        stairs_sensitive=True,
    ),
}

DEFAULT_PRESET = "weekend"

# ── 설문 3문항 개별 응답 보기 ──────────────────────────────────
#   사이드바에서 문항별 드롭다운으로 직접 고르는 값.
#   보기 구성은 아이나비 실문항 확정 전 임시이며, 확정되면 아래 표의
#   키(보기 문구)만 교체하면 됨. 값은 프리셋과 동일하게 safe_db 실측
#   분위수에서 유도한 것 (임의 발명값 없음)

# 문항 1. 등산 경력 — spec.EXPERIENCE_SAFETY의 키와 일치해야 함
EXPERIENCE_OPTIONS: tuple[str, ...] = ("1년 미만", "1년 이상 3년 미만", "3년 이상")

# 문항 2. 체력 — 실측 분위수 3단계 (부하, 확보 시간, 페이스, 허용 경사가 한 벌)
FITNESS_OPTIONS: dict[str, dict] = {
    "낮음 (실측 하위 25%)": dict(load_capacity_km=7.9, available_min=96,
                                minutes_per_load_km=15.5, slope_tolerance=15.0),
    "보통 (실측 중앙값)": dict(load_capacity_km=11.1, available_min=137,
                              minutes_per_load_km=11.4, slope_tolerance=22.0),
    "높음 (실측 상위 25%)": dict(load_capacity_km=15.6, available_min=222,
                                minutes_per_load_km=9.2, slope_tolerance=32.0),
}
DEFAULT_FITNESS = "보통 (실측 중앙값)"

# 문항 3. 선호 난이도 — 규격 difficulty 1~5 등급과 동일 척도
PREF_OPTIONS: tuple[float, ...] = (1.0, 2.0, 3.0, 4.0, 5.0)
PREF_LABELS: dict[float, str] = {
    1.0: "1 (매우 쉬움)", 2.0: "2 (쉬움)", 3.0: "3 (보통)",
    4.0: "4 (어려움)", 5.0: "5 (매우 어려움)",
}


def from_survey(experience: str, fitness_label: str, pref: float,
                stairs_sensitive: bool = False) -> UserProfile:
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
        stairs_sensitive=stairs_sensitive,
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
