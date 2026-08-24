# 9종 시나리오 통합 스펙

> ⚠️ **이 파일은 `docs/gen_spec.py` 가 생성한다. 직접 고치지 마세요.**
> 컷오프·라벨은 선언 상수가 아니라 **등급 함수를 rep 0→1 로 스윕해 읽은 실효값**
> 이다(해상도 1e-5). 선언값과 다르면 코드 결함이므로 그대로 드러난다.
> 갱신: `python docs/gen_spec.py` · 드리프트 검사: `--check`

**탑재 9종** — F1 · A1 · F4 · A2 · E1 · F2 · F3 · A5 · E2
**학습 투입(READY) 9종** — F1 · A1 · F4 · A2 · E1 · F2 · F3 · A5 · E2
**구조 검증만 0종** — 

**학습셋 203컬럼** = X 152 + y 51  (엔진 조립 규칙에서 유도)

> X = 윈도우 메타 7 + dynamic 26×5집계 + context 14 + 플래그 1
> y = 점수 20 + 대표값 8 + 등급 22 + 실측 라벨 자리 1

READY 와 STRUCTURAL_ONLY 는 **부착 여부가 아니다.** 9종 전부 정답 컬럼을 만들고,
그중 정박점이 확보된 것만 학습에 넣는다. 근거 없는 값을 학습에 투입하지 않는다는
원칙의 실행 장치다 — 자세한 등급 정의는 `ANCHOR_LEDGER.md`.

⚠️ **접두 충돌 주의** (동작에는 문제 없으나 읽을 때 혼동된다)

- `y_e1` 은 **F1** 소유인데 이름이 `E1` 시나리오처럼 읽힌다
- `y_e2` 은 **F1** 소유인데 이름이 `E2` 시나리오처럼 읽힌다
- `y_a2` 은 **A1** 소유인데 이름이 `A2` 시나리오처럼 읽힌다

---

## 요약

| 시나리오 | 이름 | 투입 | 등급 계단 | 실효 컷오프 | 하드룰 | 파라미터 버전 |
|---|---|---|---|---|---|---|
| `F1` | 피로 · 심박 이상 | **READY** | 4단 | 0.5 / 0.65 / 0.85 | — | `f1-critical-v0.1-state-target-20260823` |
| `A1` | 낭떠러지 · 낙석 접근 | **READY** | 4단 | 0.25 / 0.5 / 0.7 | 있음 | `a1-v1.0-timeline-calibrated-CONFIRMED-20260810` |
| `F4` | 코스 난이도 · 재추천 | **READY** | 3단 | 0.4416 / 0.8664 | 있음 | `f4-v1-cutoff-backderived-20260820` |
| `A2` | 야생동물 출몰 | **READY** | 4단 | 0.15 / 0.5 / 0.7 | 있음 | `a2-v0-structural-20260804` |
| `E1` | 낙상 · 무응답 에스컬레이션 | **READY** | 4단 | 0.3 / 0.55 / 0.75 | 있음 | `e1-v0-structural-20260804` |
| `F2` | 복합 위험 → 회복 | **READY** | 4단 | 0.29 / 0.38 / 0.56 | — | `f2-v0.4-proposal-20260812` |
| `F3` | 일몰 → 하산 권고 | **READY** | 4단 | 0.25 / 0.4 / 0.65 | 있음 | `f3-v0.2-proposal-20260811` |
| `A5` | 사고 다발 지역 진입 | **READY** | 4단 | 0.255 / 0.48 / 0.6474 | 있음 | `a5-v1-cutoff-backderived-20260820` |
| `E2` | 기상 급변 → E-Call | **READY** | 4단 | 0.24 / 0.31 / 0.62 | 있음 | `e2-v0-structural-20260812` |

**하드룰**(`override_fn`)은 점수와 무관하게 등급을 끌어올린다. 컷오프와 정렬되지
않으면 중간 등급을 삼켜 단조감소가 깨진다 — 역산 4요건 중 하나가 이것이다.

---

## 시나리오별 규격

### F1 — 피로 · 심박 이상 · `READY`

> 생체 주축. accident_prior 는 env 항으로만(효준님 F1 입력 v1 제외 별건).

