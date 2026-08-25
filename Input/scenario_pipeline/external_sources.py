# -*- coding: utf-8 -*-
"""
external_sources.py — 외부에서 가져온 것 **전량의 등재부**
============================================================
연구원 피드백: *"따로 수집한 데이터 및 정보는 레퍼런스(링크) 한 페이지에 정리
⇒ 근거 제시!"* / *"외부데이터로 정박한다는 건 새로운 생각"*

## 왜 손으로 적지 않나

레퍼런스를 문서에 손으로 쓰면 정박점이 승격·강등될 때 문서가 거짓말이 된다.
이 사이클에서 정확히 그 사고를 세 번 잡았다(F4 세 항목 · E2 정점 · 라벨 5벌).
그래서 **여기 한 번 적고 `gen_references.py` 가 문서를 만든다.**

## 무엇이 등재 대상인가

우리가 만들지 않은 것 전부다. 실측 데이터셋·공공 통계·공식 기준·계산 알고리즘·문헌.
**기각된 것도 등재한다** — "찾아봤고 안 됐다" 가 근거의 일부이고, 심사에서 그쪽이 강하다.

## 필드 규약

    id          코드에서 참조하는 키
    name        자료명 (발표에 그대로 쓸 수 있는 표기)
    org         제공 기관
    url         공개 주소. 없으면 None (알고리즘·문헌은 doi/논문 표기)
    license     이용 조건. **데이터 파일에 license 컬럼이 있으면 그 값을 정본으로 쓴다**
    artifacts   저장소 안의 산출 파일(들). 상대경로. 없으면 ()
    axes        이 자료가 정박하는 축
    grade       그 정박의 결과 등급 (anchor_map.GRADE_ORDER 리터럴)
    status      적재됨 / 경로개통 / 미적재 / 기각
    note        한 줄. 특히 **한계와 편향**을 적는다
    obtained    확인·수집 시점 (YYYY-MM-DD). 미적재면 조사 시점

⚠️ `grade` 는 **그 자료가 실제로 만들어 낸 등급**이다. 자료가 강해도 그것을 세션에
   붙이는 방식이 모델이면 등급이 내려간다(E2 낙뢰가 그 예다).
"""
from __future__ import annotations

# 상태 리터럴 — 테스트가 이 집합 밖의 값을 잡는다.
STATUS = ("적재됨", "경로개통", "미적재", "기각")

