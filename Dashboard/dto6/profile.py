# DTO-6 코스 추천에 쓰는 사용자 프로필
# 규격상 요청은 mountain_id, mountain_name과 헤더 userId만 담고,
# 개인 프로필은 AI 서버가 userId로 DTO-4(등반 이력)에서 조회하는 구조
#
# 현재 DTO-4 실이력 미연동 상태라 프리셋 4종으로 프로필을 대신 세우고,
# [4] What-If 패널에서 값을 직접 조정해 순위 변동을 관찰할 수 있게 함
# DTO-4 연동 시 preset 자리에 이력 파생값(평균 완주 부하, 체감 난이도 등)을 넣으면
# 아래 필드 이름 그대로 [3] 모델 계산이 동작

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class UserProfile:
    """코스 추천 입력 개인 프로필

    load_capacity_km  소화 가능 환산 거리 (거리 km + 누적 상승 m / 100 기준)
    pref_difficulty   선호 난이도 (규격 difficulty 1~5 척도)
    slope_tolerance   허용 평균 경사 (도)
    available_min     확보 가능 산행 시간 (분)
    speed_kmh         평지 환산 보행 속도 (km/h)
    """

    key: str
    label: str
    description: str
    load_capacity_km: float
    pref_difficulty: float
    slope_tolerance: float
    available_min: int
    speed_kmh: float


PRESETS: dict[str, UserProfile] = {
    "beginner": UserProfile(
        key="beginner",
        label="입문 (첫 100대 명산)",
        description="등산 경험 3회 이내, 완주 이력 짧음. 짧고 완만한 코스 선호",
        load_capacity_km=8.0,
        pref_difficulty=2.0,
        slope_tolerance=15.0,
        available_min=180,
        speed_kmh=3.2,
    ),
    "weekend": UserProfile(
        key="weekend",
        label="주말 등산 (기본)",
        description="월 2회 이상 산행, 중거리 완주 이력 보유. 표준 프로필",
        load_capacity_km=14.0,
        pref_difficulty=3.0,
        slope_tolerance=22.0,
        available_min=240,
        speed_kmh=4.0,
    ),
    "advanced": UserProfile(
        key="advanced",
        label="숙련 (장거리 종주)",
        description="장거리, 고난도 완주 이력 다수. 급경사와 긴 누적 상승 감당",
        load_capacity_km=26.0,
        pref_difficulty=4.0,
        slope_tolerance=32.0,
        available_min=360,
        speed_kmh=4.6,
    ),
    "knee_care": UserProfile(
        key="knee_care",
        label="무릎 부담 (경사 회피)",
        description="완주 이력은 있으나 급경사 구간에서 중도 하산 이력. 경사 민감",
        load_capacity_km=11.0,
        pref_difficulty=2.0,
        slope_tolerance=12.0,
        available_min=210,
        speed_kmh=3.0,
    ),
}

DEFAULT_PRESET = "weekend"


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
        ("소화 가능 부하", f"환산 {item.load_capacity_km:.0f} km"),
        ("선호 난이도", f"{item.pref_difficulty:.1f} / 5"),
        ("허용 평균 경사", f"{item.slope_tolerance:.0f} 도"),
        ("확보 산행 시간", f"{item.available_min}분"),
        ("보행 속도", f"{item.speed_kmh:.1f} km/h"),
    ]
