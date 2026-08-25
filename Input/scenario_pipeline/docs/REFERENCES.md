# 외부 데이터·근거 레퍼런스

> 🤖 **이 문서는 생성물이다.** `python gen_references.py` 로 다시 만든다.
> 손으로 고치면 다음 생성에서 사라진다. 내용을 바꾸려면 `external_sources.py` 를 고친다.

우리가 만들지 않은 것 전량이다. 실측 데이터셋·공공 통계·공식 기준·계산 알고리즘·문헌.
**기각된 것도 함께 적는다** — "찾아봤고 안 됐다" 가 근거의 일부다.

| 상태 | 건수 | 뜻 |
|---|---|---|
| ✅ 적재됨 | 12 | 저장소에 산출물이 있고 정박에 쓰인다 |
| 🟡 경로개통 | 2 | 코드는 완성, 데이터만 없다 |
| ⬜ 미적재 | 6 | 쓸 수 있는데 아직 안 받았다 |
| 🔴 기각 | 4 | 받아 보니 못 쓴다 — **사유가 근거다** |

등재 총 **24건** · 정박하는 축 30종

---

## ✅ 적재됨 (12건)

### 국민건강영양조사(KNHANES) 2020–2024 통합

| | |
|---|---|
| 제공 기관 | 질병관리청 |
| 주소 | <https://knhanes.kdca.go.kr/knhanes/sub03/sub03_02_05.do> |
| 이용 조건 | KNHANES(공식공개)  *(출처: 파일)* |
| 확인 시점 | 2026-08 |
| 정박하는 축 | hr_rest · hr_std · 체형 · 혈압 · 질환 유병 |
| 결과 등급 | `EXTERNAL_ANCHORED` — 외부정박 |
| 산출 파일 | `Input/F1/data_raw/dist_summary_knhanes.csv` · 21,094 bytes · md5 `af290c86806056ae25ae89f9324841e6` (줄바꿈 정규화) |
| 산출 파일 | `Input/F1/data_raw/baseline_hr_reference.csv` · 1,146 bytes · md5 `82c4543c2cba9adc1c9d2eccb241e336` (줄바꿈 정규화) |

연령대x성별 16셀 176행 요약. 60대남 n=398. 혈압·고혈압은 페르소나 조정자로만 쓰고 정답 라벨에 넣지 않는다(순환참조 방지). 🔴 혈압 층별 안정심박은 요약표에 없다 — 개인 수준 보정 근거가 안 된다

### PAMAP2 Physical Activity Monitoring

| | |
|---|---|
| 제공 기관 | UCI Machine Learning Repository |
| 주소 | <https://archive.ics.uci.edu/dataset/231/pamap2+physical+activity+monitoring> |
| 이용 조건 | PAMAP2(CC BY 4.0)  *(출처: 파일)* |
| 확인 시점 | 2026-08 |
| 정박하는 축 | 산행 강도 심박 대역 · 정상 강도 상한 |
| 결과 등급 | `EXTERNAL_ANCHORED` — 외부정박 |
| 산출 파일 | `Input/F1/data_raw/dist_summary_pamap2.csv` · 939 bytes · md5 `d14917fbef865f564673e379b1dad7f5` (줄바꿈 정규화) |

등산 근사 6활동 110~130bpm. 상한 165bpm 은 계단 p95(162) 근처. 🔴 165 는 60대 Tanaka 최대심박(163)보다 높다 — 개인 경로에서는 상단을 개인 최대심박으로 쓴다(hr_axis)

### Non-EEG Dataset for Assessment of Neurological Status

| | |
|---|---|
| 제공 기관 | PhysioNet |
| 주소 | <https://physionet.org/content/noneeg/1.0.0/> |
| 이용 조건 | Non-EEG(ODC-By 1.0)  *(출처: 파일)* |
| 확인 시점 | 2026-08 |
| 정박하는 축 | SpO2 기저 분포 |
| 결과 등급 | `EXTERNAL_ANCHORED` — 외부정박 |
| 산출 파일 | `Input/F1/data_raw/dist_summary_noneeg.csv` · 831 bytes · md5 `e06df04b7e838fbca260aa07c63095bf` (줄바꿈 정규화) |

SpO2 95.9 / 1.71. ⚠️ 실 DB 는 env='real' SpO2 0건이라 '미측정' 이 실서비스 상시 경로다

