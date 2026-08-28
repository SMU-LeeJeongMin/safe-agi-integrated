# scenario_pipeline — 시나리오 정답 규칙 · 학습셋 생성

Role A (Input → Feature) 산출물. DTO-1 입력을 받아 시나리오별 정답(y)이 붙은
window 학습셋을 만든다. 시나리오가 늘어도 **엔진은 수정하지 않고 스펙만 추가**하는 구조.

**탑재 9종** — F1, A1, F4, A2, E1, F2, F3, A5, E2
**부착 9/9종** (정답 컬럼 생성) · **학습 투입(READY) 9/9종**
**구조 검증만 남은 시나리오 없음** — `STRUCTURAL_ONLY` 는 비어 있다.
11차에 A2·E1 이, 이후 E2 가 승격되어 9종 전부 학습에 쓸 수 있다.

```
DTO-1 원천
  → scenario_synth.py            신호 방출 (합성 세션)
  → window_features_generic.py   공통 엔진 — 스펙 순회·집계·하드룰 훅
  → scenario_spec.py             9종 스펙 등록소
  → *_params.py                  시나리오별 상수·컷오프
  → 정답 붙은 학습셋              → Model → Dashboard
```

---

# 파일 설명

## 1. 엔진 · 등록소 — 시나리오가 늘어도 바뀌지 않는 층

### `window_features_generic.py` (181줄) — 범용 엔진

공개 진입점은 하나다.

```python
build_windows_to_csv(csv_path, out_path, specs=(F1,))
```

`resolve_signals(specs)` 로 넘어온 스펙들의 **요구 신호 합집합만** 로드하고,
`WINDOW_SIZES = [1, 3, 5, 10, 13]` 슬라이딩 윈도우로 집계한다.
dynamic 신호는 `mean/max/min/std/slope` 5집계, context 신호는 `last` 1개다.
`_check_columns()` 가 요구 신호 부재를 먼저 잡고, 없으면 생성을 중단한다.

**최근 변경: 없음.** 8/18 에 E2 를 새로 넣을 때도 이 파일은 한 줄도 안 건드렸다.
이게 이 구조의 요점이고, F1 md5 동치가 유지되는 근거다.

### `scenario_spec.py` — 9종 스펙 등록소

시나리오 하나가 `ScenarioSpec` 하나다. 필드는 아래가 전부다.

| 필드 | 역할 |
|---|---|
| `score_fn` | 분단위 점수 (dict of np.array) |
| `score_output_cols` | 점수 출력 컬럼명 — 기존과 겹치면 안 됨 |
| `rep_fn` | 윈도우 대표값 (보통 max — 위음성 회피) |
| `grades` | 등급 함수 목록 |
| `required_dynamic` / `required_context` | 요구 신호 선언. 엔진은 합집합만 로드 |
| `override_fn` | 규격 하드 룰 (선택) |
| `rep_col` | 대표값 출력 컬럼 (선택) |

`REGISTRY` / `READY` / `STRUCTURAL_ONLY` 세 딕셔너리가 여기 있다. **학습에는 `READY`만 쓴다.**

`_require_feats()` 가 하드룰이 참조하는 집계 컬럼의 부재를 **명시적 KeyError** 로 만든다.
8차에 F3 하드룰이 `context` 신호의 `__min` 을 참조해 예외 없이 건너뛰어진 사고가 있었고,
그 재발을 막는 장치다. 현재 6종에 적용돼 있다.

**최근 변경**: F3·F2·**A5** 를 `READY` 로 전환(8/12~8/20), E2 스펙 추가,
`_require_feats()` 6종 적용. 11차에 **A2·E1 승격**, 이후 **E2 까지 승격**되어
`READY` 9종 · `STRUCTURAL_ONLY` 공집합이 되었다(881행 주석 참조).

> ⚠️ 이 문서가 코드보다 낡는 것을 `test_handoff_is_current.py` 가 지킨다.
> 다만 그 테스트의 감시 대상은 `docs/HANDOFF.md` 와 `docs/INTERFACE_CONTRACT.md`
> 두 건이고 **이 README 는 포함되지 않는다.** READY 목록을 바꿀 때는 여기도 함께 고친다.