| 항목 | 값 |
|---|---|
| 점수 컬럼 | `y_e1` · `y_e2` |
| 대표값 | — |
| 등급 컬럼 | `y_risk_level` · `y_fatigue_state` |
| 하드룰 | — |
| dynamic 신호 (6) | `hr_mean_bpm` · `hr_ratio_maxhr` · `hr_z_personal` · `spo2_min_pct` · `steps_1min` · `speed_mean_mpm` |
| context 신호 (3) | `cumulative_min` · `heat_index` · `accident_prior` |
| 파라미터 버전 | `f1-critical-v0.1-state-target-20260823` |

**등급 계단** `y_risk_level` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.5` | 정상 |
| `0.5 ≤ rep < 0.65` | 주의 |
| `0.65 ≤ rep < 0.85` | 경고 |
| `0.85 ≤ rep ≤ 1` | 위험 |

**등급 계단** `y_fatigue_state` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.65` | 정상 |
| `0.65 ≤ rep < 0.85` | 휴식 권고 |
| `0.85 ≤ rep ≤ 1` | 즉시 중단 |

**정박점 상태**

> OUTCOME_PROXY:규격 등급 경계(SpO2<90 위험 · MaxHR 과부하 대역) + 컷오프 도달 가능성 유도 (실측 위험 세션 0건 — 들어오면 교체)

---

### A1 — 낭떠러지 · 낙석 접근 · `READY`

> 공간·지형 주축, 생체는 확신도 보조. 상수 다수 회의 확정 대기 (a1_params.A1_PARAM_VERSION=a1-v1.0-timeline-calibrated-CONFIRMED-20260810).

| 항목 | 값 |
|---|---|
| 점수 컬럼 | `y_a1` · `y_a2` |
| 대표값 | `y_a1_rep` |
| 등급 컬럼 | `y_a1_level` · `y_a1_label` |
| 하드룰 | `_a1_override` |
| dynamic 신호 (7) | `dist_to_hazard_m` · `off_trail_dist_m` · `slope_deg` · `approaching_flag` · `accident_density` · `hr_mean_bpm` · `hr_z_personal` |
| context 신호 (2) | `heat_index` · `age_risk_weight` |
| 파라미터 버전 | `a1-v1.0-timeline-calibrated-CONFIRMED-20260810` |

**등급 계단** `y_a1_level` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.25` | 0 |
| `0.25 ≤ rep < 0.5` | 1 |
| `0.5 ≤ rep < 0.7` | 2 |
| `0.7 ≤ rep ≤ 1` | 3 |

**등급 계단** `y_a1_label` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.25` | 정상 |
| `0.25 ≤ rep < 0.5` | 주의 |
| `0.5 ≤ rep < 0.7` | 경고 |
| `0.7 ≤ rep ≤ 1` | 위험 |

> ⚠️ 위 계단은 점수만 본 것이다. 하드룰 `_a1_override` 이
> 조건 충족 시 등급을 끌어올리므로 **실제 라벨은 이 표보다 높을 수 있다.**

**가중 (선언값)**

- `W_A1` — proximity 0.45 · off_trail 0.25 · slope 0.2 · density 0.1
- `W_A1_INDEPENDENT` — proximity 0.4 · off_trail 0.22 · slope 0.18 · density 0.1 · age 0.1
- `W_A2` — a1 0.7 · bio_confirm 0.2 · env 0.1

---

### F4 — 코스 난이도 · 재추천 · `READY`

> 잔여 코스 부담 대비 개인 수용력. fitness_level 정박점(국민체력100) 확인 대기 (f4-v1-cutoff-backderived-20260820).

| 항목 | 값 |
|---|---|
| 점수 컬럼 | `y_f4_course` · `y_f4_combined` |
| 대표값 | `y_f4_rep` |
| 등급 컬럼 | `y_f4_action_code` · `y_f4_action` |
| 하드룰 | `_f4_override` |
| dynamic 신호 (5) | `slope_deg` · `remaining_dist_m` · `trail_difficulty` · `hr_ratio_maxhr` · `spo2_min_pct` |
| context 신호 (3) | `cumulative_min` · `fitness_level` · `past_load` |
| 파라미터 버전 | `f4-v1-cutoff-backderived-20260820` |

