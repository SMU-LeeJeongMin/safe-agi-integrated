# 시나리오 확장 · 전체 피처 확정 (F1 · A1 · F4 · A2 · E1)

Role A · Input → Feature 파이프라인 | ORDA AI 등산 S·A·F·E 플랫폼
근거 문서: 07/10 회의록(A1 모델), input 작업물(피처 테이블·인풋 매핑·정박점 원칙),
프론트 검증표(통과 기준), 데이터모델 대조표, `schemas/result.py`

---

## 요약

범용 엔진 위에 **5개 시나리오를 모두 태웠습니다.** 신호 28종 → X 104컬럼,
y 27컬럼, 총 139컬럼. 검증 19항목 전부 통과했고, F1 학습셋은 F1 단독 엔진과
바이트 동일(md5 일치)합니다.

작업 중 **규칙 설계 문제 세 건**을 검산으로 잡았습니다. 두 건은 회의 결정이 필요하고,
한 건은 고쳤습니다.

| # | 발견 | 상태 |
|---|---|---|
| 1 | A1 회의록 공식과 타임라인이 상호 모순 (R_OUTER·컷오프) | **회의 결정 필요** |
| 2 | E1 점수 컬럼이 F1의 `y_e1`과 이름 충돌 | 해결 (`y_er1`/`y_er2`로 분리) |
| 3 | E1 에스컬레이션이 낙상 다음 분에 되돌아감 (충격이 순간 신호) | 해결 (신호 래치) |

정박점 기준으로 **학습 투입 가능은 F1·A1·F4**이고, **A2·E1은 구조 검증용**입니다.

---

## 1. 엔진·스펙 구조 (F1 단독 → 5)

A1을 얹으려 하자 F1 단독 구조가 세 곳에서 막혔습니다.

| 문제 | 조치 |
|---|---|
| 엔진이 전역 신호 목록만 읽어, 새 신호를 추가하면 기존 세션 CSV가 `KeyError`로 죽음 | `required_dynamic` / `required_context` — 스펙이 요구 신호를 선언, 엔진은 합집합만 로드. 누락 시 "어느 시나리오가 무엇을 요구하는지" 알리는 에러 |
| `grade_fn(rep)`이 rep만 받아 규격 하드 룰을 표현 불가 | `override_fn(labels, rep, feats, win_scores)` 훅 |
| 대표값이 학습셋에 남지 않음 | `rep_col` (선택) |

**핵심 설계 원칙 — 지속시간은 규칙이 아니라 신호로**
E1 에스컬레이션은 원래 시간 상태기계라 분단위 오라클로는 표현이 안 됩니다.
`no_motion_dur_min`, `no_response_dur_min`, `impact_recency_min`처럼 **지속·경과를
상류에서 신호로 계산해 넣으면** 상태 없는 분단위 규칙 안에서 그대로 표현됩니다.
이 원칙 덕분에 엔진에 상태를 넣지 않고 4단 에스컬레이션이 재현됩니다.

**F1 회귀 없음**: `specs=(F1,)` 출력이 F1 단독 구조와 바이트 동일
(md5 `e4854b149449580f024e0ea77cc936fc`). `test_scenario_specs.py`에 상시 고정.

⚠️ 인계 주의: `build_windows_to_csv` 반환값이 `(n, Counter)` →
`(n, dict[등급컬럼, Counter])`. 기존 F1 분포는 `dists["y_risk_level"]`로 동일하게 얻습니다.

---

## 2. 전체 신호 사전 (28종)

`feature_dictionary.csv`가 기계가 읽을 수 있는 버전입니다.

### dynamic — 5집계 (mean/max/min/std/slope)

