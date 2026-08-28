# Model

판정 규칙과 학습 모델, 그리고 둘을 같은 자리에 꽂아 쓰는 엔진 계층.

`Input`이 만든 학습셋을 받아 학습하고, `Dashboard`가 이 폴더의 엔진을 호출해 DTO-5를 만든다.
시나리오 9종은 각각 독립 엔진 슬롯을 갖고, 판이 바뀌면 슬롯의 엔진 파일만 교체한다.

## 폴더 구조

```
Model/
├── f1_model.py            # F1 확정 공식 (e1, e2 산출과 피로 상태 판정)
├── dto5.py                # DTO-5 builder (규격 v1.5)
├── personal_baseline.py   # 개인 기준선 적응 (shrinkage)
├── engines/               # 엔진 계층 — 시나리오별 판정 부품
│   ├── __init__.py        #   ENGINE_REGISTRY (시나리오 → 엔진 클래스)
│   ├── base.py            #   BaseRiskEngine 인터페이스
│   ├── rule_engine.py     #   규칙 엔진 (확정 공식 그대로, 폴백 겸용)
│   ├── dnn_engine.py      #   학습 엔진 (DNN v1, F1은 규칙 게이트 하이브리드)
│   ├── artifacts/         #   14차 정본 학습 산출물 (6종 × .pt, feature_columns.json, scaler.joblib)
│   └── artifacts_pre14/   #   구본 보존 (되돌릴 때 쓰는 것이지 읽는 것이 아님)
├── training/              # 학습과 평가
│   ├── dataset.py         #   SCENARIO_LABELS — 시나리오별 라벨 컬럼 단일 출처
│   ├── mlp.py             #   MultiHeadMLP 정의
│   ├── retrain_bukhan14.py#   14차 정본 일괄 재학습 진입점
│   ├── train_f1.py        #   F1 단독 학습
│   ├── tune_f1.py         #   Optuna 탐색
│   ├── evaluate.py        #   시나리오별 평가 리포트 생성
│   ├── rule_vs_dnn.py     #   규칙 대 DNN 비교 리포트 생성
│   ├── check_engines.py   #   엔진 적재 점검
│   ├── make_train_ready.py#   학습셋 준비 보조
│   ├── optuna_study_*.csv #   탐색 기록 (6종)
│   └── report_*.md        #   평가 리포트 (6종 + rule_vs_dnn)
└── maml/                  # FOMAML 개인화 프로토타입 (본선 경로 아님)
```

## 규칙 공식 (`f1_model.py`)

F1 피로 판정의 확정 공식. 화면 설명과 What-If 재계산도 이 함수를 그대로 호출한다.

```
e1 = 0.5 × 심박 과부하 + 0.3 × SpO2 저하 + 0.2 × 개인 편차
e2 = 0.55 × e1 + 0.20 × 이동 저하 + 0.15 × 누적 + 0.10 × 환경
representative = max(e1, e2)
등급 컷 = 0.50 / 0.65 / 0.85   (정상 / 주의 / 경고 / 위험)
```

두 심박 축은 **기준점 위 초과분**만 잰다. 산행 중이라는 사실만으로 올라가는 몫을 위험 기여로
넣지 않기 위해서다. 축 기준점(`RATIO_HIKE_FLOOR`, `Z_BASE`, `Z_MAX`)의 정본은
`Input/scenario_pipeline/hr_axis.py`이며, 이 파일은 값만 복사해 둔다. 어긋나면
`Input/scenario_pipeline/test_f1_axis_consistency.py`가 실패한다.

`_clip()`은 결측(None, NaN)을 하한 0.0으로 되돌린다. 결측은 위험의 근거가 아니라
판정 근거의 부재이기 때문이다. 판정 자체를 보류할지는 호출부가 정한다
(`Dashboard/core/db_source.drop_unscorable_minutes`).

## 엔진 계층 (`engines/`)

`ENGINE_REGISTRY`가 시나리오와 엔진 종류를 잇는다.

| 시나리오 | rule | dnn |
|---|---|---|
| F1 | 있음 | 있음 (규칙 게이트 하이브리드) |
| A1, F2, F3, F4, A5 | — | 있음 |
| A2, E1, E2 | 있음 | — (전용 엔진 수급 시 교체) |

```python
from Model.engines import get_engine
engine = get_engine("F1", "dnn")
result = engine.predict(window_features)
# {"risk_level", "e1", "e2", "confidence", "engine", "rule_override"}
```

**F1 규칙 게이트**: DNN 판정과 별개로 규칙 e1을 계산해 0.85 이상이면 등급을 위험으로
끌어올리고 `rule_override` 플래그를 세운다. 14차에 정본에 위험 972건이 실려 DNN이 위험을
직접 예측하게 되었으므로, 이 게이트는 판정 수단이 아니라 이중 안전장치로 남는다.

## 모델 구조 (`training/mlp.py`)

`MultiHeadMLP` — 공유 trunk 하나에 헤드 두 종류.

```
입력 149종 → [Linear + ReLU + Dropout] × n_layers → ┬→ head_class : n_classes logits
                                                     └→ heads_reg  : Linear + Sigmoid (0~1), 타깃 수만큼
손실 = CrossEntropy(class weight) + SmoothL1
```

점수(회귀 헤드)와 등급(분류 헤드)의 **출처가 다르다.** 대부분 시나리오는 점수 임계로 등급을
매기지만, F2와 A1은 등급 사다리가 고유 컷오프와 하드룰로 되어 있어 임계 매핑에 구조적 상한이
있다. 그래서 이 둘은 분류 헤드 출력을 등급으로 쓴다.