**등급 계단** `y_f4_action_code` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.4416` | 0 |
| `0.4416 ≤ rep < 0.8664` | 1 |
| `0.8664 ≤ rep ≤ 1` | 2 |

**등급 계단** `y_f4_action` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.4416` | 유지 |
| `0.4416 ≤ rep < 0.8664` | 완화 코스 추천 |
| `0.8664 ≤ rep ≤ 1` | 하산 코스 추천 |

> ⚠️ 위 계단은 점수만 본 것이다. 하드룰 `_f4_override` 이
> 조건 충족 시 등급을 끌어올리므로 **실제 라벨은 이 표보다 높을 수 있다.**

**가중 (선언값)**

- `W_DEMAND` — slope 0.5 · remaining 0.3 · difficulty 0.2
- `W_F4` — course 0.55 · strain 0.3 · accu 0.15
- `W_STRAIN` — hr 0.6 · spo2 0.4

---

### A2 — 야생동물 출몰 · `READY`

> ⚠️ 정박점 미확보 — 구조 검증용. MEASURED:pois.cate_cd=700930 야생동물 출몰 표지 (60점 · build_anchor_poi_db) + MODELED:sighting_recency_h = 상시(표지판은 시각을 담지 않는다)

| 항목 | 값 |
|---|---|
| 점수 컬럼 | `y_a2_zone` · `y_a2_combined` |
| 대표값 | `y_a2_rep` |
| 등급 컬럼 | `y_a2_level` · `y_a2_label` |
| 하드룰 | `_a2_override` |
| dynamic 신호 (3) | `dist_to_sighting_m` · `motion_anomaly` · `hr_z_personal` |
| context 신호 (3) | `sighting_recency_h` · `animal_risk_grade` · `hour_of_day` |
| 파라미터 버전 | `a2-v0-structural-20260804` |

**등급 계단** `y_a2_level` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.15` | 0 |
| `0.15 ≤ rep < 0.5` | 1 |
| `0.5 ≤ rep < 0.7` | 2 |
| `0.7 ≤ rep ≤ 1` | 3 |

**등급 계단** `y_a2_label` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.15` | 정상 |
| `0.15 ≤ rep < 0.5` | 주의 |
| `0.5 ≤ rep < 0.7` | 경고 |
| `0.7 ≤ rep ≤ 1` | 위험 |

> ⚠️ 위 계단은 점수만 본 것이다. 하드룰 `_a2_override` 이
> 조건 충족 시 등급을 끌어올리므로 **실제 라벨은 이 표보다 높을 수 있다.**

**가중 (선언값)**

- `W_A2_1` — proximity 0.45 · recency 0.25 · grade 0.2 · night 0.1
- `W_A2_2` — a2_1 0.7 · motion 0.2 · bio 0.1

**정박점 상태**

> MEASURED:pois.cate_cd=700930 야생동물 출몰 표지 (60점 · build_anchor_poi_db) + MODELED:sighting_recency_h = 상시(표지판은 시각을 담지 않는다)

---

### E1 — 낙상 · 무응답 에스컬레이션 · `READY`

> ⚠️ 정박점 2겹 미확보 — 구조 검증용. OUTCOME_PROXY:충격 임계 = 실측 정상 활동 p999 x 1.25 (activity_samples 20만 표본 — 낙상 라벨은 없다) + MEASURED:app_response_log(emergency_triggers T-3 실측 1,272건)

| 항목 | 값 |
|---|---|
| 점수 컬럼 | `y_er1` · `y_er2` · `y_er_nsig` |
| 대표값 | `y_er_rep` |
| 등급 컬럼 | `y_e1_level` · `y_e1_action` · `y_e1_trigger` |
| 하드룰 | `_e1_override` |
| dynamic 신호 (5) | `impact_peak_g` · `impact_recency_min` · `no_motion_dur_min` · `no_response_dur_min` · `hr_z_personal` |
| context 신호 (1) | `hour_of_day` |
| 파라미터 버전 | `e1-v0-structural-20260804` |

**등급 계단** `y_e1_level` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.3` | 0 |
| `0.3 ≤ rep < 0.55` | 1 |
| `0.55 ≤ rep < 0.75` | 2 |
| `0.75 ≤ rep ≤ 1` | 3 |

**등급 계단** `y_e1_action` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.3` | 정상 |
| `0.3 ≤ rep < 0.55` | 워치 진동 |
| `0.55 ≤ rep < 0.75` | 앱 팝업 |
| `0.75 ≤ rep ≤ 1` | 보호자 문자 |