SOURCES = (
    # ── 사람 축 ────────────────────────────────────────────
    dict(id="knhanes", name="국민건강영양조사(KNHANES) 2020–2024 통합",
         org="질병관리청",
         url="https://knhanes.kdca.go.kr/knhanes/sub03/sub03_02_05.do",
         license=None,   # 파일의 license 컬럼에서 읽는다
         artifacts=("Input/F1/data_raw/dist_summary_knhanes.csv",
                    # 위 요약에서 유도한 판정용 참조표 (baseline_reference 의 정본 원본)
                    "Input/F1/data_raw/baseline_hr_reference.csv"),
         axes=("hr_rest", "hr_std", "체형", "혈압", "질환 유병"),
         grade="EXTERNAL_ANCHORED", status="적재됨", obtained="2026-08",
         note="연령대x성별 16셀 176행 요약. 60대남 n=398. "
              "혈압·고혈압은 페르소나 조정자로만 쓰고 정답 라벨에 넣지 않는다(순환참조 방지). "
              "🔴 혈압 층별 안정심박은 요약표에 없다 — 개인 수준 보정 근거가 안 된다"),
    dict(id="pamap2", name="PAMAP2 Physical Activity Monitoring",
         org="UCI Machine Learning Repository",
         url="https://archive.ics.uci.edu/dataset/231/pamap2+physical+activity+monitoring",
         license=None,
         artifacts=("Input/F1/data_raw/dist_summary_pamap2.csv",),
         axes=("산행 강도 심박 대역", "정상 강도 상한"),
         grade="EXTERNAL_ANCHORED", status="적재됨", obtained="2026-08",
         note="등산 근사 6활동 110~130bpm. 상한 165bpm 은 계단 p95(162) 근처. "
              "🔴 165 는 60대 Tanaka 최대심박(163)보다 높다 — 개인 경로에서는 "
              "상단을 개인 최대심박으로 쓴다(hr_axis)"),
    dict(id="noneeg", name="Non-EEG Dataset for Assessment of Neurological Status",
         org="PhysioNet", url="https://physionet.org/content/noneeg/1.0.0/",
         license=None,
         artifacts=("Input/F1/data_raw/dist_summary_noneeg.csv",),
         axes=("SpO2 기저 분포",),
         grade="EXTERNAL_ANCHORED", status="적재됨", obtained="2026-08",
         note="SpO2 95.9 / 1.71. ⚠️ 실 DB 는 env='real' SpO2 0건이라 "
              "'미측정' 이 실서비스 상시 경로다"),
    dict(id="wristppg", name="Wrist PPG During Exercise",
         org="PhysioNet", url="https://physionet.org/content/wrist/1.0.0/",
         license=None,
         artifacts=("Input/F1/data_raw/dist_summary_wristppg.csv",
                    "Input/F1/data_raw/interp_validation_wristppg.csv"),
         axes=("손목 PPG 심박 보간 검증",),
         grade="EXTERNAL_ANCHORED", status="적재됨", obtained="2026-08",
         note="심박 보간 오차 검증용. ⚠️ 운동 중 손목 PPG 는 원신호 이상치율이 "
              "15~38% 로 높다(walking 기록 실측) — 필터 전후 오차가 ECG 대비 "
              "17~19bpm 이다. **실측 심박을 그대로 믿지 않는 근거**이고, "
              "그래서 hr 에 측정 노이즈를 주입한다"),

    # ── 사고·공간 축 ───────────────────────────────────────
    dict(id="fire_accident", name="소방청 산악사고 현황 (정제본)",
         org="소방청", url="https://www.data.go.kr/",
         # ⚠️ 원본 CSV 에는 license 컬럼이 없다. 같은 원천에서 유도한
         #    dist_summary_weather.csv 의 license 컬럼이 조건을 적고 있어 그것을 승계한다.
         license="소방청 산악사고 현황(공공데이터) — 재배포 조건 원출처 확인 필요",
         artifacts=("Input/F1/data_raw/현황데이터_필수선택_정제.csv",
                    # 같은 원천에서 유도한 사고 동반 기상 요약
                    "Input/F1/data_raw/dist_summary_weather.csv"),
         axes=("accident", "accident_cluster", "사고 동반 기상"),
         grade="MEASURED", status="적재됨", obtained="2026-08",
         note="전국 31,526건(좌표 유효분). 북한산 6,664 · 설악산 6,708 · "
              "🔴 **청계산 0건**. 33컬럼에 **연령 항목이 없다** → age_risk 정박 불가"),
    dict(id="hazard_poi_shp", name="등산로 위험 POI shapefile (tour_id 1961)",
         org="한국등산·트레킹지원센터", url="https://www.data.go.kr/",
         license="원출처 이용조건 확인 필요",
         artifacts=("Input/F1/data_raw/poi_1961.shp",
                    "Input/F1/data_raw/poi_1961.dbf"),
         axes=("hazard_poi",),
         grade="OUTCOME_PROXY", status="적재됨", obtained="2026-08",
         note="청계산 539행 → 위험 지점 43점. 증거 등급 실측: "
              "**명시 5 · 추정 23 · 약한추정 15**. CATE_CD 전량 공백이라 "
              "이름으로 유도했다 — 낙석·절벽·결빙은 이름 0건으로 미정박"),
    dict(id="gpx_100", name="산림청 100대명산 등산로 GPX",
         org="한국등산·트레킹지원센터 (data.go.kr)",
         url="https://www.data.go.kr/data/15098177/fileData.do",
         license="공공누리 — 원출처 표시",
         artifacts=(), axes=("elevation", "slope_deg", "trail_route",
                             "trail_difficulty"),
         grade="MEASURED", status="미적재", obtained="2026-08-23",
         note="101개 산 · 링크 148,451 · 2,009km. 청계산·수리산 포함(100대명산 "
              "목록엔 없다) · **광교산 없음**. ⚠️ 원본은 gitignore 대상이라 "
              "저장소에 담기지 않는다(각자 로컬 보관) — 있는지 없는지는 "
              "environment_status() 가 재서 말한다"),
    dict(id="gpx_peaks", name="전국 주요 봉우리 코스 GPX",
         org="한국등산·트레킹지원센터 (data.go.kr)",
         url="https://www.data.go.kr/data/15108086/fileData.do",
         license="공공누리 — 원출처 표시",
         artifacts=(), axes=("elevation", "trail_route"),
         grade="MEASURED", status="미적재", obtained="2026-08-24",
         note="100대명산 zip 하나만 보고 '광교산 GPX 없음' 이라고 판정했던 것을 "
              "정정하며 발견. 커버리지 확대 후보"),
    dict(id="dem_copernicus", name="Copernicus DEM GLO-30",
         org="ESA / Copernicus",
         url="https://spacedata.copernicus.eu/collections/copernicus-digital-elevation-model",
         license=None,
         artifacts=("Input/A1/data_raw/dist_summary_dem_slope.csv",
                    "Input/A1/data_raw/steep_zone_stats.csv"),
         axes=("경사 분포 대조",),
         grade="EXTERNAL_ANCHORED", status="적재됨", obtained="2026-08",
         note="경사 요약만 적재. F3 terrain_shade(지형 차폐)는 **래스터가 필요**하고 "
              "GPX 고도는 선형 표본이라 지평선 고도각의 재료가 못 된다"),

    # ── 기상 축 ────────────────────────────────────────────
    dict(id="kma_advisory", name="기상청 기상특보 발령 기준",
         org="기상청", url="https://www.weather.go.kr/w/weather/warning/standard.do",
         license="공공누리",
         artifacts=("Input/F1/data_raw/weather_anchor.json",),
         axes=("weather_risk_score",),
         grade="OFFICIAL_DERIVED", status="적재됨", obtained="2026-08",
         note="강풍 14/21 · 호우 20/30mm·h · 한파 −12/−15 · 폭염 33/35. "
              "주의보=0.5 · 경보=1.0"),
    dict(id="kma_lightning_yearbook", name="기상청 낙뢰연보 2023–2025",
         org="기상청", url="https://www.weather.go.kr/w/obs-climate/lightning.do",
         license="공공누리",
         artifacts=(), axes=("E2 lightning",),
         grade="PROJECT_DERIVED", status="미적재", obtained="2026-08-24",
         note="대상 산 인접 4개 구의 단위면적당 연간 낙뢰 밀도 3개년. "
              "위험반경 10.2km 는 **30-30 규칙**(340m/s x 30s)에서 유도. "
              "기저 확률 4.13%. 밀도·반경은 OFFICIAL_DERIVED 인데 세션에 붙이는 "
              "**동반 모델이 우리 가정**이라 등급이 내려간다"),
    dict(id="kma_asos", name="기상청 지상(종관, ASOS) 일자료",
         org="기상청 (data.go.kr)",
         url="https://www.data.go.kr/data/15059093/openapi.do",
         license="공공누리 — 인증키 필요",
         artifacts=(), axes=("E2 정점",),
         grade="OFFICIAL_DERIVED", status="경로개통", obtained="2026-08-24",
         note="build_weather_extremes.py 로 적재한다(인증키 필요 · 원본은 로컬 보관). "
              "🔴 서울(108)은 평지 관측소라 능선 바람을 과소평가한다 — 이 정박점은 "
              "보수적으로 틀린다. ⚠️ **지금 이 환경에 적재돼 있는가는 여기 적지 "
              "않는다** — environment_status() 가 재서 말한다"),
    dict(id="noaa_solar", name="NOAA Solar Calculator 알고리즘",
         org="NOAA Global Monitoring Laboratory",
         url="https://gml.noaa.gov/grad/solcalc/calcdetails.html",
         license="공공 도메인 (미국 연방 저작물)",
         artifacts=(), axes=("sunset", "civil_twilight"),
         grade="OFFICIAL_DERIVED", status="적재됨", obtained="2026-08",
         note="좌표·날짜에서 직접 계산 — API 키 불필요, 오차 ±1분. "
              "태양 고도 −6도를 직접 계산한다(일몰+상수 근사가 아니다)"),
    dict(id="kasi_sunrise", name="한국천문연구원 출몰시각 정보 API",
         org="한국천문연구원 (data.go.kr)",
         url="https://www.data.go.kr/data/15012688/openapi.do",
         license="공공누리 — 인증키 필요",
         artifacts=(), axes=("sunset 대조",),
         grade="OFFICIAL_DERIVED", status="미적재", obtained="2026-08-24",
         note="🟡 **승급이 아니라 대조용이다.** NOAA 계산이 이미 "
              "OFFICIAL_DERIVED 라 우선순위가 낮다"),

    # ── 오늘 발견 (미적재) ─────────────────────────────────
    dict(id="seoul_fire_age", name="서울시 소방재난본부 산악사고 연령별 구조인원",
         org="서울특별시 소방재난본부",
         url="https://news.seoul.go.kr/safe/archives/505680",
         license="공공누리 — 원출처 표시",
         artifacts=("Input/scenario_pipeline/build_age_risk_table.py",),
         axes=("age_risk_weight",),
         grade="EXTERNAL_ANCHORED", status="적재됨", obtained="2026-08-25",
         note="2017–2019 연중 산악사고 구조활동 4,089건 · 구조인원 2,826명. "
              "대역 공표분 2,597명(91.9%): 20대 300 · 30대 214 · 40대 429 · "
              "50대 835 · 60대 563 · 70대 256. 원인 실족추락 1,136 · 조난 584 · "
              "개인질환 310. ⚠️ **점유율이지 사고율이 아니다** — 노출(인구x참여율)로 "
              "나눠서 쓴다(build_age_risk_table). 🔴 원인이 섞여 있어 A1(추락) 축과 "
              "정확히 같지 않다. 종전 fnnews 2005–07 인용본을 이 1차 발표본으로 교체"),
    dict(id="forest_hiking_rate", name="산림청 등산·숲길체험 국민의식 실태조사 2022",
         org="산림청",
         url="https://www.incheontoday.com/news/articleView.html?idxno=226739",
         license="보도 인용 — 원보고서 확인 필요",
         artifacts=("Input/scenario_pipeline/build_age_risk_table.py",),
         axes=("age_risk_weight 분모",),
         grade="EXTERNAL_ANCHORED", status="적재됨", obtained="2026-08-25",
         note="월 1회 이상 등산·숲길 체험률 — 20대 59% · 30대 70% · 40대 71% · "
              "50대 85% · **60대 이상 91%** (만 19~79세 n=1,800). "
              "🔴 조사가 '60대 이상' 하나로만 주므로 60대와 70대+ 에 같은 값을 "
              "적용한다. 조사 상한이 79세라 80대+ 노출이 부풀고, 그만큼 "
              "**고령층 위험이 낮게 나온다.** 🟡 '월1회' 는 빈도이지 산행 시간·"
              "난이도가 아니다"),
    dict(id="mois_population", name="행정안전부 주민등록 인구통계 (연령대 구성비)",
         org="행정안전부", url="https://jumin.mois.go.kr/",
         license="공공누리",
         artifacts=("Input/scenario_pipeline/build_age_risk_table.py",),
         axes=("age_risk_weight 분모",),
         grade="OFFICIAL_DERIVED", status="적재됨", obtained="2026-08-25",
         note="2025-12-31 기준 총 51,117,378명. 구성비 20대 11.12 · 30대 13.06 · "
              "40대 14.83 · 50대 16.89 · 60대 15.50 · 70대이상 13.76(%). "
              "노출 분모의 인구 항이다. 🟡 사고 통계는 서울 관할(2017–19)인데 "
              "인구는 전국(2025)이다 — 연령 '모양' 만 쓰지만 일치하지 않는다. "
              "⚠️ '70대 이상' 에 80대+ 가 포함된다"),

    dict(id="forest_trail_std", name="산림빅데이터거래소 등산로 표준데이터 (전국)",
         org="한국등산·트레킹지원센터 / 산림빅데이터거래소",
         url="https://www.forestdata.kr/",
         license="원출처 이용조건 확인 필요",
         artifacts=("Input/scenario_pipeline/build_descent_ratio.py",),
         axes=("descent_ref 속도비",),
         grade="OFFICIAL_DERIVED", status="경로개통", obtained="2026-08-25",
         note="TB_FGDI_WG_MT_WAY_ALL 전국 57,890구간 · 북한산 540구간. "
              "같은 구간의 **상행·하행 소요시간**(PMNTN_UPPL/PMNTN_GODN, 분)이 "
              "나란히 있어 속도비가 바로 나온다 — F3 DESCENT_SPEED_FACTOR 의 "
              "'GIS FLINK 방향별 소요시간 확인 후 교체' 자리다. "
              "🔴 같은 표의 난이도 PMNTN_DFFL 은 **기각**: 북한산 540구간 중 "
              "쉬움 533 / 중간 7(98.7%) · 전국도 쉬움 98.5% 로 변별력이 없다. "
              "등급이 있다는 것과 라벨을 가른다는 것은 다르다. "
              "⚠️ 하행 0분 구간은 '짧다' 인지 '미기입' 인지 알 수 없어 제외한다. "
              "⚠️ 분 단위 정수라 짧은 구간(중위 175m)의 비가 거칠다 → 중위수 사용. "
              "⚠️ 기준일 2016-12-31. 원본은 로컬 보관(저장소에 담지 않는다)"),

    # ── 기각 — '찾아봤고 안 됐다' 도 근거다 ────────────────
    dict(id="nps_trail_gis", name="국립공원공단 국립공원 탐방로 공간데이터 2017",
         org="국립공원공단", url="https://www.data.go.kr/",
         license="공공누리", artifacts=(), axes=("F4 trail_difficulty",),
         grade="PROJECT_DERIVED", status="기각", obtained="2026-08-25",
         note="🔴 `난이도` 컬럼이 있으나 **등급이 아니라 연속 지수**다"
              "(2.15 · 2.88 · 1.61 …). 그리고 910,110행은 노선이 아니라 "
              "**좌표점**이라 `지리정보시스템 상 거리`·`쉐입거리`와 카운트가 "
              "정확히 같다 — 고유값이 적은 것은 단계가 적어서가 아니라 노선이 "
              "적어서다. 🟡 지수 자체는 등급 경계를 우리가 정하지 않아도 되므로 "
              "재료로는 낫지만, 우리 GPX 링크와 접합할 식별자가 없다"),
    dict(id="nie_roadkill", name="국립생태원 로드킬 신고 현황",
         org="국립생태원", url="https://www.data.go.kr/",
         license="공공누리", artifacts=(), axes=("A2 sighting_recency",),
         grade="PENDING", status="기각", obtained="2026-08-24",
         note="🔴 **좌표가 없다.** 63,843건에 종명·접수일시는 있으나 위치가 "
              "도로명뿐이다(멧돼지 136건). 특정 지점 근처 목격을 만들 수 없다"),
    dict(id="ex_roadkill", name="한국도로공사 로드킬 발생 현황",
         org="한국도로공사", url="https://www.data.go.kr/",
         license="공공누리", artifacts=(), axes=("A2 sighting_recency",),
         grade="PENDING", status="기각", obtained="2026-08-24",
         note="🟡 좌표는 있으나 **고속도로 5km 구간 단위**라 등산로와 무관하다(60행)"),
    dict(id="nfa_yearbook_age", name="소방청 소방분야 통계연보 (연령 교차표)",
         org="소방청", url="https://www.data.go.kr/",
         license="공공누리", artifacts=(), axes=("age_risk_weight",),
         grade="PENDING", status="기각", obtained="2026-08-24",
         note="🔴 **산악 x 연령 교차표가 없다.** 산악 관련은 구조대 배치·구조활동 "
              "유형별 통계뿐이고 연령 축이 없다. 연보의 연령별 표는 전체 이송환자로 "
              "질병 이송이 대부분이라 산악사고 연령 위험의 대리로 쓸 수 없다. "
              "→ 서울시 자료(seoul_fire_age)로 경로가 바뀌었다"),
    dict(id="fall_datasets", name="공개 낙상 데이터셋 (SisFall · UR Fall · FallAllD)",
         org="Univ. of Rzeszow / MDPI / IEEE DataPort", url=None,
         license="🔴 데이터셋별 상이 — 상업 이용 제한 확인 필요",
         artifacts=(), axes=("E1 충격 임계",),
         grade="OUTCOME_PROXY", status="미적재", obtained="2026-08-24",
         note="현재 임계 2.51g = 실측 정상활동 p999 x **1.25(임의 계수)**. "
              "외부 낙상셋이 오면 계수가 사라지고 교차점이 그 자리를 대신한다. "
              "⚠️ 국가 R&D 산출물이라 재배포 조건까지 봐야 한다 — **확인 전 미적재**"),
    dict(id="gbif_boar", name="GBIF 멧돼지(Sus scrofa) 관찰기록 · 한국",
         org="GBIF", url="https://www.gbif.org/species/5231190",
         license="데이터셋별 CC — 원출처 표시",
         artifacts=(), axes=("A2 sighting_recency",),
         grade="EXTERNAL_ANCHORED", status="미적재", obtained="2026-08-24",
         note="좌표 보유 16,883건 · 2015~2026 구간 3,822건. "
              "🔴 **단위가 시간이 아니라 일**이라 recency_h 를 그대로 못 채운다 "
              "(축 단위 재정의는 규격 사안). ⚠️ 조사 노력 편향 — 2016~18 에 몰려 있고 "
              "이는 개체수 변화가 아니라 조사 사업 시기다. "
              "곰(Ursus thibetanus)은 좌표 보유 12건으로 불가"),
)


