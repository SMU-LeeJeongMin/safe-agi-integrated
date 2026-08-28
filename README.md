# 산행안전 AI 통합 레포

`Input → Model → Dashboard` 흐름을 한 레포에 정리한 통합본

## 폴더 구조

```
safe-agi-integrated/
├── Input/                      # 원천 데이터 → feature/라벨 산출물
│   ├── scenario_pipeline/      # 9종 시나리오 통합 생성기 (현재 주 경로)
│   │   ├── scenario_spec.py    #   시나리오 레지스트리 (점수 공식, 등급, 하드룰)
│   │   ├── grade_labels.py     #   출력 라벨 문자열 정본
│   │   ├── <sid>_params.py     #   시나리오별 상수 (컷오프, 가중치, 하드룰 스위치)
│   │   ├── anchor_map.py       #   신호별 정박점 선언과 등급 게이트
│   │   ├── build_anchor_sets.py#   정박점 세트 생성 진입점 (청계산, 북한산 두 벌)
│   │   ├── dataset_manifest.py #   산출물 무결성 대장 (정박점 md5, 라벨 분포)
│   │   ├── data*/              #   정박점 파일 (POI, 사고, 지정로 등, 미커밋)
│   │   ├── out_bukhan/         #   통합 학습셋 정본 (미커밋)
│   │   ├── out/                #   자동 재생성 산출물 (미커밋)
│   │   └── docs/               #   HANDOFF, INTERFACE_CONTRACT, ANCHOR_LEDGER 등
│   ├── anchors/                # 외부 데이터 조달과 DB 조사 기록
│   ├── F1/                     # F1 전용 파이프라인 (원천 시계열 → 분 단위 피처)
│   │   ├── data_adapters/      #   워치, GPS, 기상, 사고, safe_db 어댑터
│   │   ├── features/           #   1분 리샘플, 보간, 20컬럼 스키마
│   │   ├── pipeline_api.py     #   session_id → 20컬럼 피처표 (대시보드 실시간 경로)
│   │   ├── synth/              #   구세대 전용 학습셋 (현재 화면 경로에서는 읽지 않음)
│   │   └── run_features.py
│   └── A1/ A2/ A5/ F2/ F3/ F4/ E1/ E2/    # 시나리오별 산출물 위치
├── Model/                      # 모델과 판정 규칙
│   ├── f1_model.py             #   F1 확정 공식 (e1, e2 계산)
│   ├── dto5.py                 #   DTO-5 builder
│   ├── personal_baseline.py    #   개인 기준선 적응 (shrinkage)
│   ├── engines/                #   엔진 계층
│   │   ├── __init__.py         #     ENGINE_REGISTRY (시나리오 → 엔진 클래스)
│   │   ├── rule_engine.py      #     규칙 엔진 (확정 공식, 폴백 겸용)
│   │   ├── dnn_engine.py       #     학습 엔진 (F1은 규칙 게이트 하이브리드)
│   │   ├── artifacts/          #     14차 정본 학습 산출물 6종
│   │   └── artifacts_pre14/    #     구본 보존 (되돌릴 때만 씀)
│   ├── training/               #   학습, 평가, Optuna 기록, 리포트 7종
│   └── maml/                   #   FOMAML 개인화 프로토타입
├── Dashboard/                  # Streamlit 대시보드
│   ├── main.py                 #   진입점
│   ├── core/                   #   데이터 적재, 규칙 오라클 접근, 엔진 다리, DB 소스
│   ├── scenarios/              #   시나리오 9종 화면 (a1 … e2, 패널 7종)
│   ├── dto6/                   #   산행 전 코스 추천 화면 (패널 6종)
│   ├── monitor/                #   실시간 모니터링 화면
│   ├── components/             #   공용 레이아웃과 패널 부품
│   ├── tools/                  #   참조표 생성과 환경 점검 스크립트
│   └── assets/                 #   코스, 등산로, POI 참조표, 이미지
├── tests/                      # 서빙 스모크 (smoke_dnn_serving.py 등)
├── requirements.txt
└── README.md
```

## 실행 방법

```bash
pip install -r requirements.txt
streamlit run Dashboard/main.py
```

`requirements.txt`는 버전을 고정한다. streamlit 버전이 다르면 같은 레이어 JSON에서도 지도 마커 처리가 달라져 PC마다 화면이 어긋난다. 환경 대조는 아래로 확인한다.

```bash
python Dashboard/tools/env_check.py
```

safe_db를 조회하는 스크립트(정박점 생성, DB 세션 조회, 실시간 모니터링)를 쓸 때는 저장소 루트에 `.env`가 필요하다. 접속 정보는 코드에 두지 않는다.

```
SAFE_DB_HOST=...
SAFE_DB_PORT=5432
SAFE_DB_NAME=safe_db
SAFE_DB_USER=...
SAFE_DB_PASSWORD=...
```

## 데이터 경로

