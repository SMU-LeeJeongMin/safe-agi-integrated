# E2 Input Pipeline — 기상 급변 + 사용자 이상 동시 → E-Call

상태: **STRUCTURAL_ONLY** (스펙·규칙 확정, 세션 신호 미방출)

- 스펙/상수: `scenario_pipeline/e2_params.py` (`e2-v0-structural-20260812`)
- 규칙: `scenario_pipeline/scenario_spec.py` 의 `E2`
- 검증: `test_scenario_specs.py [10]` — 13항목 통과

## 격리 사유

1. **기상 급변 실측 없음** — `weather_risk_score` 결합식이 PLACEHOLDER.
   ERA5/AWS 과거 극한기상 사례 확보 후 확정.
2. **세션 synth 미방출** — `weather_risk_score` / `weather_deterioration_dur_min` /
   `lightning_flag` 3종. `scenario_synth.py` 가 `signals_not_emitted` 로 명시 보고한다.
3. iNavi 실시간 기상 연계 경로 미확정 (2차 데이터 요청 4-2 항목).

E1 과 달리 정박점이 1건이라 **E1 과 독립적으로 해제 가능**하다.

## 설계 판단 (계획서 원안과 다른 지점)

| # | 판단 | 이유 |
|---|---|---|
| 1 | E1 활성을 전제로 하지 않음 | 검증표 E2 입력에 충격·응답 없음. 전제로 두면 E1 정박점 2겹을 상속해 영구 격리 |
| 2 | '위험 점수'를 입력에서 제외 | 규칙 산출값을 라벨 규칙에 넣으면 순환참조 → DTO-5 출력 필드로 해석 |
| 3 | 가중합 대신 곱 게이트 `sqrt(user·weather)` | "동시" 요건을 가중합으로는 만족 불가(F2 결함 ⑩과 같은 형태) |
| 4 | 낙뢰는 하드룰 전용 | 생체 무관 발동 필요 + 연속 점수 이중계상 회피 |

## 미결

- 컷오프 0.30/0.50/0.70 **[PENDING]** — 신호 방출 후 수용 시나리오 역산. 이식 금지.
- `WX_RISK_THRESHOLD` 0.50 · `WX_DETERIOR_REF_MIN` 60분 **[PENDING]**
- `descent_warning` reason 우선순위 (F3 와 공용 필드) — 대시보드 인계 필요