| 신호 | 사용 | tier | 위험 방향 |
|---|---|---|---|
| `hr_mean_bpm` | F1·A1 | 가상 | ↑ |
| `hr_ratio_maxhr` | F1·F4 | 가상 | ↑ |
| `hr_z_personal` | F1·A1·A2·E1 | 공식 | ↑ |
| `spo2_min_pct` | F1·F4 | 가상 | **↓ (`__min`)** |
| `steps_1min` | F1 | 가상 | ↓ |
| `speed_mean_mpm` | F1 | 가상 | ↓ |
| `dist_to_hazard_m` | A1 | 공식 | **↓ (`__min`)** |
| `off_trail_dist_m` | A1 | 공식 | ↑ |
| `slope_deg` | A1·F4 | 공식(DEM) | ↑ |
| `approaching_flag` | A1 | 공식 | ↑ |
| `accident_density` | A1 | 실측 | ↑ |
| `remaining_dist_m` | F4 | 공식(GIS) | ↑ |
| `trail_difficulty` | F4 | 유도 | ↑ |
| `dist_to_sighting_m` | A2 | 실측 | **↓ (`__min`)** |
| `motion_anomaly` | A2 | 측정(IMU) | ↑ |
| `impact_peak_g` | E1 | 측정(IMU) | ↑ |
| `impact_recency_min` | E1 | 유도 | **↓** |
| `no_motion_dur_min` | E1 | 유도 | ↑ |
| `no_response_dur_min` | E1 | 측정(앱로그) | ↑ |

### context — last

`cumulative_min`(F1·F4) · `heat_index`(F1·A1) · `accident_prior`(F1) ·
`age_risk_weight`(A1) · `fitness_level`(F4) · `past_load`(F4) ·
`sighting_recency_h`(A2) · `animal_risk_grade`(A2) · `hour_of_day`(A2·E1)

**위험 방향 주의**: F1은 모든 신호가 "클수록 위험"이지만 A1·A2·F4는 아닙니다.
`dist_to_hazard_m`, `dist_to_sighting_m`, `spo2_min_pct`는 **작을수록 위험**이라
위험 신호가 `__min` 컬럼입니다. 효준님 피처 선택 시 이 방향을 반영해야 합니다.

---

## 3. 시나리오별 판정 규칙

모두 F1의 **2단 점수 + max 대표 + 하드 룰** 구조를 계승합니다.

### F1 — 피로·심박 이상 (변경 없음)
`e1 = 0.5·과부하 + 0.3·SpO₂저하 + 0.2·개인편차` / `e2 = 0.55·e1 + 0.20·이동저하 + 0.15·누적 + 0.10·환경`
→ `y_risk_level`, `y_fatigue_state`

### A1 — 낭떠러지·낙석 접근
```
a1 = approaching_flag × (0.45·proximity + 0.25·off_trail
                         + 0.20·slope + 0.10·accident_density × age_risk_weight)
a2 = 0.70·a1 + 0.20·bio_confirm + 0.10·env
```
하드 룰(적용 순서 중요): ① 접근 해제 → 1단 하향 ② `dist__min ≤ R_INNER` → **level 4 무조건**.
②가 나중이라 어떤 하향보다 우선합니다(안전 우선).
→ `y_a1_level`(0~4), `y_a1_label`

**연령 가중은 곱 방식 권고.** 독립 항은 4항 가중치 합 재분배가 필요한데, 곱은
`clip(0,1)` 안에 자연히 갇히고 "연령 = 지형 위험의 증폭 계수" 해석이 사고데이터
근거(40~60대 남성 단독산행)와 맞습니다. `AGE_WEIGHT_MODE`로 전환 가능.

### F4 — 개인 체력 기반 코스 재추천 (신규 · Role A 제안)
회의록에 공식이 없어 새로 세웠습니다. F1이 "지금 몸이 나쁜가"라면 F4는
**"남은 코스가 이 사람 체력에 과한가"**입니다.
```
demand   = 0.50·slope + 0.30·remaining + 0.20·difficulty
cap_eff  = fitness_level × (1 − 0.25·past_load) × (1 − 0.40·accu)
f4_1     = clip(demand × (1.40 − 0.80·cap_eff))       코스 부담
f4_2     = 0.55·f4_1 + 0.30·strain + 0.15·accu        복합
```
하드 룰: SpO₂ < 90 → 완화가 아니라 **하산**(규격 SpO₂ 등급 준수)
→ `y_f4_action` = 유지 / 완화 코스 추천 / 하산 코스 추천

### A2 — 야생동물 출몰 (신규 · Role A 제안)
```
a2_1 = 0.45·proximity + 0.25·recency + 0.20·animal_grade + 0.10·night
a2_2 = 0.70·a2_1 + 0.20·motion_anomaly + 0.10·bio_confirm
```
하드 룰: `dist_to_sighting__min ≤ 100m` → **level ≥ 2(경고)**
(프론트 통과 기준 "출몰 반경 진입 시 알림 발생")
→ `y_a2_level`, `y_a2_label`