### Wrist PPG During Exercise

| | |
|---|---|
| 제공 기관 | PhysioNet |
| 주소 | <https://physionet.org/content/wrist/1.0.0/> |
| 이용 조건 | WristPPG(ODC-By 1.0)  *(출처: 파일)* |
| 확인 시점 | 2026-08 |
| 정박하는 축 | 손목 PPG 심박 보간 검증 |
| 결과 등급 | `EXTERNAL_ANCHORED` — 외부정박 |
| 산출 파일 | `Input/F1/data_raw/dist_summary_wristppg.csv` · 413 bytes · md5 `452e9678a3e2870e188211b1256016eb` (줄바꿈 정규화) |
| 산출 파일 | `Input/F1/data_raw/interp_validation_wristppg.csv` · 690 bytes · md5 `fea0e10f78f95f3d72538b867cd2154b` (줄바꿈 정규화) |

심박 보간 오차 검증용. ⚠️ 운동 중 손목 PPG 는 원신호 이상치율이 15~38% 로 높다(walking 기록 실측) — 필터 전후 오차가 ECG 대비 17~19bpm 이다. **실측 심박을 그대로 믿지 않는 근거**이고, 그래서 hr 에 측정 노이즈를 주입한다

### 소방청 산악사고 현황 (정제본)

| | |
|---|---|
| 제공 기관 | 소방청 |
| 주소 | <https://www.data.go.kr/> |
| 이용 조건 | 소방청 산악사고 현황(공공데이터) — 재배포 조건 원출처 확인 필요  *(출처: 파일)* |
| 확인 시점 | 2026-08 |
| 정박하는 축 | accident · accident_cluster · 사고 동반 기상 |
| 결과 등급 | `MEASURED` — 실측 |
| 산출 파일 | `Input/F1/data_raw/현황데이터_필수선택_정제.csv` · 15,931,586 bytes · md5 `3c6e797ddc43f4aec8f3215f49f2a095` (줄바꿈 정규화) |
| 산출 파일 | `Input/F1/data_raw/dist_summary_weather.csv` · 3,329 bytes · md5 `96c80241d249e61d6d6eb5134ac230ea` (줄바꿈 정규화) |

전국 31,526건(좌표 유효분). 북한산 6,664 · 설악산 6,708 · 🔴 **청계산 0건**. 33컬럼에 **연령 항목이 없다** → age_risk 정박 불가

### 등산로 위험 POI shapefile (tour_id 1961)

| | |
|---|---|
| 제공 기관 | 한국등산·트레킹지원센터 |
| 주소 | <https://www.data.go.kr/> |
| 이용 조건 | 원출처 이용조건 확인 필요  *(출처: 등재부)* |
| 확인 시점 | 2026-08 |
| 정박하는 축 | hazard_poi |
| 결과 등급 | `OUTCOME_PROXY` — 대리라벨 |
| 산출 파일 | `Input/F1/data_raw/poi_1961.shp` · 15,192 bytes · md5 `545481b5907d8135161857720766fe4d` |
| 산출 파일 | `Input/F1/data_raw/poi_1961.dbf` · 151,209 bytes · md5 `a4079d3ce93f896e9ceb1510f19b1388` |

청계산 539행 → 위험 지점 43점. 증거 등급 실측: **명시 5 · 추정 23 · 약한추정 15**. CATE_CD 전량 공백이라 이름으로 유도했다 — 낙석·절벽·결빙은 이름 0건으로 미정박

### Copernicus DEM GLO-30

| | |
|---|---|
| 제공 기관 | ESA / Copernicus |
| 주소 | <https://spacedata.copernicus.eu/collections/copernicus-digital-elevation-model> |
| 이용 조건 | Copernicus DEM(free)  *(출처: 파일)* |
| 확인 시점 | 2026-08 |
| 정박하는 축 | 경사 분포 대조 |
| 결과 등급 | `EXTERNAL_ANCHORED` — 외부정박 |
| 산출 파일 | `Input/A1/data_raw/dist_summary_dem_slope.csv` · 238 bytes · md5 `320bbc5bf530344c8adb1af771a349c8` (줄바꿈 정규화) |
| 산출 파일 | `Input/A1/data_raw/steep_zone_stats.csv` · 252 bytes · md5 `42969b5b4f8840c610bfeb4b1df4a2ca` (줄바꿈 정규화) |

