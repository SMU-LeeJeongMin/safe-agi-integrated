# Input → Model → Output 인터페이스 계약

작성 2026-08-24 (12차) · 대상: Role B(모델) · Role C(대시보드) · 서버
소관: 이 문서는 **Role A(Input)가 무엇을 내보내고 무엇을 약속하는가**를 적는다.

> 연구원 피드백: *"내 작업이 뒤에까지 연결이 되려면 소통이 필요…
> 내가 만든 작업이 댕글링 되지 않도록"*
>
> 이 지적은 가능성이 아니라 **이력**이다. 아래 §5 에 네 번의 사고가 있다.

---

## 1. 방출 규약 — 학습셋을 어떻게 받나

```bash
python export_dashboard_trainset.py --sessions 484 --windows all
<!-- CURRENT_COLUMNS: 205 -->
  → out/train_ready.csv          94,147행 · 205컬럼 (X 154 + y 51)
  → out/dataset_manifest.json    ← **반드시 함께 받는다**
```

### 대조 절차가 계약의 핵심이다

```bash
python dataset_manifest.py --verify <상대 매니페스트>.json
```

| 결과 | 뜻 |
|---|---|
| 정박점 md5 **같은데** 행 수가 다르다 | 🔴 **코드·환경 결함이다. 잡아야 한다** |
| 정박점 md5 **다른데** 행 수가 다르다 | ✅ 당연하다. **비교 자체가 무효** |

`data/*.json` 은 `.gitignore` 대상이다(실측 원본 재배포 방지). 따라서
**정박점 파일은 환경마다 다르고, 학습셋도 다르다.** 그게 정상이다.
비정상은 산출물이 자기가 어느 정박점 위에서 나왔는지 말하지 않는 것이다.

### `--out-dir` 로 세트를 지정한다 — **정본은 북한산이다**

<!-- CANONICAL_SET: bukhan -->

| 세트 | 산 | 역할 |
|---|---|---|
| `out_bukhan` | 북한산 | **정본 — 인계 대상** |
| `out_cheonggye` | 청계산 | 대조(회귀 감시) — 인계하지 않는다 |

**세트를 섞어 비교하지 않는다.**

대상 산은 12차에 북한산으로 확정됐다(`mountain_registry.DEFAULT_MOUNTAIN`).
정본은 문서가 정하지 않고 **대상 산이 정한다** — `build_anchor_sets.canonical_set()`
가 레지스트리에서 유도하므로 대상 산을 바꾸면 정본도 따라온다.

⚠️ [14차] 이 문단은 얼마 전까지 "대상 산 **결정 전** 잠정 상태" 라고 적고
   있었다. 코드는 이미 북한산으로 확정돼 있었고 문서만 멈춰 있었다. 그래서
   **받는 쪽에게 '어느 세트를 주는가' 가 어디에도 없었다.**
   `test_canonical_set_is_declared` 가 이 표와 코드를 대조한다.

**청계산을 버리지 않는 이유.** 검증된 분포가 있어서, 코드를 고쳤을 때
'건드리면 안 되는 쪽이 안 움직였는가' 를 보는 자리다. 13차 A1 하드룰 변경
때 실제로 그 역할을 했다(청계산 0건 변화 확인).

---

## 2. 함정 — 실제로 밟은 것들

### 🔴 `window_features_generic` 을 직접 호출하지 않는다

기본값이 F1 단독이라 **46컬럼만 나오고 157컬럼이 조용히 빠진다.**
기본값 호출 시 경고가 뜨도록 조치했지만, 정본 경로는
`export_dashboard_trainset.py` 다.

### 🔴 135컬럼 기준은 폐기됐다

A2·E1·E2 가 READY 로 올라가 **9종 전량**(F1 · F2 · F3 · F4 · A1 · A2 · A5 · E1 · E2)의
라벨이 정본이다. 격리는 **없다**. 205컬럼 (203 + `user_lat`/`user_lon`).
종전 135컬럼 기준으로 받으면 157컬럼이 빠진다.

