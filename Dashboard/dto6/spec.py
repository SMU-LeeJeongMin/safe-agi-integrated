# DTO-6 (산행 시작 시 코스 추천) 규격 상수와 예시 데이터
# 출처: DTO v1.5 및 이메일 확정 사항
#   요청: mountain_id, mountain_name
#   응답: code, msg, type="inference_course", top3_courses[]
#   top3_courses 항목: course_id, name, score, distance_m, est_min, difficulty
# 용도: DTO-6 응답 뷰어 골격과 F4 [6] course_recommendation 표시 공용
# 주의: 코스 DB 연계 전까지 예시 데이터로 구조만 정합하게 표시

from __future__ import annotations

# 난이도 표기 (규격 difficulty 값 표시용)
DIFFICULTY_LABELS = {1: "쉬움", 2: "보통", 3: "어려움"}

# DTO-6 요청 예시 (구조 표시용)
SAMPLE_REQUEST: dict[str, Any] = {
    "mountain_id": 116301101,
    "mountain_name": "북한산",
}

# DTO-6 응답 예시 (구조 표시용 — 코스 DB 연계 전 예시 값)
SAMPLE_RESPONSE: dict[str, Any] = {
    "code": 200,
    "msg": "success",
    "type": "inference_course",
    "top3_courses": [
        {
            "course_id": "C-1163-02",
            "name": "북한산성 입구 순환 코스",
            "score": 0.91,
            "distance_m": 5200,
            "est_min": 150,
            "difficulty": 1,
        },
        {
            "course_id": "C-1163-05",
            "name": "대남문 능선 코스",
            "score": 0.84,
            "distance_m": 7400,
            "est_min": 210,
            "difficulty": 2,
        },
        {
            "course_id": "C-1163-01",
            "name": "백운대 정상 코스",
            "score": 0.72,
            "distance_m": 8600,
            "est_min": 260,
            "difficulty": 3,
        },
    ],
}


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
            "difficulty": min(easy + 1, 3),
        },
        {
            "course_id": "C-ALT-03",
            "name": "최단 하산 경로",
            "score": 0.71,
            "distance_m": int(base_dist * 0.7),
            "est_min": int(base_dist * 0.7 / 30.0),
            "difficulty": min(easy + 1, 3),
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