경사 요약만 적재. F3 terrain_shade(지형 차폐)는 **래스터가 필요**하고 GPX 고도는 선형 표본이라 지평선 고도각의 재료가 못 된다

### 기상청 기상특보 발령 기준

| | |
|---|---|
| 제공 기관 | 기상청 |
| 주소 | <https://www.weather.go.kr/w/weather/warning/standard.do> |
| 이용 조건 | 공공누리  *(출처: 등재부)* |
| 확인 시점 | 2026-08 |
| 정박하는 축 | weather_risk_score |
| 결과 등급 | `OFFICIAL_DERIVED` — 공식유도 |
| 산출 파일 | `Input/F1/data_raw/weather_anchor.json` · 3,584 bytes · md5 `7acf6428b3158410951c3deb277fb0e2` (줄바꿈 정규화) |

강풍 14/21 · 호우 20/30mm·h · 한파 −12/−15 · 폭염 33/35. 주의보=0.5 · 경보=1.0

### NOAA Solar Calculator 알고리즘

| | |
|---|---|
| 제공 기관 | NOAA Global Monitoring Laboratory |
| 주소 | <https://gml.noaa.gov/grad/solcalc/calcdetails.html> |
| 이용 조건 | 공공 도메인 (미국 연방 저작물)  *(출처: 등재부)* |
| 확인 시점 | 2026-08 |
| 정박하는 축 | sunset · civil_twilight |
| 결과 등급 | `OFFICIAL_DERIVED` — 공식유도 |

좌표·날짜에서 직접 계산 — API 키 불필요, 오차 ±1분. 태양 고도 −6도를 직접 계산한다(일몰+상수 근사가 아니다)

### 서울시 소방재난본부 산악사고 연령별 구조인원

| | |
|---|---|
| 제공 기관 | 서울특별시 소방재난본부 |
| 주소 | <https://news.seoul.go.kr/safe/archives/505680> |
| 이용 조건 | 공공누리 — 원출처 표시  *(출처: 등재부)* |
| 확인 시점 | 2026-08-25 |
| 정박하는 축 | age_risk_weight |
| 결과 등급 | `EXTERNAL_ANCHORED` — 외부정박 |
| 산출 파일 | `Input/scenario_pipeline/build_age_risk_table.py` · 11,968 bytes · md5 `098c3cfc693e5d09980c5c73f5d7de0b` (줄바꿈 정규화) |

2017–2019 연중 산악사고 구조활동 4,089건 · 구조인원 2,826명. 대역 공표분 2,597명(91.9%): 20대 300 · 30대 214 · 40대 429 · 50대 835 · 60대 563 · 70대 256. 원인 실족추락 1,136 · 조난 584 · 개인질환 310. ⚠️ **점유율이지 사고율이 아니다** — 노출(인구x참여율)로 나눠서 쓴다(build_age_risk_table). 🔴 원인이 섞여 있어 A1(추락) 축과 정확히 같지 않다. 종전 fnnews 2005–07 인용본을 이 1차 발표본으로 교체

### 산림청 등산·숲길체험 국민의식 실태조사 2022

| | |
|---|---|
| 제공 기관 | 산림청 |
| 주소 | <https://www.incheontoday.com/news/articleView.html?idxno=226739> |
| 이용 조건 | 보도 인용 — 원보고서 확인 필요  *(출처: 등재부)* |
| 확인 시점 | 2026-08-25 |
| 정박하는 축 | age_risk_weight 분모 |
| 결과 등급 | `EXTERNAL_ANCHORED` — 외부정박 |
| 산출 파일 | `Input/scenario_pipeline/build_age_risk_table.py` · 11,968 bytes · md5 `098c3cfc693e5d09980c5c73f5d7de0b` (줄바꿈 정규화) |

월 1회 이상 등산·숲길 체험률 — 20대 59% · 30대 70% · 40대 71% · 50대 85% · **60대 이상 91%** (만 19~79세 n=1,800). 🔴 조사가 '60대 이상' 하나로만 주므로 60대와 70대+ 에 같은 값을 적용한다. 조사 상한이 79세라 80대+ 노출이 부풀고, 그만큼 **고령층 위험이 낮게 나온다.** 🟡 '월1회' 는 빈도이지 산행 시간·난이도가 아니다

### 행정안전부 주민등록 인구통계 (연령대 구성비)