⚠️ 컬럼 수의 정본은 이 문장이 아니라 동봉된 `dataset_manifest.json` 이다.
   이 저장소는 '표가 코드보다 낡는' 사고를 이미 네 번 잡았고, 그중 한 번이
   바로 이 인계 문서였다(HANDOFF 가 "6종만 투입 가능" 이라고 적고 있었다).
   `test_handoff_is_current.py` 가 이 문서와 코드·매니페스트를 대조한다.

### 🔴 컬럼 접두 충돌 3건 — 이름이 시나리오를 가리키지 않는다

| 컬럼 | 실제 소유 | 오해 |
|---|---|---|
| `y_e1` · `y_e2` | **F1** (하위 점수) | E1 · E2 시나리오 |
| `y_a2` | **A1** (두 번째 하위 점수) | A2 시나리오 |

E1 은 `y_er1`/`y_er2`/`y_e1_level`, E2 는 `y_ee_*` 를 쓴다.
알려진 3건을 **상한으로 못 박아** 새 시나리오가 같은 함정을 추가하면 검증이 걸린다.

### 라벨의 성격 — 순서를 매기면 안 되는 것들

| 컬럼 | 성격 |
|---|---|
| E1 · E2 라벨 | **위험 등급이 아니라 단계별 체류시간** — 단조감소를 요구하면 안 된다 |
| `y_e1_trigger` · `y_ee_descent_reason` | **발동 사유** — 등급이 아니므로 순서를 매기면 안 된다 |
| 하드룰 7종 | 대표값에서 등급을 **다시 계산하면** CSV 등급과 달라질 수 있다 |

`test_grade_labels.py` 가 발동 사유가 등급 어휘와 겹치지 않는지 확인한다.

### 목록은 코드에서 읽는다

```python
from scenario_spec import READY, STRUCTURAL_ONLY
from grade_labels import RISK4, DESCENT4, ANCHOR_GRADE_KO, POI_EVIDENCE_KO
from anchor_map import GRADE_ORDER, UNGROUNDED
from external_sources import SOURCES
```

**문자열 목록을 손으로 베끼면 승격·강등이 반영되지 않는다.**

---

## 3. 복제 지점 — 같은 값이 여러 곳에 있다

**목록을 손으로 관리하지 않는다.** 도구가 낸다.

```bash
python diag_duplication.py
```

`test_duplication.py` 가 **등재되지 않은 값 불일치가 0건**임을 지킨다.
모든 값 불일치는 셋 중 하나여야 한다 — ① 지키는 테스트가 있다
② 확인된 이름 충돌로 등재됐다 ③ 우연한 이름 재사용으로 등재됐다.

### 🔴 확인된 이름 충돌 — `SPO2_WARN`

**세 층이 같은 이름으로 다른 경계를 가리킨다.**

| 위치 | 값 | 그 자리의 뜻 |
|---|---|---|
| `Dashboard/utils/xAI.py:20` | `95.0` | 경고 **상한** — "미만이면 경고" |
| `Input/F1/features/schema.py:79` | `90` | 경고 **하한** — "이상이면 경고" |
| `Input/F1/synth/sessions/risk_synth.py:20` | `94` | 경고 구간 **상단** |

규격(정의서 v0.3)은 **정상 ≥95 / 경고 90~94 / 위험 <90** 이고
**세 값 모두 자기 자리에서는 맞다. 이름만 같다.**

지금 깨져 있지는 않다. 위험한 것은 **누가 이것을 통일하려 들 때**다 —
세 값 중 하나로 맞추면 나머지 두 곳의 판정이 뒤집힌다.

> **권고**: `SPO2_NORMAL_MIN`(95) / `SPO2_WARN_MIN`(90) / `SPO2_WARN_MAX`(94)
> 로 분리. **계층을 넘는 변경이라 B·C 합의 사안**이므로 Role A 가 단독으로
> 바꾸지 않고 여기 적어 둔다.

