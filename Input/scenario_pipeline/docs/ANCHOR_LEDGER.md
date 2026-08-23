# 정박점 대장 (ANCHOR LEDGER)

**9종 시나리오의 모든 축이 어떤 근거에서 나왔는가**를 한 표에 담는다.
"근거 없는 값은 쓰지 않는다"는 원칙이 실제로 지켜지고 있는지 확인하는 문서이며,
발표·심사에서 "이 값은 어디서 왔나"에 즉답하기 위한 근거표다.

기준: 2026-08-20 · `scenario_synth.ANCHORS` 21항 + `identity_origin.ORIGIN` 전수

---

## 0. 등급 정의

`label_origin`(컬럼별 출처)과 같은 어휘를 쓴다. 뒤로 갈수록 근거가 약하다.

| 등급 | 의미 | 판단 기준 |
|---|---|---|
| `MEASURED` | 실측 상수 | 실제 관측·통계에서 직접 나온 값 |
| `EXTERNAL_ANCHORED` | 외부 공개 데이터 정박 합성 | 값은 합성이나 분포가 외부 실측에 정박 |
| `OFFICIAL_DERIVED` | 공식·규격 유도 | 학계 공식이나 아이나비 규격에서 유도 |
| `PROJECT_DERIVED` | 규칙 파생 | 우리가 정의한 규칙·공식의 산출값 |
| `PLACEHOLDER` | 대체값 | 근거 확보 전 임시값. **학습 투입 금지 사유** |
| `PENDING` | 미확보 | 데이터 자체가 없음 |
| `STRUCTURAL` | 구조·식별자 | 근거 개념이 적용되지 않음 |

> **원칙**: `READY`(학습 투입)로 올리는 시나리오에 판정을 좌우하는 `PLACEHOLDER`·`PENDING`
> 축이 남아 있으면 안 된다. 남아 있으면 `STRUCTURAL_ONLY` 로 격리한다.

---

## 1. 확보된 실측 정박점 (외부 공개 데이터)

전부 동일 규격(`dist_summary_*.csv` 요약표 + `dist_samples_*.csv` 샘플 보존 + `license` 컬럼)으로 산출했다.

| 소스 | 채운 축 | 규모 | 라이선스 | 산출 스크립트 |
|---|---|---|---|---|
| **KNHANES** 국민건강영양조사 | 사람 축 — 연령·성별 안정심박·체형·혈압·질환 | 5개년 176행 요약 (60대남 n=398) | 질병관리청 | `F1/research/extract_knhanes_extended.py` |
| **PAMAP2** | 활동 축 — 활동별 정상 심박 | 6활동 (등산 근사 110~130bpm) | CC BY 4.0 | `F1/research/extract_pamap2_hr.py` |
| **Non-EEG** (PhysioNet) | SpO₂ 축 — 정상 분포 | 46,229 샘플 (평균 95.9%) | ODC-By 1.0 | `F1/research/extract_noneeg_spo2hr.py` |
| **Wrist PPG** (PhysioNet) | 손목 심박 노이즈 신뢰도 | 보간 전후 MAE 근거표 | ODC-By 1.0 | `F1/research/extract_wristppg_hr.py` |
| **Copernicus DEM** GLO-30 | 지형 축 — 경사 | 수도권 2,041,200 픽셀 | 무료 공개 | `A1/research/compute_dem_slope.py` |
| **소방청 산악사고** | 사고 축 — 클러스터·반경 근거 | 31,526행 → **439 클러스터** | 내부 확보 | `scenario_pipeline/accident_cluster.py` |

**검산을 통과한 것만 정박점으로 채택했다.** 예: DEM 경사는 "급경사(30°+) 평균고도 302m >
전체 평균 114m"로 물리적 타당성을 확인한 뒤 채택했다. 틀렸다면 고도와 무관하게 흩어졌을 것이다.

---

## 2. 시나리오별 축 대장

판정을 좌우하는 축만 싣는다. 각 행의 **교체 지점**은 데이터가 도착했을 때 고칠 곳이다.

