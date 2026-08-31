# 연구실 PC 실행 가이드 — DNN 서빙 재현 절차

대상: 이 레포를 새로 clone하는 한글 Windows PC (예: 이정민 연구원 연구실 PC).
목표: 모델 6종(F1·F2·F3·F4·A1·A5) DNN 엔진이 **rule_fallback 없이** 실추론(`source=dnn_v1`)으로
대시보드에 서빙되는 상태를 만드는 것.

검증 기준 환경: Windows 11 / Python 3.11.9 / dashboard 브랜치 HEAD `2b9b98a` (2026-08-31 검증).

---

## 0. 사전 요구사항

| 항목 | 버전 | 확인 명령 |
|---|---|---|
| Python | **3.11** (3.11.9로 검증) | `py -3.11 --version` |
| Git | 최신 | `git --version` |

- GPU는 필요 없다. requirements의 torch는 CPU 빌드 기준이다.
- 관리자 권한 불필요. 인터넷 연결 필요 (pip 다운로드 약 1GB, torch 포함).

**clone 전에 반드시 두 가지를 지킨다** (Windows 경로 260자 제한 — 실제 재현된 문제):

1. git 긴 경로 지원을 켠다. 레포 안에 한글 파일명이 깊게 있어서, 끄면 clone 중
   `Filename too long`으로 checkout이 실패한다.
   ```bash
   git config --global core.longpaths true
   ```
2. **짧은 경로에 clone한다** (예: `C:\work\safe-agi-integrated`).
   깊은 폴더에 만들면 가상환경의 torch가 파일 일부 누락으로 설치되어
   `ModuleNotFoundError: No module named 'torch._strobelight'` 같은 import 에러가 난다.

## 1. clone → 가상환경 → 설치

명령 프롬프트(cmd) 기준. PowerShell이면 활성화 명령만 `.venv\Scripts\Activate.ps1`로 바꾼다.

```bash
git clone <레포 주소> safe-agi-integrated
cd safe-agi-integrated
git checkout dashboard

py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

정상이면 마지막 줄이 다음처럼 끝난다 (버전 전부 고정 — 다르게 풀리면 안 된다):

```
Successfully installed ... scikit-learn-1.8.0 ... streamlit-1.45.1 ... torch-2.13.0 ...
```

설치 후 환경 대조:

```bash
python Dashboard/tools/env_check.py
```

## 2. 스모크 테스트 (DNN 서빙 검증)

한글 콘솔 깨짐 방지를 위해 UTF-8 모드로 실행한다.

```bash
set PYTHONUTF8=1
python tests/smoke_dnn_serving.py
python tests/test_dto5_v2.py
```

### 정상 출력 예시 (smoke_dnn_serving.py)

```
[artifacts] F1: f1_dnn_v1.pt + f1_scaler.joblib + f1_feature_columns.json 정상 경로 로드 (피처 149종, 클래스 ['정상', '주의', '경고', '위험'])
... (6종 전부 출력)
[F4] 액션 코드 매핑 정본 대조 통과: {0: '유지', 1: '완화 코스 추천', 2: '하산 코스 추천'}

SID   mode session   windows   rule level 분포   dnn모드 level 분포   일치율  fallback  ms/window
F1     dnn     154        45   {...}             {...}                97.8%         0      ...
F2     dnn     281        45   {...}             {...}                97.8%         0      ...
F3    rule     391        45   {...}             {...}               100.0%         0      ...
F4     dnn      38        45   {...}             {...}                95.6%         0      ...
A1     dnn     394        45   {...}             {...}                95.6%         0      ...
A5     dnn     113        45   {...}             {...}                84.4%         0      ...