대시보드는 세 갈래에서 읽는다.

| 화면 | 읽는 곳 | 만드는 것 |
|---|---|---|
| 시나리오 9종 | `Input/scenario_pipeline/out_bukhan/` 우선, 없으면 `out/` | 부재 또는 낡으면 대시보드가 1회 자동 생성 (`out/`에만 씀) |
| DTO-6 코스 추천 | `Dashboard/assets/courses/` | `Dashboard/tools/build_course_ref.py` |
| 실시간 모니터링 | 위 학습셋(시연 모드) 또는 safe_db 실세션(실시간 모드) | — |

탐색 순서가 `out_bukhan` 먼저인 것에는 이유가 있다. 정본 학습셋은 `out_bukhan/`에 배치하고 자동 재생성은 `out/`에만 쓰므로, 자동 생성이 발동해도 시연 데이터 세대가 흔들리지 않는다. (`Dashboard/core/trainset.py`의 `PIPELINE_OUT_CANDIDATES`)

**F1도 통합 학습셋을 읽는다.** `Input/F1/synth/`는 구세대 전용 학습셋이고 지금 화면 경로에서는 읽지 않는다. 전용 학습셋에는 위치 좌표가 없어 코스 지도 패널이 빈 채로 남았기 때문이며, 되돌리려면 `Dashboard/core/trainset.py`의 `PREFER_PIPELINE_SCENARIOS`를 비우면 된다.

통합 학습셋은 `.gitignore` 대상이라 clone 직후에는 없다. 시나리오 화면에 처음 들어가면 `Input/scenario_pipeline/export_dashboard_trainset.py`가 자동으로 1회 실행된다. seed가 고정되어 있어 같은 정박점 환경이면 결과가 같다.

정박점 파일(`Input/scenario_pipeline/data*/`)도 미커밋이다. 없으면 생성값으로 폴백한다(아래 정박점 준비 절 참조). **정박점이 다른 환경끼리는 행 수와 등급 분포를 직접 비교하면 안 된다.**

## 모델 엔진

시나리오별 판정은 `Model/engines`의 엔진이 담당하고, 대시보드는 `Dashboard/core/engine_bridge.py`를 거쳐 호출한다. 지금 DTO-5의 위험도는 규칙 오라클이 아니라 **학습 엔진의 실추론**이 낸다.

| 시나리오 | 엔진 |
|---|---|
| F1 | 학습 엔진 (규칙 e1 ≥ 0.85 게이트를 이중 안전장치로 병행) |
| A1, F2, F4, A5 | 학습 엔진 |
| F3 | 규칙 엔진 고정 (아래 사유) |
| A2, E1, E2 | 규칙 엔진 (전용 엔진 수급 시 교체) |

모드 전환 스위치는 세 단계이고 아래로 갈수록 우선한다.

| 스위치 | 기본값 | 하는 일 |
|---|---|---|
| `SAFE_ENGINE_MODE` | `dnn` | 전역 모드. `rule`로 두면 전체가 검증된 규칙 체제로 복귀 |
| `SCENARIO_ENGINE_MODE` | `{"F3": "rule"}` | 시나리오 단위 오버라이드 (코드 상수) |
| `SAFE_ENGINE_MODE_{SID}` | 없음 | 시연 중 개별 전환용 환경변수 (예: `SAFE_ENGINE_MODE_F3=dnn`) |

F3가 규칙으로 고정된 이유는 회귀 헤드가 고위험 구간에서 붕괴하기 때문이다(14차 실측에서 실제 평균 0.613인 세션을 0.111로 과소예측). 데이터 보강 후 전환 예정이다.

분 단위 추론이 실패하면 그 분만 규칙 값을 유지하고 DTO-5의 `source`에 `rule_fallback`을 남긴다. `source` 값으로 어느 경로가 낸 판정인지 사후에 구분할 수 있다(`dnn_v1`, `rule_fallback`, `rule_oracle_db`).

서빙 검증은 아래로 돌린다.

```bash
python tests/smoke_dnn_serving.py
```

## 정박점 준비 (선택)

**정박점 파일이 없어도 대시보드는 동작한다.** 파이프라인이 생성값으로 폴백하고 그 사실을 산출물의 `dataset_manifest.json`에 기록한다. 클론 직후 상태로 확인한 결과 학습셋이 정상 생성되고 등급 분포도 정상 범위였다. 즉 아래 스크립트는 실행 필수가 아니라, **돌리면 해당 신호가 생성값에서 실측으로 올라가는** 성격이다.

학습셋 생성(`export_dashboard_trainset.py`, `scenario_synth.py`)은 손으로 돌리지 않는다. 대시보드가 시나리오 화면 첫 진입에서 1회 자동 실행한다.