| | |
|---|---|
| 제공 기관 | 행정안전부 |
| 주소 | <https://jumin.mois.go.kr/> |
| 이용 조건 | 공공누리  *(출처: 등재부)* |
| 확인 시점 | 2026-08-25 |
| 정박하는 축 | age_risk_weight 분모 |
| 결과 등급 | `OFFICIAL_DERIVED` — 공식유도 |
| 산출 파일 | `Input/scenario_pipeline/build_age_risk_table.py` · 11,968 bytes · md5 `098c3cfc693e5d09980c5c73f5d7de0b` (줄바꿈 정규화) |

2025-12-31 기준 총 51,117,378명. 구성비 20대 11.12 · 30대 13.06 · 40대 14.83 · 50대 16.89 · 60대 15.50 · 70대이상 13.76(%). 노출 분모의 인구 항이다. 🟡 사고 통계는 서울 관할(2017–19)인데 인구는 전국(2025)이다 — 연령 '모양' 만 쓰지만 일치하지 않는다. ⚠️ '70대 이상' 에 80대+ 가 포함된다

---

## 🟡 경로개통 (2건)

### 기상청 지상(종관, ASOS) 일자료

| | |
|---|---|
| 제공 기관 | 기상청 (data.go.kr) |
| 주소 | <https://www.data.go.kr/data/15059093/openapi.do> |
| 이용 조건 | 공공누리 — 인증키 필요  *(출처: 등재부)* |
| 확인 시점 | 2026-08-24 |
| 정박하는 축 | E2 정점 |
| 결과 등급 | `OFFICIAL_DERIVED` — 공식유도 |

build_weather_extremes.py 로 적재한다(인증키 필요 · 원본은 로컬 보관). 🔴 서울(108)은 평지 관측소라 능선 바람을 과소평가한다 — 이 정박점은 보수적으로 틀린다. ⚠️ **지금 이 환경에 적재돼 있는가는 여기 적지 않는다** — environment_status() 가 재서 말한다

### 산림빅데이터거래소 등산로 표준데이터 (전국)

| | |
|---|---|
| 제공 기관 | 한국등산·트레킹지원센터 / 산림빅데이터거래소 |
| 주소 | <https://www.forestdata.kr/> |
| 이용 조건 | 원출처 이용조건 확인 필요  *(출처: 등재부)* |
| 확인 시점 | 2026-08-25 |
| 정박하는 축 | descent_ref 속도비 |
| 결과 등급 | `OFFICIAL_DERIVED` — 공식유도 |
| 산출 파일 | `Input/scenario_pipeline/build_descent_ratio.py` · 7,661 bytes · md5 `a6f5e71730a4d7552849a22360dc0b68` (줄바꿈 정규화) |

TB_FGDI_WG_MT_WAY_ALL 전국 57,890구간 · 북한산 540구간. 같은 구간의 **상행·하행 소요시간**(PMNTN_UPPL/PMNTN_GODN, 분)이 나란히 있어 속도비가 바로 나온다 — F3 DESCENT_SPEED_FACTOR 의 'GIS FLINK 방향별 소요시간 확인 후 교체' 자리다. 🔴 같은 표의 난이도 PMNTN_DFFL 은 **기각**: 북한산 540구간 중 쉬움 533 / 중간 7(98.7%) · 전국도 쉬움 98.5% 로 변별력이 없다. 등급이 있다는 것과 라벨을 가른다는 것은 다르다. ⚠️ 하행 0분 구간은 '짧다' 인지 '미기입' 인지 알 수 없어 제외한다. ⚠️ 분 단위 정수라 짧은 구간(중위 175m)의 비가 거칠다 → 중위수 사용. ⚠️ 기준일 2016-12-31. 원본은 로컬 보관(저장소에 담지 않는다)

---

## ⬜ 미적재 (6건)

### 산림청 100대명산 등산로 GPX

| | |
|---|---|
| 제공 기관 | 한국등산·트레킹지원센터 (data.go.kr) |
| 주소 | <https://www.data.go.kr/data/15098177/fileData.do> |
| 이용 조건 | 공공누리 — 원출처 표시  *(출처: 등재부)* |
| 확인 시점 | 2026-08-23 |
| 정박하는 축 | elevation · slope_deg · trail_route · trail_difficulty |
| 결과 등급 | `MEASURED` — 실측 |