### F1 — 피로·심박 이상 → 휴식 권고 · `READY`

| 축 | 등급 | 근거 / 사유 | 교체 지점 |
|---|---|---|---|
| `hr_mean_bpm` · `hr_z_personal` | `EXTERNAL_ANCHORED` | KNHANES 안정심박·표준편차 | `baseline_reference.py` |
| `hr_ratio_maxhr` 분모 | `OFFICIAL_DERIVED` | **Tanaka 208−0.7·age** (Fox 220−age 에서 전환 — 고연령 오경보 51%→24%) | `baseline_reference.MAX_HR_METHOD` |
| `spo2_min_pct` | `EXTERNAL_ANCHORED` | Non-EEG 정상 분포 (경고·위험 하강은 상황축) | `spo2_baseline.py` |
| `heat_index` | `MEASURED` | Open-Meteo archive 실측 (폭염일) | weather provider |
| `accident_prior` | `MEASURED` | 사고 33,380건 여름·탈진 비율 0.31 | — |
| `steps_1min` · `speed_mean_mpm` | `SCENARIO_VIRTUAL` | 시나리오 주입 — **판정 주축이 아님** | — |
| 컷오프 0.50/0.65/0.85 | 규격 승계 | DTO 규격서 (승인 완료) | — |

### A1 — 낭떠러지·낙석 접근 · `READY`

| 축 | 등급 | 근거 / 사유 | 교체 지점 |
|---|---|---|---|
| `R_INNER` 25m / `R_OUTER` 300m | **`MEASURED`** | 쌍상관 반경 근거표 — 25m 배경의 **101.24배** → 300m **2.03배** → 750m 0.98배 수렴 | `a1_params` |
| `slope_deg` | `PLACEHOLDER` | DEM 대체 고도장. 실측 대비 3.4배 완만 → **기여 0인 분 99.73%** | `a1_session_synth.altitude_field()` |
| `accident_density` | `PLACEHOLDER` | 🔴 **구조적 불가** — 사고데이터는 국립공원급 18개 산(설악·북한·지리…)이고 위험 POI 는 청계산뿐이다. **청계산 사고 기록 0건**(최근접 8건이 19km 밖). 두 정박점이 지리적으로 겹칠 수 없다. 원천에는 북한산 POI 1,053점이 있으므로 **북한산 POI 파일(tour_id 1787)을 받으면** POI·사고·A5 클러스터가 한 산에서 만난다 | 북한산 POI 확보 |
| `dist_to_hazard_m` | **`OUTCOME_PROXY`** | **10차 해소 (7/10 회의 안건 2)** — 원천은 저장소에 이미 있었다(`Input/F1/data_raw/poi_1961.shp` · 539행 청계산). 위험 지점 **43개** = 명시 위험 표기 5 (`EXPLICIT`) + 추락방지 시설 23 (`PROXY`) + 경계·차단 시설 15 (`WEAK_PROXY`). 지정로를 **명시 위험 표기 지점**으로 평행이동해 캘리브 66m 보존 → 실측 65.6m | `build_hazard_poi.py` |
| ⤷ 유형 분리 근거 | — | 철조망·철망(13)·경계석(2)은 서울 인접 능선에서 군사·사유지 경계·측량 표석인 경우가 압도적이라 추락방지로 단정할 수 없다 → `WEAK_PROXY` 로 내렸다. 같은 파일의 `T.P기준석`·`삼각점`·`표석`·`안테나` 가 그 해석을 지지. **낙석을 붙이지 않은 것과 같은 규율** | 10차 검토 반영 |
| 낙석 · 절벽 · 결빙 | `PENDING` | **확인했고 없음** — 이름에 0건. 원천 코드 체계에는 `700900 위험구간 경고(낙석·결빙·추락주의)` 가 있으나 이 파일은 `CATE_CD` 전량 공백. 추락방지 시설을 낙석이라 이름 붙이지 않는다 | 다른 산 POI 또는 `CATE_CD` 채워진 파일 |
| `age_risk_weight` | `PLACEHOLDER` | 연령대별 실족·추락 비율 유도 대기 | `data/age_risk_table.json` |
| 프로필 / 컷오프 | **`[CONFIRMED]`** | `timeline_calibrated` (교수님 승인 2026-08-10). 타임라인 T0~T4 5/5 재현 | `a1_params.A1_PROFILE` |