### E1 — 복합 이상 + 무응답 (신규 · Role A 제안)
```
er1 = 0.40·impact + 0.30·no_motion + 0.30·hr_anomaly
er2 = 0.75·er1 + 0.25·no_response
nsig = 이상신호 개수 (충격 래치 / 무움직임 / 심박이상)
```
하드 룰(에스컬레이션): `nsig ≥ 2` → level ≥ 2(앱 팝업) → 무응답 ≥ T2 → level 3(T-2, 보호자 문자)
→ 무응답 ≥ T3 → level 4(T-3, 구조 요청)
→ `y_e1_level`, `y_e1_action`, `y_e1_trigger`

---

## 4. 발견 ① — A1 회의록 공식과 타임라인의 모순 (회의 결정 필요)

회의록 §1 타임라인을 수용 기준으로 삼아 §5 공식을 검산했습니다.

**모순 1 — `R_OUTER = 150m`이면 T0와 T1이 수치상 동일.**
`proximity = clip(1 − dist/R_OUTER)`이라 `dist = R_OUTER`인 T1은 proximity = 0.
T0(300m)와 T1(150m)이 둘 다 a1 = 0.0400 → T1의 "주의(사전 안내)"를 만들 수 없습니다.
사전 안내를 하려는 거리가 정규화 분모와 같아서는 안 됩니다.

**모순 2 — F1 컷오프가 a1 스케일에서 도달 불가.**
proximity 가중이 0.45이므로 **지정로 위(off=0)·경사 25° 미만인 사람은 절벽에 아무리
가까워도 a1 ≤ 0.55**입니다. F1 컷오프는 `hr_ratio_maxhr` 단독이 0.7~0.9인 분포에
맞춰 정한 값이라, 가중합 구조가 다른 a1에 옮기면 등급이 전부 아래로 눌립니다.

### 타임라인 재현

| 시점 | dist | off | slope | 기대 | 회의록 원안 | 보정안 |
|---|---|---|---|---|---|---|
| T0 정상 능선 | 300m | 0m | 15° | 정상 | 0.0405 정상 ✓ | 0.0405 정상 ✓ |
| T1 전망대 접근 | 150m | 0m | 22° | 주의 | 0.0480 **정상 ✗** | 0.2650 주의 ✓ |
| T2 지정로 이탈 | 80m | 18m | 34° | 경고 | 0.3870 **정상 ✗** | 0.5070 경고 ✓ |
| T3 반경 진입 | 25m | 40m | 41° | 위험 | 0.7180 위험 ✓ ※ | 0.7555 위험 ✓ |
| T4 우회·복귀 | 200m | 0m | 18° | 정상 | 0.0250 정상 ✓ | 0.0250 정상 ✓ |
| | | | | | **3/5** | **5/5** |

※ 원안의 T3는 점수가 아니라 R_inner 하드 룰로만 위험이 됩니다. 점수 경로는 사실상 작동하지 않습니다.

### 등급 분포 (윈도우 115,285개)

| 프로필 | 정상 | 주의 | 경고 | 위험 | 단조감소 요건 |
|---|---|---|---|---|---|
| 회의록 원안 | 95.08% | 2.27% | 0.05% | 2.60% | **위반** (경고 < 위험) |
| 보정안 | 73.26% | 22.97% | 2.64% | 1.13% | 충족 |

원안은 교수님 요건(정상 > 주의 > 경고 > 위험)을 만족하지 못합니다. 경고가 사실상 소멸합니다.

### 보정안

| 상수 | 원안 | 보정안 | 근거 |
|---|---|---|---|
| `R_OUTER` | 150m | **300m** | T1(150m)이 정규화 분모 안쪽에 들어와야 사전 안내가 가능 |
| 컷오프 | 0.50/0.65/0.85 | **0.25/0.50/0.70** | 타임라인 T0~T4를 5/5 재현하는 최소 조정 |

