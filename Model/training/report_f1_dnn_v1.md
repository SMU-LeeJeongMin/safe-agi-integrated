# F1 DNN v1 평가 리포트

- 데이터: `Input/F1/synth/windows/window_dataset_sample.csv` (100,000 windows, 세션 단위 70/15/15 분할, seed=42)
- test set: 15,484 windows
- 학습 파라미터: `{'hidden_dim': 64, 'n_layers': 2, 'lr': 0.008691089486124966, 'dropout': 0.09985013233647587, 'batch_size': 256, 'epochs': 30, 'patience': 5}`

## 1. 분류 성능 (y_risk_level, test set)

| 클래스 | precision | recall | F1 | support |
|---|---|---|---|---|
| 정상 | 0.9942 | 0.9947 | 0.9945 | 6,048 |
| 주의 | 0.9740 | 0.9849 | 0.9795 | 4,381 |
| 경고 | 0.9936 | 0.9835 | 0.9885 | 5,035 |
| 위험 ⚠️ | 1.0000 | 0.9500 | 0.9744 | 20 |

**macro-F1 = 0.9842**

### ⚠️ '위험' 클래스 recall = 0.9500
안전 시스템 특성상 미탐(false negative)이 치명적이므로 별도 강조. 위험 20건 중 19건 탐지, 미탐 1건.

## 2. Confusion Matrix (test set)

| 실제\예측 | 정상 | 주의 | 경고 | 위험 |
|---|---|---|---|---|
| **정상** | 6,016 | 32 | 0 | 0 |
| **주의** | 35 | 4,315 | 31 | 0 |
| **경고** | 0 | 83 | 4,952 | 0 |
| **위험** | 0 | 0 | 1 | 19 |

## 3. e1/e2 회귀 (규칙 공식 출력 대비)

| 지표 | e1 | e2 |
|---|---|---|
| MAE | 0.0209 | 0.0202 |
| 상관계수(Pearson) | 0.9794 | 0.9861 |

## 4. RuleEngine vs DNNEngine 예측 일치율

- 전체 일치율: **93.32%**

| 실제 클래스 | 일치율 |
|---|---|
| 정상 | 91.14% |
| 주의 | 90.53% |
| 경고 | 98.35% |
| 위험 | 95.00% |

> RuleEngine 라벨은 f1_model.py 확정 공식 e1/e2 → representative=max → dto5.risk_level 임계(0.50/0.65/0.85) 기준. y_risk_level 원 라벨과 규칙 임계 라벨이 다른 행(label_disagreement_flag)이 있어 일치율 100%가 목표는 아님.

## 부록 A. baseline vs OPTUNA 튜닝 비교 (참고)

| 모델 | val macro-F1 | test macro-F1 | test 위험 recall |
|---|---|---|---|
| baseline (128×3, lr 1e-3, dropout 0.2, batch 512) | 0.9714 | 0.9925 | 1.0000 (20/20) |
| **OPTUNA best (64×2, lr 8.7e-3, dropout 0.10, batch 256) ← 채택** | **0.9828** | 0.9842 | 0.9500 (19/20) |

- 모델 선택은 validation macro-F1 기준(지시서 §8: test set 기반 선택 금지). val 기준 우수한 OPTUNA best를 채택.
- OPTUNA study: 16 trials 완료 (n_trials=30 설정, timeout 1800초 도달로 조기 종료 — 지시서 §4 설계 의도). 전체 trial 기록: `optuna_study_f1.csv`
- 위험 recall 차이(1건)에 대한 해석 주의: test set의 위험 support가 20건뿐이라 recall 1건 차이 = 5%p. 세션 단위 분할 특성상 위험 윈도우(전체 약 1.5~2%)가 소수 세션에 몰려 있음. 정본 168컬럼 학습셋 수급 시 재평가 필요.

## 부록 B. 한계 및 후속 과제

- y_e1/y_e2 라벨은 분 단위 규칙 평가의 창 집계로 추정되어, 창 집계 피처만으로는 규칙 공식의 완전 재현이 불가능. RuleEngine의 window 매핑은 창 내 최악값(worst-case) 조합 채택 (전수 검증: |e1−y_e1| 평균 0.0082, |e2−y_e2| 평균 0.0102).
- 본 모델은 규칙 기반 라벨의 학습 기반 근사(distillation 계열). 정본 168컬럼 학습셋 수급 시 재학습 예정.