> ⚠️ ~~A1 은 위치 축이 `PLACEHOLDER` 인 상태로 `READY` 다.~~ **10차에 위치 축도
> 정박했다.** 판정 주축(반경·프로필)이 실측·승인이고, 위치는 이제 실측 위험 지점
> 43개에 정박한 `OUTCOME_PROXY` 다.
> **A5 는 10차에 이 선례보다 강한 조건(좌표까지 실측)으로 승격했다.** 역으로 A5 의
> 실좌표 정박 방식을 A1 에 적용하면 A1 의 위치 축도 `PLACEHOLDER` 를 벗을 수 있다 —
> 다만 A1 은 컷오프가 `[CONFIRMED]` 승인 상태라 프레임 교체가 승인 재확인 사안이다.

### F4 — 코스 난이도·재추천 · `READY`

| 축 | 등급 | 근거 / 사유 | 교체 지점 |
|---|---|---|---|
| `slope_deg` (가중 **0.50**) | `PLACEHOLDER` | 🔴 **기여 0인 분 98.82%** — 부하 주축이 무동작인 상태로 컷오프가 확정됨 | 지형 실측 |
| `fitness_level` | `PROJECT_DERIVED` | 국민체력100 확인 대기 → BMI+허리둘레 사전추정 (`BODY_INFERRED` 태그) | `_fitness_level()` |
| `trail_difficulty` | `PENDING` | `trail_links × trail_nodes × mountains` 유도 대기 | `data/trail_network.json` |
| `cap_decay_rate` | 훅 (기본 off) | 전보람 박사님 실산출식 대기. **기본 off 로 수치 무회귀** | `f4_params.cap_decay_rate` |
| 컷오프 0.45 / 0.85 | 역산 | 수용 시나리오 3종 역산 (행동 라벨) | — |

> 🔴 **지형 실측이 붙으면 F4 컷오프 재역산이 확정이다.** 경사 축 발동률이 1.1% → 40.3%로
> 바뀐다(DTO-2 실측 대조). 효준님께 사전 공유 완료.

### F3 — 일몰 임박 → 하산 권고 · `READY`

| 축 | 등급 | 근거 / 사유 | 교체 지점 |
|---|---|---|---|
| `sunset_margin_min` (정본) | `PROJECT_DERIVED` | `min_to_sunset − expected_descent_min` — 상류 1회 정의 | `f3_params` |
| 일몰 시각 | `PLACEHOLDER` | **KASI 공급자 계층 완성 · API 키 대기**. 오프라인 자기검사 통과 | `kasi_sunset.ACTIVE_PROVIDER` |
| 시민박명 종료 | `PLACEHOLDER` | 일몰 + 30분 근사 | 동상 |
| 지형 차폐 | `PLACEHOLDER` | 상수 −20분, 근거 없음. 스텁 기본 off (DEM 음영 별건) | `f3_params.terrain_shade_min` |
| `descent_speed_mpm` | `PROJECT_DERIVED` | GPS 관측 속도 3분 후행 평활(인과적) × 1.0. GIS `FW_TM`/`BW_TM` 확인 전 배수 미적용 | — |
| 컷오프 0.25/0.40/0.65 | **역산 `[제안]`** | `CUT_WARNING` 을 **margin=0**(일몰 전 하산 불가 시점)에 정렬 → 컷이 **분 단위**로 해석 | — |

### F2 — 복합 위험 → 회복 산행 · `READY`