**DTO-5 호환 논거**: 대시보드·규격이 소비하는 것은 `level`/`label`이고 raw 점수는
선택 노출입니다. 점수→level 매핑을 시나리오별로 보정해도 인터페이스 호환은 level
단계에서 유지됩니다. F1 컷오프 자체도 "규격 임계값과는 다른, 팀 합의 v0 값"으로
승인된 선례가 있습니다.

두 안 모두 `a1_params.A1_PROFILE`로 생성 가능합니다 — 회의에서 양쪽 숫자를 나란히
보여줄 수 있습니다.

---

## 5. 발견 ② — E1 이름 충돌 (해결)

DTO-5의 `e1_biometric`은 **F1의 생체 단독 점수**이고 `E1`은 긴급구조 시나리오 ID입니다.
철자가 겹칩니다. E1 점수를 `y_e1`으로 쓰면 F1 컬럼을 조용히 덮어씁니다.

→ E1 점수는 `y_er1` / `y_er2` / `y_er_nsig`, 대표값은 `y_er_rep`으로 분리했습니다.
동일한 이유로 F2·E2를 채울 때도 `y_e2`(F1 소유)를 피해야 합니다.

---

## 6. 발견 ③ — E1 에스컬레이션 역행 (해결)

첫 구현에서 낙상 직후 level이 **2 → 0 → 0 → 2**로 되돌아갔습니다.
충격이 1분만 존재하는 순간 신호라 다음 분에 "이상신호 2개" 조건이 풀린 것입니다.
낙상은 없던 일이 되지 않으므로 규격상 잘못된 동작입니다.

→ 충격을 신호 레벨에서 래치했습니다(`impact_peak_g`, `impact_recency_min`,
`IMPACT_LATCH_MIN = 15분`). 지속성을 규칙이 아니라 신호로 올리는 원칙과 동일한 처리입니다.
수정 후 에스컬레이션이 단조 비감소로 진행하고 T-2 → T-3 순서도 맞습니다.

---

## 7. 등급 분포 (최종 · 세션 600개 / 윈도우 115,285개)

| 시나리오 | 분포 | 단조감소 |
|---|---|---|
| F1 `y_risk_level` | 정상 77.89 / 주의 19.84 / 경고 2.27 / 위험 0.00 | OK |
| A1 `y_a1_label` | 정상 73.26 / 주의 22.97 / 경고 2.64 / 위험 1.13 | OK |
| F4 `y_f4_action` | 유지 78.32 / 완화 21.48 / 하산 0.21 | OK |
| A2 `y_a2_label` | 정상 84.20 / 주의 9.34 / 경고 4.94 / 위험 1.52 | OK |
| E1 `y_e1_action` | 정상 96.62 / 워치 0.19 / 팝업 1.26 / 문자 1.17 / 구조 0.76 | **비적용** |

**E1은 단조감소 요건을 적용하지 않았습니다.** `y_e1_action`은 위험등급이 아니라
**에스컬레이션 단계**이고, 윈도우 수는 각 단계의 체류시간이 결정합니다.
`워치 진동`(level 1)은 "2개 이상" 하드 룰이 곧바로 level 2로 올려 거의 우회되고,
`보호자 문자`는 T2~T3 구간 길이만큼 나옵니다. 이를 억지로 단조로 만들려면
에스컬레이션 시간 임계를 분포에 맞춰 비틀어야 하는데, 그건 규격을 데이터에
맞추는 역방향입니다. 대신 **순서 검증**(낙상 전 정상 → 2개 이상 → T-2 → T-3,
단조 비감소)을 수용 기준으로 삼았습니다.

**F1 위험이 0.00%인 이유**: 이 통합 세션은 A1·F4·A2·E1 아키타입 중심이라 급성 생체
이상 세션이 포함되지 않았습니다. F1 학습셋의 기준은 기존 합성 세션 파이프라인
(4,000세션 / 221만 윈도우)이고, 이 데이터셋은 다중 시나리오 구조 검증용입니다.

---

## 8. 학습셋 규격 (139컬럼)

- 메타 7 — `window_id, session_id, persona_name, age, situation, window_size, start_min`
- **X 104** — dynamic 19종 × 5집계 = 95, context 9종 × last = 9
- **y 27** — 점수 11 + 대표값 4 + 등급/라벨 10 + `y_outcome`, `label_disagreement_flag`