101개 산 · 링크 148,451 · 2,009km. 청계산·수리산 포함(100대명산 목록엔 없다) · **광교산 없음**. ⚠️ 원본은 gitignore 대상이라 저장소에 담기지 않는다(각자 로컬 보관) — 있는지 없는지는 environment_status() 가 재서 말한다

### 전국 주요 봉우리 코스 GPX

| | |
|---|---|
| 제공 기관 | 한국등산·트레킹지원센터 (data.go.kr) |
| 주소 | <https://www.data.go.kr/data/15108086/fileData.do> |
| 이용 조건 | 공공누리 — 원출처 표시  *(출처: 등재부)* |
| 확인 시점 | 2026-08-24 |
| 정박하는 축 | elevation · trail_route |
| 결과 등급 | `MEASURED` — 실측 |

100대명산 zip 하나만 보고 '광교산 GPX 없음' 이라고 판정했던 것을 정정하며 발견. 커버리지 확대 후보

### 기상청 낙뢰연보 2023–2025

| | |
|---|---|
| 제공 기관 | 기상청 |
| 주소 | <https://www.weather.go.kr/w/obs-climate/lightning.do> |
| 이용 조건 | 공공누리  *(출처: 등재부)* |
| 확인 시점 | 2026-08-24 |
| 정박하는 축 | E2 lightning |
| 결과 등급 | `PROJECT_DERIVED` — 규칙파생 |

대상 산 인접 4개 구의 단위면적당 연간 낙뢰 밀도 3개년. 위험반경 10.2km 는 **30-30 규칙**(340m/s x 30s)에서 유도. 기저 확률 4.13%. 밀도·반경은 OFFICIAL_DERIVED 인데 세션에 붙이는 **동반 모델이 우리 가정**이라 등급이 내려간다

### 한국천문연구원 출몰시각 정보 API

| | |
|---|---|
| 제공 기관 | 한국천문연구원 (data.go.kr) |
| 주소 | <https://www.data.go.kr/data/15012688/openapi.do> |
| 이용 조건 | 공공누리 — 인증키 필요  *(출처: 등재부)* |
| 확인 시점 | 2026-08-24 |
| 정박하는 축 | sunset 대조 |
| 결과 등급 | `OFFICIAL_DERIVED` — 공식유도 |

🟡 **승급이 아니라 대조용이다.** NOAA 계산이 이미 OFFICIAL_DERIVED 라 우선순위가 낮다

### 공개 낙상 데이터셋 (SisFall · UR Fall · FallAllD)

| | |
|---|---|
| 제공 기관 | Univ. of Rzeszow / MDPI / IEEE DataPort |
| 주소 | — (알고리즘·문헌) |
| 이용 조건 | 🔴 데이터셋별 상이 — 상업 이용 제한 확인 필요  *(출처: 등재부)* |
| 확인 시점 | 2026-08-24 |
| 정박하는 축 | E1 충격 임계 |
| 결과 등급 | `OUTCOME_PROXY` — 대리라벨 |

현재 임계 2.51g = 실측 정상활동 p999 x **1.25(임의 계수)**. 외부 낙상셋이 오면 계수가 사라지고 교차점이 그 자리를 대신한다. ⚠️ 국가 R&D 산출물이라 재배포 조건까지 봐야 한다 — **확인 전 미적재**

### GBIF 멧돼지(Sus scrofa) 관찰기록 · 한국

| | |
|---|---|
| 제공 기관 | GBIF |
| 주소 | <https://www.gbif.org/species/5231190> |
| 이용 조건 | 데이터셋별 CC — 원출처 표시  *(출처: 등재부)* |
| 확인 시점 | 2026-08-24 |
| 정박하는 축 | A2 sighting_recency |
| 결과 등급 | `EXTERNAL_ANCHORED` — 외부정박 |

좌표 보유 16,883건 · 2015~2026 구간 3,822건. 🔴 **단위가 시간이 아니라 일**이라 recency_h 를 그대로 못 채운다 (축 단위 재정의는 규격 사안). ⚠️ 조사 노력 편향 — 2016~18 에 몰려 있고 이는 개체수 변화가 아니라 조사 사업 시기다. 곰(Ursus thibetanus)은 좌표 보유 12건으로 불가

---

## 🔴 기각 (4건)

### 국립공원공단 국립공원 탐방로 공간데이터 2017