### ⚠️ F1 점수 공식 — 5벌

| 파일 | 역할 | 어긋나면 |
|---|---|---|
| `Model/f1_model.py` | **정본** — 모델이 실제로 쓴다 | — |
| `Input/scenario_pipeline/rule_ref.py` | 검산 사본 | 검산이 다른 것을 검산한다 |
| `Input/scenario_pipeline/scenario_spec.py` | 벡터 사본 | **모델이 다른 라벨을 배운다** |
| `Dashboard/components/model_explanation_panel.py` | 화면 설명 | **사용자가 모델이 하지 않은 계산을 근거로 본다** |
| `Dashboard/utils/xAI.py` | 기여도 설명 | 동상 |

`f1_model` 이 Input 을 import 하지 않는 것은 **소관 분리**이므로 값을 복사할
수밖에 없다. `test_f1_axis_consistency.py`(7건)가 다섯 벌의 일치를 지킨다 —
**하나만 고치면 실패한다.**

### ⚠️ 축척 경량판 — 대시보드 3곳

`geo_engine` 의 스칼라 경량 사본이 대시보드 3곳에 있다.
Role A 가 **WGS84 축척 일괄 교체**를 하면 두 계층의 거리 계산이 갈라진다.
현재는 교체를 보류했으므로 **아직 갈라지지 않았다.**
→ **교체 시점에 이 사실을 함께 전달한다.**

---

## 4. 바뀌면 누가 깨지나

| Role A 가 바꾸는 것 | 하류 영향 | 통보 대상 |
|---|---|---|
| 심박축 기준점 (`hr_axis`) | **학습셋 라벨 전량** → 재학습 · class weight 재산출 | B |
| F1 컷오프 | 라벨 + 화면 등급 + DTO-5 | B · C · 서버 |
| 라벨 문자열 (`grade_labels`) | 화면 표기 · DTO-5 `descent_warning` | C · 서버 |
| 정박점 세트 (대상 산) | 라벨 분포 전량 · 좌표 프레임 | B · C |
| 컬럼 추가·삭제 | 스키마 · 매니페스트 · 대시보드 패널 | B · C |
| 정박점 등급 (`anchor_origin`) | "근거 있음" 주장 · 게이팅으로 **빠지는 컬럼** | B · C |
| WGS84 축척 | 거리 계산 — **대시보드 경량판과 갈라진다** | C |

### 라벨을 바꾸는 플래그 — 현재 상태 (2026-08-24 단독 확정 반영)

| 플래그 | 무엇 | 상태 | 측정된 영향 |
|---|---|---|---|
| `a1_params.HARD_RULE_INNER_REQUIRES_OFFTRAIL` | A1 하드룰에 지정로 이탈 조건 | **켜짐** | 북한산 위험 10,982 → 30 · 청계산 0건 변화 |
| `a1_params.A1_OFFTRAIL_PRIMARY` | 이탈량을 1차 목표로 (실측 지정로에서 이탈 생성) | **켜짐** | 위 조건과 **짝**이다 — 하나만 켜면 A1 위험 표본이 30건이 된다 |
| `f4_params.REMAIN_FROM_TRAIL_ARC` | F4 잔여거리 호장 정박 | **켜짐** | 하산 코스 추천 −5.0% |
| `a1_params.AGE_WEIGHT_MODE` | A1 연령 가중 | **`off`** | 경고 +1,068 (정의가 비율이 아니라 점유율이었다) |
| `f3_params.TERRAIN_SHADE_ADJ_MIN` | F3 지형 음영 보정 | **0분** | 즉시 하산 −8.6% (근거 없는 20분이었다) |
| `hr_axis.PERSONALIZE` | 심박축 개인화 | **꺼짐** | 배선이 스키마 변경이다 (%HRR 신호 필요 · B·C 협의) |