스모크 통과: 예외 0건, 점수 전부 [0,1], alert 문구 v1.5 원문 일치, 길이 동일, rule_fallback 0건
```

확인 포인트:

- **fallback 열이 전부 0**이어야 한다. 0이 아니면 아래 문제 해결 표를 본다.
- **F3만 `mode=rule`인 것은 정상**이다. F3 회귀 헤드가 고위험 구간에서 과소예측하는 문제로
  `Dashboard/core/engine_bridge.py`의 `SCENARIO_ENGINE_MODE = {"F3": "rule"}` 오버라이드가
  걸려 있다 (재학습 후 dnn 전환 예정). 버그가 아니므로 임의로 바꾸지 말 것.
- 세션 번호·분포·일치율 수치는 학습셋 재생성 여부(아래 §5)에 따라 위 예시와 다르다.
  clone 직후 환경은 정박점 폴백 학습셋이 자동 생성되므로 일치율이 정본 환경보다
  낮게 나올 수 있다 (2026-08-31 신규 clone 검증: F2 57.8%까지 하락, fallback은 0 유지).
  판정 기준은 수치가 아니라 **exit 0 + fallback 0**이다.
- 첫 실행이면 스모크 시작 전에 통합 학습셋 자동 생성(§5)이 먼저 돌아 수십 초 걸린다.
- `missing ScriptRunContext!`, `No runtime found, using MemoryCacheStorageManager` 경고 다수는
  streamlit 캐시를 streamlit 밖(bare mode)에서 쓸 때 나오는 정상 소음이다. 무시한다.

### 정상 출력 예시 (test_dto5_v2.py)

```
PASS test_ecall_stage_transitions
PASS test_f1_fatigue
... (16개)
16개 테스트 전부 통과
```

## 3. 대시보드 실행

```bash
streamlit run Dashboard/main.py
```

- 브라우저가 `http://localhost:8501`로 열리면 성공.
- **최초 시나리오 화면 진입 시 "통합 학습셋 생성 중 (최초 1회, seed 고정 재현)..." 스피너가 뜬다.**
  clone 직후에는 통합 학습셋이 없어서(§5) 자동 생성되는 것이며, 수십 초 내로 끝난다.
- 부팅 시 `"theme.dataframeHeaderBackgroundColor" is not a valid config option` 경고 한 줄은
  streamlit 1.45.1이 모르는 테마 옵션이 config에 있어서 나오는 것으로, 무해하다.
- **DB(.env) 없는 환경에서 safe_db 연결 실패/실세션 목록 빈 화면은 정상이다.**
  학습셋 기반 화면과 DNN 서빙은 DB 없이 전부 동작한다. DB가 필요한 건
  실세션 모니터링과 일부 정박점 생성 스크립트뿐이다 (README의 `.env` 절 참조).
- 모니터 화면에서 위험도 출처가 `dnn-v1`으로 표기되는지 확인한다
  (rule 모드면 "모델 추론 결과가 아닙니다" 문구가 뜬다).

## 4. 문제 해결 표 (증상 → 원인 → 해결)

| 증상 | 원인 | 해결 |
|---|---|---|
| clone 중 `fatal: cannot create directory ...: Filename too long` | Windows 경로 260자 제한 + 레포 내 깊은 한글 파일명 | `git config --global core.longpaths true` 후 다시 clone (§0). 이미 실패한 clone은 폴더를 지우고 새로 받는 것이 깔끔함 |
| `import torch`에서 `ModuleNotFoundError: No module named 'torch._strobelight'` 등 내부 모듈 누락 | clone 경로가 너무 깊어 torch wheel 전개 시 일부 파일이 경로 제한에 걸림 | 짧은 경로(예: `C:\work`)에 clone하고 venv를 다시 만든 뒤 재설치 |
| `pip install -r requirements.txt`에서 `UnicodeDecodeError: 'cp949' codec can't decode ...` | requirements.txt에 비ASCII 문자가 섞임 (한글 Windows pip는 cp949로 읽음) | 이 브랜치의 requirements.txt는 ASCII 전용으로 정리돼 있음 — 에러가 나면 파일을 임의 수정했는지 확인하고 `git checkout -- requirements.txt`. 편집 시 한글 주석을 넣지 말 것 |
| 스모크에서 fallback > 0, 대시보드 위험도 출처가 `rule_fallback` | torch 미설치 또는 import 실패 (구버전 requirements에는 torch가 없었음) | `pip install -r requirements.txt` 재실행 후 `python -c "import torch; print(torch.__version__)"`로 확인. 대시보드는 재기동 필요 |
| 스모크에서 `산출물 없음: ..._dnn_v1.pt` | `Model/engines/artifacts/` 미체크아웃 (브랜치가 dashboard가 아님) | `git checkout dashboard` 후 `git ls-files Model/engines/artifacts/`로 18개 확인 |
| scaler 로드 시 `InconsistentVersionWarning` (sklearn 버전 불일치 경고) | 아티팩트의 scaler.joblib이 다른 sklearn 버전에서 저장됨 | **경고만 나오고 결과가 정상이면 그대로 쓴다.** 2026-08-31 검증에서는 1.9.0 저장분을 1.8.0으로 로드해도 경고가 나오지 않았음. 로드가 아예 실패하면 requirements를 임의로 올리지 말고 팀에 보고 (1.8.0은 대시보드 담당자 고정 버전) |
| 지도가 안 뜨고 단순 점 지도(st.map)로만 나옴 | pillow 미설치 (`panel_kit._triangle_icon`이 PNG 마커 생성에 사용) | `pip install -r requirements.txt` 재실행 (pillow==11.3.0 포함) |
| 콘솔 한글이 `����`로 깨짐 | 한글 Windows 콘솔 기본 인코딩(cp949)과 UTF-8 출력 불일치 | 실행 전 `set PYTHONUTF8=1` (또는 `chcp 65001`). 표시 문제일 뿐 판정에는 영향 없음 |
| `DtypeWarning: Columns (202) have mixed types` | pandas가 큰 CSV를 나눠 읽으며 내는 알림 | 무해. 무시 |
| 대시보드에서 safe_db 연결 에러 | 루트에 `.env` 없음 | DB 없는 환경에서는 정상. 실세션 모니터링이 필요할 때만 README의 `.env` 절대로 작성 |