| | |
|---|---|
| 제공 기관 | 국립공원공단 |
| 주소 | <https://www.data.go.kr/> |
| 이용 조건 | 공공누리  *(출처: 등재부)* |
| 확인 시점 | 2026-08-25 |
| 정박하는 축 | F4 trail_difficulty |
| 결과 등급 | `PROJECT_DERIVED` — 규칙파생 |

🔴 `난이도` 컬럼이 있으나 **등급이 아니라 연속 지수**다(2.15 · 2.88 · 1.61 …). 그리고 910,110행은 노선이 아니라 **좌표점**이라 `지리정보시스템 상 거리`·`쉐입거리`와 카운트가 정확히 같다 — 고유값이 적은 것은 단계가 적어서가 아니라 노선이 적어서다. 🟡 지수 자체는 등급 경계를 우리가 정하지 않아도 되므로 재료로는 낫지만, 우리 GPX 링크와 접합할 식별자가 없다

### 국립생태원 로드킬 신고 현황

| | |
|---|---|
| 제공 기관 | 국립생태원 |
| 주소 | <https://www.data.go.kr/> |
| 이용 조건 | 공공누리  *(출처: 등재부)* |
| 확인 시점 | 2026-08-24 |
| 정박하는 축 | A2 sighting_recency |
| 결과 등급 | `PENDING` — 근거없음(대기) |

🔴 **좌표가 없다.** 63,843건에 종명·접수일시는 있으나 위치가 도로명뿐이다(멧돼지 136건). 특정 지점 근처 목격을 만들 수 없다

### 한국도로공사 로드킬 발생 현황

| | |
|---|---|
| 제공 기관 | 한국도로공사 |
| 주소 | <https://www.data.go.kr/> |
| 이용 조건 | 공공누리  *(출처: 등재부)* |
| 확인 시점 | 2026-08-24 |
| 정박하는 축 | A2 sighting_recency |
| 결과 등급 | `PENDING` — 근거없음(대기) |

🟡 좌표는 있으나 **고속도로 5km 구간 단위**라 등산로와 무관하다(60행)

### 소방청 소방분야 통계연보 (연령 교차표)

| | |
|---|---|
| 제공 기관 | 소방청 |
| 주소 | <https://www.data.go.kr/> |
| 이용 조건 | 공공누리  *(출처: 등재부)* |
| 확인 시점 | 2026-08-24 |
| 정박하는 축 | age_risk_weight |
| 결과 등급 | `PENDING` — 근거없음(대기) |

🔴 **산악 x 연령 교차표가 없다.** 산악 관련은 구조대 배치·구조활동 유형별 통계뿐이고 연령 축이 없다. 연보의 연령별 표는 전체 이송환자로 질병 이송이 대부분이라 산악사고 연령 위험의 대리로 쓸 수 없다. → 서울시 자료(seoul_fire_age)로 경로가 바뀌었다

---

## 등급이 무엇을 뜻하나

| 등급 | 한글 | 뜻 |
|---|---|---|
| `MEASURED` | 실측 | 우리 데이터에서 직접 잰 값 |
| `OFFICIAL_DERIVED` | 공식유도 | 공공기관 공식 기준·관측에서 유도한 값 |
| `EXTERNAL_ANCHORED` | 외부정박 | 공개 데이터셋·문헌에 정박한 값 |
| `OUTCOME_PROXY` | 대리라벨 | 정답 대신 쓰는 대리지표 |
| `MODELED` | 모델가정 | 우리가 세운 모델로 채운 값 |
| `PROJECT_DERIVED` | 규칙파생 | 실측 재료에 우리 가정을 더해 만든 값 |
| `PLACEHOLDER` | 근거없음(임시) | 아직 아무 근거가 없다 |
| `PENDING` | 근거없음(대기) | 자료를 확보하지 못했다 |
| `STRUCTURAL` | 구조검증만 | 구조만 검증했고 라벨을 학습에 쓸 수 없다 |

> 시나리오의 등급은 **가장 약한 정박점**이 정한다. 강한 것 하나로 약한 것을 가릴 수 없다.
> 자료가 강해도 그것을 세션에 붙이는 방식이 모델이면 등급이 내려간다 — E2 낙뢰가 그 예다.

## 무결성 확인

✅ 등재부와 실물이 일치한다 (상태 · 등급 리터럴 · 파일 존재 · 라이선스 표기).

