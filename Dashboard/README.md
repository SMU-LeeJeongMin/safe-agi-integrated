# SAFE 산행안전 AI Dashboard

산행 전 코스 추천(DTO-6)과 산행 중 위험 감지 시나리오 9종의 모델 결과를 검증하고 시연하기 위한 Streamlit 대시보드.
Input(A)과 Model(B)이 만든 산출물과 엔진을 읽어 화면에 표시하는 역할만 담당하며, Dashboard 내부에서 데이터를 만들어내지 않음.

- 공통 작업 레포: https://github.com/SMU-LeeJeongMin/safe-agi-integrated

## 실행
레포 루트에서 실행.

```bash
pip install -r requirements.txt
streamlit run Dashboard/main.py
```

`streamlit==1.45.1` 고정. 부분 갱신에 `st.fragment`를 쓰고, 지도 마커 처리가 버전마다 달라 PC 간 화면이 어긋나기 때문에 버전을 맞춘다. 환경 대조는 `python Dashboard/tools/env_check.py`.

실시간 모니터링의 실시간 모드와 DTO-6의 일부 자산 생성은 safe_db 접속을 쓴다. 레포 루트의 `.env`에 접속 정보를 둔다.

## 화면 흐름

```
Intro ──> 시나리오 agent ──┬──> DTO-6 코스 추천 ([1]~[6] 패널)
                           ├──> 시나리오 9종 ([1]~[7] 패널, 9종 동일 구성)
                           │      A1, A2, A5, F1, F2, F3, F4, E1, E2
                           └──> 실시간 모니터링
```

- 페이지 이동은 `st.session_state["page"]`와 URL 쿼리(`?page=intro|scenario|dashboard|monitor|dto6`)로 처리.
- 화면 사이 이동은 사이드바 상단의 홈, 뒤로가기 아이콘을 쓴다. 홈은 시나리오 agent 화면으로 간다.

### DTO-6 화면 패널 6종

| 패널 | 내용 |
|---|---|
| [1] DTO-6 Request Panel | 앱에서 산을 선택했을 때 들어온 요청 값의 형태 |
| [2] Course Feature Engineering Panel | DTO-2 등산로망 좌표를 코스 단위 feature로 변환하는 과정 |
| [3] Official Difficulty Check Panel | 코스 난이도를 국립공원공단 탐방로 등급제와 대조해 검증 |
| [4] Model Explanation Panel | 안전 선행 판정으로 거른 뒤 남은 코스의 순서를 적합도 점수로 정하는 과정 |
| [5] Course Map Panel | 추천 코스의 실제 경로와 고도 프로파일 |
| [6] DTO-6 Output Panel | 아이나비 서버로 전달될 DTO-6 핵심 필드 |

사이드바에서 산, 설문 3문항(등산 경력, 체력, 선호 난이도), 요청 시각을 고른다. 요청 시각은 시연용이며 실제 운영에서는 요청 수신 시각을 쓴다. 늦은 시각을 고르면 일몰까지 남은 시간이 줄어 선행 판정 결과가 달라지는 것을 화면에서 확인할 수 있다.

### 시나리오 화면 패널 7종

| 패널 | 내용 |
|---|---|
| [1] DTO-1 Input Panel | 워치, GPS, 기상, 사고 데이터가 모델에 들어가기 전 값 |
| [2] Feature Engineering Panel | 입력값을 1분 단위 feature로 변환하는 과정 |
| [3] Model Explanation Panel | 변환된 feature로 위험도와 피로 상태가 계산되는 과정 |
| [4] What-If Simulating Panel | 입력값을 바꿨을 때 모델 결과의 변화 |
| [5] Meta Learning 개인화 Panel | 개인 기준선 반영 여부에 따른 판정 비교 |
| [6] DTO-5 Output Panel | 앱과 서버로 전달될 DTO-5 핵심 필드 |
| [7] InferenceResult 저장 Panel | 분석 결과와 What-If 결과 저장 |

9종 모두 화면이 열린다. 다만 실데이터가 붙은 정도가 다르고, 그 구분은 시나리오 agent 화면의 카드 상태 표시로 확인한다.

### 실시간 모니터링 화면

사이드바에서 데이터 소스(시연 리플레이, safe_db 실시간), 자동 갱신 주기, 관찰할 산행 세션을 고른다. 본문은 위치 지도, 워치 유입 지표 3종, 이벤트 주입, 위험도 게이지, 그리고 아래 패널 2종으로 구성된다.