---

## 2. 세션 합성 — 신호를 만드는 층

### `scenario_synth.py` (732줄) — 9종 통합 세션 합성

`ARCHETYPES` 12종이 각각 특정 시나리오를 발동시키도록 설계돼 있다.
**목표 점수·목표 거리에서 역산해 궤적을 만드는 방식**이라, 컷오프를 바꾸면 아키타입도 따라온다.

| 아키타입 | 비율 | 발동 |
|---|---|---|
| `on_trail` | 0.28 | — (정상 산행) |
| `viewpoint_peek` | 0.15 | A1 (최근접 34~52m) |
| `off_trail_approach` | 0.10 | A1 (14~28m) |
| `overload_course` | 0.17 | F4 |
| `wildlife_zone` | 0.15 | A2 |
| `fall_unresponsive` | 0.15 | E1 |
| `sunset_delayed` | 0.12 | **F3** — 하산 준비 대역 |
| `sunset_critical` | 0.05 | **F3** — 지금/즉시 하산 대역 |
| `f2_moderate` | 0.12 | **F2** — 주의 대역 |
| `f2_combined` | 0.08 | **F2** — 경고~위험 대역 |
| `cluster_edge` | 0.10 | **A5** — 반경 내·핵심 밖 (120~260m) |
| `cluster_core` | 0.07 | **A5** — 핵심 반경 진입 → 하드룰 (18~42m) |

A1·A5 를 2종으로 나눈 이유는 **하드룰과 연속 점수를 각각 검증**하기 위해서다.
한 대역만 두면 하드룰이 항상 먼저 걸려 점수 구간이 검증되지 않는다.

`--focus F3` 로 특정 시나리오 아키타입을 가중한 보강셋을 만들 수 있다.
보강셋은 분포 요건이 면제되며 그 사실이 `_meta.json` 에 기록된다.

**최근 변경(8/12~8/18)**: F3·F2·A5 아키타입 6종 추가, `_stress_index()` 생성,
`_causal_speed_estimate()` — 세션 전체 중위값을 쓰던 비인과 계산을 시점 t 까지의
확장 중위로 교체(3분째 피처가 40분째를 알던 문제), max_hr Tanaka 반영.

> ⚠️ 아키타입에는 **독립 rng 스트림**을 준다. 9차에 A5 추첨이 공유 rng 를 밀어
> F3 분포를 깨뜨린 적이 있다. 기본 시드만 통과했는지 다중 시드로 확인할 것.

### `a1_session_synth.py` — A1 단독 세션 합성

A1 만 따로 검증할 때 쓴다. 청계산 매봉 능선 좌표(`REF_LAT`, `REF_LON`)를 기준으로
궤적을 만든다. **좌표는 PLACEHOLDER** 다 — 위험 POI `CATE_CD` 재검증 대기 상태.

DEM 고도는 `altitude_field()` 한 함수에 격리돼 있어, Copernicus DEM 을 붙일 때
**그 함수만 교체**하면 파이프라인이 따라온다.

---

## 3. 정박점 산출 — 외부 근거를 값으로 바꾸는 층

### `accident_cluster.py` (408줄) · **신규**

사고데이터 33k 를 클러스터로 바꾸고, A5 신호의 앵커와 A1 반경의 근거를 산출한다.

| 상수 | 값 | 의미 |
|---|---|---|
| `EPS_M` / `MIN_SAMPLES` | 100m / 10 | DBSCAN 파라미터 → **클러스터 439개** |
| `LON_RANGE` / `LAT_RANGE` | 124~132 / 33~39 | 한국 범위 밖 좌표 제외 |
| `SLOPE_DECIDEG_MAX` | 900 | 90도 초과 = 물리 불가 (실측 1건) |
| `SEVERITY_WEIGHT` | 실족추락 1.00 · 조난 0.70 · 환경성 0.55 · 기타 0.40 | 유형 가중 |
| `SEVERITY_PENDING` | 질환 · 사고부상 | 값 미정. `SEVERITY_PENDING_BOUNDS` 0.40~0.70 으로 민감도 검사 |

