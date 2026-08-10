# scenario_pipeline — 시나리오 정답 규칙 · 학습셋 생성

Role A (Input → Feature) 산출물. DTO-1 입력을 받아 시나리오별 정답(y)이 붙은
window 학습셋을 만든다. 시나리오가 늘어도 **엔진은 수정하지 않고 스펙만 추가**하는 구조.

현재 탑재: **F1 · A1 · F4 · A2 · E1** (5종)

---

## 빠른 시작

```bash
cd scenario_pipeline

# 1) 합성 세션 생성 (5개 시나리오 신호 전부, seed 고정)
python scenario_synth.py --sessions 600 --out out/all_sessions.csv

# 2) 학습셋 생성 — 원하는 시나리오만 골라도 됨
python -c "
from scenario_spec import READY
import window_features_generic as e
n, d = e.build_windows_to_csv('out/all_sessions.csv','out/train.csv',
                              specs=tuple(READY.values()))
print(n, {k: dict(v) for k, v in d.items()})"

# 3) 검증 (19항목)
python test_scenario_specs.py
```

---

## 학습에 쓸 수 있는 시나리오

```python
from scenario_spec import REGISTRY, READY, STRUCTURAL_ONLY

READY            # F1 · A1 · F4  — 정박점 확보, 학습 투입 가능
STRUCTURAL_ONLY  # A2 · E1       — 정박점 미확보, 구조 검증용
REGISTRY         # 전체 5종
```

**모델 학습에는 `READY`만 쓸 것.** `A2`·`E1`은 규칙과 구조는 완성됐지만
정박점(실측 근거)이 없어 라벨 신뢰도가 없다.

| 시나리오 | 미확보 정박점 |
|---|---|
| A2 | 야생동물 출몰 데이터 · 동물 위험등급(safe_db 부재) |
| E1 | 낙상 실측(공개 3종 상업 라이선스 제외) · 앱 응답 로그(iNavi 필수) |

---

## 파일 구조

| 파일 | 역할 |
|---|---|
| `window_features_generic.py` | 범용 엔진. 스펙 순회 · 신호 합집합 · 하드룰 훅. **시나리오 추가 시 수정 불필요** |
| `scenario_spec.py` | 5개 시나리오 스펙 + `REGISTRY`/`READY`/`STRUCTURAL_ONLY` |
| `rule_ref.py` | F1 규칙 검산 사본 (단일 출처는 `Model/f1_model.py`) |
| `a1_params.py` `f4_params.py` `a2_params.py` `e1_params.py` | 시나리오별 상수 단일 출처 |
| `geo_engine.py` | Haversine · bearing · 경사 · 등산로 수직거리 · 사고밀도 · 연령가중 |
| `scenario_synth.py` | 5종 통합 세션 합성 |
| `a1_session_synth.py` | A1 단독 세션 합성 |
| `test_scenario_specs.py` | 검증 19항목 (실질적 사양서) |
| `data/` | 실측 정박점 파일 위치 (아래 참조) |
| `docs/` | 규격 문서 · 작업 보고 · 피처 사전 |

---

## 상수는 `*_params.py`에서만 고친다

각 파일에 `[CONFIRMED]` / `[PENDING]` 표기가 있다.
`[PENDING]`은 회의 확정 대기 항목이며, 확정 전까지 학습셋은 잠정본이다.

**A1은 프로필 스위치가 있다.** 회의록 원안과 타임라인 보정안을 모두 재현할 수 있다.

```python
import a1_params as AP
AP.use_profile("meeting_verbatim")      # 회의록 값 그대로
AP.use_profile("timeline_calibrated")   # 타임라인 재현 보정 (기본값)
```

배경은 `a1_params.py` 최상단 주석과 `docs/SPEC_and_open_decisions.md` 참조.

---

## `data/` — 실측 정박점

아래 파일을 넣으면 자동으로 실측을 쓴다. 없으면 문서화된 대체값으로 생성하고,
그 사실을 `out/*_meta.json`의 `anchor_origin`에 기록한다.

| 파일 | 내용 | 현재 |
|---|---|---|
| `hazard_poi.json` | 위험 POI 좌표·유형(cliff/rockfall) | 미확보 (청계산 CATE_CD 재검증 대기) |
| `trail_network.json` | GIS 세그먼트 좌표 | 미확보 |
| `accident_points.json` | 사고 좌표 | 미확보 (33,053행 로딩 대기) |
| `age_risk_table.json` | 연령대별 실족·추락 비율 | 미확보 |