**등급 계단** `y_e1_trigger` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.55` |  |
| `0.55 ≤ rep < 0.75` | T-1 |
| `0.75 ≤ rep ≤ 1` | T-2 |

> ⚠️ 위 계단은 점수만 본 것이다. 하드룰 `_e1_override` 이
> 조건 충족 시 등급을 끌어올리므로 **실제 라벨은 이 표보다 높을 수 있다.**

**가중 (선언값)**

- `W_ER1` — impact 0.4 · no_motion 0.3 · hr 0.3
- `W_ER2` — er1 0.75 · no_response 0.25

**정박점 상태**

> OUTCOME_PROXY:충격 임계 = 실측 정상 활동 p999 x 1.25 (activity_samples 20만 표본 — 낙상 라벨은 없다) + MEASURED:app_response_log(emergency_triggers T-3 실측 1,272건)

---

### F2 — 복합 위험 → 회복 · `READY`

> 복합 위험(심박·스트레스·기상·고도) → 회복 산행. y_e2(F1) 회피 위해 y_f2_* 사용. 컷오프 v0 역산 대기(Phase 3). MODELED:stress_index 2성분 모델(부하 결합분 + 독립 성분) — 계수는 우리가 정했다. 값 분포에 외부 정박점이 없다 + OUTCOME_PROXY:밴드 경계 0/25/50/75/100 삼성헬스 UI 규격 승계 + ⚠️ 커버리지: safe_db 스트레스 테이블 부재로 실데이터는 **미측정** 경로를 탄다. 운동 부하 혼입은 실측 수령 후 검증 과제 (f2-v0.4-proposal-20260812).

| 항목 | 값 |
|---|---|
| 점수 컬럼 | `y_f2_risk` · `y_f2_combined` |
| 대표값 | `y_f2_rep` |
| 등급 컬럼 | `y_f2_level` · `y_f2_label` · `y_f2_advice` |
| 하드룰 | — |
| dynamic 신호 (4) | `hr_ratio_maxhr` · `hr_z_personal` · `stress_index` · `spo2_min_pct` |
| context 신호 (4) | `heat_index` · `altitude_m` · `fitness_level` · `cumulative_min` |
| 파라미터 버전 | `f2-v0.4-proposal-20260812` |

**등급 계단** `y_f2_level` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.29` | 0 |
| `0.29 ≤ rep < 0.38` | 1 |
| `0.38 ≤ rep < 0.56` | 2 |
| `0.56 ≤ rep ≤ 1` | 3 |

**등급 계단** `y_f2_label` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.29` | 정상 |
| `0.29 ≤ rep < 0.38` | 주의 |
| `0.38 ≤ rep < 0.56` | 경고 |
| `0.56 ≤ rep ≤ 1` | 위험 |

**등급 계단** `y_f2_advice` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.29` | 유지 |
| `0.29 ≤ rep ≤ 1` | 회복 산행 권고 |

**가중 (선언값)**

- `W_F2_1` — hr 0.3 · z 0.2 · stress 0.2 · fatigue 0.3
- `W_F2_2` — bio 0.6 · heat 0.22 · alt 0.18
- `W_F2_FATIGUE` — spo2 0.55 · accu 0.45

**정박점 상태**

> MODELED:stress_index 2성분 모델(부하 결합분 + 독립 성분) — 계수는 우리가 정했다. 값 분포에 외부 정박점이 없다 + OUTCOME_PROXY:밴드 경계 0/25/50/75/100 삼성헬스 UI 규격 승계 + ⚠️ 커버리지: safe_db 스트레스 테이블 부재로 실데이터는 **미측정** 경로를 탄다. 운동 부하 혼입은 실측 수령 후 검증 과제

---

### F3 — 일몰 → 하산 권고 · `READY`

> 일몰 여유(margin) 기반 하산 권고 → descent_warning. synth 방출 완료. 일몰 정박점은 KASI API 미연결(PLACEHOLDER), 컷오프는 [제안]·승인 대기 (f3-v0.2-proposal-20260811).