**밀도는 선형 cap 이 아니라 `log1p` 로 정규화한다.** 클러스터 크기 분포가
중위 18 / p99 350 / max 708 로 꼬리가 두꺼워, 어떤 cap 도 포화율과 중위를
동시에 맞출 수 없었다. (A1 의 cap 3회 조정이 값 선택 문제가 아니었음이 여기서 규명됐다.)

산출물: `data/accident_cluster_anchor.json` (439 클러스터 결합분포),
A1 쌍상관 반경 근거표.

**클러스터는 원형이 아니라 등산로를 따라 늘어져 있다**(장단축비 중위 2.41).
따라서 거리는 중심거리가 아니라 `geo_engine.nearest_hazard` 최근접으로 산출한다.

### `kasi_sunset.py` (248줄) · **신규**

천문연(KASI) 일몰 시각 공급자 계층. F3 의 정박점이다.

```
SunsetProvider (추상)
├── PlaceholderSunsetProvider
├── SolarSunsetProvider         ← ACTIVE_PROVIDER (현재. 천문 근사식, 오차 ±1분)
└── KasiSunsetProvider          ← API 키 수령 시 여기로 교체
```

`verify_response(xml)` 이 있어서 **실응답 1건만 넣으면 `FIELD_MAP` 정합을 즉시 판정**한다.
현재 `FIELD_MAP_STATUS = "UNVERIFIED (실제 응답 1건 대조 전)"`.
`FIXTURE_XML` + `_selftest()` 로 키 없이 오프라인 자기검사가 돌아간다(통과 상태).

키가 오면 `ACTIVE_PROVIDER` 한 줄만 바꾸면 된다. 그 외 코드는 손대지 않는다.

### `geo_engine.py` (212줄) — 공간 계산 단일 출처

| 함수 | 용도 |
|---|---|
| `haversine_m` · `bearing_deg` · `to_local_xy` | 기본 거리·방위 |
| `slope_deg_from_track` | 궤적 고도차 → 경사 (A1·F4·A5) |
| `point_to_polyline_dist_m` | 등산로 수직거리 → `off_trail_dist_m` |
| `nearest_hazard` | 최근접 위험 지점 (A1·A5) |
| `approaching_flag_from_dist` / `_from_bearing` | 접근 중 판정 |
| `accident_density` | 반경 내 사고 밀도 |
| `age_risk_weight` | 연령대 위험 가중 |

> ⚠️ 대시보드 `Dashboard/monitor/poi_layer.py` 에 **경량 사본**이 있다
> (주석: "geo_engine.haversine_m 와 동일 공식, 스칼라 전용"). 이 파일의 공식을
> 바꾸면 그쪽도 함께 갱신해야 두 계층의 거리 계산이 갈라지지 않는다.

---

## 4. 시나리오 상수 — 값을 고치는 유일한 곳

**상수는 `*_params.py` 에서만 고친다.** 각 파일에 `[CONFIRMED]` / `[PENDING]` 표기가 있고,
`[PENDING]` 이 남아 있으면 그 시나리오 학습셋은 잠정본이다.

| 파일 | 줄수 | 담긴 것 | 컷오프 |
|---|---|---|---|
| `a1_params.py` | 148 | 프로필 2종 · 반경 · 연령가중 | 0.25 / 0.50 / 0.70 `[CONFIRMED]` |
| `a2_params.py` | 92 | 종별 위험등급 6종 · 목격 반경 · 박명 가중 | 0.25 / 0.50 / 0.70 (잠정) |
| `a5_params.py` | 74 | 클러스터 반경 · 유형 가중 · 질환 축 | **0.25 / 0.47 / 0.64** `[제안]` · 역산 |
| `e1_params.py` | 73 | `IMPACT_G_THRESHOLD` **2.51** (실측 p999 유도, 종전 2.5 는 `_V0` 로 보존) · `NO_MOTION_MIN_THRESHOLD` 3.0 · `HR_Z_THRESHOLD` 3.0 | 임계 기반 (에스컬레이션) |
| `e2_params.py` | 145 | **신규** · 곱 게이트 · 낙뢰 하드룰 | **0.24 / 0.31 / 0.62** `[제안]` |
| `f2_params.py` | 167 | 4축 가중 · `TARGET_SCORE_AT_CUT` | **0.29 / 0.38 / 0.52** |
| `f3_params.py` | 170 | margin 정의 · `MARGIN_AT_CUT_*` · 지형차폐 스텁 | **0.25 / 0.40 / 0.65** |
| `f4_params.py` | 82 | demand/capacity · `cap_decay_rate` 훅 | `CUT_EASE` 0.45 / `CUT_DESCEND` 0.85 (행동 라벨) |

