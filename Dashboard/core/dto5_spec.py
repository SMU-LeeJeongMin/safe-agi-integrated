# DTO v1.5 확정 알림 문구 테이블
# 출처: DTO_v1.5_20260728.docx 5.7 시나리오별 알림 문구 (2026.07.28 확정본)
# 용도: 대시보드 표시 계층 전용 상수. 화면에 노출되는 알림 제목과 메시지를
#       규격 확정 문구로 고정하기 위한 단일 출처
# 주의: Model(build_dto5) 코드가 반환하는 문구와 무관하게 표시 시 본 테이블을 우선 적용

from __future__ import annotations

from typing import Any

# (알림 유형, 알림 레벨) -> (제목, 메시지)
# 알림 레벨은 DTO-5 5.5 기준(alerts[].level)의 값
# A1은 위험 유형(낙석, 낭떠러지)에 따라 레벨과 문구가 분리됨
#
# Model/dto5.py ALERT_TEXT와의 대응 (2026-08-19 대조)
#   문구가 양쪽에 다 있는 18쌍은 title, message가 완전 일치함
#   ("F3", 4) sunset_urgent  Model에는 별 키로 존재하나 v1.5 5.7 미정의 항목이라
#                            여기서는 키를 두지 않고 alert_phrase의 하위 레벨 폴백에 맡김
#                            (폴백 결과 문구가 ("F3", 3)과 동일하므로 전송 문구와 어긋나지 않음)
#   ("E1", 1) ecall_detect   아래에 [EXT] 표기로 추가함
ALERT_PHRASES: dict[tuple[str, int], tuple[str, str]] = {
    ("F1", 1): (
        "잠시 쉬어가세요",
        "심박과 피로 신호가 평소보다 높아요. 가까운 쉼터에서 5분 정도 쉬어가세요.",
    ),
    ("F1", 2): (
        "즉시 휴식이 필요해요",
        "피로가 많이 쌓였어요. 가까운 쉼터에서 충분히 휴식을 취한 후 산행을 이어가세요.",
    ),
    ("F2", 1): (
        "속도를 조절하세요",
        "평소보다 몸에 무리가 가고 있어요. 속도를 늦추고 호흡을 정리하세요.",
    ),
    ("F2", 2): (
        "회복이 필요해요",
        "평소보다 몸에 무리가 많이 갔어요. 가까운 쉼터에서 충분히 휴식을 취한 후 컨디션에 맞춰 산행을 이어가세요.",
    ),
    ("F3", 2): (
        "하산 준비를 해주세요",
        "산행 중 일몰 가능성이 높아요. 안내된 최단 하산 경로를 따라 하산을 시작해 주세요.",
    ),
    ("F3", 3): (
        "즉시 하산하세요",
        "일몰이 임박했어요. 야간 산행은 위험하니 안전에 유의하여 최단 하산 경로로 즉시 하산해 주세요.",
    ),
    ("F4", 1): (
        "더 적합한 코스가 있어요",
        "지금 체력과 컨디션에 맞는 코스를 새로 찾았어요. 추천 목록을 확인해 보세요.",
    ),
    # [EXT] v1.5 5.7 미정의 — 사전 감지 단계(워치 진동)
    #   출처: Model/dto5.py ALERT_TEXT["ecall_detect"][1] 원문 그대로
    #   추가 사유: Z_MAX 3.0 적용으로 E1 level 1 발동률이 0.14% → 6.09%로 올라와
    #   4단 에스컬레이션 UI에서 1단계가 실제로 표출됨. 문구가 없으면 None이 반환됨
    #   규격 확정 시 이 주석을 지우고 v1.5 원문으로 교체할 것
    ("E1", 1): (
        "괜찮으신가요?",
        "이상 신호가 감지됐어요. 응답이 없으면 보호자에게 알림이 전송돼요.",
    ),
    ("E1", 2): (
        "이상 신호가 감지되었어요",
        "위급한 상황이신가요? 도움이 필요하면 등록된 긴급 연락처로 도움을 요청해 주세요.",
    ),
    ("E1", 3): (
        "긴급 연락처로 도움을 요청할까요?",
        "응답이 없어 안전을 확인하기 어려워요. 등록된 긴급 연락처로 현재 위치를 전송하여 도움을 요청해 보세요.",
    ),
    ("E1", 4): (
        "119 신고가 진행됩니다",
        "위급 상황으로 판단되어 119에 위치 정보와 함께 자동 신고됩니다.",
    ),
    ("E2", 2): (
        "안전한 장소에서 대기해 주세요",
        "몸에 무리가 가면서 날씨도 갑자기 나빠지고 있어요. 안전한 장소에서 잠시 대기하거나 하산을 준비해 주세요.",
    ),
    ("E2", 3): (
        "즉시 하산하세요",
        "날씨와 몸 상태가 더 안 좋아졌어요. 최단 하산 경로로 즉시 하산해 주세요.",
    ),
    ("E2", 4): (
        "119 신고가 진행됩니다",
        "기상 급변 상황에서 응답이 확인되지 않아 119에 자동 신고됩니다.",
    ),
    ("A1_낙석", 2): (
        "낙석 위험 구간이에요",
        "위험 구간을 피해 안전한 경로로 이동해 주세요.",
    ),
    ("A1_낭떠러지", 3): (
        "낭떠러지 주의 구간이에요",
        "위험 구간을 피해 안전한 경로로 이동해 주세요.",
    ),
    ("A2", 2): (
        "야생동물 출몰 구간이에요",
        "이 구간은 야생동물이 자주 나타나는 구간이에요. 주변을 살피며 안전하게 이동해 주세요.",
    ),
    ("A2", 3): (
        "야생동물 출몰 가능성이 있어요",
        "현재 구간에서 평소와 다른 움직임이 감지되었어요. 주변을 살피며 안전하게 이동해 주세요.",
    ),
    ("A5", 1): (
        "사고가 잦은 구간이에요",
        "산악 사고가 자주 발생하는 구간이에요. 주변을 살피며 안전하게 이동해 주세요.",
    ),
}