| 항목 | 값 |
|---|---|
| 점수 컬럼 | `y_f3` |
| 대표값 | `y_f3_rep` |
| 등급 컬럼 | `y_f3_level` · `y_f3_action` |
| 하드룰 | `_f3_override` |
| dynamic 신호 (2) | `descent_speed_mpm` · `sunset_margin_min` |
| context 신호 (3) | `min_to_sunset` · `expected_descent_min` · `hour_of_day` |
| 파라미터 버전 | `f3-v0.2-proposal-20260811` |

**등급 계단** `y_f3_level` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.25` | 0 |
| `0.25 ≤ rep < 0.4` | 1 |
| `0.4 ≤ rep < 0.65` | 2 |
| `0.65 ≤ rep ≤ 1` | 3 |

**등급 계단** `y_f3_action` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.25` | 정상 |
| `0.25 ≤ rep < 0.4` | 하산 준비 |
| `0.4 ≤ rep < 0.65` | 지금 하산 |
| `0.65 ≤ rep ≤ 1` | 즉시 하산 |

> ⚠️ 위 계단은 점수만 본 것이다. 하드룰 `_f3_override` 이
> 조건 충족 시 등급을 끌어올리므로 **실제 라벨은 이 표보다 높을 수 있다.**

**가중 (선언값)**

- `W_F3` — margin 0.8 · slow 0.2

**정박점 상태**

> PLACEHOLDER (KASI 출몰시각 API 조사 완료·미연결, 지형 차폐 보정 상수 근거 없음)

---

### A5 — 사고 다발 지역 진입 · `READY`

> 사고 다발 클러스터 근접(A1 구조 계승). 소방청 31,526행 → 439 클러스터. 10차 READY 전환 — 근접·밀도·심각도·경사·고도 5축이 모두 실측 정박이고 반경 2종은 쌍상관 밀도표에서 근거화, 컷오프는 역산 완료. (a5-v1-cutoff-backderived-20260820)

| 항목 | 값 |
|---|---|
| 점수 컬럼 | `y_a5_1` · `y_a5_2` |
| 대표값 | `y_a5_rep` |
| 등급 컬럼 | `y_a5_level` · `y_a5_label` |
| 하드룰 | `_a5_override` |
| dynamic 신호 (2) | `dist_to_accident_cluster_m` · `slope_deg` |
| context 신호 (4) | `accident_cluster_density` · `accident_severity` · `heat_index` · `altitude_m` |
| 파라미터 버전 | `a5-v1-cutoff-backderived-20260820` |

**등급 계단** `y_a5_level` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.255` | 0 |
| `0.255 ≤ rep < 0.48` | 1 |
| `0.48 ≤ rep < 0.6474` | 2 |
| `0.6474 ≤ rep ≤ 1` | 3 |

**등급 계단** `y_a5_label` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.255` | 정상 |
| `0.255 ≤ rep < 0.48` | 주의 |
| `0.48 ≤ rep < 0.6474` | 경고 |
| `0.6474 ≤ rep ≤ 1` | 위험 |

> ⚠️ 위 계단은 점수만 본 것이다. 하드룰 `_a5_override` 이
> 조건 충족 시 등급을 끌어올리므로 **실제 라벨은 이 표보다 높을 수 있다.**

**가중 (선언값)**

- `W_A5_1` — proximity 0.45 · density 0.25 · slope 0.2 · severity 0.1
- `W_A5_2` — a5_1 0.7 · env 0.2 · alt 0.1

**정박점 상태**

> MEASURED:accident_cluster (사고 31,526행 → DBSCAN 439 클러스터 · density·severity·center_lat/lon·elev·slope 결합분포). 10차: 좌표 실매핑 완료 — A5 세션 프레임을 클러스터 실좌표로 강체 평행이동하고 그 지점의 실측 고도·경사를 주입한다. 잔여 [PENDING] 은 severity 의 질환·부상 가중 하나뿐이며 순위상관 0.863 으로 구조는 보존된다.

---

### E2 — 기상 급변 → E-Call · `READY`