**컷오프를 바꾸면 아키타입 목표가 자동으로 재유도된다** (`MARGIN_AT_CUT_*`,
`TARGET_SCORE_AT_CUT`). 손으로 다시 맞추지 않는다. 되돌리기도 값 교체 + 재생성이면 된다.

### 최근 변경(8/12~8/18)

**`f2_params.py`** — `f2_1` 을 4축화했다.

```
8차   f2_1 = 0.50·hr_over + 0.30·hr_z + 0.20·stress
9차   f2_1 = 0.30·hr_over + 0.20·hr_z + 0.20·stress + 0.30·fatigue
      fatigue = 0.55·spo2_drop + 0.45·accu      (accu 이중계상 제거)
```

프론트 검증표의 F2 입력에 "피로도"가 있는데 8차 `f2_1` 에 그 축이 없었다.
그래서 심박 단독으로 경고가 떴다 — 단일 축 최대 기여 0.500 → **0.300**(경고컷 0.38 미만),
`F1 정상 × F2 위험` **397건 → 0건**. 구 컷오프는 `CUT_V0_INHERITED_F1` 로 보존.

**`f3_params.py`** — 컷오프를 역산하고 `CUT_WARNING` 을 `margin=0` 에 정렬했다.
하드룰(`margin ≤ 0` → level ≥ 2)과 규칙의 충돌이 이걸로 사라졌다.
구 값은 `CUT_V0_PROVISIONAL`. 지형 차폐는 `USE_TERRAIN_SHADE_FN=False` 스텁으로 자리만 잡아뒀다.

**`a1_params.py`** — `R_INNER` 25m / `R_OUTER` 300m 을 `[CONFIRMED:MEASURED]` 로 전환.
**값은 그대로고 근거만 붙였다** — 25m 에서 배경 밀도의 101.2배, 300m 에서 2.03배,
750m 에서 배경 수렴(0.98배). 점수·컷오프 파급 0건.

**`e2_params.py` (신규)** — E2 를 가중합이 아니라 **곱 게이트**로 뒀다.

```
user    = 0.50·hr_z + 0.50·no_motion
weather = 0.75·wx_risk + 0.25·지속
joint   = sqrt(user · weather)
```

통과 기준이 "기상 급변 + 이상 상태"인데 가중합은 한 축만 포화돼도 발동한다.
곱 게이트는 **단일 축 단독 발동이 산술적으로 불가능**하다 — F2 는 불변식을
테스트로 감시해야 했지만 E2 는 구조가 막는다.
낙뢰(WMO 95·96·99)는 게이트를 우회하는 **하드룰 전용**으로 빼서 이중 계산을 피했다.
기상 3종은 10차에 방출을 붙여 **부착 9/9** 를 달성했고, 컷오프도 역산했다 —
`CUT_L2` 를 **기상 급변이 성립하는 순간**(`wxr = WX_RISK_THRESHOLD 0.50`)에 정렬해서,
컷오프가 점수가 아니라 기상 조건 단위로 해석된다(F3 가 `CUT_WARNING` 을 `margin=0` 에
맞춘 것과 같은 방식). 구 값은 `CUT_V0_STRUCTURAL` 로 보존.
당시에는 기상 신호 자체가 PLACEHOLDER 라 STRUCTURAL_ONLY 로 두었으나,
이후 기상 정박점이 붙어 **E2 도 `READY` 로 승격**되었다. 실측 기상이 갱신되면
같은 절차로 재역산한다.