| 패널 | 내용 |
|---|---|
| [1] 알림 발송 로그 | 알림 시각을 고르면 발송 전 10분의 신체 신호를 같은 사용자의 평소 산행과 비교 |
| [2] 과거 산행 기록 | 현재 산행의 위험도 추이와 과거 산행 기록을 겹쳐 비교 |

## 폴더 구조

```
Dashboard/
├── main.py                        # 화면 흐름(intro/scenario/dashboard/dto6/monitor) + 라우팅
├── components/                    # 공용 디자인 골격만 존재 (시나리오 내용 없음)
│   ├── layout.py                  #   전역 CSS, Intro, 시나리오 agent 화면, GitHub 링크 헬퍼
│   ├── panel_kit.py               #   패널 공용 골격: 배너, 카드, 기여도 분해, 지도, JSON, 차트
│   └── sidebar.py                 #   상단 바(로고, 홈, 뒤로가기), 시점 선택, 패널 내비, Links
├── core/
│   ├── registry.py                # 시나리오별 renderer와 외부 파일 후보 경로
│   ├── source_loader.py           # 선택 시나리오 파일만 로드 (mtime 캐시)
│   ├── router.py                  # 선택 시나리오 page.py만 lazy import
│   ├── rulebook.py                # scenario_pipeline 직접 import — 상수 단일 출처 (복사 금지)
│   ├── trainset.py                # 학습셋 리더 (out_bukhan 우선, 없으면 out)
│   ├── db_source.py               # safe_db 실세션 → payload (실시간 모니터링 소스)
│   ├── engine_bridge.py           # Model/engines 호출 다리, 엔진 모드 스위치
│   ├── dto5_spec.py               # DTO-5 알림 문구 정본
│   ├── poi_ref.py, refdist.py     # POI 참조표, 참조 분포
│   └── contracts.py               # ScenarioPayload 등 Dashboard 내부 계약
├── scenarios/                     # 시나리오 9종 화면
│   ├── common.py                  # 관찰 대상 선택, 연결 대기 카드 등 공통 조각
│   ├── scenario_kit.py            # F1 패널 디자인을 따르는 범용 렌더러
│   ├── scenario_views.py          # 시나리오별 화면 구성(ScenarioView) 정의
│   ├── peer_ref.py                # 또래 비교 참조
│   ├── f1/                        # 패널 7종 (page.py + 패널 파일 7개 + title_panel)
│   └── a1/ a2/ a5/ f2/ f3/ f4/ e1/ e2/   # F1과 동일한 파일명, 동일한 시그니처
├── dto6/                          # 산행 전 코스 추천 화면
│   ├── page.py                    #   패널 6종 조립
│   ├── sidebar.py                 #   산 선택, 설문 3문항, 요청 시각
│   ├── spec.py                    #   순위 규칙, 난이도 산출, 일몰 연동
│   ├── profile.py                 #   설문 응답 → 사용자 프로필 (실측 분위 기반)
│   ├── course_ref.py              #   코스 참조표 리더
│   └── request/feature/official/model/course_map/output_panel.py
├── monitor/                       # 실시간 모니터링 화면
│   ├── page.py                    #   화면 조립, 세션 선택, 스트림 재생
│   ├── session_registry.py        #   세션 목록 구성 (학습셋 + 실 DB)
│   ├── history.py                 #   알림 발송 로그, 과거 산행 기록 패널
│   ├── injection.py               #   이벤트 주입
│   ├── charts.py, poi_layer.py, trail_ref.py, demo_track.py, state.py
├── tools/                         # 참조표 생성과 환경 점검
│   ├── build_course_ref.py        #   DTO-2 JSON → 코스 참조표
│   ├── build_official_scale.py    #   공단 경사 기준 → 난이도 척도
│   ├── build_trail_ref.py, build_facilities.py, apply_poi_summit.py
│   └── env_check.py
├── assets/                        # courses/, poi/, trails/ 참조표와 이미지
├── static/fonts/
├── utils/
│   ├── explanation.py             # 규칙 기반 중요도, 판단 근거 문장, 위험 임계값 상수
│   └── time_utils.py              # UTC 저장값의 KST 표기 변환
└── README.md
```

## 데이터 원칙

