# DTO-6 [1] Request Panel
# 앱에서 산을 선택했을 때 AI 서버로 들어온 요청 값을 표기
#
# 요청 스키마 (아이나비 회신 2026-08-19 확정)
#   user_id와 함께 설문 3문항(등산 경력, 체력, 선호 난이도)이 전달됨
#   현재 위치는 요청에 없음 — 규격 6.3의 입구 마커 클릭이 출발 지점 역할
#
# 사용자 유형 두 갈래
#   기존 유저는 산행 기록과 패턴을 종합, 신규 유저는 설문 3문항으로 추천
#   DTO-4 이력 미연동 상태라 화면은 신규 유저 경로를 재현함

from __future__ import annotations

from typing import Any

from components.panel_kit import (
    render_detail_expander,
    render_input_bubbles,
    render_panel_banner,
)
from dto6 import profile, spec

# ── [1] DTO-6 Request Panel ───────────────────────────────


def render_request_panel(mountain: dict, user: profile.UserProfile, request: dict,
                         request_time_text: str) -> None:
    render_panel_banner(
        1,
        "DTO-6 Request Panel",
        "앱에서 산을 선택했을 때 AI 서버로 들어온 요청 값이 어떤 형태인지 확인하는 panel",
    )

    track_label, track_note = spec.USER_TRACKS[spec.CURRENT_USER_TRACK]

    groups: list[tuple[str, list[tuple]]] = [
        (
            "요청 Header",
            [
                ("env", "dev", "개발 및 상용 서버 구분. real 전환 시 상용 응답"),
                ("userId", "user_001", "아이나비 앱 사용자 ID (pkey)"),
                ("사용자 유형", track_label, track_note),
            ],
        ),
        (
            "요청 Parameter",
            [
                ("mountain_id", str(request["mountain_id"]), "아이나비 100대 명산 ID. DTO-2 mountain_id와 동일 값"),
                ("mountain_name", request["mountain_name"], "산 이름. 사람이 읽기 위한 참고용"),
                ("코스 후보", f"{mountain['course_count']}건", "DTO-2 등산로망으로 경로가 확보된 코스 수"),
            ],
        ),
        (
            "설문 3문항",
            [
                ("등산 경력", user.experience, "설문 1문항. 안전 여유 폭(부하, 시간, 강도 상한)을 정하는 값 — 경력이 짧을수록 보수적으로 판정"),
                ("체력", f"환산 {user.load_capacity_km:.1f} km",
                 "설문 2문항. 소화 가능 환산 부하(거리 km + 누적 상승 m / 100)로 해석"),
                ("선호 난이도", f"{user.pref_difficulty:.1f} / 5",
                 "설문 3문항. 코스 난이도와 대조해 지형 적합을 산출. 코스 난이도는 "
                 "국립공원공단 등급구분표의 경사도 기준(8, 12, 25, 32%)을 코스 고도 데이터에 적용한 점수를 전체 코스 5분위로 나눈 값"),
            ],
        ),
        (
            "설문 외 파생값",
            [
                ("확보 산행 시간", f"{user.available_min}분",
                 "설문에 없는 값. safe_db 실측 분위수에서 체력 등급에 대응시킨 값"),
                ("환산 1km당 소요", f"{user.minutes_per_load_km:.1f} 분",
                 "safe_db 등산 세션 실측 계수. est_min = 환산 부하 × 이 값"),
                ("허용 평균 경사", f"{user.slope_tolerance:.0f} 도",
                 "설문에 없고 대응 이력도 없어 아직 설정값"),
            ]
            + ([(
                "일몰까지 남은 시간",
                (f"{user.sunset_remain_min:.0f}분" if user.sunset_remain_min >= 0
                 else "일몰 이후 요청"),
                "요청 시각과 산 좌표로 계산한 일몰(천문 근사식, 오차 약 2분)까지의 여유. "
                "예상 소요가 이 시간을 넘는 코스는 일몰 전 하산 완료 기준"
                "(국립공원공단 입산시간지정제 취지)에 따라 순위를 뒤로 내림",
            )] if user.sunset_remain_min is not None else []),
        ),
    ]
    # 요청 시점 카드와 아이콘은 시나리오 [1]과 완전히 동일 (워치 아이콘 그대로 사용)
    render_input_bubbles(groups, time_text=request_time_text, clock_title="요청 시점")

    detail_rows: list[dict[str, Any]] = []
    for group_title, items in groups:
        for item in items:
            detail_rows.append({"구분": group_title, "항목": str(item[0]), "값": str(item[1])})
    render_detail_expander(detail_rows, title="원본 요청 상세 보기")