⚠️ **A1 두 플래그는 함께 켜고 함께 끈다.** `test_a1_hardrule_flag` 가 소스에서
직접 읽어 못질하고 있다 — 값을 되돌리려면 테스트를 지우지 말고 함께 바꾸십시오.
꺼진 채 남은 것은 `hr_axis.PERSONALIZE` 뿐이고, 이것은 Role A 단독으로 못 켠다.

⚠️ **하드룰의 이탈 조건은 새로 붙인 조건이 아니다.** 회의록 타임라인이 원래
이탈량을 갖고 있었다(T3 = 반경 25m + 이탈 40m). `test_scenario_specs.test_timeline`
이 그 열을 그대로 넘겨 5/5 재현한다. 대신 A1 하드룰은 이제
`off_trail_dist_m__max` 를 **요구**한다 — 이 컬럼 없이 호출하면
`_require_feats` 가 `KeyError` 를 던진다(조용히 미발동하지 않는다).

---

## 5. 왜 이 계약서가 있나 — 네 번의 사고

| 사건 | 무엇이 갈라졌나 | 어떻게 막았나 |
|---|---|---|
| F1 공식 5벌 | 정본만 고치면 화면이 다른 계산을 그리고 학습셋은 구 라벨을 만든다 | `test_f1_axis_consistency` (7건) |
| 라벨 문자열 7벌 | F3 를 고치면 DTO-5 `descent_warning` 이 조용히 어긋난다 | `grade_labels` 정본 + `test_grade_labels` (33건) |
| 정적 정박점 표 | 정박점이 승격됐는데 표가 낡아 **F4 가 계속 `PENDING`** 이었다 | `test_anchor_classification` (28건) |
| 135 → 205컬럼 | 종전 기준으로 받으면 157컬럼이 조용히 빠진다 | 매니페스트 동봉 + `--verify` |

**공통 형태는 하나다 — 같은 것을 두 곳이 말하면 늘 한쪽이 낡는다.**
그래서 이 프로젝트의 규약은 *"사본을 만들지 않는다. 못 하면 테스트로 묶는다."* 다.

---

## 6. 연락 규약

| 상황 | Role A 가 하는 일 |
|---|---|
| 라벨 정의·컷오프 변경 | 변경 전 수치를 붙여 안건으로 올린다. 플래그 기본값 off |
| 학습셋 재생성 | `train_ready.csv` + `dataset_manifest.json` 을 **함께** 전달 |
| 정박점 승격·강등 | `docs/REFERENCES.md` 재생성 + 등급 표 갱신 |
| 컬럼 추가 | 이 계약서 §2 · §4 를 먼저 고치고 통보 |
| 축척 교체 | 대시보드 경량판 3곳을 **함께** 지목해 전달 |

### 받는 쪽이 확인할 것 (한 줄씩)

```bash
python -m pytest -q                                  # 전항 통과
python dataset_manifest.py --verify <상대>.json        # 정박점부터 맞댄다
python diag_duplication.py                           # 새 복제 없음
python gen_references.py --check                     # 외부 자료 등재 일치
python false_alarm.py                                # 오경보율 (윈도우별)
python diag_hr_personal.py                           # 심박축 개인화 대가
```

---

## 7. Role A 의 범위 경계

Role A 는 **신호 방출과 컬럼 규약 전달까지**다. 다음은 A 의 소관이 아니다.

| 항목 | 소관 |
|---|---|
| F1 점수 공식·등급 임계 | **B** (`Model/f1_model.py`) |
| 모델 학습·class weight | **B** |
| 화면 표현·패널 구성 | **C** (`Dashboard/`) |
| DTO-5 필드 정의 | 아이나비 합의본 |

> 11차에 A 가 F1 컷오프를 **적용**한 것은 결정문의 지시에 따른 것이고
> 커밋에 그 사실을 명시했다. **공식·컷오프의 소유는 그대로 B 다.**
