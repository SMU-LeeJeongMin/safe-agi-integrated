# 산행안전 AI 통합 레포

`Input → Model → Dashboard` 흐름을 한 레포에 정리한 통합본

## 폴더 구조

```
safe-agi-hiking/
├── Input/                      # 원천 데이터 → feature/라벨 산출물
│   ├── scenario_pipeline/      # 9종 시나리오 통합 생성기 (현재 주 경로)
│   │   ├── scenario_spec.py    #   시나리오 레지스트리 (점수 공식, 등급, 하드룰)
│   │   ├── grade_labels.py     #   출력 라벨 문자열 정본
│   │   ├── <sid>_params.py     #   시나리오별 상수 (컷오프, 가중치, 하드룰 스위치)
│   │   ├── anchor_map.py       #   신호별 정박점 선언과 등급 게이트
│   │   ├── data/               #   정박점 파일 (POI, 사고, 지정로 등, 미커밋)
│   │   └── out/                #   통합 학습셋 산출물 (미커밋)
│   ├── anchors/                # 외부 데이터 조달과 DB 조사 기록
│   ├── F1/                     # F1 전용 파이프라인 (원천 시계열 → 분 단위 피처)
│   │   ├── data_adapters/
│   │   ├── features/
│   │   ├── synth/              #   F1 전용 학습셋 (세션과 윈도우)
│   │   ├── outputs/            #   run_features.py 산출물 (미커밋)
│   │   ├── run_features.py
│   │   └── export.py
│   └── A1/ A2/ A5/ F2/ F3/ F4/ E1/ E2/    # 시나리오별 산출물 위치
├── Model/                      # 모델과 판정 규칙
│   ├── f1_model.py             #   F1 확정 공식 (e1, e2 계산)
│   ├── dto5.py                 #   DTO-5 builder
│   ├── personal_baseline.py    #   개인 기준선 적응 (shrinkage)
│   ├── engines/                #   Rule/DNN 엔진과 학습 산출물(artifacts)
│   ├── training/               #   DNN 학습 및 평가 (OPTUNA 탐색 기록 포함)
│   └── maml/                   #   FOMAML 개인화 프로토타입
├── Dashboard/                  # Streamlit 대시보드
│   ├── main.py                 #   진입점
│   ├── core/                   #   데이터 적재, 규칙 오라클 접근, 엔진 다리
│   ├── scenarios/              #   시나리오 9종 화면 (a1 … e2, 패널 7종)
│   ├── dto6/                   #   산행 전 코스 추천 화면
│   ├── monitor/                #   실시간 모니터링 화면
│   ├── components/             #   공용 레이아웃과 패널 부품
│   ├── utils/
│   ├── tools/                  #   참조표 생성과 환경 점검 스크립트
│   └── assets/                 #   코스, 등산로, POI 참조표, 이미지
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

safe_db를 조회하는 스크립트(정박점 생성, DB 세션 조회)를 쓸 때는 저장소 루트에 `.env`가 필요하다. 접속 정보는 코드에 두지 않는다.

```
SAFE_DB_HOST=...
SAFE_DB_PORT=5432
SAFE_DB_NAME=safe_db
SAFE_DB_USER=...
SAFE_DB_PASSWORD=...
```

## 데이터 경로

대시보드는 두 갈래에서 읽는다.

| 화면 | 읽는 곳 | 만드는 것 |
|---|---|---|
| F1 시나리오 | `Input/F1/synth/` (전용 학습셋) | 커밋됨 |
| 나머지 8종 | `Input/scenario_pipeline/out/` (통합 학습셋) | 부재 또는 낡으면 대시보드가 1회 자동 생성 |
| DTO-6 코스 추천 | `Dashboard/assets/courses/` | `Dashboard/tools/build_course_ref.py` |
| 실시간 모니터링 | 위 학습셋 또는 safe_db 실세션 | — |

통합 학습셋은 `.gitignore` 대상이라 clone 직후에는 없다. 시나리오 화면에 처음 들어가면 `Input/scenario_pipeline/export_dashboard_trainset.py`가 자동으로 1회 실행된다. seed가 고정되어 있어 같은 정박점 환경이면 결과가 같다.

정박점 파일(`Input/scenario_pipeline/data/`)도 미커밋이다. 없으면 파이프라인이 생성값으로 폴백하며, 그 사실이 산출물의 `dataset_manifest.json`에 기록된다. **정박점이 다른 환경끼리는 행 수와 등급 분포를 직접 비교하면 안 된다.**

## 브랜치 현황

| 브랜치 | 상태 |
|---|---|
| `main` | 2026-07-15 이후 갱신 없음. `dashboard`보다 105커밋 뒤 |
| `dashboard` | 대시보드 작업분. `feat/model-engine-v1`과 `input`을 머지해 들고 있음 |
| `input` | Input 파이프라인 작업분 |
| `feat/model-engine-v1` | 모델 엔진화와 DNN 학습분. `dashboard`에 머지 완료 |

작업은 브랜치를 나눠 진행하고 Pull Request로 합친다. `main`을 실행 가능한 상태로 되돌리려면 세 브랜치를 정리해 병합하는 작업이 별도로 필요하다.

## 주의 사항

1. **점수 공식과 상수는 `Input/scenario_pipeline`이 단일 출처다.** 대시보드는 그 모듈을 직접 import해 화면 설명과 What-If 재계산에 쓴다. 상수나 라벨 문자열을 복사하면 한쪽만 낡는다.
2. **AI 모델 코드는 루트의 `Model/`에 둔다.** `Dashboard/model/`을 만들지 않는다.
3. 시나리오를 추가할 때는 `scenario_spec.py`에 스펙을 넣는다. 대시보드의 부착 판정은 산출된 라벨 컬럼에서 유도하므로 화면 쪽 목록을 손으로 고치지 않아도 인지된다.
4. 하드룰 스위치와 축 개인화처럼 라벨을 바꾸는 변경은 기본값을 꺼 둔 채 안건으로 올린다. 켤 때는 Input과 대시보드의 재현 판정을 함께 맞춘다.
5. InferenceResult는 현재 화면 세션에서 비교하고 CSV로 내려받는다. DB 저장은 서버 REST API 연결 후로 미뤄져 있다.