## 학습 설정

- 데이터: `Input/scenario_pipeline/out_bukhan/train_ready.csv` (94,147 windows, 205컬럼)
- 피처 149종: dynamic 26 × 5집계 + context 14 × `__last` + `window_size` 원핫 5
  (`user_lat`, `user_lon`은 모델 입력에서 제외)
- 분할: 세션 단위 층화 70 / 15 / 15, seed 42 — 같은 산행이 학습과 시험에 함께 들어가지 않는다
- 클래스 가중치: 신본 분포로 재산출
- Optuna: 14차 재학습에서는 재탐색 없이 `optuna_study_*.csv`의 best를 고정
- 일반 CPU에서 재학습 가능

## 성능 (test set, 14차 정본)

**F1** — macro-F1 0.7787

| 클래스 | precision | recall | F1 | support |
|---|---|---|---|---|
| 정상 | 0.9883 | 0.9836 | 0.9860 | 10,683 |
| 주의 | 0.8704 | 0.8055 | 0.8367 | 2,093 |
| 경고 | 0.7612 | 0.7758 | 0.7685 | 1,200 |
| 위험 | 0.3651 | 0.9250 | 0.5236 | 120 |

위험 recall 0.9250 (120건 중 111건 탐지, 미탐 9건). 회귀는 y_e1 MAE 0.0445 상관 0.9780,
y_e2 MAE 0.0466 상관 0.9287.

**규칙 대 DNN 일치율** (`report_rule_vs_dnn.md`)

| 시나리오 | test 건수 | DNN 일치율 | 상향(과잉) | 하향(과소) |
|---|---|---|---|---|
| F4 | 14,161 | 95.69% | 442 | 168 |
| A1 | 14,164 | 94.17% | 620 | 206 |
| A5 | 14,076 | 93.91% | 798 | 59 |
| F2 | 14,475 | 92.55% | 763 | 315 |
| F3 | 14,139 | 90.76% | 1,118 | 189 |

라벨을 규칙 오라클이 만들었으므로 규칙 재현율은 정의상 상한(약 100%)이다. 위 일치율은 그
상한 대비 수치이며, DNN의 값어치는 재현율이 아니라 일반화와 연속 점수, 규칙 미정의 구간
보간에 있다. **하향(위험 과소평가)이 상향보다 위험한 방향**이므로 리포트에 따로 센다.

## 서빙 (대시보드 연결)

대시보드는 `Dashboard/core/engine_bridge.py`를 거쳐 이 폴더의 엔진을 호출한다.

| 스위치 | 기본값 | 하는 일 |
|---|---|---|
| `SAFE_ENGINE_MODE` | `dnn` | 전역 엔진 모드. `rule`로 두면 전체가 규칙 체제로 복귀 |
| `SCENARIO_ENGINE_MODE` | `{"F3": "rule"}` | 시나리오 단위 오버라이드 (코드 상수) |
| `SAFE_ENGINE_MODE_{SID}` | 없음 | 시연 중 개별 전환용 환경변수 (예: `SAFE_ENGINE_MODE_F3=dnn`) |

F3가 rule로 고정된 이유는 회귀 헤드가 고위험 구간에서 붕괴하기 때문이다
(14차 실측: 세션 391 실제 평균 0.613을 0.111로 과소예측). 데이터 보강 후 전환 예정.

분 단위 추론이 실패하면 그 분만 규칙 값을 유지하고 `source`에 `rule_fallback`을 남긴다.
DTO-5의 `source` 필드로 어느 경로가 낸 판정인지 사후 확인할 수 있다
(`dnn_v1` / `rule_fallback` / `rule_oracle_db`).

스모크 검증은 `tests/smoke_dnn_serving.py`. 6종 rule 대 dnn 비교와 롤백 스위치 동작을 함께 본다.

## 재학습 절차

```bash
# 1) 새 정본 무결성 확인 (Input 쪽 manifest 대조)
python Input/scenario_pipeline/dataset_manifest.py --verify

# 2) 6종 일괄 재학습
python Model/training/retrain_bukhan14.py

# 3) 리포트 재생성
python Model/training/evaluate.py
python Model/training/rule_vs_dnn.py

# 4) 엔진 적재 점검과 서빙 스모크
python Model/training/check_engines.py
python tests/smoke_dnn_serving.py
```

교체 대상은 `engines/artifacts/`의 파일뿐이며 시스템 코드는 건드리지 않는다.
구본은 `artifacts_pre14/`처럼 세대 이름을 붙여 남긴다.

## 주의 사항

1. **판정 상수는 복사하지 않는다.** 축 기준점과 컷오프의 정본은 `Input/scenario_pipeline`이다.
   이 폴더에 값이 복사된 곳(`f1_model.py` 축 상수)은 정합성 테스트가 지키고 있다.
2. **점수와 등급의 출처가 다를 수 있다.** F2와 A1은 등급을 분류 헤드에서 가져온다.
   점수만 보고 등급을 역산하면 어긋난다.
3. **결측을 위험으로 환산하지 않는다.** 값이 비어 있는 것은 판정 근거의 부재이지
   위험의 근거가 아니다.
4. **하향(위험 과소평가)을 상향과 같은 무게로 보지 않는다.** 평가 리포트가 두 방향을
   따로 세는 이유다.