### A1 프로필 스위치

회의록 원안과 타임라인 보정안을 모두 재현할 수 있다.

```python
import a1_params as AP
AP.use_profile("meeting_verbatim")      # 회의록 값 그대로 (검산·비교용)
AP.use_profile("timeline_calibrated")   # 타임라인 재현 보정 (기본값 · CONFIRMED)
```

---

## 5. 검증 — 실질적 사양서

### `test_scenario_specs.py` — 검증 73항

수용 기준을 코드로 고정한 파일이다. **문서보다 이쪽이 정본**이다.

검사군: 수용 시나리오 · 점수 단조성 · 컷오프 도달 가능성 · 단일축 불변식 ·
축 발동 가능성 · 하드룰 정합 · 등급 분포 단조감소 · 컬럼 중복 · 부착 목록 감사.

**최근 변경(8/12~8/18)**

- 부착 시나리오 목록을 **하드코딩에서 헤더 유도로 전환**. 7종으로 굳어 있어서 F2 가
  조용히 빠지고 컬럼 수 표기까지 잘못 나가던 것을 정정했다(당시 실측 X 137 / y 42 / 총 179.
  14차 정본은 X 154 / y 51 / 총 205).
- **부분 실행 경고 추가.** 세션 CSV 없이 돌리면 CSV 의존 검사군이 제외된 채
  42/44 로 나온다. 이제 경고가 함께 찍힌다.
- 정박점 인벤토리 출력, A5 xfail 을 정박점 존재 여부로 조건화.

```bash
python test_scenario_specs.py out/all_sessions.csv     # 73항
python test_scenario_specs.py                          # 42/44 — 부분 실행
```

> ⚠️ 인자 없는 결과를 "전항 통과"로 보고하지 말 것.

### `rule_ref.py` — F1 규칙 검산 사본

`Model/f1_model.py` 의 `compute_e1_e2` · `risk_level` 사본이다. 단일 출처는 원본이고
이쪽은 검산용이다. **직접 import 로 교체하지 않은 이유**는 동작 중인 파이프라인의
실행 결합을 늘리지 않으려는 것이고, 대신 드리프트를 상시 검사로 잡는다.

### `../F1/synth/test_rule_ref_equivalence.py` · **신규**

`rule_ref` ↔ `f1_model` / `dto5` 등가성 상시 검사.
난수 5만 건 · 결측 경로 · 등급 경계 2,201점에서 **불일치 0건**.
`Model/f1_model.py` 나 `Model/dto5.py` 의 공식·상수를 바꾸면 이 테스트가 알려준다.

### `../F1/synth/sessions/test_persona_fallback.py` · **신규**

표본 CSV 가 없을 때 페르소나 샘플러 폴백 동작을 고정했다.

---

## 6. 연결 · 문서

### `export_dashboard_trainset.py` — 대시보드 리더용 산출물

```
out/all_sessions.csv       통합 세션 신호
out/all_windows_w1.csv     분 단위(window_size=1) 규칙 오라클 정답
```

**정본은 `out_bukhan/` 이다.** `build_anchor_sets.py` 가 만드는 정본 세트에는
창 전체가 실린 `train_ready.csv` 가 들어가고, 대시보드 리더는 `out_bukhan` 을
먼저 찾은 뒤 없을 때만 `out` 으로 내려간다. 자동 재생성은 `out/` 에만 쓰므로
정본 세대가 자동 생성에 덮이지 않는다.

| 폴더 | 만드는 것 | 들어가는 파일 |
|---|---|---|
| `out_bukhan/` | `build_anchor_sets.py` | `all_sessions.csv` · `train_ready.csv` · `dataset_manifest.json` |
| `out/` | 대시보드 자동 재생성 | `all_sessions.csv` · `all_windows_w1.csv` |

대시보드는 분 단위 라벨만 쓰므로 `export_dashboard_trainset.py` 는 `window_size=1`
만 내보내 파일 크기를 줄인다. `train_ready.csv` 는 창이 섞여 있으나 리더가
`window_size == 1` 만 남기므로 분 단위 라벨로 쓰는 데 문제 없다.
`_attachable_specs()` 가 **세션 CSV 헤더에서 부착 가능한 스펙을 자동 선별**하고,
신호를 방출하지 않는 시나리오는 사유를 출력하며 건너뛴다.
→ 신호만 방출되면 A5·E2 도 자동 포함된다.