## 5. 학습셋 자동 재생성 — 반드시 알아야 할 것

**clone 직후에는 통합 학습셋이 없다.** `Input/scenario_pipeline/out/`, `out_bukhan/`(인계 정본),
정박점 파일(`data/*.json`)은 전부 `.gitignore` 대상이라 커밋되어 있지 않다.

- 대시보드(또는 스모크 테스트)가 첫 진입 시 `export_dashboard_trainset.py`를 **1회 자동 실행**해
  `out/`을 만든다. seed 고정이라 같은 정박점 환경이면 결과가 같다.
- 정박점 파일이 없으면 **생성값으로 폴백**하고 그 사실이 `out/dataset_manifest.json`에 기록된다.
  동작에는 문제없지만, **정박점이 다른 환경끼리 행 수·등급 분포를 직접 비교하면 안 된다**
  (비교 전 `python dataset_manifest.py --verify <상대 매니페스트>.json`).
- 자동 재생성은 **mtime 기준**으로도 발동한다: 파이프라인 코드(`Input/scenario_pipeline/*.py`)나
  정박점 파일이 산출 CSV보다 새로우면 산출물을 낡은 것으로 보고 다시 만든다.
  git 조작(checkout/pull)으로 파일 mtime이 바뀌기만 해도 재생성될 수 있다.

### 파이프라인을 손으로 돌릴 때의 순서 (중요)

정박점을 새로 만들거나 교체할 때는 **아래 순서를 지켜야 한다.** 순서를 바꾸면 뒤 단계가
낡은(또는 폴백) 정박점 위에서 학습셋을 만들어 조용히 어긋난다.

```
cd Input/scenario_pipeline
python accident_cluster.py            # 1. 사고 클러스터 정박점 (원자료 CSV 필요)
python build_hazard_poi.py            # 2. 위험 POI 정박점
python scenario_synth.py              # 3. 세션 합성
python export_dashboard_trainset.py   # 4. 학습셋 내보내기 (out/ + dataset_manifest.json)
```

### 인계받은 정본 학습셋을 보존해야 할 때

인계 정본(`out_bukhan/train_ready.csv` 등)을 별도로 전달받아 쓰는 경우, 정박점만 갱신하고
학습셋 재생성은 건너뛰어야 정본이 덮어써지지 않는다:

```bash
python build_anchor_sets.py --skip-train
```

인계 정본을 배치하는 위치는 `Input/scenario_pipeline/out_bukhan/`이며, 대시보드는
`out_bukhan → out` 순서로 먼저 있는 것을 읽는다. 정본을 받으면 반드시
`dataset_manifest.json`을 **함께** 받아 `--verify`로 대조한다
(`Input/scenario_pipeline/docs/INTERFACE_CONTRACT.md` 참조).

## 6. 긴급 롤백 스위치 — SAFE_ENGINE_MODE

시연 중 DNN 서빙에 문제가 생기면 코드 수정 없이 환경변수로 즉시 규칙 경로로 되돌린다.

```bash
set SAFE_ENGINE_MODE=rule
streamlit run Dashboard/main.py
```

- `rule`이면 6종 전부 기존 규칙 오라클 경로로만 동작한다 (dnn 배선 전부 비활성).
- 검증: `set SAFE_ENGINE_MODE=rule` 후 `python tests/smoke_dnn_serving.py` →
  `롤백 스위치(rule 모드) 검증 통과` 출력 확인 (2026-08-31 검증 완료).
- 시나리오 개별 전환은 `SAFE_ENGINE_MODE_<SID>` (예: `set SAFE_ENGINE_MODE_F3=dnn`).
- 되돌리기: 환경변수 제거(`set SAFE_ENGINE_MODE=`) 후 재기동. 기본값은 `dnn`.