| 축 | 등급 | 근거 / 사유 | 교체 지점 |
|---|---|---|---|
| `stress_index` | `PLACEHOLDER` | 기기(워치) 산출 지표를 받는 인터페이스. 밴드 경계만 삼성헬스 UI 규격 0/25/50/75/100 준용 | `f2_params.F2_ANCHOR_STATUS` |
| `hr_*` · `spo2_min_pct` | `EXTERNAL_ANCHORED` | F1 과 동일 (공유 신호) | 동상 |
| `altitude_m` | `EXTERNAL_ANCHORED` | ~~🔴 영구 미발동~~ **10차 해소** — A5 실좌표 정박이 세션 고도 대역을 46~1,538m 로 넓혀 축이 발동한다(최대 기여 1.000). 정박점은 A5 가 쓰는 클러스터 `elev_mean` | `altitude_field(base_alt_m=…)` |
| `fitness_level` | `PROJECT_DERIVED` | F4 와 동일 | `_fitness_level()` |
| 컷오프 0.29/0.38/0.52 | **역산 7차 `[제안]`** | 4요건 동시 충족. 단일축 최대 기여 0.500→**0.300**(경고컷 0.38 미만) | 구값 `CUT_V0_INHERITED_F1` |

### A5 — 사고 다발 지역 진입 · `READY` (10차 승격)

| 축 | 등급 | 근거 / 사유 | 교체 지점 |
|---|---|---|---|
| `accident_cluster_density` · `accident_severity` | **`MEASURED`** | 사고 31,526행 → DBSCAN **439 클러스터** 결합분포. 밀도는 log1p 하한고정 정규화 | `data/accident_cluster_anchor.json` |
| 사고 유형 가중 6키 | `MEASURED` | 실측 라벨 20종 → 6키 정규화 매핑 (종전 표는 완전일치 0건으로 100%가 기본값 낙하) | `accident_cluster.SEVERITY_WEIGHT` |
| 질환·사고부상 가중 | `PENDING` | 사고데이터에 질환 종류 없음 → 의학적 판단 필요. 민감도 경계 0.40~0.70 | 동상 |
| 클러스터 **좌표** | **`MEASURED`** | **10차 해소** — 439 클러스터 `center_lat/lon` 을 앵커 같은 행에 실어, A5 세션 프레임(궤적·지정로·POI·사고점)을 그 좌표로 **강체 평행이동**한다. 실현 범위 위도 35.07~38.17 · 경도 126.93~128.94 (18개 산) | `accident_cluster.write_synth_anchor` |
| `R_INNER` 50m / `R_OUTER` 300m | **`MEASURED`** | **10차 근거화** — 쌍상관 밀도표: 50m = 배경 **19.8배**(하드룰 발동점), 300m = **2.03배**(400m 는 1.46배로 배경과 구별 불가 → 최외곽) | `out/a1_radius_evidence.csv` |
| `slope_deg` | **`MEASURED`** | **10차 해소** — 클러스터 `slope_mean_deg`(중위 19.18° · p75 24.98° · 최대 50.50°)를 능선 기복으로 주입. A5 세션 실현 중위 **19.52° = 실측 19.5°** | `altitude_field(grade=…)` |
| `altitude_m` | **`MEASURED`** | **10차 해소** — 클러스터 `elev_mean`(46~1,803m)을 기준 고도로 주입. 전 세션 고도 실현 69~1,538m | `altitude_field(base_alt_m=…)` |
| 능선 기복 파장 800m | `PROJECT_DERIVED` | 국내 능선 봉우리 간격 500~1,000m 의 중앙값. **실측인 것은 국소 경사 진폭이고 파장은 구조 선택** — 파장을 바꾸면 진폭이 비례해 바뀌지만 판정에 들어가는 국소 경사는 불변 | `a1_session_synth.RELIEF_WAVE_M` |
| 컷오프 0.25/0.47/0.64 | **역산 `[제안]`** | `CUT_WARNING` 을 **핵심 반경 50m 진입**(하드룰 발동점)에 정렬 → 컷이 **미터 단위**로 해석 | 구값 `CUT_V0_PROVISIONAL` |