> 기상 급변 × 사용자 이상 동시성(곱 게이트). E1 의 하위 조건부가 아니다 — 충격·응답 신호를 쓰지 않는다. ⚠️ OFFICIAL_DERIVED:기상청 특보 발령 기준 (강풍 14/21 · 호우 20/30mm·h · 한파 -12/-15 · 폭염 33/35) — 주의보=0.5 · 경보=1.0 + MEASURED:정상 기상 대역 (소방청 사고 31,526건 동반 관측)

| 항목 | 값 |
|---|---|
| 점수 컬럼 | `y_ee1` · `y_ee2` · `y_ee_joint` · `y_ee_gate` |
| 대표값 | `y_ee_rep` |
| 등급 컬럼 | `y_ee_level` · `y_ee_action` · `y_ee_descent` · `y_ee_descent_reason` |
| 하드룰 | `_e2_override` |
| dynamic 신호 (5) | `weather_risk_score` · `weather_deterioration_dur_min` · `lightning_flag` · `hr_z_personal` · `no_motion_dur_min` |
| context 신호 (1) | `hour_of_day` |
| 파라미터 버전 | `e2-v0-structural-20260812` |

**등급 계단** `y_ee_level` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.24` | 0 |
| `0.24 ≤ rep < 0.31` | 1 |
| `0.31 ≤ rep < 0.62` | 2 |
| `0.62 ≤ rep ≤ 1` | 3 |

**등급 계단** `y_ee_action` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.24` | 정상 |
| `0.24 ≤ rep < 0.31` | 기상 주의 |
| `0.31 ≤ rep < 0.62` | 하산 권고 |
| `0.62 ≤ rep ≤ 1` | E-Call 발동 |

