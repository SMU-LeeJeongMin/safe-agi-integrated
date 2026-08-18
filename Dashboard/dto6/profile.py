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
# 아직 실데이터가 없는 값
#   pref_difficulty  users.preferred_difficulty가 69,631명 중 15명만 채워져 있어 임의
#   slope_tolerance  구간 경사 이력이 없어 임의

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
    """

    key: str
    label: str
    description: str
    load_capacity_km: float
    pref_difficulty: float
    slope_tolerance: float
    available_min: int
    minutes_per_load_km: float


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
    ),
}

DEFAULT_PRESET = "weekend"

# 프리셋 근거 표기 (화면 안내 문구 공용)
SOURCE_NOTE = (
    "safe_db 등산 세션(exercise_type=22) 4,472건, 2회 이상 산행한 432명의 "
    "사용자 단위 분위수에서 산출한 값입니다. "
    "선호 난이도와 허용 경사는 대응 이력이 없어 아직 설정값입니다."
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
        ("소화 가능 부하", f"환산 {item.load_capacity_km:.1f} km"),
        ("선호 난이도", f"{item.pref_difficulty:.1f} / 5"),
        ("허용 평균 경사", f"{item.slope_tolerance:.0f} 도"),
        ("확보 산행 시간", f"{item.available_min}분"),
        ("환산 1km당 소요", f"{item.minutes_per_load_km:.1f} 분"),
    ]