> **10차에 격리를 해제했다.** 판정 5축(근접·밀도·심각도·경사·고도)이 전부 실측 정박이고,
> 반경 2종도 밀도표에서 근거화됐다. 남은 `PENDING` 은 severity 의 질환·부상 가중
> 하나인데 순위상관 0.863 으로 구조가 보존되므로 절대값 이동이 등급 순서를 바꾸지
> 않는다. A1 선례(위치 축 `PLACEHOLDER` 로 READY)보다 강한 조건이다.
>
> ⚠️ 부작용으로 **F2 의 `altitude_m` 영구 미발동이 함께 풀렸다.** A5 세션이 실제
> 고도 대역(최대 1,538m)에 올라가면서 F2 고도 축(기여 0 지점 800m)이 발동한다 —
> 7차부터 xfail 로 남아 있던 "Phase 3 컷오프 역산의 선결 항목"이 해소됐다.

### A2 — 야생동물 출몰 · `STRUCTURAL_ONLY`

| 축 | 등급 | 근거 / 사유 | 교체 지점 |
|---|---|---|---|
| `animal_risk_grade` | `PROJECT_DERIVED` `[TEAM_DEFINED]` | 종별 위험등급표 6종 (기본위험 × 공격성 × 개체수 × 계절) | `a2_params.ANIMAL_RISK_TABLE` |
| `dist_to_sighting_m` | 🔴 `PENDING` | **safe_db 에 출몰 테이블 자체가 없음** — 공간 신호를 만들 수 없다 | `data/` 출몰 좌표 |
| `sighting_recency_h` | `PENDING` | 동상 | 동상 |
| 컷오프 | 잠정 | 역산 대기 (분포 근거 없음) | — |

**조달 방향**: ASF 발생현황(야산 분포·주 앵커) + 야생동물구조센터 + 로드킬 2종(도로 편향·보조).
어댑터 구현 완료 — `Input/anchors/adapters/wildlife.py`.

### E1 — 낙상·무응답 → 긴급 구조 · `STRUCTURAL_ONLY`

| 축 | 등급 | 근거 / 사유 | 교체 지점 |
|---|---|---|---|
| `impact_peak_g` 임계 2.5g | 🔴 `PENDING` | 낙상 실측 없음 (공개 3종 상업 라이선스 제외 판단) | `e1_params.IMPACT_G_THRESHOLD` |
| `no_response_dur_min` | 🔴 `PENDING` | 앱 응답 로그 없음 — iNavi 필수 | `e1_params` |
| 에스컬레이션 순서 | `PROJECT_DERIVED` | 지속시간을 신호로 올려 상태 없는 분단위 규칙으로 표현 (역행은 래치로 해결) | `scenario_spec._e1_*` |
| 컷오프 | 임계 기반 | 단조감소 비적용 — 단계별 **체류시간** 라벨. 순서(단조 비감소)를 수용 기준으로 | — |

**조달 방향**: DB `activity_samples` 940,704점(정상 활동 분포) × 공개 낙상셋(낙상 구간)
**상호 검산**으로 임계 유도. 무응답 임계는 서버 계약 `T-3(장시간 정지)`를 앵커로.

### E2 — 기상 급변 → E-Call · `STRUCTURAL_ONLY`