**등급 계단** `y_ee_descent` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.24` | 정상 |
| `0.24 ≤ rep < 0.31` | 하산 준비 |
| `0.31 ≤ rep < 0.62` | 지금 하산 |
| `0.62 ≤ rep ≤ 1` | 즉시 하산 |

**등급 계단** `y_ee_descent_reason` (rep 스윕 실측)

| rep 구간 | 라벨 |
|---|---|
| `0 ≤ rep < 0.31` |  |
| `0.31 ≤ rep ≤ 1` | 기상급변 |

> ⚠️ 위 계단은 점수만 본 것이다. 하드룰 `_e2_override` 이
> 조건 충족 시 등급을 끌어올리므로 **실제 라벨은 이 표보다 높을 수 있다.**

**가중 (선언값)**

- `W_E2_USER` — hr 0.5 · no_motion 0.5
- `W_E2_WEATHER` — risk 0.75 · duration 0.25

**정박점 상태**

> OFFICIAL_DERIVED:기상청 특보 발령 기준 (강풍 14/21 · 호우 20/30mm·h · 한파 -12/-15 · 폭염 33/35) — 주의보=0.5 · 경보=1.0 + MEASURED:정상 기상 대역 (소방청 사고 31,526건 동반 관측)

---

## 정박점 인벤토리 (`scenario_synth.ANCHORS`)

신호 축별 근거 상태. 등급 정의와 조달 계획은 `ANCHOR_LEDGER.md`.

| 축 | 상태 |
|---|---|
| `A1_hazard_poi` | OUTCOME_PROXY (청계산 POI 539행 → 위험 지점 43개: 명시 위험 표기 5 + 추락방지 시설 38. 지정로를 실측 지점으로 평행이동해 캘리브 66m 보존. 10차: CATE_CD 재검증 완료 — 전량 공백 확인, 이름으로 대체. 낙석은 미정박(이름 0건)) |
| `A1_accident` | PLACEHOLDER (사고데이터 33,053행 좌표 로딩 대기) |
| `A1_age_risk` | PLACEHOLDER (연령대별 실족·추락 비율 유도 대기) |
| `F4_slope` | MEASURED:공식 GPX 고도 → 링크 경사 (101개 산 · 링크 148,451 · 2,009km). Copernicus DEM 은 검토했으나 채택 경로가 아니다 — 고도 없는 점의 경사는 0 이 아니라 None 이다 |
| `F4_fitness_level` | MEASURED:users.fitness_level 4단계 0~3 · 널률 0% (db_probe1 실측). 국민체력100 대조는 승급이 아니라 분포 검증용 — 우선순위 낮음 |
| `F4_trail_difficulty` | PROJECT_DERIVED:공식 GPX 링크 경사 × 규격 경계 (f4_params.SLOPE_LO 10° / SLOPE_HI 35°) → 1~4 (build_trail_gpx.assign_difficulty). 등산로 난이도 공개 API 수령 시 OFFICIAL_DERIVED 로 교체 |
| `A5_cluster_attr` | MEASURED (사고 31,526행 → 439 클러스터 density·severity 결합분포) |
| `A5_cluster_coord` | MEASURED (439 클러스터 center_lat/lon 실좌표 — A5 세션 프레임을 해당 좌표로 강체 평행이동. 10차: 좌표계 불일치 해소) |
| `A5_cluster_radius` | MEASURED (쌍상관 밀도표 — 핵심 50m=배경 19.8배, 최외곽 300m=2.03배. out/a1_radius_evidence.csv) |
| `A5_terrain` | MEASURED (클러스터 elev_mean 46~1,803m · slope_mean_deg 중위 19.2° 주입. 능선 기복 파장 800m 은 [PROJECT_DERIVED] — 실측인 것은 국소 경사 진폭이고 파장은 구조 선택이다) |
| `A2_sighting_grade` | MEASURED:pois.cate_cd=700930 야생동물 출몰 표지 (60점 · build_anchor_poi_db) + MODELED:sighting_recency_h = 상시(표지판은 시각을 담지 않는다) |
| `E1_impact` | OUTCOME_PROXY:충격 임계 = 실측 정상 활동 p999 x 1.25 (activity_samples 20만 표본 — 낙상 라벨은 없다) + MEASURED:app_response_log(emergency_triggers T-3 실측 1,272건) |
| `E1_no_response` | MEASURED:app_response_log emergency_triggers T-3 실측 1,272건 · 95세션 · trigger_value p50 정확히 300초 + PROJECT_DERIVED:T-1/T-2 경계는 회의 합의값 ⚠️ 참고 분포(T-1 143건 p50 44.2초 · T-2 21건 p50 53.0초)와 가정 T-2 120초가 어긋난다 — trigger_value 의미 확인 필요(DB 1회) |
| `F1_fatigue` | OUTCOME_PROXY:규격 등급 경계(SpO2<90 위험 · MaxHR 과부하 대역) + 컷오프 도달 가능성 유도 (실측 위험 세션 0건 — 들어오면 교체) |
| `F3_sunset` | OFFICIAL_DERIVED:NOAA Solar Calculator (좌표·날짜에서 계산 · API 키 불필요 · 오차 약 ±1분) |
| `F3_civil_twilight` | OFFICIAL_DERIVED:태양 고도 −6도 직접 계산(NOAA) — 일몰+상수 근사가 아니다 |
| `F3_terrain_shade` | PROJECT_DERIVED:지형 차폐 보정 미적용(0분) — 근거 없는 상수 20분을 뺐다(2026-08-24 확정). 이 항은 라벨에 들어가지 않는다. DEM 음영 계산은 별건 미구현이며, 되살리려면 USE_TERRAIN_SHADE_FN 과 horizon_angle_deg 구현이 필요하다. ⚠️ GPX 고도는 선형 표본이라 이 계산의 재료가 못 된다 |
| `F3_descent_speed` | PROJECT_DERIVED (GPS 관측 속도 × 1.0. GIS FLINK 방향별 소요시간 FW_TM/BW_TM 확인 전 배수 미적용) |
| `F3_descent_dist` | PROJECT_DERIVED (등산로 폴리라인 호장 기준 들머리 잔여거리) |
| `F2_stress` | MODELED:stress_index 2성분 모델(부하 결합분 + 독립 성분) — 계수는 우리가 정했다. 값 분포에 외부 정박점이 없다 + OUTCOME_PROXY:밴드 경계 0/25/50/75/100 삼성헬스 UI 규격 승계 + ⚠️ 커버리지: safe_db 스트레스 테이블 부재로 실데이터는 **미측정** 경로를 탄다. 운동 부하 혼입은 실측 수령 후 검증 과제 |
| `E2_weather` | OFFICIAL_DERIVED:기상청 특보 발령 기준 (강풍 14/21 · 호우 20/30mm·h · 한파 -12/-15 · 폭염 33/35) — 주의보=0.5 · 경보=1.0 + MEASURED:정상 기상 대역 (소방청 사고 31,526건 동반 관측) | 정점: PLACEHOLDER:정점 대역 실례 부재 — 관측 극한 미확보 (build_weather_extremes.py 로 ASOS 적재) |
| `E2_lightning` | OFFICIAL_DERIVED:기상청 낙뢰연보 2023-2025 북한산 인접 4개 구 단위면적당 낙뢰 밀도 + 30-30 규칙 위험반경 10.2km + PROJECT_DERIVED:극한기상 세션 동반 모델(뇌우 대역이면 동반) |
| `max_hr` | OFFICIAL_DERIVED:Tanaka 208−0.7·age (정본 baseline_reference.MAX_HR_METHOD, Fox 롤백 가능) |

---

## 신호 사전 (40종)

`dynamic` 은 윈도우에서 5집계(mean/max/min/std/slope)로 펼쳐지고 `context` 는
last 하나만 남는다. 그래서 X 컬럼 수 = dynamic×5 + context 다.

| 신호 | 종류 | 학습셋 컬럼 | 사용 시나리오 |
|---|---|---|---|
| `accident_density` | dynamic | 5 | A1 |
| `approaching_flag` | dynamic | 5 | A1 |
| `descent_speed_mpm` | dynamic | 5 | F3 |
| `dist_to_accident_cluster_m` | dynamic | 5 | A5 |
| `dist_to_hazard_m` | dynamic | 5 | A1 |
| `dist_to_sighting_m` | dynamic | 5 | A2 |
| `hr_mean_bpm` | dynamic | 5 | F1 · A1 |
| `hr_ratio_maxhr` | dynamic | 5 | F1 · F4 · F2 |
| `hr_z_personal` | dynamic | 5 | F1 · A1 · A2 · E1 · F2 · E2 |
| `impact_peak_g` | dynamic | 5 | E1 |
| `impact_recency_min` | dynamic | 5 | E1 |
| `lightning_flag` | dynamic | 5 | E2 |
| `motion_anomaly` | dynamic | 5 | A2 |
| `no_motion_dur_min` | dynamic | 5 | E1 · E2 |
| `no_response_dur_min` | dynamic | 5 | E1 |
| `off_trail_dist_m` | dynamic | 5 | A1 |
| `remaining_dist_m` | dynamic | 5 | F4 |
| `slope_deg` | dynamic | 5 | A1 · F4 · A5 |
| `speed_mean_mpm` | dynamic | 5 | F1 |
| `spo2_min_pct` | dynamic | 5 | F1 · F4 · F2 |
| `steps_1min` | dynamic | 5 | F1 |
| `stress_index` | dynamic | 5 | F2 |
| `sunset_margin_min` | dynamic | 5 | F3 |
| `trail_difficulty` | dynamic | 5 | F4 |
| `weather_deterioration_dur_min` | dynamic | 5 | E2 |
| `weather_risk_score` | dynamic | 5 | E2 |
| `accident_cluster_density` | context | 1 | A5 |
| `accident_prior` | context | 1 | F1 |
| `accident_severity` | context | 1 | A5 |
| `age_risk_weight` | context | 1 | A1 |
| `altitude_m` | context | 1 | F2 · A5 |
| `animal_risk_grade` | context | 1 | A2 |
| `cumulative_min` | context | 1 | F1 · F4 · F2 |
| `expected_descent_min` | context | 1 | F3 |
| `fitness_level` | context | 1 | F4 · F2 |
| `heat_index` | context | 1 | F1 · A1 · F2 · A5 |
| `hour_of_day` | context | 1 | A2 · E1 · F3 · E2 |
| `min_to_sunset` | context | 1 | F3 |
| `past_load` | context | 1 | F4 |
| `sighting_recency_h` | context | 1 | A2 |

---

## 재현 절차

```bash
cd Input/scenario_pipeline
python accident_cluster.py                      # 0) A5 정박점 — 먼저
python scenario_synth.py --sessions 400         # 1) 9종 신호 세션
python test_scenario_specs.py out/all_sessions.csv   # 2) 검증
python docs/gen_spec.py                         # 3) 이 문서 갱신
```

시드 고정이라 같은 입력 → 같은 출력이다. 학습셋 생성은 `README.md` 참조.