# ══════════════════════════════════════════════════════════
#  지금 이 환경에 무엇이 있는가 — **적어 두지 않고 잰다**
# ══════════════════════════════════════════════════════════
# ⚠️ [14차] 두 항목의 note 가 로컬 파일 상태를 상수로 주장하고 있었다
#    ("적재 전이라 현재 정점은 PLACEHOLDER" · "이 환경에서는 폴백").
#    등재부는 저장소에 커밋되는데 그 문장은 **환경마다 다른 사실**이다.
#    F4·E2 정점·F3 지형차폐에서 세 번 잡은 '표가 코드보다 낡음' 의 4번째다.
#    등재부는 '이 자료가 무엇인가' 만 말하고, '지금 있는가' 는 여기서 잰다.
import os as _os

_ROOT = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", ".."))

# 등재 자료가 **런타임에** 만들어 내는 산출물. artifacts 는 저장소에 커밋되는
# 파일이고, 이쪽은 gitignore 대상이라 환경마다 있고 없다.
RUNTIME_OUTPUTS = {
    "kma_asos": ("Input/scenario_pipeline/data/weather_extremes.json",),
    "gpx_100": ("Input/scenario_pipeline/data/trail_network.json",
                "Input/scenario_pipeline/data_bukhan/trail_network.json"),
    "gpx_peaks": ("Input/scenario_pipeline/data_bukhan/trail_network.json",),
    "seoul_fire_age": (),
    "forest_hiking_rate": (),
    "mois_population": (),
}


def environment_status(root=None):
    """지금 이 환경에서 자료별로 무엇이 실제로 있는지. **파일을 본다.**

    반환: {id: {"committed": bool, "runtime": bool, "paths": [있는 경로]}}
      committed  등재된 artifacts 가 저장소에 있는가
      runtime    그 자료의 런타임 산출물이 이 환경에 있는가 (없으면 폴백)
    """
    base = root or _ROOT
    out = {}
    for s in SOURCES:
        arts = [a for a in s["artifacts"]
                if _os.path.exists(_os.path.join(base, a))]
        rts = [a for a in RUNTIME_OUTPUTS.get(s["id"], ())
               if _os.path.exists(_os.path.join(base, a))]
        out[s["id"]] = {
            "committed": bool(s["artifacts"]) and len(arts) == len(s["artifacts"]),
            "runtime": bool(rts),
            "paths": sorted(arts + rts),
        }
    return out


def by_id(sid):
    for s in SOURCES:
        if s["id"] == sid:
            return s
    raise KeyError(f"등재되지 않은 외부 자료: {sid!r}")


def by_status(status):
    return tuple(s for s in SOURCES if s["status"] == status)


def all_axes():
    out = set()
    for s in SOURCES:
        out.update(s["axes"])
    return sorted(out)