시나리오별 y:

| 시나리오 | 점수 | 대표 | 등급 |
|---|---|---|---|
| F1 | `y_e1`, `y_e2` | (없음) | `y_risk_level`, `y_fatigue_state` |
| A1 | `y_a1`, `y_a2` | `y_a1_rep` | `y_a1_level`, `y_a1_label` |
| F4 | `y_f4_course`, `y_f4_combined` | `y_f4_rep` | `y_f4_action_code`, `y_f4_action` |
| A2 | `y_a2_zone`, `y_a2_combined` | `y_a2_rep` | `y_a2_level`, `y_a2_label` |
| E1 | `y_er1`, `y_er2`, `y_er_nsig` | `y_er_rep` | `y_e1_level`, `y_e1_action`, `y_e1_trigger` |

`y_outcome`은 iNavi 실측 정답용으로 비워 둡니다(OPTUNA 본실행 선행 조건).

---

## 9. 정박점 상태 — 학습 투입 가능 여부

"정박점 없는 값 금지" 원칙에 따라 각 항목의 출처를 `*_meta.json`의
`anchor_origin`에 기록합니다. **아래가 `MEASURED:`로 바뀔 때까지 잠정본입니다.**

| 시나리오 | 학습 투입 | 미확보 정박점 |
|---|---|---|
| **F1** | 가능 | — (기존 파이프라인 기준) |
| **A1** | 조건부 가능 | 위험 POI(청계산 CATE_CD 재검증) · 사고 좌표 · 연령위험표 · DEM |
| **F4** | 조건부 가능 | `fitness_level`(국민체력100 확인) · `trail_difficulty`(GIS 유도) |
| **A2** | **구조 검증만** | 야생동물 출몰 데이터 · 동물 위험등급(safe_db 부재, 외부 필요) |
| **E1** | **구조 검증만** | 낙상 실측(공개 3종 상업 라이선스 제외) · 앱 응답 로그(iNavi 필수) |

교체 지점은 각 1함수/1파일로 고정해 뒀습니다 — DEM은 `altitude_field()`,
체력은 `_fitness_level()`, 나머지는 `data/*.json` 로딩부입니다.

---

## 10. 확정 대기 항목 (회의 안건)

### A1
| # | 항목 | 현재값 | 사유 |
|---|---|---|---|
| 1 | `A1_PROFILE` | timeline_calibrated | **최상위 안건.** 원안 vs 보정안 |
| 2 | 위험 POI 실존 | 미검증 | 청계산 CATE_CD — A1 방향 전체가 여기 달림 |
| 3 | `R_OUTER`/`R_INNER` | 300m / 25m | 사고 좌표 반경 분포로 근거화 가능 |
| 4 | 컷오프 | 0.25/0.50/0.70 | F1 승계 vs A1 전용 |
| 5 | `D_MAX`/버퍼 | 50m / 5m | 등산로 버퍼 폭 |
| 6 | `W_A1` | 0.45/0.25/0.20/0.10 | 팀 정의 v0로 시작할지 |
| 7 | `W_A2.bio_confirm` | 0.20 | A1 생체 반영 비중 |
| 8 | `Z_MAX` | 8.0 | `hr_z_personal` 단위 — **F1에도 영향** |
| 9 | `AGE_WEIGHT_MODE` | multiply | 곱 vs 독립 항 |

**8번은 F1까지 번집니다.** `rule_ref`가 `hr_z / 8`인데, `hr_z_personal`이 이미
표준화된 z-score면 z=2가 0.25로 눌립니다. bpm 편차라면 맞습니다. A1·A2·E1도 같은
스케일로 맞췄으니, 단위가 다르면 4개 시나리오를 함께 고쳐야 합니다.

### F4 / A2 / E1
| 시나리오 | 확정 필요 |
|---|---|
| F4 | `fitness_level` 정의(국민체력100) · `REMAIN_REF_M`(GPX 시간축 부재로 거리 대체) · 컷오프 0.45/0.85 · demand 가중치 |
| A2 | `R_SIGHT_OUTER/INNER`(500/100m) · `RECENCY_REF_H`(72h, 종별 상이) · 야간 시간대 정의 · `MOTION_ANOMALY_REF` |
| E1 | `IMPACT_G_THRESHOLD`(2.5g) · `T2/T3_NO_RESPONSE_MIN`(2/5분) · `IMPACT_LATCH_MIN`(15분) · level 1 우회 허용 여부 |