생성 시 콘솔에 `!!` 표시가 뜨는 항목이 대체값이다. 전부 `OK`가 될 때까지 잠정본이다.

DEM 고도는 `a1_session_synth.altitude_field()` 한 함수에 격리돼 있어,
Copernicus DEM을 붙일 때 그 함수만 교체하면 된다.

---

## 학습셋 규격

```
신호 28종 (dynamic 19 × 5집계 + context 9 × last) → X 104 컬럼
y 27 컬럼 (점수 11 + 대표 4 + 등급/라벨 10 + y_outcome + label_disagreement_flag)
메타 7 컬럼
총 139 컬럼
```

### 위험 방향 주의 (중요)

F1은 모든 신호가 "클수록 위험"이지만 다른 시나리오는 아니다.
**아래 세 신호는 `__min` 컬럼이 위험 신호다.**

- `dist_to_hazard_m` (A1)
- `dist_to_sighting_m` (A2)
- `spo2_min_pct` (F1·F4)

피처 선택 시 방향을 반영하지 않으면 부호가 뒤집힌 학습이 된다.
전체 목록은 `docs/feature_dictionary.csv`.

### 컬럼 이름 충돌 주의

DTO-5의 `e1_biometric`은 **F1의 생체 점수**이고 `E1`은 시나리오 ID다.
따라서 E1 점수는 `y_e1`이 아니라 **`y_er1`/`y_er2`**를 쓴다.
같은 이유로 **F2·E2를 추가할 때 `y_e2`(F1 소유)를 피해야 한다.**

---

## 새 시나리오 추가하는 방법

`scenario_spec.py`에 `ScenarioSpec` 하나를 추가한다. 엔진은 건드리지 않는다.

```python
NEW = ScenarioSpec(
    id="F2",
    score_fn=_f2_scores,                    # 분단위 점수 (dict of np.array)
    score_output_cols=["y_f2_a", "y_f2_b"],  # ⚠️ 기존 y 컬럼과 겹치지 않게
    rep_fn=lambda ws: np.maximum(ws["y_f2_a"], ws["y_f2_b"]),
    grades=[("y_f2_level", _f2_level)],
    required_dynamic=[...],                  # 이 시나리오가 요구하는 신호
    required_context=[...],
    override_fn=_f2_override,                # 규격 하드 룰 (선택)
    rep_col="y_f2_rep",                      # 대표값 출력 (선택)
)
REGISTRY["F2"] = NEW
```

체크리스트:

1. **점수 도달 가능 범위를 먼저 계산** — 컷오프는 점수 분포에 종속적이다.
   F1 컷오프를 그대로 쓰면 등급이 아래로 눌릴 수 있다(A1에서 실제로 발생).
2. **시간 조건은 규칙이 아니라 신호로** — 지속·경과 시간을 상류에서 계산해
   신호로 넣으면 분단위 오라클 안에서 그대로 표현된다.
3. **수용 시나리오를 `test_scenario_specs.py`에 먼저 쓸 것** — 나중에 쓰면
   이미 만들어진 동작을 정당화하는 테스트가 된다.
4. **하드 룰이 어떤 중간 등급을 삼키는지 확인** — A1 level 3, E1 level 1이
   하드 룰 때문에 거의 발생하지 않는다.

---

## 커밋하지 않는 것

`out/` 전체와 생성 CSV는 커밋하지 않는다. **seed가 고정돼 있어 생성기로 언제든
같은 데이터를 재현할 수 있으므로 대용량 파일을 저장소에 넣을 이유가 없다.**

```gitignore
scenario_pipeline/out/
*_sessions.csv
*_windows.csv
deid_map.csv
data/*.json
!data/.gitkeep
```

`data/*.json`을 제외한 이유: 사고 좌표·POI는 원본 데이터 재배포에 해당할 수 있어
저장소에 올리지 않고 각자 로컬에 둔다.

---

## 문서

| 문서 | 대상 |
|---|---|
| `docs/SPEC_and_open_decisions.md` | 회의 배포용. 규격 · 확정 대기 항목 |
| `docs/WORK_REPORT.md` | 판단 근거 · 시행착오 · 인사이트 전 과정 |
| `docs/feature_dictionary.csv` | 신호 28종 × 사용 시나리오 × 집계 (기계 판독) |