### `docs/`

| 문서 | 대상 | 생성물 |
|---|---|---|
| **`SPEC_9scenarios.md`** | **9종 통합 스펙** — 규격 · 실효 컷오프 · 등급 계단 · 신호 사전 | ✅ `gen_spec.py` |
| **`HANDOFF.md`** | **Model·Dashboard 인계** — 무엇을 믿고 쓸지 · 컬럼 함정 · 빨간 선 | |
| **`VALIDATION.md`** | **검증 보장 범위** — 무엇을 보장하고 **무엇을 안 하는지** | |
| **`ANCHOR_LEDGER.md`** | **정박점 대장** — 9종 축별 등급 · 근거 · 교체 지점 · 조달 계획 | |
| **`DECISIONS.md`** | **결정 이력** — 채택·기각 사유 · 시행착오 전량 · 열린 안건 | |
| `feature_dictionary.csv` | 신호 40종 × 사용 시나리오 × 집계 (기계 판독) | ✅ `gen_spec.py` |
| **`INTERFACE_CONTRACT.md`** | **Role B 인계 계약** — 컬럼 규약 · 쓰면 안 되는 것 (`test_handoff_is_current.py` 감시 대상) | |
| **`REFERENCES.md`** | **외부 자료 등재** — 자료명 · 기관 · URL · 이용조건 · 파일 해시 | ✅ 출처 레지스트리 |
| `manifest_기준_정본.json` · `repro_*.json` | 재현 기준선 (정박점 md5, 라벨 분포) | ✅ `dataset_manifest.py` |
| `gen_spec.py` | 위 생성물의 생성기. `--check` 로 드리프트 판정 | |
| ~~`SPEC_and_open_decisions.md`~~ | **대체됨** (5종·139컬럼에서 굳음) — 5종 시점 회의 안건 이력으로만 | |
| `WORK_REPORT.md` | 5종 시점 판단 근거 · 시행착오 전 과정 | |

> **생성물 표시가 있는 문서는 직접 고치지 마세요.** `python docs/gen_spec.py` 로
> 갱신하고, 검증 `[12]` 가 코드와의 일치를 강제한다. 손으로 쓴 통합 스펙이 5종·139컬럼에서
> 굳은 채 9종·203컬럼 시점까지 남아 있던 사고가 있었고, 그 재발 방지 장치다.

---

# 빠른 시작

```bash
cd Input/scenario_pipeline

# 0-a) 정박점 세트를 한 번에 (권장)
python build_anchor_sets.py --only bukhan --skip-train
#   ⚠️ --skip-train 을 빼면 학습셋이 새로 생성되어 인계본을 덮는다.
#      인계받은 train_ready.csv 를 쓰는 중이면 반드시 붙인다.

# 0-b) 개별 실행 (없으면 PLACEHOLDER 폴백 — 조용히 다른 값이 나온다)
python accident_cluster.py        # A5 사고 클러스터
python build_hazard_poi.py        # A1 위험 POI (청계산 POI 539행 → 43점)
# 기상 정박점(E2 하단)은 별도 계층 — Input/anchors 에서 돌린다
#   cd ../anchors && python extract_anchor.py --source weather

# 1) 합성 세션 (seed 고정)
python scenario_synth.py --sessions 484 --out out/all_sessions.csv

# 2) 학습셋 — 학습에는 READY 만
python -c "
from scenario_spec import READY
import window_features_generic as e
n, d = e.build_windows_to_csv('out/all_sessions.csv','out/train_ready.csv',
                              specs=tuple(READY.values()))
print(n, {k: dict(v) for k, v in d.items()})"

# 2-b) 대시보드 관찰용
python export_dashboard_trainset.py --sessions 484

# 3) 검증
python test_scenario_specs.py out/all_sessions.csv
```

---

# 저장소에 없는 파일 — 클론 후 재생성

