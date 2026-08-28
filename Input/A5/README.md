# A5 Input Pipeline — 과거 사고 다발 지역 진입

상태: **STRUCTURAL_ONLY** (클러스터 산출·신호 방출 완료, 컷오프 역산 대기)

- 스펙/상수: `scenario_pipeline/a5_params.py`
- 클러스터 산출: `scenario_pipeline/accident_cluster.py`
- 산출물: `out/accident_clusters.csv` · `out/a1_radius_evidence.csv` · `*_meta.json`

## 앵커 (9차 Phase 4 · MEASURED)

| 항목 | 값 | 근거 |
|---|---|---|
| 모집단 | 31,526행 | 소방청 산악사고, 좌표 한국범위. 월 유효 33,053 의 진부분집합 |
| slope 단위 | 0.1도 → `/10` | 격자 고도장 쌍상관 검산. 사고지점 경사 중위 19.5° · p95 33.0° |
| 클러스터 | 439개 (eps 100m / min_samples 10) | 역검증 6기준 유일 통과. 차선 150/10 은 롤백 경로 |
| 밀도 정규화 | log 하한고정 (LO=10 / HI=p99 349.5) | 선형 cap 은 두꺼운 꼬리에서 실패(A1 이 3회 조정) |
| 유형 매핑 | 실측 20종 → 6키 | `LABEL_TO_SEVERITY`. 미등록 라벨은 즉시 실패 |

## 세션 신호 (9차 Phase 5 · 방출 완료)

| 신호 | 방출 방식 |
|---|---|
| `dist_to_accident_cluster_m` | 세션 궤적 기준 클러스터 배치(이탈 없음). A5 아키타입은 목표거리 역산, 그 외는 반경 밖 |
| `accident_cluster_density` | 실측 439 클러스터 결합분포에서 세션 단위 추출 · 반경 밖 0 게이팅 |
| `accident_severity` | 동일 결합분포(독립 추출 금지) · 반경 밖 0 게이팅 |

아키타입 2종 추가 — `cluster_edge`(목표 120~260m) · `cluster_core`(18~42m, 하드룰 발동).
등급 분포 정상 96.54 / 주의 2.20 / 경고 1.15 / 위험 0.10 (단조감소 만족).
균형셋에서 A5 발동 분이 얇으므로 학습 투입 시 `--focus A5` 보강셋을 쓴다.

## 미결

- `SEVERITY_WEIGHT` 신규 2키(`질환` 3,978 · `사고부상` 1,975 = 18.9%) **[PENDING]**
  0.40/0.70 민감도: Spearman 0.863 · 상위 20 중 4개 교체 → Phase 5 착수 전 확정 필요
- `dist_to_accident_cluster_m` 은 **중심 거리 아님** — 클러스터가 등산로를 따라 늘어져
  있으므로(장단축비 중위 2.41 · p90 11.7) `geo_engine.nearest_hazard` 로 군집 소속
  사고 지점 최근접 거리를 쓴다
- `slope_deg` 축 영구 미발동 (기여 0 인 분 99.71%) — 대상 산 범위 결정에 종속
- 컷오프 0.25/0.50/0.70 **[PENDING]** — 역산 선행 조건 2건: 경사 축 부활(대상 산 결정)
  + `severity` 신규 2키 가중 확정. 현재 실현 최대 rep 0.72 로 위험컷 도달은 가능
- 활동내역 출동취소·오인지령 1,048행(3.32%) 포함 여부 미결
