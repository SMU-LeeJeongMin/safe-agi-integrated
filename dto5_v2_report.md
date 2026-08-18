# dto5 v2 작업 보고 — Model/dto5.py DTO v1.5 정합 9종 확장

- 작업일: 2026-08-18 / 브랜치: `feat/dto5-v2` (dashboard 1b567e8 기반, origin push 완료)
- 커밋: (a) e5a4948 ALERT_TEXT+문구 / (b) a00d7c6 build_dto5 v2 구조 / (c) 9821a00 테스트
- Dashboard/·Input/ 무수정, `.env.save` 미접촉, DB·서버 접속 없음.

## 1. 변경 요약
- **최상위 구조 v1.5**: `uuid / userId / ts / user_location{lat,lon} / risk / fatigue /
  descent_warning / course_recommendation / alerts[]`. 신규 인자는 전부 키워드 기본값
  (`userId=None, user_location=None, non_response_sec=0, scenario_alerts=None, scenario_type="F1"`)
  → 기존 F1 호출부(`Model/f1_model.py`) 무변경 동작 확인.
- **ALERT_TEXT 신설**: situation 키 기준 9종(F1·F2·F3·F4·A1·A2·A5·E1·E2) 전 문구를
  구어체("~해요"/"~주세요")로 확정 반영. A1 낙석=lv2 / 낭떠러지=lv3 (v1.5 명시).
  기존 `F1_ALERTS`는 ALERT_TEXT를 참조하는 얇은 래퍼로 존치 (import 호환).
- **헬퍼 3종**: `make_alert`(title/message 자동 조회, A계열 location+detour_available 필수,
  detail 봉투 그대로 수용), `build_processing()`, `build_error(msg)`.
- **E계열 escalation**: `ecall_stage(non_response_sec)` — 30/60/120초 전이, stage 4 cap.
  escalation{action,stage}는 optional·기본 미포함.
- **미사용 블록 null**: fatigue_state=None → fatigue=null, descent 인자 전부 비면
  descent_warning=null (v1.5 기본값).
- 기존 함수 4종(`build_dto5, f1_alert, make_shelter, risk_level`) 이름·시그니처 유지,
  삭제·리네임 없음.
- **주의(스펙 내 모순 해소)**: 지시서 예시 문구 "속도를 조절하세요"/"즉시 하산하세요"는
  문구 회귀 규칙("하세요" 금지)과 충돌 → "속도를 조절해 주세요"/"즉시 하산해 주세요"로
  통일. 원문 유지가 필요하면 협의 후 문구만 교체하면 됨(테스트 규칙도 함께 조정 필요).

## 2. [EXT] 목록 (v1.5 규격 외 — 대시보드 하위호환)
- `risk.level` / `risk.label` — risk 블록 내 존치, `# [EXT]` 주석 표기
  (`Dashboard/utils/explanation.py:154`가 `risk_level` import → 함수도 존치)

## 3. TODO(협의) 목록
- `wildlife_anomaly` 종별(animal_species) 분기 문구 — 곰/멧돼지/뱀 대응 상반,
  국립공원공단 기준 확정 대기. 현재 범용 문구("주변을 살피며 안전하게 이동해 주세요") 사용.
- `escalation.action` — DTO-1 §1.4 본문 모순 → optional·기본 미포함, 서버팀 정렬 필요.
  action 명칭(notify_user/recheck_user/notify_guardian/call_119)은 임시.
- E계열 stage 전이 임계(30/60/120초)는 임시값 — 서버팀 정렬 필요.

## 4. 테스트 결과 (tests/test_dto5_v2.py)
- **16개 전부 통과** (Python 3.11.9, pytest 미설치 환경 → `__main__` 러너 실행).
- 9종 대표 케이스 build·필수 필드/타입 ✅ / F1 회귀(f1_model 실제 import, risk·fatigue
  동일 산출) ✅ / 문구 회귀("합니다"·"하세요" 전무, "주세요" 허용) ✅ /
  level 경계 0.50·0.65·0.85 ✅ / E1 stage 전이·stage 4 cap ✅ / A1 낙석2·낭떠러지3 ✅ /
  A계열 필수 인자 누락 예외 ✅ / 상태 봉투 ✅

## 5. 0단계 window-loader push 결과
- `git branch --list feat/window-loader` → **로컬 부재**. push 미실행 (지시대로 기록만).

## 6. 미팅 보고용 3줄 요약
1. Model/dto5.py를 DTO v1.5(아이나비 합의본) 최상위 구조로 확장하고 9종 시나리오
   전 문구를 구어체 ALERT_TEXT로 확정 반영했습니다 — 기존 F1·대시보드 import는 전부 하위호환.
2. 테스트 16종(9종 빌드·F1 회귀·문구 회귀·경계값·A1 등급 상이) 전부 통과,
   feat/dto5-v2로 push 완료(PR 생성 가능 상태).
3. 협의 필요 3건: 야생동물 종별 문구, escalation.action 정의(DTO-1 §1.4 모순),
   E계열 stage 전이 임계값.