| 축 | 등급 | 근거 / 사유 | 교체 지점 |
|---|---|---|---|
| `weather_risk_score` 하단 | **`OUTCOME_PROXY`** | **10차 부분 정박** — 사고데이터에 **사고 시점 기상 관측**이 함께 붙어 있었다(TA·HM·WS·TD·SS). 풍속 사분위 `WS p25 1.2 / p75 3.1` ÷ 강풍주의보 14 m/s = **0.086~0.221**. 종전 발명값 0.05~0.20 과 거의 겹쳤다 | `scenario_synth.WX_BASE_RANGE` |
| `weather_risk_score` 정점 | 🔴 `PLACEHOLDER` | **음성 결과 — 이 데이터로는 불가.** `WS p95 4.9 · p99 6.6 m/s` 로 강풍주의보 14 m/s 에 p99 도 못 미친다. 사고종별 대조도 평평(`TA p50 18.7~21.2` · `WS p50 1.9~2.2`) — **산악사고는 평범한 날씨에 일어난다.** case-only 표본에서 위험 기울기 추출 실패 | ERA5/AWS 극한기상 사례 |
| 결합식 | `PENDING` | 기온 급강하율·강수·풍속의 결합 형태. **규칙 공식은 협의 대상**이라 Role A 가 정하지 않는다. 급강하율은 사고데이터가 단일 시점만 주므로 정박 불가 | 회의 |
| `weather_deterioration_dur_min` | `PROJECT_DERIVED` | 지속을 신호로 올림 (E1 원칙 계승). 임계 미달 시 0 리셋 래치 | `scenario_synth._session_weather` |
| `lightning_flag` | `PLACEHOLDER` | WMO 95·96·99 규약만 확정 — 낙뢰 관측자료 대기 | 동상 |
| 결합 구조 | `PROJECT_DERIVED` | **곱 게이트** `joint = √(user·weather)` — 단일 축 단독 발동이 산술적으로 불가능 | `e2_params` |
| 컷오프 0.24/0.31/0.62 | **역산 `[제안]`** | `CUT_L2` 를 **기상 급변 성립 순간**(`wxr = 0.50`)에 정렬 | 구값 `CUT_V0_STRUCTURAL` |

**쓰지 못한 기상 컬럼과 사유** (재조사 방지)

| 컬럼 | 사유 |
|---|---|
| `SD` 적설 | 유효 25건 — 표본 부족 |
| `RN` 강수 | 유효 2,028건(6.4%) — 조건부 분포만 기록(비가 왔을 때 p95 5.5mm) |
| `VS` 시정 | **단위 미규명** — p50 2000 · max 6453. 10m 단위면 64.5km(비현실), m 단위면 중위 2km(산지치곤 낮음). `slope` 가 decidegree 였던 것과 같은 유형 |
| `WC` 체감 | **단위 미규명** — 범위 1~97. ℃ 가 아니다 |
| `GST` 돌풍 | **단위 미규명** — p50 27 · 상한 36 이 `WD`(10° 단위)와 같아 스케일 혼입 의심 |

**결측 센티널**: `-9.0` · `-99.0` **두 값 정확히**. 음수 전량 제거 금지 — `TA` 는 센티널이
10건인데 **실제 영하가 1,765건**(−20.3~−0.1℃)이라 통째로 버리면 겨울 사고가 사라진다.
회귀 테스트 `[14]` 가 고정한다.

**조달 방향**: Open-Meteo Archive(공급자 이미 구현) + 기상청 ASOS 변화율 분포 + 낙뢰 관측자료.
셋 다 **네트워크 필요** — 샌드박스 프록시가 차단하므로 로컬 실행이 필요하다.

---

## 3. 종합

| 시나리오 | 부착 | 투입 | 컷오프 | 격리 사유 (판정 좌우 축) |
|---|---|---|---|---|
| F1 | ✅ | **READY** | 규격 승인 | — |
| A1 | ✅ | **READY** | `[CONFIRMED]` | — (10차: 위치 축도 실측 43점 정박. 낙석 유형만 미정박) |
| F4 | ✅ | **READY** | **역산 `[제안]`** | — (10차 역산 완료: 컷이 경사 단위(도)로 해석) |
| F3 | ✅ | **READY** | 역산 `[제안]` | — (일몰 공급자 교체만 남음) |
| F2 | ✅ | **READY** | 역산 `[제안]` | — |
| A5 | ✅ | **READY** | 역산 `[제안]` | — (10차 승격: 좌표·경사·고도 실측 정박 + 반경 근거화) |
| A2 | ✅ | 격리 | 역산 대기 | **출몰 좌표 (DB 테이블 없음)** |
| E1 | ✅ | 격리 | 임계 기반 | **낙상 라벨 · 응답 로그** |
| E2 | ✅ | 격리 | 역산 `[제안]` | **기상 정점** (하단은 10차 정박 · 극한기상 부재 확인) |