데이터셋은 **seed 고정이라 코드로 재현되므로** 커밋에서 제외한다.
클론했을 때 아래가 없는 것이 정상이다.

| 없는 것 | 재생성 |
|---|---|
| `out/` 전체 (`all_sessions.csv` · `all_windows_w1.csv` · `train_*.csv`) | `scenario_synth.py` → `export_dashboard_trainset.py` |
| `data/accident_cluster_anchor.json` | `python accident_cluster.py` ← **A5 전에 필수** |
| `data/hazard_poi.json` · `_meta.json` | `python build_hazard_poi.py` ← **A1 전에 필수** |
| `data/accident_points.json` · `hazard_poi.json` · `trail_network.json` · `age_risk_table.json` | 원본 재배포 방지로 각자 로컬 보관 |
| `../F1/data_raw/dist_samples_*.csv` | 부트스트랩용 원본값(국건영 10MB). 요약표 `dist_summary_*.csv` 는 커밋됨 |
| `*.tif` (`slope_sudogwon.tif`) | `python ../A1/research/compute_dem_slope.py` |
| `.env` | `.env.example` 복사 후 각자 채운다 |

> ⚠️ **`accident_cluster_anchor.json` 이 없으면 A5 가 PLACEHOLDER 로 폴백하고
> 등급 분포가 붕괴한다** (정상 99.23% / 주의 0.00% / 위험 0.00%).
> 테스트가 xfail 사유로 표시해 주지만, 처음 클론했을 때 "A5 규칙이 잘못됐나"로
> 오해하기 쉬운 지점이다.
> 이 파일은 원본이 아니라 **파생 집계**이므로 커밋 대상 전환을 검토 중이다.

생성 시 콘솔에 `!!` 표시가 뜨는 항목이 대체값이다. 전부 `OK` 가 될 때까지 잠정본이다.

## 7월에 제거한 파일

| 제거분 | 시점 | 사유 |
|---|---|---|
| `Input/F1/outputs/` 3종<br>(`fatigue_minute_features.csv` · `dto5_sequence.json` · `validation_report.json`) | 7/21 | 학습셋 중심 전환. 현재 정본은 `scenario_pipeline/out/` |
| `synth_sessions.csv` · `window_dataset.csv` | 7/22 | 대용량 → gitignore 전환 |

구 F1 체인(`../F1/synth/sessions/`)은 **정본에서 해제된 상태**다. 세션 생성은
`scenario_pipeline` 쪽을 쓴다. 되살리면 F1 md5 무효화와 class weight 재산출을
강제하므로 진단 메시지만 부착해 두었다.

> `synth_sessions.csv`(46MB) 와 `window_dataset_sample.csv`(28MB) 가
> `dashboard` 브랜치에는 아직 남아 있다(2026-08-28 확인). `input` 기준 정본은
> 위 재생성 경로이고, 대시보드도 이 두 파일을 읽지 않는다.

---

# 학습셋 규격

```
신호 40종 (dynamic 26 × 5집계 = 130 + context 14 × last = 14)
검증 실측 출력 →  총 205 컬럼 = X 154 + y 51     (부착 9종, 14차 정본)

X 154 = 집계 130 + context 14 + 식별자 10
        (window_id, session_id, persona_name, age, situation,
         window_size, start_min, user_lat, user_lon, label_disagreement_flag)

모델 입력 149 = 집계 130 + context 14 + window_size 원핫 5
        (식별자와 좌표는 학습에서 제외. 원핫은 학습 단계에서 window_size 로 파생)
```

컬럼 수는 문서 값이 아니라 `test_scenario_specs.py` 의 **컬럼 감사 출력**을 정본으로 본다.

## 위험 방향 주의 (중요)

F1 은 모든 신호가 "클수록 위험"이지만 다른 시나리오는 아니다.
**아래 신호는 `__min` 컬럼이 위험 신호다.**

| 신호 | 시나리오 |
|---|---|
| `dist_to_hazard_m` | A1 |
| `dist_to_sighting_m` | A2 |
| `dist_to_accident_cluster_m` | A5 |
| `sunset_margin_min` | F3 |
| `min_to_sunset` | F3 (context) |
| `spo2_min_pct` | F1 · F4 · F2 |

