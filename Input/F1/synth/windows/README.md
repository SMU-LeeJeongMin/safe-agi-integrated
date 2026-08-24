# ⚠️ 이 폴더는 구세대입니다 — 정본은 `Input/scenario_pipeline/`

F1 단독 시절(8차 이전)의 파이프라인입니다. **새 작업은 여기서 하지 마십시오.**

## 무엇이 사본인가

| 이 폴더 | 정본 | 차이 (실측) |
|---|---|---|
| `rule_ref.py` | `Input/scenario_pipeline/rule_ref.py` | 2 추가 / 7 삭제 — 거의 동일한 사본 |
| `scenario_spec.py` | `Input/scenario_pipeline/scenario_spec.py` | 36 추가 / **843 삭제** — F1 하나만 있는 구버전 |
| `window_features_generic.py` | `Input/scenario_pipeline/window_features_generic.py` | 사본 |
| `window_features.py` · `window_features_fast.py` | (정본에 없음 — 구세대 전용) | — |

`scenario_spec.py` 를 여기서 import 하면 **F1 만 나옵니다.** 9종 시나리오는
정본에만 있습니다.

## 정본으로 무엇을 하나

```bash
cd Input/scenario_pipeline
python export_dashboard_trainset.py --sessions 484 --windows all
  → out/train_ready.csv        94,147행 · 203컬럼
  → out/dataset_manifest.json  ← 함께 전달
python -m pytest -q             # 463항
```

## 이 폴더에서 살아 있는 것

| 파일 | 성격 |
|---|---|
| `diff_datasets.py` | 학습셋 대조 — stdlib 전용 · **독립 실행 가능** |
| `detection_verification.py` | sklearn 검증 — **모델 평가라 Role B 영역에 가깝다** |

나머지는 이력 보존용입니다.

## 왜 지우지 않나

지우면 이 파일을 로컬에 갖고 있던 사람의 드리프트 위험이 사라지지 않고
**보이지 않게만** 됩니다. 남겨 두고 `test_f1_axis_consistency` 가 사본의
일치를 지키게 하는 편이 낫습니다 — 하나만 고치면 검증이 실패합니다.