**부착 9/9 · 투입 6/9 · 컷오프 역산 8/9** (남은 1종 = A2 — 출몰 좌표 대기)
격리 3종의 사유는 **전부 외부 데이터**이며 규칙·엔진 결함은 0건이다.

### 컷오프가 상황 단위로 해석되는 4종

역산의 품질을 보여주는 지점이다. 컷오프가 점수가 아니라 물리량으로 읽힌다.

| 시나리오 | 정렬점 | 해석 단위 |
|---|---|---|
| F3 | `CUT_WARNING` ↔ `margin = 0` (일몰 전 하산 불가) | **분** |
| F4 | `CUT_EASE` ↔ 경사 10°(부하 시작점) · `CUT_DESCEND` ↔ 실측 p90 29.2° | **도(경사)** |
| A5 | `CUT_WARNING` ↔ 핵심 반경 50m 진입 (하드룰 발동점) | **미터** |
| E2 | `CUT_L2` ↔ `weather_risk = 0.50` (기상 급변 성립) | **기상 조건** |

---

## 4. 조달 계획 (외부 공개 데이터)

DB에 없는 축은 기다리지 않고 외부에서 조달한다. 조달하면 `SCENARIO_VIRTUAL`·`PENDING` 이
아니라 `EXTERNAL_ANCHORED` 가 되므로, **원칙을 지킨 채 격리를 해제할 수 있다.**
F1 이 실측 0명인 60대를 KNHANES·PAMAP2·Non-EEG 로 뚫은 것과 같은 방법이다.

| 대상 축 | 조달 소스 | 상태 |
|---|---|---|
| A2 출몰 좌표 | ASF 발생현황 · 야생동물구조센터 · 로드킬 2종 | 어댑터 구현 완료 (`anchors/adapters/wildlife.py`) |
| E1 낙상 임계 | DB 가속도 940,704점 × 공개 낙상셋 상호 검산 | 어댑터 대기 |
| E1 무응답 | 서버 계약 `T-3` (Swagger 검증 완료) | `LITERATURE_ANCHORED` 전환 가능 |
| E2 기상 | Open-Meteo Archive · 기상청 ASOS · 낙뢰 관측 | 공급자 계층 완성 · 연결 대기 |
| 지형 (A1·F4·F2) | DEM 전국 확장 · 전국등산로표준데이터 · 국립공원 선형시설 | 대기 (A5 는 10차에 클러스터 실측 지형으로 자립) |
| A1 낙석 코드 | `CATE_CD` 가 채워진 다른 산 POI (원천 7개 산 표본에서 `700900` 대역 확인됨) · 국립공원 위험지역 공간데이터 | 대기 — 청계산 파일은 코드 공백 확정 |
| A1 위험구역 | **국립공원공단 국립공원 위험지역 공간데이터** | 대기 — A1 마지막 PLACEHOLDER |
| A5 밀도 분모 | 국립공원기본통계 · KOSIS 탐방객 수 | 대기 |

산출 경로는 `Input/anchors/extract_anchor.py` 하나로 통일했다.
출력 규격은 기존 `dist_summary_*.csv` 와 동일하며, 라이선스·편향을 `_meta` 에 기록한다.

---

## 5. 유지 규칙

1. **새 축을 추가하면 이 표에 한 행을 추가한다.** 등급 없는 축은 만들지 않는다.
2. **`READY` 전환 시 판정 좌우 축에 `PLACEHOLDER`·`PENDING` 이 없는지 확인한다.**
   있으면 격리하거나, 그 축이 주축이 아님을 근거와 함께 기록한다(A1 위치 축 선례).
3. **교체 지점은 1함수 / 1파일로 유지한다.** 데이터가 도착했을 때 고칠 곳이 한 곳이어야 한다.
4. **값이 같아도 근거가 생기면 등급을 올린다.** A1 반경(값 변경 0 · `[CONFIRMED:MEASURED]`),
   A5 `CUT_CAUTION` 0.25(값 동일 · 반경 근거표 정박)가 그 예다.