# 파이프라인 hazard_type 코드 -> A1 알림 유형 키 및 규격 레벨
A1_HAZARD_ALERTS: dict[str, tuple[str, int]] = {
    "rockfall": ("A1_낙석", 2),
    "cliff": ("A1_낭떠러지", 3),
}

# 알림 미발동 시 대시보드 공통 표기
NO_ALERT_TITLE = "현재 알림 없음"


def no_alert_message(alert_type: str) -> str:
    """알림 미발동 시 시나리오별 안내 문구 생성"""
    return f"현재 사용자에게 전달할 {alert_type} 알림이 없습니다."


def alert_phrase(alert_type: str, level: int) -> tuple[str, str] | None:
    """(유형, 레벨)의 확정 문구 조회

    정확히 일치하는 항목이 없으면 같은 유형에서 요청 레벨 이하의
    최대 레벨 항목으로 폴백. 해당 항목이 전혀 없으면 None 반환
    """
    exact = ALERT_PHRASES.get((alert_type, level))
    if exact is not None:
        return exact
    candidates = [
        (lv, phrase)
        for (typ, lv), phrase in ALERT_PHRASES.items()
        if typ == alert_type and lv <= level
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda item: item[0])[1]


def build_alert(alert_type: str, level: int) -> dict | None:
    """확정 문구가 실린 alerts[] 항목 생성

    문구가 정의되지 않은 (유형, 레벨) 조합이면 None 반환.
    상위 레벨(예: F1 위험 구간)은 해당 유형의 최대 정의 레벨 문구로 폴백
    """
    phrase = alert_phrase(alert_type, int(level))
    if phrase is None:
        return None
    title, message = phrase
    return {"type": alert_type, "level": int(level), "title": title, "message": message}


def a1_alert_phrase(hazard_type: str | None) -> tuple[str, int, str, str] | None:
    """A1 위험 유형별 확정 문구 조회

    반환: (알림 유형 표기, 규격 레벨, 제목, 메시지). 미등록 유형이면 None 반환
    """
    key = str(hazard_type or "").strip().lower()
    mapped = A1_HAZARD_ALERTS.get(key)
    if mapped is None:
        return None
    type_key, level = mapped
    title, message = ALERT_PHRASES[(type_key, level)]
    display_type = type_key.replace("_", "(") + ")" if "_" in type_key else type_key
    return display_type, level, title, message