| 스크립트 | 올라가는 정박점 | 필요한 재료 | 클론 직후 실행 가능 |
|---|---|---|---|
| `build_hazard_poi.py` | 위험 POI (A1) | `Input/F1/data_raw/poi_1961.shp` | 가능 (커밋됨) |
| `accident_cluster.py` | 사고 클러스터 (A5) | 사고 통계 CSV | 불가 (원자료 미커밋) |
| `build_accident_points.py` | 사고 실좌표 (A1 밀도) | 위 사고 CSV | 불가 (같은 재료) |
| `build_anchor_poi_db.py` | 위험 POI, 야생동물 (A1, A2) | safe_db 접속 | DB 환경에서만 |
| `build_trailhead_poi.py` | 들머리 기준점 (F3 하산거리) | safe_db 접속 | DB 환경에서만 |
| `build_shelter_poi.py` | 쉼터 (F1 최근접 쉼터) | safe_db 접속 | DB 환경에서만 |
| `build_trail_gpx.py` | 실측 지정로와 고도 | 공개 GPX 파일 (data.go.kr 별도 수급) | 재료 확보 후 |
| `build_trail_network.py` | 실측 지정로 (F3, A5) | 위 GPX 적재분 + `trailhead_poi.json` | 재료 확보 후 |
| `build_relief_wave.py` | 능선 기복 파장 | `trail_network.json` | 지정로 생성 후 |

실행 순서에 규칙이 있다. **들머리, 지정로, 능선 파장 순서를 지킨다.** `build_trail_network.py`는 같은 폴더에 `trailhead_poi.json`이 있을 때만 잔여 하산거리의 기준점을 실측 들머리로 잡고, `build_relief_wave.py`는 `trail_network.json`을 재료로 쓴다. 순서를 바꾸면 조용히 대리값으로 떨어진다.

개별 실행 대신 세트 생성 진입점을 쓸 수도 있다.

```bash
cd Input/scenario_pipeline
python build_anchor_sets.py --only bukhan --skip-train
```

`--skip-train`은 정박점만 만들고 학습셋 생성을 건너뛴다. 인계받은 학습셋을 쓰는 중이라면 이 옵션이 필요하다. 빼면 학습셋이 새로 생성되어 인계본을 덮는다.

정박점을 새로 만들거나 교체한 뒤에는 학습셋을 다시 만들어야 한다. 대시보드가 파이프라인 코드와 정박점 파일의 수정 시각을 산출물과 대조해 낡았으면 자동으로 재생성하므로, 보통은 streamlit을 재시작하는 것으로 충분하다.

## 브랜치 현황

| 브랜치 | 상태 |
|---|---|
| `main` | 2026-07-15 이후 갱신 없음. `dashboard`보다 171커밋 뒤 |
| `dashboard` | 통합 작업분. `input`, `feat/model-engine-v1`, `feat/dnn-serving-0826`을 머지해 들고 있음 |
| `input` | Input 파이프라인 작업분 |
| `feat/model-engine-v1` | 모델 엔진화와 DNN 학습분. `dashboard`에 머지 완료 |
| `feat/dnn-serving-0826` | DTO-5를 DNN 실추론으로 전환. `dashboard`에 머지 완료 |
| `feat/dto5-v2`, `feat/heat-fatigue`, `feat/maml` | 과거 작업분 |

작업은 브랜치를 나눠 진행하고 Pull Request로 합친다. `main`을 실행 가능한 상태로 되돌리려면 브랜치를 정리해 병합하는 작업이 별도로 필요하다.

## 주의 사항

1. **점수 공식과 상수는 `Input/scenario_pipeline`이 단일 출처다.** 대시보드는 그 모듈을 직접 import해 화면 설명과 What-If 재계산에 쓴다. 상수나 라벨 문자열을 복사하면 한쪽만 낡는다.
2. **AI 모델 코드는 루트의 `Model/`에 둔다.** `Dashboard/model/`을 만들지 않는다.
3. 시나리오를 추가할 때는 `scenario_spec.py`에 스펙을 넣는다. 대시보드의 부착 판정은 산출된 라벨 컬럼에서 유도하므로 화면 쪽 목록을 손으로 고치지 않아도 인지된다.
4. 하드룰 스위치와 축 개인화처럼 라벨을 바꾸는 변경은 기본값을 꺼 둔 채 안건으로 올린다. 켤 때는 Input과 대시보드의 재현 판정을 함께 맞춘다.
5. **결측을 위험으로 환산하지 않는다.** 값이 비어 있는 것은 판정 근거의 부재이지 위험의 근거가 아니다. 실 DB 세션에서 심박 축이 빈 분은 판정 대상에서 제외한다.
6. **파일 하나를 통째로 덮어쓸 때는 원격이 앞서 있는지 먼저 본다.** 머지 이후 옛 기준 파일을 덮어 DNN 서빙 코드가 조용히 사라진 적이 있다.
7. InferenceResult는 현재 화면 세션에서 비교하고 CSV로 내려받는다. DB 저장은 서버 REST API 연결 후로 미뤄져 있다.