- 파일이 아직 없으면 임의 숫자를 만들지 않고 "데이터 연결 대기" 카드를 표시한다.
- 학습셋 관찰: `Input/scenario_pipeline/out_bukhan/` 우선, 없으면 `out/`을 시나리오별로 잘라 읽는다. 정본을 `out_bukhan`에 두고 자동 재생성은 `out`에만 쓰므로 시연 데이터 세대가 흔들리지 않는다.
  - `.gitignore` 정책상 미커밋이며 seed 고정으로 재현된다. 시나리오 화면 첫 진입에서 대시보드가 1회 자동 생성한다.
- `Input/F1/synth/`(F1 전용 학습셋)는 구세대이며 지금 경로에서는 읽지 않는다. 좌표가 없어 지도 패널이 비기 때문이다. 되돌리려면 `core/trainset.py`의 `PREFER_PIPELINE_SCENARIOS`를 비운다.
- 실시간 모니터링의 실시간 모드는 `core/db_source.py`가 safe_db에서 직접 읽는다. 심박 축이 비어 있는 분은 판정 근거가 없으므로 표에서 제외한다(`drop_unscorable_minutes`). 결측을 0으로 채우면 정상으로 읽히고, 그대로 두면 최대 위험으로 환산된다.

## 판정 경로

시나리오 화면과 실시간 모니터링의 DTO-5 위험도는 `core/engine_bridge.py`를 거쳐 `Model/engines`의 엔진이 낸다. 기본은 학습 엔진이고, F3는 규칙 엔진으로 고정되어 있다. 분 단위 추론이 실패하면 그 분만 규칙 값을 유지한다.

DTO-5의 `source` 필드로 경로를 구분한다.

| source | 의미 |
|---|---|
| `dnn_v1` | 학습 엔진 추론 |
| `rule_fallback` | 추론 실패로 그 분만 규칙 값 유지 |
| `rule_oracle_db` | 규칙 오라클 (rule 모드) |

전환 스위치와 F3 고정 사유는 루트 README의 "모델 엔진" 절에 있다.

## [3] Model Explanation 구성

패널 흐름: 요약 지표 3개 → 등급과 판단 근거(게이지 + 한 줄 요약) → (버튼) 모델 계산 단계 + 기여도 분해 + 학습 가중치 근거. "결과는 위, 계산 과정과 근거 상세는 버튼 안" 구성.

- 판단 근거 문장: `utils/explanation.py`가 규칙 기반으로 생성. 실시간 SHAP/LIME 결합은 시스템 부하 문제로 생략.
- 기여도 분해: e1과 e2는 가중합 구조이므로 각 항의 곱이 수학적으로 정확한 기여도. 화면 계산만으로 분해하므로 성능 부담이 없다.
- 학습 가중치 근거: 학습 파이프라인이 1회 export하는 `explanation.json`을 읽어 표시한다. 무거운 계산은 학습 단계에서 끝내고 대시보드는 파일만 읽는다.

## 이벤트 주입

실제 산행에서 위험 상황이 나기를 기다릴 수 없으므로, 들어오는 값을 화면에서 임시로 흔들어 모델 반응을 본다. 심박, SpO2, 걸음 수를 올리고 내릴 수 있고 "정상 복귀"로 되돌린다.

- 저장된 데이터를 고치지 않는다. 화면 상태만 바꾼다.
- 위험도 게이지에 원본 값과 변동 값이 함께 표시되어, 올라간 것이 실제 유입인지 주입인지 구분된다.
- 재계산은 F1 확정 공식(`compute_e1_e2`, `judge_fatigue`)을 그대로 호출한다.

## 성능 원칙

- Intro와 시나리오 agent 화면에서는 패널을 미리 import하지 않는다. 시나리오를 선택하면 그 시나리오의 page 모듈과 파일만 로드한다(`core/router.py`, `core/source_loader.py`).
- 파일 캐시는 mtime 기반이며 9종 곱하기 소스 2~3개를 감당하도록 상한을 둔다.
- 실시간 모니터링은 `st.fragment(run_every=…)`로 갱신 영역만 부분 rerun하므로 다른 페이지 성능에 영향이 없다. 차트는 최근 표시 구간만 잘라 그린다.
- DNN 추론은 세션 단위로 한 번에 돌리고 `st.cache_data`로 재사용한다. rerun마다 재추론하지 않는다.
- 새 시나리오 추가 방법: `scenarios/<id>/` 폴더 생성 후 `core/registry.py`에 `ScenarioDefinition`과 파일 후보 경로를 등록.

## 링크

사이드바 최하단 Links 섹션과 인트로 footer에 GitHub 링크가 있다. URL은 `components/layout.py`의 `GITHUB_REPO_URL` 한 곳에서 관리한다.