### 대시보드(정민님) 확인
- **A1 level 3이 0건**입니다. `rep ≥ 0.70`인 상황이 대체로 R_inner 안쪽이라 level 4로
  덮어써집니다. label은 3·4 모두 "위험"이라 무관하지만, 화면이 3과 4를 구분하면
  확인이 필요합니다(3 = 점수 기반, 4 = 반경 진입 하드 룰).
- **E1 level 1(워치 진동)도 0.19%**로 거의 우회됩니다(동일 원인).

---

## 11. 재현 절차

```bash
# 1) 통합 세션 생성 (5개 시나리오 신호 전부)
python scenario_synth.py --sessions 600 --out out/all_sessions.csv

# 2) 학습셋 생성 — 원하는 조합만 골라도 됨
python -c "
from scenario_spec import REGISTRY, READY
import window_features_generic as e
specs = tuple(REGISTRY[k] for k in ('F1','A1','F4','A2','E1'))
n, d = e.build_windows_to_csv('out/all_sessions.csv','out/all_windows.csv',specs=specs)
print(n, {k: dict(v) for k,v in d.items()})"

# 3) 검증 19항목
python test_scenario_specs.py out/baseline_f1.csv out/test_sessions_f1.csv out/all_sessions.csv

# 4) A1 프로필 비교 (회의 자료용)
python -c "
import a1_params as AP; AP.use_profile('meeting_verbatim')
from scenario_spec import A1
import window_features_generic as e
print(e.build_windows_to_csv('out/all_sessions.csv','out/a1_verbatim.csv',specs=(A1,))[1])"

# 5) A1 단독 세션만 필요할 때
python a1_session_synth.py --sessions 300 --out out/a1_sessions.csv
```

`READY`(F1·A1·F4)와 `STRUCTURAL_ONLY`(A2·E1)로 나눠 뒀으니, 모델 학습 인계 시
`READY`만 쓰면 정박점 없는 라벨이 섞이지 않습니다.

---

## 12. 파일 구성

| 파일 | 역할 |
|---|---|
| `window_features_generic.py` | 범용 엔진 (스펙 순회, 신호 합집합, override 훅) |
| `scenario_spec.py` | 5개 시나리오 스펙 + `REGISTRY`/`READY`/`STRUCTURAL_ONLY` |
| `rule_ref.py` | F1 규칙 검산 사본 (변경 없음) |
| `a1_params.py` `f4_params.py` `a2_params.py` `e1_params.py` | 시나리오별 상수 단일 출처 (`[CONFIRMED]`/`[PENDING]` 표기) |
| `geo_engine.py` | Haversine·bearing·경사·폴리라인 수직거리·사고밀도·연령가중 |
| `a1_session_synth.py` | A1 단독 세션 합성 |
| `scenario_synth.py` | 5종 통합 세션 합성 |
| `test_scenario_specs.py` | 검증 19항목 |
| `feature_dictionary.csv` | 신호 28종 × 사용 시나리오 × 집계 (기계 판독용) |
| `sample_sessions.csv` / `sample_windows.csv` | 100세션 샘플 (전체는 생성기로) |
| `dist_summary.json` | 최종 등급 분포 |

---

## 13. 다음 단계

1. **회의**: A1 프로필 확정(안건 1) + 청계산 POI CATE_CD 검증(안건 2) + `Z_MAX` 단위 확인(안건 8)
2. **근거표 산출**: 사고데이터 33,053행으로 `R_OUTER`/`R_INNER` 반경 분포 → 안건 3 근거화
3. **효준님 인계**: `READY` 3종 학습셋을 MAML 입력 형태로. 위험 방향(`__min` 컬럼) 문서 동봉
4. **정민님 확인**: A1 level 3 / E1 level 1 우회 건
5. **F2·F3·A5 확장**: 같은 패턴. `y_e2`(F1 소유) 이름 충돌만 주의
6. **iNavi 데이터 도착 후**: `y_outcome` 채우기 → OPTUNA 본실행 → PLACEHOLDER 전량 교체·재생성