방향을 반영하지 않으면 부호가 뒤집힌 학습이 된다. 전체 목록은 `docs/feature_dictionary.csv`.

## 컬럼 이름 충돌 주의

DTO-5 의 `e1_biometric` 은 **F1 의 생체 점수**이고 `E1` 은 시나리오 ID다.
따라서 E1 점수는 `y_e1` 이 아니라 `y_er1` / `y_er2` 를 쓴다.
같은 이유로 F2·E2 도 `y_e2`(F1 소유)를 피했다.

| 시나리오 | 점수 컬럼 |
|---|---|
| F1 | `y_e1` · `y_e2` |
| E1 | `y_er1` · `y_er2` |
| F2 | `y_f2_risk` · `y_f2_combined` |
| F3 | `y_f3` |
| E2 | `y_ee1` · `y_ee2` · `y_ee_joint` · `y_ee_gate` |

9종 50컬럼 전수 중복 검사 통과(중복 0건).

## `descent_warning` 은 F3·E2 공용 필드

| level | 의미 | reason |
|---|---|---|
| 0 | 정상 | — |
| 1 | 기상 주의 / 하산 준비 | — |
| 2 | 하산 권고 / 지금 하산 | 기상급변 (E2 유래 시) |
| 3 | E-Call 발동 / 즉시 하산 | 기상급변 (E2 유래 시) |

`DESCENT_REASON_PRIORITY_LEVEL = 2` 부터 reason 이 붙는다. 대시보드 직렬화 확인 필요.

---

# 새 시나리오 추가하는 방법

`scenario_spec.py` 에 `ScenarioSpec` 하나를 추가한다. **엔진은 건드리지 않는다.**

```python
NEW = ScenarioSpec(
    id="F2",
    score_fn=_f2_scores,
    score_output_cols=["y_f2_risk", "y_f2_combined"],   # ⚠️ 기존과 겹치지 않게
    rep_fn=lambda ws: np.maximum(ws["y_f2_risk"], ws["y_f2_combined"]),
    grades=[("y_f2_level", _f2_level)],
    required_dynamic=[...],
    required_context=[...],
    override_fn=_f2_override,      # 규격 하드 룰 (선택)
    rep_col="y_f2_rep",
)
REGISTRY["F2"] = NEW
```

## 체크리스트 — 전부 실제로 사고가 났던 항목이다

1. **점수 도달 가능 범위를 먼저 계산.** 컷오프는 점수 분포에 종속적이다.
   F1 컷오프를 그대로 이식하면 등급이 아래로 눌린다(A1·F2 에서 발생).
2. **시간 조건은 규칙이 아니라 신호로.** 지속·경과를 상류에서 계산해 신호로 넣으면
   상태기계 없이 분단위 오라클에서 표현된다(E1 → F3 → E2 로 계승).
3. **수용 시나리오를 테스트에 먼저 쓸 것.** 나중에 쓰면 이미 만들어진 동작을
   정당화하는 테스트가 된다.
4. **하드 룰이 어떤 중간 등급을 삼키는지 확인.** 하드룰이 컷보다 먼저 걸리면 그 사이
   등급이 도달 불가가 된다(8차 F3 level 1).
5. **하드룰이 `__min`/`__max` 를 참조하면 그 신호는 `required_dynamic` 이어야 한다.**
   `context` 로 분류하면 `__last` 로만 집계돼 **하드룰이 조용히 무동작한다**(8차 F3).
6. **단일 축 단독으로 상위 등급에 도달하지 못하게.** 불변식을 테스트로 고정한다.
   "복합"을 주장하려면 축 하나를 빼면 상위 등급이 소멸해야 한다(F2 절제 실험).
   구조로 막을 수 있으면 더 좋다(E2 곱 게이트).
7. **아키타입에 독립 rng 스트림을 줄 것.** 공유 rng 는 이후 모든 신호를 밀어낸다
   (9차 A5 → F3 분포 붕괴). 다중 시드로 확인한다.