# 공통 레이아웃 및 스타일 컴포넌트 (CSS)

from __future__ import annotations

import base64
import html
from pathlib import Path
from typing import Iterable

import streamlit as st


PANEL_OPTIONS = [
    "시나리오 요약 Panel",
    "[1] DTO-1 Input Panel",
    "[2] Feature Engineering Panel",
    "[3] Model Explanation Panel",
    "[4] What-If Simulating Panel",
    "[5] Meta Learning 개인화 Panel",
    "[6] DTO-5 Output Panel",
    "[7] InferenceResult 저장 Panel",
]

SCENARIOS = [
    # 4번째 값: 시연 가능 여부(선택 화면 pill 표기용). 모든 시나리오는 골격 화면으로 진입 가능.
    # Input 통합 학습셋이 연동된 시나리오는 시연 가능 표기 (2026-08-24 E2 연동으로 9종 전량)
    ("A1", "낭떠러지 및 낙석 위험 구역 접근", "위험 구역 접근 시 생체 반응 + 지형 분석 → 경고 및 우회 경로", True),
    ("A2", "야생동물 출몰 지역 진입", "야생동물 출몰 지역 진입 시 이상 행동 패턴 감지 → 즉각 경고", True),
    ("A5", "과거 사고 다수 발생 지역 진입", "과거 사고 다수 발생 지역 진입 감지 → 경고 및 주의 안내", True),
    ("F1", "피로 및 심박 이상 감지", "이상 징후 감지 → 휴식 권고, 속도 및 경로 조절", True),
    ("F2", "위험 점수 임계치 초과", "위험 점수 임계치 초과 → 휴식 권고 및 회복 중심 산행 유도", True),
    ("F3", "일몰 시간 임박", "일몰 시간 임박 → 하산 권고, 야간 산행 예방", True),
    ("F4", "산행 코스 재추천", "개인 체력 기반 코스 실시간 재추천", True),
    ("E1", "복합 이상 감지 + 무응답", "복합 생체 및 물리 이상 감지 + 무응답 → 단계적 확인 후 자동 구조 요청", True),
    ("E2", "기상 급변 + 상태 이상", "기상 급변 + 사용자 상태 이상 동시 발생 → 임계치 초과 시 E-Call 자동 발동", True),
]


ASSET_DIR = Path(__file__).resolve().parents[1] / "assets"

# 공통 작업 레포 링크 (단일 URL)
GITHUB_REPO_URL = "https://github.com/SMU-LeeJeongMin/safe-agi-integrated"
GITHUB_LINK_LABEL = "SAFE AI Project"


def github_link_html(extra_class: str = "") -> str:
    """GitHub 아이콘 + 'SAFE AI Project' 문구로 구성된 링크 HTML을 반환한다."""
    icon_uri = _asset_data_uri("Github.png", "image/png")
    icon_img = f'<img src="{icon_uri}" alt="GitHub" />' if icon_uri else ""
    class_attr = f"project-link {extra_class}".strip()
    return (
        f'<a class="{class_attr}" href="{GITHUB_REPO_URL}" target="_blank" '
        f'rel="noopener noreferrer" aria-label="공통 GitHub 레포로 이동">'
        f'{icon_img}<span>{GITHUB_LINK_LABEL}</span></a>'
    )


def _asset_data_uri(filename: str, mime: str) -> str:
    """Streamlit HTML/CSS에서 쓸 base64 data URI를 반환한다."""
    path = ASSET_DIR / filename
    if not path.exists():
        return ""
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def inject_global_css() -> None:
    st.markdown(
        """
        <style>
        /* Pretendard 가변 폰트 (로컬 서빙): static/fonts/PretendardVariable.woff2,
           .streamlit/config.toml의 enableStaticServing = true 전제.
           아이콘 폰트와 코드 폰트는 적용 대상에서 제외 */
        @font-face {
            font-family: "Pretendard Variable";
            font-weight: 45 920;
            font-style: normal;
            font-display: swap;
            src: local("Pretendard Variable"),
                 url("app/static/fonts/PretendardVariable.woff2") format("woff2-variations");
        }
        html, body,
        [data-testid="stAppViewContainer"] *:not([data-testid="stIconMaterial"]):not([class*="material-symbols"]):not(code):not(pre):not(kbd):not(samp),
        [data-testid="stSidebar"] *:not([data-testid="stIconMaterial"]):not([class*="material-symbols"]):not(code):not(pre) {
            font-family: "Pretendard Variable", Pretendard, "Malgun Gothic", "Apple SD Gothic Neo", sans-serif !important;
        }
        :root {
            --safe-navy: #10233f;
            --safe-blue: #2e6b35;  /* 구 파란 브랜드색을 진초록으로 재지정 (변수명은 호환 유지) */
            --safe-sky: #eef1e8;
            --safe-green: #1f7a5a;
            --safe-red: #c83e3e;
            --safe-amber: #ad741b;
            --safe-gray: #667085;
            --safe-border: #e2e5dc;
            --safe-card: #ffffff;
        }
        .block-container { padding-top: 3.4rem; max-width: 1320px; }
        .main .block-container { font-size: 1.06rem; }
        .main .block-container p, .main .block-container li { font-size: 1.06rem; line-height: 1.65; }
        .main .block-container div[data-testid="stMarkdownContainer"] { font-size: 1.06rem; }
        h1 { font-size: 2.75rem !important; letter-spacing: -0.035em; }
        h2, h3 { letter-spacing: -0.025em; }
        [data-testid="stMetricValue"] { font-size: 2.25rem; }
        [data-testid="stMetricLabel"] { font-size: 1.06rem; }
        .safe-hero {
            border: 1px solid var(--safe-border);
            border-radius: 28px;
            padding: 42px 44px;
            background: linear-gradient(135deg, #f4f6f0 0%, #ffffff 46%, #eff7f1 100%);
            margin-bottom: 22px;
        }
        .safe-eyebrow { color: var(--safe-blue); font-weight: 800; letter-spacing: .08em; font-size: .9rem; }
        .safe-title { color: var(--safe-navy); font-size: 3.35rem; line-height: 1.08; font-weight: 900; margin: 10px 0 12px; letter-spacing: -0.05em; }
        .safe-subtitle { color: #344054; font-size: 1.25rem; line-height: 1.65; max-width: 880px; }
        .safe-card {
            border-radius: 20px;
            padding: 20px 22px;
            background: var(--safe-card);
            height: 100%;
        }
        .safe-card.soft { background: #f8f9f4; }
        .safe-card.green { background: #f2fbf7; border-color: #cdebdc; }

        /* 패널 제목 배너: 왼쪽 큰 번호 + 오른쪽 사선 초록 리본 */
        .panel-banner {
            display: flex;
            align-items: center;
            gap: 20px;
            margin: 2px 0 20px;
        }
        .panel-banner-num {
            flex: 0 0 76px;
            font-size: 3.4rem;
            font-weight: 900;
            color: #2e6b35;
            line-height: .95;
            letter-spacing: -0.03em;
        }

        /* 본문 상세보기 expander: 박스 테두리 제거, 라벨과 화살표 한 줄 가운데 정렬.
           라벨 래퍼에 Streamlit이 flex-grow와 width 100%를 주므로 !important로 눌러야
           가운데 정렬이 적용된다 (사이드바 expander는 흰 카드 유지, 1.45.1 DOM 기준) */
        [data-testid="stMain"] [data-testid="stExpander"] details {
            border: none;
        }
        [data-testid="stMain"] [data-testid="stExpander"] summary {
            display: flex;
            flex-direction: row;
            justify-content: center !important;
            align-items: center;
            gap: 6px;
        }
        [data-testid="stMain"] [data-testid="stExpander"] summary > span,
        [data-testid="stMain"] [data-testid="stExpander"] summary > div,
        [data-testid="stMain"] [data-testid="stExpander"] summary [data-testid="stMarkdownContainer"] {
            flex: 0 0 auto !important;
            width: auto !important;
        }
        [data-testid="stMain"] [data-testid="stExpander"] summary [data-testid="stMarkdownContainer"] p {
            text-align: center;
        }

        /* panel 내부 소제목: 장식 없이 굵은 글씨로만 표기 */
        .panel-subsection {
            margin: 30px 0 14px;
        }
        /* 배너 바로 아래 첫 소제목: 다른 패널 첫 내용과 시작선을 맞춤 */
        .panel-subsection.first {
            margin-top: 0;
        }
        .panel-subsection span {
            display: inline-block;
            font-size: 1.25rem;
            font-weight: 800;
            color: #1f2937;
            padding: 0 2px 2px;
        }
        .panel-banner-body {
            flex: 1;
            background: #2e6b35;
            color: #ffffff;
            padding: 14px 52px 14px 22px;
            clip-path: polygon(0 0, 100% 0, calc(100% - 40px) 100%, 0 100%);
            border-radius: 4px;
        }
        .panel-banner-title {
            font-size: 1.55rem;
            font-weight: 800;
            line-height: 1.25;
        }
        .panel-banner-desc {
            font-size: .95rem;
            color: rgba(255, 255, 255, 0.88);
            margin-top: 3px;
        }

        /* 연한 초록 안내 박스 (파란 info 대체) */
        .soft-notice {
            background: #eef1e8;
            border-radius: 12px;
            padding: 14px 16px;
            color: #33402c;
        }

        /* [6] DTO-5: 나비형 4분할 + 중앙 서버 아이콘 */
        .dto5-quad {
            position: relative;
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 18px;
            margin: 6px 0 10px;
        }
        .dto5-quad-bubble {
            min-height: 190px;
            display: flex;
            flex-direction: column;
            justify-content: center;
        }
        .dto5-quad-row {
            display: flex;
            flex-wrap: wrap;
            gap: 6px 52px;
        }
        /* 필드명 줄맞춤용 격자 배치 (DTO-6 [6] Output 카드)
           flex 배치는 값 길이에 따라 다음 줄 필드명의 시작 위치가 밀리므로,
           열 수를 고정한 격자를 써서 위아래 줄의 필드명이 같은 x에 오게 함 */
        /* 열 수는 클래스로 지정함. streamlit markdown이 인라인 style 속성을
           걸러내서 CSS 사용자 정의 속성(--cols)이 전달되지 않았음 */
        .dto5-quad-grid {
            display: grid;
            /* 열 사이 가로 간격. 카드 폭이 고정이라 너무 넓히면 값이 줄바꿈되므로
               카드 좌우 여백을 34px에서 26px로 줄여 확보한 폭만큼만 늘림 */
            gap: 12px 32px;
            align-items: start;
        }
        /* 열 폭은 내용에 맞추되(auto) 격자이므로 모든 줄이 같은 폭을 공유함.
           1fr로 균등 분할하면 값이 불필요하게 줄바꿈되어 카드가 세로로 길어짐 */
        .dto5-quad-grid { justify-content: start; }
        .dto5-quad-grid.cols-1 { grid-template-columns: minmax(0, auto); }
        .dto5-quad-grid.cols-2 { grid-template-columns: repeat(2, minmax(0, auto)); }
        .dto5-quad-grid.cols-3 { grid-template-columns: repeat(3, minmax(0, auto)); }
        /* 값이 짧은 카드는 열을 균등 분할해 카드 폭을 채움
           auto(내용 기준)만 쓰면 값이 짧을 때 열이 왼쪽에 몰리고 오른쪽이 비어
           같은 규격의 카드인데도 DTO-6 카드보다 좁아 보임.
           값이 길면 균등 분할 시 줄바꿈이 생기므로 짧을 때만 적용함 */
        .dto5-quad-grid.fill.cols-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .dto5-quad-grid.fill.cols-3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
        /* 긴 알림 문구는 칸 폭 안에서 두 줄로 줄바꿈 */
        .dto5-quad .dto1-block { min-width: 0; }
        .dto5-quad .dto1-value {
            white-space: normal;
            word-break: keep-all;
            line-height: 1.45;
        }
        .dto5-quad .dto1-bubble::after {
            display: none; /* 말풍선 꼬리는 사용하지 않음 */
        }
        /* 4분할 카드: 다른 카드와 동일한 모서리(20px), 글씨 왼쪽 정렬 */
        .dto5-quad .dto5-quad-bubble {
            border-radius: 20px;
            text-align: left;
            padding-left: 26px;
            padding-right: 26px;
            background: #ecefe2;   /* [1] 입력 카드와 동일한 연한 배경으로 통일 */
        }

        /* ── [3] 같은 연령대 비교 위치 막대 (meter) ──────────
           하는 일: 기준 분포 안에서 이 사용자의 값이 어디인지 한 눈에 보이게 함
           형태 근거: 값 하나를 알려진 범위와 견주는 것이라 막대 그래프가 아니라
                      게이지(meter)가 맞음. [3] 위험 등급 게이지와 같은 문법을 씀
           색 근거: 계열이 하나뿐이라 범례가 필요 없고 단일 색조를 씀.
                    상위 25% 상태는 색만으로 알리지 않고 글씨(순위 문구와 꼬리표)와
                    마커 굵기로 함께 알림 (적록 색약에서 초록과 주황이 구분되지 않음) */
        /* 같은 연령대 비교 게이지
           폭과 높이는 위험 등급 그래프(.risk-gauge)와 동일하게 전체 폭 32px.
           색은 [4] What-If 시뮬레이션 입력값 게이지와 같은 값
             바탕 #ecefe2, 채움 #c9d4bb (scenario_kit의 gauge_styles와 동일)
           마커는 위험 등급 그래프처럼 세로 직선이며, 막대에 overflow:hidden을 두어
           위아래로 삐져나오지 않게 함 (.risk-gauge와 같은 방식)
           항목 이름은 "측정값과 판단 기준" 소제목과 같은 글씨 규격을 씀 */
        /* 항목 사이 간격 — 앞 항목 해석 문구와 다음 항목 이름이 붙어 보이지 않게 띄움 */
        .peer-item { margin: 0 0 34px; }
        .peer-item:last-child { margin-bottom: 0; }
        .peer-head {
            display: flex; align-items: baseline; justify-content: space-between;
            gap: 10px; margin: 0 0 6px;
        }
        /* 항목 이름 — [3] "판정의 근거" 카드 제목과 같은 규격 (1.06rem / 800 / #374151) */
        .peer-name { font-size: 1.06rem; font-weight: 800; color: #374151; }
        /* 순위 문구 — 마커 직선과 같은 진초록 */
        .peer-rank {
            color: #2e6b35; font-weight: 800; font-size: 1.06rem; white-space: nowrap;
        }
        /* 마커 위 값 표기 자리를 위해 위쪽 여백을 둠 (.risk-gauge-wrap과 같은 방식) */
        .peer-gauge-wrap { position: relative; padding-top: 24px; }
        .peer-mark-label {
            position: absolute; top: 0; transform: translateX(-50%);
            font-size: 1rem; font-weight: 700; color: #2e6b35;
            white-space: nowrap; letter-spacing: -0.01em;
        }
        .peer-track {
            position: relative; height: 32px; border-radius: 999px;
            overflow: hidden;          /* 마커가 막대 밖으로 나가지 않게 자름 */
            background: #ecefe2;       /* What-If 시뮬레이션 게이지 바탕과 동일 */
        }
        /* 가운데 50% 구간 (p25~p75). What-If 채움색과 동일 */
        .peer-band {
            position: absolute; top: 0; bottom: 0; border-radius: 999px;
            background: #c9d4bb;
        }
        /* 중앙값 눈금 — 채움 위에서 읽히도록 흰 얇은 선. 축을 중앙값 기준으로
           대칭으로 잡으므로 언제나 막대 가운데에 옴 */
        .peer-median {
            position: absolute; top: 0; bottom: 0; width: 2px;
            background: #ffffff; opacity: 0.9; transform: translateX(-1px);
        }
        /* 내 값 마커 — 위험 등급 그래프와 같은 세로 직선. 테두리를 두지 않음 */
        .peer-mark {
            position: absolute; top: 0; bottom: 0; width: 3px;
            border-radius: 99px; background: #2e6b35; transform: translateX(-1.5px);
        }
        /* 위험한 쪽 25% 이내도 마커 모양을 바꾸지 않음. 굵기가 갑자기 달라지면
           막대끼리 비교할 때 눈에 걸림. 경고는 게이지 아래 해석 문구가 말로 알림
           (색으로도 알리지 않음 — 적록 색약에서 초록과 주황은 ΔE 2.7로 구분되지 않아
           색 자체가 정보를 담지 못함) */
        /* 눈금 글씨는 위험 등급 그래프 눈금과 같은 크기, 같은 회색 */
        .peer-axis { position: relative; height: 22px; margin: 6px 0 0; }
        .peer-tick {
            position: absolute; top: 0; transform: translateX(-50%);
            color: #667085; font-size: 1rem; font-weight: 500; white-space: nowrap;
        }
        /* 항목 아래 해석 문구 — 기여도 그래프의 원문 표기(.model-contrib-name span)와
           같은 색, 같은 크기 */
        .peer-meaning { color: #667085; font-size: .95rem; font-weight: 600; margin: 6px 0 0; line-height: 1.55; }
        .peer-source { color: #667085; font-size: 0.86rem; margin: 2px 0 0; }

        /* [4] What-If: VS 게이지 레이아웃 */
        .whatif-vs {
            text-align: center;
            font-size: 1.9rem;
            font-weight: 900;
            color: #1f2937;
            padding-top: 14px;
            line-height: 1.1;
        }
        .whatif-side-title {
            text-align: left;
            font-size: 1.2rem;
            font-weight: 800;
            color: #1f2937;
            margin: 0 0 2px;
        }
        .whatif-side-status {
            text-align: left;
            color: #475467;
            font-size: 1rem;
            margin: 0;
        }
        .whatif-side-status b { color: #111827; }
        /* 상태 줄의 값(수치, 등급, 피로 상태) 캡슐 */
        .whatif-chip {
            display: inline-block;
            padding: 1px 11px;
            border-radius: 999px;
            background: #eef1e8;
            color: #111827;
            font-weight: 700;
            font-size: .95rem;
            line-height: 1.5;
            vertical-align: baseline;
        }
        .whatif-track {
            position: relative;
            height: 26px;
            border-radius: 999px;
            /* 카드 팔레트와 동일한 연세이지 바탕 */
            background: #ecefe2;
        }
        .whatif-track.gray { background: #ececea; }
        .whatif-fill {
            position: absolute;
            left: 0;
            top: 0;
            height: 100%;
            border-radius: 999px;
        }
        .whatif-fill.gray { background: #d6d6d2; }
        .whatif-metric-label {
            text-align: left;
            font-size: 1.06rem;
            font-weight: 800;
            color: #2e6b35;
            word-break: keep-all;   /* 한글 라벨의 단어 중간 줄바꿈 방지 */
        }
        .whatif-metric-label.gray { color: #374151; }
        .whatif-bar-value {
            font-size: 1.06rem;
            font-weight: 700;
            color: #111827;
            white-space: nowrap;
        }
        /* 오른쪽 게이지: 슬라이더 자체를 26px 알약 막대로 스타일링.
           채움은 테마 primary에 filter를 걸어 연한 초록 톤으로, 바탕은 밝은 웜 그레이로 보인다. */
        [class*="st-key-wfbar_"] [data-testid="stSlider"] {
            padding: 0;
        }
        [class*="st-key-wfbar_"] div[data-baseweb="slider"] {
            height: 30px;
            align-items: center;
            padding-top: 0;
            padding-bottom: 0;
        }
        [class*="st-key-wfbar_"] [data-testid="stSlider"] {
            min-height: 30px;
        }
        [class*="st-key-wfbar_"] div[data-baseweb="slider"] > div:first-child {
            position: relative;
        }
        /* 네이티브 트랙은 투명화하고, 실제 게이지는 파이썬이 주입하는
           ::before 알약(왼쪽 막대와 동일한 색 gradient)이 그린다 */
        [class*="st-key-wfbar_"] div[data-baseweb="slider"] > div:first-child > div {
            background: transparent !important;
        }
        [class*="st-key-wfbar_"] div[data-baseweb="slider"] {
            z-index: 1;
        }
        [class*="st-key-wfbar_"] [data-testid="stSliderTickBarMin"],
        [class*="st-key-wfbar_"] [data-testid="stSliderTickBarMax"],
        [class*="st-key-wfbar_"] [data-testid="stSliderThumbValue"] {
            display: none;
        }
        [class*="st-key-wfbar_"] div[data-baseweb="slider"] [role="slider"] {
            width: 24px;
            height: 24px;
            background: #2e6b35;
            border: 2px solid #ffffff;
            cursor: grab;
        }
        [class*="st-key-wfbar_"] div[data-baseweb="slider"] [role="slider"]:active {
            cursor: grabbing;
        }

        /* [2] Feature: 좌우 번갈아 배치되는 라운드 밴드 */
        /* [3] Model: 단계 카드 행, 마지막 대표값 카드만 초록 강조 (발표 슬라이드 구도) */
        .model3-grid {
            display: grid;
            gap: 16px;
            align-items: stretch;
        }
        .model3-card {
            background: #e9ecdf;
            border-radius: 14px;
            padding: 26px 24px 28px;
            display: flex;
            flex-direction: column;
        }
        .model3-card.highlight {
            background: #5b8f62;
        }
        .model3-name {
            color: #2e6b35;
            font-size: 1.06rem;
            font-weight: 800;
            letter-spacing: .01em;
        }
        .model3-value {
            color: #111827;
            font-size: 1.72rem;
            font-weight: 900;
            margin: 10px 0 12px;
        }
        /* 문장 제목용 변형 ([5] 개인화 전후 흐름 카드) */
        .model3-value.text { font-size: 1.2rem; line-height: 1.45; word-break: keep-all; }
        .model3-desc {
            color: #667085;
            font-size: .95rem;
            line-height: 1.55;
            word-break: keep-all;
        }
        .model3-card.highlight .model3-name { color: rgba(255, 255, 255, .85); }
        .model3-card.highlight .model3-value { color: #ffffff; }
        .model3-card.highlight .model3-desc { color: rgba(255, 255, 255, .82); }

        /* [2] Feature: feature명 헤더 카드 + 본문 카드 (발표 슬라이드 팔레트) */
        .feat2-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 16px;
            align-items: stretch;
        }
        .feat2-col {
            display: flex;
            flex-direction: column;
        }
        .feat2-head {
            background: #dfe6d6;
            color: #2e6b35;
            font-weight: 800;
            font-size: 1.06rem;
            text-align: center;
            border-radius: 12px;
            padding: 12px 10px;
            letter-spacing: .01em;
            word-break: break-all;
        }
        .feat2-body {
            flex: 1;
            margin-top: 12px;
            background: #ecefe2;
            border-radius: 12px;
            padding: 18px 18px 20px;
        }
        .feat2-sub {
            color: #667085;
            font-size: .95rem;
            font-weight: 500;
            margin-top: 12px;
        }
        .feat2-sub:first-child { margin-top: 0; }
        .feat2-text {
            color: #1f2937;
            font-size: 1rem;
            font-weight: 700;
            line-height: 1.5;
            margin-top: 2px;
            word-break: keep-all;
        }


        /* [1] Input: 왼쪽 현재 시점 카드 + 오른쪽 2x2 입력 카드 (연초록 팔레트) */
        .dto1-grid {
            display: grid;
            grid-template-columns: 1fr 2.05fr;
            gap: 16px;
            align-items: stretch;
        }
        .dto1-clock-card {
            background: #ecefe2;
            border-radius: 14px;
            padding: 22px 24px 24px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            gap: 22px;
        }
        .dto1-clock-title {
            color: #2e6b35;
            font-size: 1.2rem;
            font-weight: 800;
            margin-bottom: 8px;
        }
        .dto1-clock-head .time-value {
            color: #667085;
            font-size: 1rem;
            font-weight: 600;
            line-height: 1.5;
        }
        .dto1-clock-wrap {
            display: flex;
            justify-content: flex-start;
        }
        .dto1-watch-img {
            width: auto;
            height: 130px;
            margin-left: -10px; /* 카드 왼쪽 여백에 더 붙여 배치 */
            margin-bottom: 14px; /* 카드 하단과의 간격 확보 */
            opacity: .5; /* 진초록 아이콘을 연초록 톤으로 표현 */
        }
        .dto1-input-cards {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 16px;
        }
        .dto1-input-card {
            background: #ecefe2;
            border-radius: 14px;
            padding: 20px 22px;
        }
        .dto1-input-card .dto1-bubble-title {
            color: #2e6b35;
            margin-bottom: 10px;
        }
        .dto1-card-body {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 4px 20px;
        }
        .dto1-input-card .dto1-value { font-size: 1.06rem; }
        /* 현재 시점 카드의 값도 입력 카드와 동일한 크기로 표시 */
        .dto1-clock-card .dto1-value { font-size: 1.06rem; }

        /* [1] Input: 말풍선 4개 + 중앙 워치 구도 */
        .dto1-bubble-row {
            display: flex;
            gap: 18px;
            align-items: stretch;
            flex-wrap: wrap;
            margin: 6px 0 0;
        }
        .dto1-bubble {
            position: relative;
            flex: 1 1 0;
            min-width: 200px;
            background: var(--bubble, #e2e8d9);
            border-radius: 26px;
            padding: 18px 18px 20px;
        }
        .dto1-bubble-title {
            font-weight: 800;
            color: #2e6b35;
            font-size: 1.2rem;
            margin-bottom: 10px;
        }
        .dto1-bubble .dto1-value {
            font-size: 1.2rem;
        }
        .dto1-bubble::after {
            content: "";
            position: absolute;
            bottom: -16px;
            width: 0;
            height: 0;
            border: 17px solid transparent;
            border-top-color: var(--bubble, #e2e8d9);
            border-bottom: 0;
        }
        .dto1-bubble:nth-child(1)::after { right: 24px; transform: skewX(28deg); }
        .dto1-bubble:nth-child(2)::after { right: 34%; transform: skewX(14deg); }
        .dto1-bubble:nth-child(3)::after { left: 34%; transform: skewX(-14deg); }
        .dto1-bubble:nth-child(4)::after { left: 24px; transform: skewX(-28deg); }
        .dto1-watch {
            display: flex;
            justify-content: center;
            margin: 30px 0 6px;
        }
        .dto1-watch img {
            width: 96px;
            height: 96px;
        }
        .dto1-watch-time {
            text-align: center;
            color: #33402c;
            line-height: 1.45;
            margin: 0 0 22px;
        }
        .dto1-watch-time .time-label {
            font-weight: 800;
            color: #2e6b35;
            font-size: .95rem;
        }
        .dto1-watch-time .time-value {
            font-size: 1rem;
            font-weight: 600;
        }

        /* 시나리오 헤더: 초록 배너 + 겹치는 요약 카드 */
        .scenario-hero {
            /* 테마 primary(#2e6b35) 기준 초록. 본문 컨테이너 패딩(1rem)만큼
               좌우로 당겨 가로 가득 배치한다. */
            background: #2e6b35;
            border-radius: 0;
            margin-left: -1rem;
            margin-right: -1rem;
            padding: 32px calc(1rem + 34px) 30px;
            color: #ffffff;
        }
        .scenario-hero-eyebrow {
            color: rgba(255, 255, 255, 0.78);
            font-weight: 800;
            letter-spacing: .08em;
            font-size: .9rem;
        }
        .scenario-hero-title {
            color: #ffffff !important;
            font-size: 2.7rem;
            line-height: 1.15;
            font-weight: 900;
            letter-spacing: -0.04em;
            margin: 10px 0 0;
            padding: 0;
        }
        .scenario-hero-sub {
            margin-top: 14px;
            color: rgba(255, 255, 255, .86);
            font-size: 1rem;
            line-height: 1.65;
            max-width: 980px;
        }
        .safe-card.amber { background: #fff8ec; border-color: #f1d19a; }
        .safe-card.red { background: #fff3f3; border-color: #efc0c0; }
        .safe-card h3, .safe-card h4 { margin-top: 0; color: var(--safe-navy); }
        .safe-card h3 { font-size: 1.55rem; }
        .safe-card h4 { font-size: 1.2rem; }
        .safe-card .big { font-size: 2.05rem; font-weight: 900; color: var(--safe-navy); }

        .panel-description {
            color: #98a2b3;
            font-size: 1rem;
            line-height: 1.65;
            margin: -8px 0 18px;
        }
        .dto1-time-card {
            margin: 0 0 16px;
        }
        .dto1-time-value {
            display: inline-block;
            margin-left: 18px;
        }
        .dto1-time-muted {
            color: #667085;
            margin-left: 12px;
        }
        .dto1-card {
            min-height: 410px;
            height: 410px;
            box-sizing: border-box;
            overflow: visible;
        }
        [data-testid="column"]:has(.dto1-card),
        [data-testid="stVerticalBlock"]:has(.dto1-card),
        [data-testid="stHorizontalBlock"]:has(.dto1-card),
        [data-testid="column"]:has(.feature-card),
        [data-testid="stVerticalBlock"]:has(.feature-card),
        [data-testid="stHorizontalBlock"]:has(.feature-card),
        [data-testid="column"]:has(.model-metric-card),
        [data-testid="stVerticalBlock"]:has(.model-metric-card),
        [data-testid="stHorizontalBlock"]:has(.model-metric-card),
        [data-testid="column"]:has(.model-step-card),
        [data-testid="stVerticalBlock"]:has(.model-step-card),
        [data-testid="stHorizontalBlock"]:has(.model-step-card),
        [data-testid="column"]:has(.maml-persona-card),
        [data-testid="stVerticalBlock"]:has(.maml-persona-card),
        [data-testid="stHorizontalBlock"]:has(.maml-persona-card) {
            overflow: visible !important;
        }
        .dto1-main-value {
            color: var(--safe-navy);
            font-size: 1.72rem;
            font-weight: 900;
            line-height: 1.22;
            margin: 26px 0 16px;
        }
        .dto1-metric-block {
            margin: 13px 0 15px;
        }
        .dto1-label-row {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            margin-bottom: 3px;
        }
        .dto1-label {
            color: #667085;
            font-size: 1rem;
            font-weight: 500;
            line-height: 1.35;
        }
        .dto1-tooltip {
            position: relative;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 16px;
            height: 16px;
            border-radius: 999px;
            background: #f1f0ec;
            color: #667085;
            font-size: .72rem;
            font-weight: 800;
            cursor: help;
        }
        .dto1-tooltip-text {
            visibility: hidden;
            opacity: 0;
            position: absolute;
            left: 50%;
            bottom: calc(100% + 8px);
            transform: translateX(-50%);
            min-width: 230px;
            max-width: 280px;
            padding: 9px 11px;
            border-radius: 10px;
            background: #2e6b35;
            color: #ffffff;
            font-size: .9rem;
            font-weight: 600;
            line-height: 1.45;
            z-index: 9999;
            white-space: normal;
            word-break: keep-all;
        }
        .dto1-tooltip.dto1-tooltip-wide .dto1-tooltip-text {
            min-width: 480px;
            max-width: 620px;
            white-space: nowrap;
        }
        .dto1-tooltip.dto1-tooltip-nowrap .dto1-tooltip-text {
            min-width: max-content;
            max-width: none;
            white-space: nowrap;
        }
        .dto1-tooltip:hover .dto1-tooltip-text {
            visibility: visible;
            opacity: 1;
        }
        .dto1-expander-gap {
            height: 24px;
        }

        .feature-card {
            min-height: 290px;
            height: 290px;
            box-sizing: border-box;
            overflow: visible;
        }
        .feature-metric-block {
            margin-top: 18px;
        }
        .feature-table-gap {
            height: 28px;
        }
        /* [2] 하단 설명 블록 — 패널 소제목(panel-subsection)과 설명(panel-description)
           디자인을 그대로 사용하고, 카드 상자와 연결선 없이 흰 배경 위에 배치 */
        .story-subsection {
            display: flex;
            align-items: center;
            justify-content: space-between;
            /* 소제목 위 간격을 [3] 위험 등급 그래프 소제목과 동일한 실측 48px로 통일 */
            margin-top: 48px;
        }
        /* 헤드라인: feature 카드 머리글과 같은 초록, 같은 크기, bold 미사용 */
        .story-head {
            font-size: 1.06rem;
            font-weight: 500;
            color: #2e6b35;
            line-height: 1.45;
            word-break: keep-all;
            margin-bottom: 12px;
        }
        /* 헤드라인 내 핵심 수치 강조만 bold 유지 */
        .story-hl { background: #ecefe2; border-radius: 8px; padding: 1px 8px; color: #16734f; font-weight: 800; }
        .story-item {
            display: flex;
            align-items: baseline;
            gap: 9px;
            margin: 8px 0;
            font-size: 1rem;
            font-weight: 500;
            color: #667085;
            line-height: 1.55;
            word-break: keep-all;
        }
        .story-item::before {
            content: "";
            width: 7px;
            height: 7px;
            border-radius: 99px;
            /* 기여도 막대 범례 점(초록 계열)과 구분되도록 글자색과 동일한 회색으로 표기 */
            background: #667085;
            flex: none;
            /* 두 줄 이상 문장에서도 점이 첫 줄에 맞도록 상단 정렬 */
            align-self: flex-start;
            margin-top: 0.52em;
        }
        .story-item > span { flex: 1; min-width: 0; }
        /* 항목 내 강조(b)는 본문과 같은 회색, 같은 굵기로 표시 (별도 강조 미사용) */
        .story-item b { color: inherit; font-size: inherit; font-weight: inherit; }
        /* 이유 줄도 본문과 같은 회색으로 통일 (feature 카드 라벨 회색 #667085) */
        .story-item.why { color: #667085; }
        .story-item.why::before { background: #667085; }
        /* 배지: feature 카드 라벨과 같은 회색 일반 글씨
           (.panel-subsection span 규칙보다 우선하도록 선택자 구체화) */
        .panel-subsection span.story-badge {
            color: #667085;
            font-size: 0.95rem;
            font-weight: 500;
            white-space: nowrap;
            padding: 0;
        }
        .story-wbar {
            margin: 4px 0 10px;
            height: 32px;
            display: flex;
            /* 세그먼트를 이어 붙이고 맨 양끝만 둥글게 (위험 등급 그래프와 동일한 인상) */
            border-radius: 999px;
            overflow: hidden;
            background: transparent;
        }
        .story-wbar span {
            display: flex;
            align-items: center;
            justify-content: center;
            height: 100%;
            /* 세그먼트 안 비중 % 표기 */
            font-size: .88rem;
            font-weight: 700;
            white-space: nowrap;
            overflow: hidden;
        }
        /* 기여도 결론 줄 — 막대와 범례가 말한 것을 한 줄로 닫음.
           글머리 점을 두지 않아 아래 항목 목록(.story-item)과 층이 구분됨 */
        .story-conclusion {
            margin: 12px 0 0;
            font-size: 1rem;
            font-weight: 700;
            color: #374151;
            line-height: 1.55;
            word-break: keep-all;
        }
        .story-conclusion b { color: inherit; font-size: inherit; font-weight: 800; }
        .story-legend { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 1rem; font-weight: 500; color: #667085; }
        .story-legend i {
            display: inline-block;
            width: 9px;
            height: 9px;
            border-radius: 99px;
            margin-right: 5px;
            font-style: normal;
        }

        .feature-plain-desc {
            color: #667085;
            font-size: 1rem;
            font-weight: 500;
            line-height: 1.45;
            margin-top: 12px;
            word-break: keep-all;
        }
        .feature-formula-box {
            border-top: 1px solid #edf1f7;
            margin-top: 22px;
            padding-top: 12px;
        }
        .feature-formula-row {
            margin-bottom: 10px;
        }
        .feature-formula-label {
            display: block;
            color: #667085;
            font-size: .95rem;
            font-weight: 500;
            margin-bottom: 3px;
        }
        .feature-formula-text {
            display: block;
            color: #475467;
            font-size: 1rem;
            line-height: 1.45;
            font-weight: 500;
            word-break: keep-all;
        }
        .dto1-value {
            color: var(--safe-navy);
            font-size: 1.72rem;
            font-weight: 900;
            line-height: 1.18;
        }
        .dto1-note {
            color: #667085;
            font-size: 1rem;
            font-weight: 500;
            line-height: 1.5;
            margin-top: 3px;
            word-break: keep-all;
        }
        .safe-muted { color: var(--safe-gray); font-size: 1.06rem; line-height: 1.65; }
        .safe-pill {
            display: inline-flex; align-items: center; gap: 6px;
            padding: 6px 11px; border-radius: 999px; background: #eef1e8;
            border: 1px solid #dfe6d6; color: #33402c; font-weight: 800; font-size: .84rem;
        }
        .safe-pill.gray { background: #f2f4f7; border-color: #e4e7ec; color: #667085; }
        .safe-pill.green { background: #eaf8f0; border-color: #c7ead5; color: #16734f; }
        .safe-pill.amber { background: #fff4db; border-color: #f3d28b; color: #8a5900; }
        /* 시나리오 선택: 표지 카드 위로 종이가 덮이는 hover 연출 */
        .scenario-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 16px;
        }
        a.scenario-card, a.scenario-card:hover { text-decoration: none; }
        .scenario-card {
            position: relative;
            display: block;
            height: 214px;
            border: 1px solid var(--safe-border);
            border-radius: 20px;
            background: #ffffff;
            box-sizing: border-box;
            overflow: hidden;
        }
        .scenario-face {
            display: flex;
            flex-direction: column;
            height: 100%;
            padding: 18px 18px 16px;
            box-sizing: border-box;
        }
        .scenario-code { font-size: .9rem; color: #2e6b35; font-weight: 900; letter-spacing: .04em; }
        .scenario-title { font-size: 1.12rem; font-weight: 900; color: #1f2937; margin: 6px 0 8px; line-height: 1.35; word-break: keep-all; }
        .scenario-status { margin-top: auto; padding-top: 12px; }
        /* 종이: 크림색 배경과 연초록 괘선, hover 시 살짝 기울며 카드를 덮음 */
        .scenario-paper {
            position: absolute;
            inset: 0;
            box-sizing: border-box;
            padding: 22px 26px 20px;
            background: #f7f5ef;
            border-bottom: 1px solid #e3ded2;
            transform: translateY(-104%);
            transition: transform .45s cubic-bezier(.25, .8, .3, 1);
            display: flex;
            flex-direction: column;
        }
        .scenario-card:hover .scenario-paper,
        .scenario-card:focus-visible .scenario-paper {
            transform: translateY(0);
        }
        .scenario-paper::before {
            content: "";
            position: absolute;
            inset: 0;
            background: repeating-linear-gradient(0deg, transparent 0 30px, rgba(46, 107, 53, .06) 30px 31px);
            pointer-events: none;
        }
        /* SCENARIO 코드 왼쪽, 종이 위 테두리에서 늘어뜨린 책갈피 (하단 V 홈) */
        .scenario-paper-ribbon {
            position: absolute;
            top: 0;
            left: 26px;
            width: 16px;
            height: 46px;
            background: #2e6b35;
            clip-path: polygon(0 0, 100% 0, 100% 100%, 50% calc(100% - 8px), 0 100%);
        }
        .scenario-paper-code {
            position: relative;
            font-size: .78rem;
            font-weight: 800;
            color: #33402c;
            letter-spacing: .07em;
            margin-top: 2px;
            margin-left: 28px;
        }
        .scenario-paper-desc { position: relative; font-size: .95rem; color: #33402c; line-height: 1.55; margin-top: 8px; word-break: keep-all; }
        .scenario-paper-meta { position: relative; font-size: .84rem; color: #7a8471; line-height: 1.5; margin-top: 8px; word-break: keep-all; }
        .scenario-paper-open {
            position: relative;
            margin-top: auto;
            align-self: flex-end;
            font-size: .9rem;
            font-weight: 800;
            color: #2e6b35;
        }
        .scenario-arrow { display: inline-block; margin-top: 4px; }
        div.stButton > button[kind="primary"],
        div.stButton > button[data-testid="baseButton-primary"] {
            background: #2e6b35 !important;
            border-color: #2e6b35 !important;
            color: #ffffff !important;
            font-weight: 900 !important;
        }
        div.stButton > button[kind="primary"]:hover,
        div.stButton > button[data-testid="baseButton-primary"]:hover {
            background: #367b3f !important;
            border-color: #367b3f !important;
            color: #ffffff !important;
        }
        .pipeline-strip {
            display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 8px; margin: 18px 0 10px;
        }
        .pipeline-step {
            border-radius: 14px; padding: 12px 10px; background: #ffffff; text-align: center;
            font-weight: 800; font-size: .84rem; color: var(--safe-navy);
        }
        .pipeline-step span { display: block; color: var(--safe-gray); font-size: .76rem; font-weight: 700; margin-bottom: 3px; }
        /* 위험 등급 그래프: [2] 기여도 그래프와 같은 얇은 막대, 테두리 없음 */
        /* 설명 문구와의 간격을 기여도 그래프 수준으로 축소 (위 여백은 값 표기 공간만 유지) */
        .risk-gauge-wrap { position: relative; margin: -6px 0 16px; padding-top: 24px; }
        .risk-gauge {
            position: relative;
            height: 32px;
            border-radius: 999px;
            overflow: hidden;
            background: linear-gradient(to right, #ddeee6 0%, #ddeee6 50%, #fbecc4 50%, #fbecc4 65%, #f9dcbc 65%, #f9dcbc 85%, #eda6a6 85%, #eda6a6 100%);
        }
        .risk-marker {
            position: absolute;
            top: -4px;
            width: 3px;
            height: 40px;
            background: #111827;
            border-radius: 99px;
            box-shadow: 0 0 0 2px #fff;
        }
        .risk-marker-label {
            position: absolute;
            top: 0;
            transform: translateX(-50%);
            font-size: 1rem;
            font-weight: 700;
            white-space: nowrap;
            letter-spacing: -0.01em;
        }
        .risk-axis {
            position: relative;
            height: 42px;
            margin-top: 4px;
        }
        /* 등급명과 눈금 글씨는 [2] 범례와 같은 회색, 같은 크기 */
        .risk-axis .risk-label {
            position: absolute;
            top: 0;
            transform: translateX(-50%);
            color: #667085;
            font-size: 1rem;
            font-weight: 500;
            white-space: nowrap;
        }
        .risk-axis .risk-tick {
            position: absolute;
            top: 24px;
            transform: translateX(-50%);
            color: #667085;
            font-size: 1rem;
            font-weight: 500;
            white-space: nowrap;
        }
        .risk-axis .risk-tick.first { transform: translateX(0); }
        .risk-axis .risk-tick.last { transform: translateX(-100%); }
        .risk-zone-card {
            transition: background-color .16s ease, border-color .16s ease;
        }
        .risk-zone-normal {
            background: #f2fbf7 !important;
            border-color: #cdebdc !important;
        }
        .risk-zone-normal b { color: #16734f; }
        .risk-zone-caution {
            background: #fff8ec !important;
            border-color: #f1d19a !important;
        }
        .risk-zone-caution b { color: #8a5900; }
        .risk-zone-warning {
            background: #fff4ea !important;
            border-color: #f0c49a !important;
        }
        .risk-zone-warning b { color: #a8571a; }
        .risk-zone-danger {
            background: #ffe9e9 !important;
            border-color: #e99a9a !important;
        }
        .risk-zone-danger b { color: #8f1010; }
        .model-button-gap { height: 14px; }
        /* 소제목 위 간격 규격: 스페이서 18px + 소제목 margin-top 30px = 48px
           (위험 등급 그래프 앞 18px 스페이서와 동일 실측 간격) */
        .model-section-gap { height: 18px; }
        .model-after-steps-gap { height: 34px; }
        .model-importance-item {
            margin: 0 0 22px;
        }
        .model-importance-title {
            color: var(--safe-navy);
            font-size: 1.2rem;
            font-weight: 800;
            line-height: 1.45;
        }
        .model-importance-title span {
            color: #475467;
            font-weight: 600;
        }
        .model-importance-reason {
            color: #667085;
            font-size: 1.06rem;
            line-height: 1.65;
            margin-top: 8px;
        }
        .model-metric-card {
            min-height: 160px;
            height: 160px;
            box-sizing: border-box;
            overflow: visible;
        }
        .model-metric-value { margin-top: 4px; }
        .model-metric-desc {
            color: #667085;
            font-size: 1rem;
            font-weight: 500;
            line-height: 1.45;
            margin-top: 18px;
            word-break: keep-all;
        }
        /* 계산 단계 그리드: 카드들을 가장 긴 내용 기준의 같은 높이로 배치 */
        .model-step-grid {
            display: grid;
            gap: 16px;
            align-items: stretch;
        }
        .model-step-grid .feat2-col { height: 100%; }
        .model-step-card { box-sizing: border-box; overflow: visible; }
        .model-step-summary {
            color: #475467;
            font-size: 1rem;
            line-height: 1.58;
            word-break: keep-all;
            font-weight: 500;
        }
        .model-step-value {
            margin: 12px 0 16px;
        }
        .model-formula-line {
            border-top: 1px solid #edf1f7;
            padding-top: 8px;
            margin-top: 8px;
        }
        .model-formula-label {
            display: block;
            color: #667085;
            font-size: .95rem;
            font-weight: 500;
            margin-bottom: 4px;
        }
        .model-formula-text {
            display: block;
            color: #475467;
            font-size: 1rem;
            line-height: 1.5;
            font-weight: 500;
            word-break: keep-all;
        }

        .whatif-current-line {
            color: var(--safe-navy);
            font-size: 1.12rem;
            line-height: 1.75;
            margin: 0 0 10px;
        }
        .whatif-current-line b {
            font-size: 1.12rem;
            font-weight: 900;
        }
        .main [data-testid="stSlider"] label,
        .main [data-testid="stSlider"] label p {
            font-size: 1.06rem !important;
            color: var(--safe-navy) !important;
            font-weight: 600 !important;
        }
        .main [data-testid="stSlider"] [data-testid="stTickBarMin"],
        .main [data-testid="stSlider"] [data-testid="stTickBarMax"] {
            font-size: 1rem !important;
        }
        .main [data-testid="stSlider"] {
            font-size: 1.06rem !important;
        }
        .whatif-result-gap { height: 28px; }
        .whatif-info-gap { height: 18px; }

        .maml-hero-card {
            border-radius: 24px;
            padding: 24px 26px;
            background: linear-gradient(135deg, #f2fbf7 0%, #ffffff 58%, #fff8ec 100%);
            display: grid;
            grid-template-columns: minmax(0, 1.7fr) minmax(240px, .7fr);
            gap: 22px;
            align-items: center;
            margin-bottom: 28px;
        }
        .maml-hero-title {
            color: var(--safe-navy);
            font-size: 1.55rem;
            font-weight: 900;
            letter-spacing: -.02em;
            margin-bottom: 8px;
        }
        .maml-hero-desc {
            color: #667085;
            font-size: 1.06rem;
            line-height: 1.65;
            word-break: keep-all;
        }
        .maml-current-box {
            border-radius: 18px;
            background: rgba(255,255,255,.78);
            padding: 18px 20px;
        }
        .maml-current-box span {
            display: block;
            color: #667085;
            font-size: 1rem;
            font-weight: 600;
            margin-bottom: 4px;
        }
        .maml-current-box b {
            display: block;
            color: var(--safe-navy);
            font-size: 2.1rem;
            line-height: 1.15;
        }
        .maml-current-box em {
            display: block;
            color: #475467;
            font-style: normal;
            font-size: 1rem;
            line-height: 1.5;
            margin-top: 8px;
        }
        /* [5] 개인화 전후 흐름: feat2 카드 2장을 화살표로 연결 */
        .maml-flow {
            display: grid;
            grid-template-columns: minmax(0, 1fr) 64px minmax(0, 1fr);
            gap: 18px;
            align-items: stretch;
            margin: 8px 0 28px;
        }
        .maml-flow-arrow {
            color: #2e6b35;
            font-size: 2.4rem;
            font-weight: 900;
            text-align: center;
            align-self: center;
        }

        .maml-tooltip .dto1-tooltip-text {
            min-width: 500px;
            max-width: 620px;
            background: #10233f !important;
            color: #ffffff !important;
            font-weight: 600 !important;
            white-space: normal;
        }
        .maml-detail-gap {
            height: 24px;
        }

        .maml-result-row {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin: 14px 0 4px;
        }
        .maml-risk-pill,
        .maml-state-pill {
            display: inline-flex;
            border-radius: 999px;
            padding: 7px 12px;
            font-size: .9rem;
            font-weight: 800;
            background: #ffffff;
            color: #344054;
        }
        /* 등급 캡슐 색 = 위험 등급 그래프와 동일 (배경 = 구간색, 글씨 = 마커 글씨색) */
        .maml-risk-pill.normal { background: #ddeee6; color: #16734f; }
        .maml-risk-pill.caution { background: #fbecc4; color: #8a5900; }
        .maml-risk-pill.warning { background: #f9dcbc; color: #a8571a; }
        .maml-risk-pill.danger { background: #eda6a6; color: #7a1f1f; }
        .maml-interpretation {
            color: #475467;
            font-size: 1rem;
            line-height: 1.55;
            word-break: keep-all;
        }
        @media (max-width: 900px) {
            .maml-hero-card,
            .maml-flow {
                grid-template-columns: 1fr;
            }
            .maml-flow-arrow { transform: rotate(90deg); }
        }

        .status-hit { color: #16734f; font-weight: 900; }
        .status-miss { color: #667085; font-weight: 800; }
        .app-preview {
            border-radius: 28px; background: #f8f9f4; padding: 22px;
            box-shadow: inset 0 0 0 8px #eef1e8;
        }
        .app-preview-inner { background: #ffffff; border-radius: 22px; padding: 20px; }
        .icon-row { display:flex; gap:12px; flex-wrap:wrap; align-items:center; margin: 8px 0; }
        .legend-dot { width: 14px; height: 14px; border-radius: 999px; display: inline-block; margin-right: 6px; vertical-align: middle; }
        .dot-blue { background:#2e6b35; } .dot-red { background:#c83e3e; }
        .dot-gray { background:#667085; } .dot-amber { background:#8a5900; }

        .dto5-core-card {
            min-height: 292px;
            height: 292px;
            box-sizing: border-box;
            overflow: visible;
        }
        .dto5-field-block {
            margin: 13px 0 16px;
        }
        .dto5-value {
            font-size: 1.48rem;
        }
        .dto5-note {
            word-break: keep-all;
        }
        .dto5-section-gap {
            height: 34px;
        }
        .dto5-alert-wide {
            margin-top: 18px;
            min-height: 170px;
            height: auto;
            box-sizing: border-box;
        }
        .dto5-alert-grid {
            display: grid;
            grid-template-columns: minmax(170px, .8fr) minmax(0, 2.2fr);
            gap: 22px;
            align-items: start;
        }
        .dto5-alert-title {
            font-size: 1.2rem;
            line-height: 1.45;
            font-weight: 800;
        }
        .dto5-alert-message {
            color: var(--safe-navy);
            font-size: 1.25rem;
            font-weight: 800;
            line-height: 1.45;
            word-break: keep-all;
        }
        .dto5-map-legend {
            font-size: 1rem;
            font-weight: 600;
            color: #344054;
        }
        .mountain-mark {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 18px;
            height: 18px;
            margin-right: 6px;
            color: #2e6b35;
            font-weight: 900;
            vertical-align: middle;
        }
        .infer-save-gap {
            height: 14px;
        }

        /* ── 사이드바 디자인 통일 (Streamlit 1.45.1 고정 전제) ──
           배경은 hero 배너와 같은 진초록 계열, 바탕 위 글씨는 흰색,
           카드류(시점 박스, expander)는 흰 카드로 띄워 대비 확보 */
        [data-testid="stSidebar"] {
            background: #2e6b35;
            border-right: 1px solid #1d4a26;
        }
        /* 구분선은 선 없이 구간 여백 역할만 수행 */
        [data-testid="stSidebar"] hr {
            border: none;
            height: 0;
            margin: 30px 0;
        }
        [data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"],
        [data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button {
            color: #ffffff !important;
        }
        /* 사이드바 상단 바: 로고(왼쪽), 홈과 뒤로가기 아이콘(오른쪽) */
        .sidebar-topbar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin: 2px 0 30px;
        }
        .sidebar-topbar img {
            height: 38px;
        }
        .sidebar-topbar-icons {
            display: flex;
            gap: 6px;
        }
        .sidebar-topbar-icons a {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 40px;
            height: 40px;
            border-radius: 10px;
            text-decoration: none;
        }
        .sidebar-topbar-icons a:hover {
            background: rgba(255, 255, 255, .14);
        }
        /* 사이드바 토글(위험도 내림차순 정렬 등): 트랙 흰색, 손잡이 진초록 */
        [data-testid="stSidebar"] [data-testid="stCheckbox"] label[data-baseweb="checkbox"] > div:first-child {
            background-color: rgba(255, 255, 255, .92) !important;
        }
        [data-testid="stSidebar"] [data-testid="stCheckbox"] label[data-baseweb="checkbox"] > div:first-child > div {
            background-color: #2e6b35 !important;
        }
        /* 진초록 바탕 위 위젯 라벨: 셀렉트박스, 슬라이더, 토글, 라디오 등 (monitor 사이드바 포함)
           expander 흰 카드 내부에는 위젯 라벨이 없다는 전제의 규칙 */
        [data-testid="stSidebar"] [data-testid="stWidgetLabel"] p,
        [data-testid="stSidebar"] [data-testid="stCheckbox"] p,
        [data-testid="stSidebar"] [data-testid="stRadio"] label p {
            color: #ffffff !important;
        }
        /* expander 흰 카드 안의 위젯은 위 흰 글씨 규칙에서 제외한다.
           (DTO-6 사이드바의 프로필 토글처럼 흰 배경 위에 라디오를 두는 경우
            흰 글씨가 되어 항목 이름이 보이지 않는 문제 방지) */
        [data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stWidgetLabel"] p,
        [data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stCheckbox"] p,
        [data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stRadio"] label p {
            color: #31333f !important;
        }
        /* 진초록 바탕 위 슬라이더: 핸들 흰색, 트랙 세이지, 값 표기는 흰색 */
        [data-testid="stSidebar"] [data-testid="stSlider"] div[role="slider"] {
            background-color: #ffffff !important;
            border-color: #ffffff !important;
            box-shadow: 0 0 0 2px #2e6b35 !important;
        }
        /* 트랙: 채워진 구간(테마 primary 진초록)이 배경에 묻히므로
           트랙 안쪽 div의 인라인 gradient를 통째로 흰색으로 덮는다 */
        [data-testid="stSidebar"] [data-testid="stSlider"] [data-baseweb="slider"] > div:first-child > div:first-child {
            background: rgba(255, 255, 255, .92) !important;
        }
        /* 최소/최대/현재값 표기: 배경 칩 제거, 흰 글자만 표시 */
        [data-testid="stSidebar"] [data-testid="stSliderThumbValue"],
        [data-testid="stSidebar"] [data-testid="stSliderTickBarMin"],
        [data-testid="stSidebar"] [data-testid="stSliderTickBarMax"] {
            background: transparent !important;
        }
        [data-testid="stSidebar"] [data-testid="stSliderThumbValue"],
        [data-testid="stSidebar"] [data-testid="stSliderTickBarMin"],
        [data-testid="stSidebar"] [data-testid="stSliderTickBarMax"] {
            color: #ffffff !important;
        }
        /* 진초록 바탕에 직접 놓이는 링크 (실시간 모니터링, GitHub) */
        [data-testid="stSidebar"] .sidebar-nav-monitor a,
        [data-testid="stSidebar"] .project-link {
            color: rgba(255, 255, 255, .94) !important;
        }
        /* GitHub 레포와 실시간 모니터링 링크: 전체 폭 클릭 영역 + 테두리 박스 */
        [data-testid="stSidebar"] .project-link {
            display: flex;
            width: 100%;
            box-sizing: border-box;
        }
        [data-testid="stSidebar"] .project-link,
        [data-testid="stSidebar"] .sidebar-nav-monitor a {
            border: 1px solid rgba(255, 255, 255, .55);
        }
        [data-testid="stSidebar"] .sidebar-nav-monitor a:hover,
        [data-testid="stSidebar"] .project-link:hover {
            background: rgba(255, 255, 255, .12);
            border-color: rgba(255, 255, 255, .35);
            color: #ffffff !important;
        }
        /* 시나리오 expander: 흰 카드, 펼친 항목은 진초록 세로 바와 연초록 배경으로 강조 */
        [data-testid="stSidebar"] [data-testid="stExpander"] details {
            background: #ffffff;
            border: 1px solid #e3e6dd;
            border-radius: 10px;
        }
        [data-testid="stSidebar"] [data-testid="stExpander"] details[open] {
            border-color: #c7dfc8;
        }
        [data-testid="stSidebar"] [data-testid="stExpander"] details[open] > summary {
            background: #eef7ef;
            box-shadow: inset 4px 0 0 #2e6b35;
        }

        .sidebar-time-box {
            margin-top: 10px;
            margin-bottom: 16px;
            background: #ffffff;
            border: 1px solid #dfe6d6;
            border-radius: 12px;
            padding: 12px 14px;
        }
        .sidebar-time-label {
            color: #111827;
            font-size: .95rem;
            font-weight: 900;
            margin-bottom: 4px;
        }
        .sidebar-time-value {
            color: #2e6b35;
            font-size: 1rem;
            font-weight: 800;
            line-height: 1.35;
        }
        .sidebar-section-heading {
            margin: 0 0 3px;
            padding-left: 10px;
            border-left: 4px solid #dfe6d6;
            color: #ffffff;
            font-size: 1.12rem;
            font-weight: 900;
            line-height: 1.25;
        }
        .sidebar-section-caption {
            margin: 0 0 8px;
            padding-left: 14px;
            color: rgba(255, 255, 255, .78);
            font-size: .95rem;
            font-weight: 400;
            line-height: 1.45;
        }
        .sidebar-nav {
            display: flex;
            flex-direction: column;
            gap: 6px;
            margin-top: 0;
        }
        .sidebar-nav a {
            display: block;
            padding: 7px 10px;
            border-radius: 10px;
            color: #1f2937 !important;
            text-decoration: none !important;
            font-weight: 700;
            border: 1px solid transparent;
            line-height: 1.25;
        }
        .scenario-sidebar-nav {
            margin-top: 0;
            padding-top: 0;
        }

        /* 사이드바 시나리오 expander 라벨: 긴 제목이 잘리지 않도록 줄바꿈 허용 */
        [data-testid="stSidebar"] details summary p,
        [data-testid="stSidebar"] details summary span {
            white-space: normal !important;
            overflow: visible !important;
            text-overflow: clip !important;
            word-break: keep-all;
            line-height: 1.35;
        }
        [data-testid="stSidebar"] details summary [data-testid="stMarkdownContainer"] p {
            font-size: .95rem;
            font-weight: 700;
        }

        .scenario-sidebar-nav a {
            padding-left: 0.15rem;
        }

        .sidebar-nav a:hover {
            background: #eef7ef;
            border-color: #c7dfc8;
            color: #2e6b35 !important;
        }
        .panel-anchor {
            display: block;
            position: relative;
            top: -72px;
            visibility: hidden;
        }

        /* Streamlit slider accent color */
        [data-testid="stSlider"] div[role="slider"] {
            background-color: #2e6b35 !important;
            border-color: #2e6b35 !important;
            box-shadow: 0 0 0 1px #2e6b35 !important;
        }
        [data-testid="stSlider"] [data-baseweb="slider"] div[style*="background"] {
            background-color: #2e6b35 !important;
        }
        [data-testid="stSlider"] div[style*="rgb(255, 75, 75)"],
        [data-testid="stSlider"] div[style*="#ff4b4b"] {
            background-color: #2e6b35 !important;
            color: #2e6b35 !important;
        }
        body:has(.intro-root) .block-container {
            max-width: 100% !important;
            padding: 0 !important;
        }
        body:has(.intro-root) .main .block-container {
            padding-left: 0 !important;
            padding-right: 0 !important;
        }
        body:has(.intro-root) header[data-testid="stHeader"] {
            background: transparent;
        }
        .intro-link, .intro-link:hover, .intro-link:visited, .intro-link:active {
            color: inherit !important;
            text-decoration: none !important;
        }
        .intro-root {
            position: relative;
            min-height: calc(100vh - 1px);
            overflow: hidden;
            background-color: #16291c;
            color: #ffffff;
            padding: 70px 7.5vw 54px;
        }
        .intro-root::before {
            content: "";
            position: absolute;
            inset: 0;
            background:
                radial-gradient(circle at 72% 22%, rgba(75, 123, 79, .22), transparent 34%),
                linear-gradient(180deg, rgba(255,255,255,.03), rgba(255,255,255,0) 40%);
            pointer-events: none;
        }
        .intro-root::after {
            content: "";
            position: absolute;
            left: 0;
            right: 0;
            bottom: -2px;
            height: 38vh;
            background-image: var(--intro-mountain-url);
            background-repeat: repeat-x;
            background-position: bottom center;
            background-size: auto 100%;
            opacity: .96;
            pointer-events: none;
        }
        .intro-content {
            position: relative;
            z-index: 1;
            width: min(1260px, 100%);
            margin: 0 auto;
            min-height: calc(100vh - 124px);
            display: flex;
            flex-direction: column;
            text-align: left;
        }
        .intro-brand {
            display: grid !important;
            grid-template-columns: 58px minmax(0, auto);
            align-items: center;
            column-gap: 18px;
            width: fit-content;
            margin-bottom: 88px;
        }
        .intro-logo {
            width: 58px;
            height: 58px;
            object-fit: contain;
            border-radius: 999px;
            background: rgba(255,255,255,.94);
        }
        .intro-lab-ko {
            color: #f7fff7;
            font-size: 1.12rem;
            font-weight: 900;
            letter-spacing: -.02em;
            margin-bottom: 3px;
        }
        .intro-eyebrow-line {
            color: rgba(255,255,255,.78);
            font-size: .82rem;
            font-weight: 800;
            letter-spacing: .08em;
        }
        .intro-title {
            max-width: 1150px;
            font-size: clamp(3.2rem, 6.3vw, 6.9rem);
            line-height: 1.02;
            font-weight: 900;
            letter-spacing: -.035em;
            margin: 0 0 22px;
            color: #ffffff;
            text-shadow: 0 10px 26px rgba(0,0,0,.18);
        }
        .intro-platform {
            display: flex;
            flex-wrap: wrap;
            align-items: baseline;
            gap: 18px;
            padding-top: 22px;
            border-top: 1px solid rgba(255,255,255,.34);
            font-size: clamp(1.65rem, 2.25vw, 2.55rem);
            font-weight: 800;
            letter-spacing: -.035em;
            color: rgba(255,255,255,.88);
        }
        .intro-platform .green { color: #9cc567; font-weight: 900; }
        .intro-platform .orange { color: #f2952d; font-weight: 900; }
        .intro-desc {
            max-width: 980px;
            margin-top: 30px;
            color: rgba(255,255,255,.80);
            font-size: 1.12rem;
            line-height: 1.75;
            font-weight: 600;
        }
        .intro-desc-line {
            display: block;
            white-space: nowrap;
        }
        .intro-footer {
            margin-top: auto;
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 26px 42px;
            color: rgba(255,255,255,.78);
            font-weight: 700;
            padding-bottom: 18px;
        }
        .intro-footer strong { color: #9cc567; margin-right: 8px; }
        .intro-cta {
            margin-top: 26px;
            display: inline-flex;
            width: fit-content;
            align-items: center;
            justify-content: center;
            gap: 10px;
            padding: 15px 46px;
            border-radius: 999px;
            background: #2e6b35;
            color: #ffffff !important;
            font-weight: 900;
            letter-spacing: .02em;
            transition: transform .16s ease, background .16s ease;
        }
        .intro-cta:hover {
            background: #367b3f;
            transform: translateY(-1px);
        }
        @media (max-width: 760px) {
            .intro-root { padding: 54px 7vw 44px; }
            .intro-brand { margin-bottom: 54px; }
            .intro-title { font-size: 3rem; }
            .intro-root::after { height: 30vh; background-size: auto 100%; }
            .intro-desc { font-size: 1rem; }
        }
        /* ── 신규: 프로젝트 링크 (GitHub) — sidebar-nav와 동일한 시각 언어 ── */
        .project-link {
            display: inline-flex;
            align-items: center;
            gap: 9px;
            padding: 8px 11px;
            border-radius: 10px;
            border: 1px solid transparent;
            color: #1f2937 !important;
            text-decoration: none !important;
            font-weight: 700;
            line-height: 1.25;
        }
        .project-link:hover {
            background: #eef7ef;
            border-color: #c7dfc8;
            color: #2e6b35 !important;
        }
        .project-link img {
            width: 20px;
            height: 20px;
            border-radius: 999px;
            display: block;
        }
        .intro-footer .project-link {
            padding: 6px 10px;
            color: rgba(255,255,255,.86) !important;
            font-weight: 700;
        }
        .intro-footer .project-link:hover {
            background: rgba(255,255,255,.10);
            border-color: rgba(255,255,255,.28);
            color: #ffffff !important;
        }

        /* ── 신규: [3] Model Explanation 기여도 분해 바 ── */
        .model-contrib-row { margin: 0 0 14px; }
        .model-contrib-head {
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            margin-bottom: 5px;
        }
        .model-contrib-name {
            color: var(--safe-navy);
            font-size: 1rem;
            font-weight: 800;
        }
        .model-contrib-name span { color: #667085; font-weight: 600; font-size: .95rem; }
        .model-contrib-value { color: #344054; font-size: 1rem; font-weight: 800; }
        .model-contrib-track {
            height: 12px;
            border-radius: 999px;
            background: #ffffff;
            overflow: hidden;
        }
        /* 기여도 채움색: [2] 기여도 그래프와 같은 초록 계열 */
        .model-contrib-fill {
            height: 100%;
            border-radius: 999px;
            background: #2e6b35;
        }
        .model-contrib-fill.green { background: #688e5d; }
        .model-contrib-fill.amber { background: #a3b285; }
        .model-contrib-fill.gray { background: #c3cfa8; }

        /* ── 신규: 실시간 모니터링 페이지 ── */
        .monitor-risk-now {
            font-size: 0.72em;
            font-weight: 500;
            color: #5b6472;
            margin-left: 10px;
        }
        .monitor-live-pill {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 6px 12px;
            border-radius: 999px;
            background: #f2fbf7;
            border: 1px solid #cdebdc;
            color: #16734f;
            font-weight: 800;
            font-size: .9rem;
        }
        .monitor-live-pill.paused {
            background: #f2f4f7;
            border-color: #e4e7ec;
            color: #667085;
        }
        .monitor-live-dot {
            width: 9px;
            height: 9px;
            border-radius: 999px;
            background: #1f7a5a;
            animation: monitor-pulse 1.4s ease-in-out infinite;
        }
        .monitor-live-pill.paused .monitor-live-dot {
            background: #98a2b3;
            animation: none;
        }
        @keyframes monitor-pulse {
            0% { box-shadow: 0 0 0 0 rgba(31, 122, 90, .45); }
            70% { box-shadow: 0 0 0 8px rgba(31, 122, 90, 0); }
            100% { box-shadow: 0 0 0 0 rgba(31, 122, 90, 0); }
        }
        .monitor-metric-card {
            min-height: 150px;
            height: 150px;
            box-sizing: border-box;
            overflow: visible;
        }
        .monitor-inject-note {
            color: #667085;
            font-size: 1rem;
            line-height: 1.55;
            word-break: keep-all;
            margin: 6px 0 4px;
        }
        .scenario-card.monitor {
            border-color: #dfe6d6;
        }
        .scenario-card.monitor .scenario-face {
            background: #eef1e8;
        }

        /* ── 신규: 실시간 모니터링 세션 리스트 ── */
        .monitor-session-row {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 10px 12px;
            border: 1px solid var(--safe-border);
            border-radius: 14px;
            background: #ffffff;
            margin: 4px 0;
        }
        .monitor-session-row.selected {
            background: #f2fbf7;
            border-color: #cdebdc;
        }
        .monitor-session-meta {
            display: flex;
            flex-direction: column;
            min-width: 0;
        }
        .monitor-session-meta b {
            color: var(--safe-navy);
            font-size: 1rem;
            line-height: 1.3;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }
        .monitor-session-meta span {
            color: #667085;
            font-size: .9rem;
            line-height: 1.35;
        }
        .monitor-session-dot {
            flex: 0 0 auto;
            width: 11px;
            height: 11px;
            border-radius: 999px;
        }
        .monitor-session-dot.normal { background: #1f7a5a; }
        .monitor-session-dot.caution { background: #d99a1b; }
        .monitor-session-dot.warning {
            background: #e07a2f;
            animation: monitor-pulse-orange 1.4s ease-in-out infinite;
        }
        .monitor-session-dot.danger {
            background: #c83e3e;
            animation: monitor-pulse-red 1.4s ease-in-out infinite;
        }
        @keyframes monitor-pulse-orange {
            0% { box-shadow: 0 0 0 0 rgba(224, 122, 47, .5); }
            70% { box-shadow: 0 0 0 8px rgba(224, 122, 47, 0); }
            100% { box-shadow: 0 0 0 0 rgba(224, 122, 47, 0); }
        }
        @keyframes monitor-pulse-red {
            0% { box-shadow: 0 0 0 0 rgba(200, 62, 62, .5); }
            70% { box-shadow: 0 0 0 8px rgba(200, 62, 62, 0); }
            100% { box-shadow: 0 0 0 0 rgba(200, 62, 62, 0); }
        }
        /* 실시간 지표 카드: [1] 입력 카드(dto1-input-card)와 동일한 배경과 라운드.
           :has는 상위 래퍼까지 전부 매칭되므로, 내부에 다른 border 래퍼가 없는
           최내곽(카드 3개)에만 적용되도록 :not(:has(...))로 한정 */
        [data-testid="stVerticalBlockBorderWrapper"]:has(.monitor-spark-text):not(:has([data-testid="stVerticalBlockBorderWrapper"])) {
            background: #ecefe2;
            border: none;
            border-radius: 14px;
        }
        /* 이벤트 주입 버튼 (정상 복귀 제외): 지표 카드와 동일한 배경.
           st-key-* 클래스는 Streamlit이 위젯 key로 부여 */
        .st-key-inject_hr_up button, .st-key-inject_hr_down button,
        .st-key-inject_spo2_up button, .st-key-inject_spo2_down button,
        .st-key-inject_steps_up button, .st-key-inject_steps_down button {
            background: #ecefe2;
            border: none;
            border-radius: 14px;
            font-size: 1rem;
        }
        .st-key-inject_hr_up button:hover, .st-key-inject_hr_down button:hover,
        .st-key-inject_spo2_up button:hover, .st-key-inject_spo2_down button:hover,
        .st-key-inject_steps_up button:hover, .st-key-inject_steps_down button:hover {
            background: #e2e7d4;
            color: inherit;
        }
        .monitor-session-list {
            display: flex;
            flex-direction: column;
            gap: 3px;
        }
        .monitor-session-item {
            display: flex;
            align-items: center;
            gap: 9px;
            padding: 7px 10px;
            border-radius: 10px;
            border: 1px solid transparent;
            color: #1f2937 !important;
            text-decoration: none !important;
            font-weight: 700;
            line-height: 1.25;
        }
        a.monitor-session-item:hover {
            background: #eef7ef;
            border-color: #c7dfc8;
            color: #2e6b35 !important;
        }
        .monitor-session-item.selected {
            background: #f2fbf7;
            border-color: #cdebdc;
        }
        .monitor-session-id {
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
            font-size: .9rem;
        }
        /* 사이드바 배치용 컴팩트 스타일 */
        [data-testid="stSidebar"] .monitor-session-row {
            padding: 8px 10px;
            margin: 3px 0;
            gap: 8px;
        }
        [data-testid="stSidebar"] .monitor-session-meta b {
            font-size: .9rem;
        }
        [data-testid="stSidebar"] .monitor-session-meta span {
            font-size: .8rem;
        }
        [data-testid="stSidebar"] .monitor-session-dot {
            width: 10px;
            height: 10px;
        }
        /* ── 2026-11-30 피드백 반영 (1027 보고서) ───────────────────── */
        /* DTO-6 [2] 카드: 한글 이름 아래 응답 필드명 작은 글씨 */
        .feat2-head-field {
            color: #688e5d; font-size: .82rem; font-weight: 600;
            margin-top: 2px; letter-spacing: 0;
        }
        /* 카드 값: 의미가 먼저 읽히도록 크게 */
        .feat2-value-big {
            color: #1f2937; font-size: 1.32rem; font-weight: 800;
            line-height: 1.35; margin-top: 2px; word-break: keep-all;
        }
        .feat2-value-note { color: #667085; font-size: .88rem; font-weight: 600; margin-top: 4px; }
        /* 공식과 계산 과정은 접어 둠 */
        .feat2-calc { margin-top: 14px; border-top: 1px dashed #c9d4bb; padding-top: 8px; }
        .feat2-calc > summary {
            cursor: pointer; color: #2e6b35; font-size: .92rem; font-weight: 700;
            list-style: none;
        }
        .feat2-calc > summary::-webkit-details-marker { display: none; }
        .feat2-calc > summary::before { content: "▸ "; }
        .feat2-calc[open] > summary::before { content: "▾ "; }

        /* DTO-6 [3] 난이도 흐름 카드 */
        .diff-step {
            background: #ffffff; border-radius: 10px; padding: 10px 12px;
            border: 1px solid #dfe6d6;
        }
        .diff-step-name { color: #2e6b35; font-weight: 800; font-size: .98rem; }
        .diff-step-no {
            display: inline-flex; align-items: center; justify-content: center;
            width: 20px; height: 20px; border-radius: 50%; margin-right: 6px;
            background: #2e6b35; color: #ffffff; font-size: .78rem; font-weight: 800;
        }
        .diff-step-detail { color: #374151; font-size: .92rem; font-weight: 600; margin-top: 4px; line-height: 1.5; }
        .diff-step-arrow { text-align: center; color: #688e5d; font-weight: 800; margin: 2px 0; }
        .diff-final {
            background: #2e6b35; color: #ffffff; border-radius: 10px;
            padding: 12px 14px; margin-top: 2px;
        }
        .diff-final-name { font-weight: 800; font-size: 1rem; }
        .diff-final-value { margin-top: 6px; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
        .diff-dots { display: inline-flex; gap: 5px; }
        .diff-dot {
            width: 14px; height: 14px; border-radius: 50%;
            background: rgba(255, 255, 255, .28); display: inline-block;
        }
        .diff-dot.on { background: #ffffff; }
        .diff-dot-label { font-weight: 800; font-size: 1.1rem; }
        .diff-check {
            margin-top: 14px; border: 1px dashed #a3b285; border-radius: 10px;
            padding: 10px 12px; background: #f6f8f1;
        }
        .diff-check-name { color: #667085; font-size: .88rem; font-weight: 700; }
        .diff-check-value { color: #1f2937; font-size: 1rem; font-weight: 800; margin-top: 4px; }
        .diff-check-note { color: #667085; font-size: .86rem; font-weight: 600; margin-top: 2px; line-height: 1.45; }
        /* 현행 계산 순서: 개인화 흐름과 같은 카드 4장을 화살표로 연결 */
        .diff-order-title { color: #374151; font-size: 1rem; font-weight: 800; margin: 4px 0 4px; }
        .maml-flow.diff-order-flow {
            grid-template-columns: minmax(0, 1fr) 40px minmax(0, 1fr) 40px minmax(0, 1fr) 40px minmax(0, 1fr);
            gap: 10px;
        }
        .maml-flow.diff-order-flow .maml-flow-arrow { font-size: 1.8rem; }
        .maml-flow.diff-order-flow .model3-card { padding: 20px 18px 22px; }
        @media (max-width: 900px) {
            .maml-flow.diff-order-flow { grid-template-columns: 1fr; }
        }
        .diff-legacy { color: #98a2b3; font-size: .82rem; font-weight: 500; margin-top: 10px; }

        /* What-If 0, 1 입력: 왼쪽 보기 전용 체크 상자와 오른쪽 체크박스를 같은 모양으로 */
        .whatif-check { display: flex; align-items: center; gap: 8px; min-height: 32px; }
        .whatif-check-box {
            width: 22px; height: 22px; border-radius: 6px; border: 2px solid #a3b285;
            background: #ffffff; display: inline-flex; align-items: center; justify-content: center;
            color: #ffffff; font-size: .9rem; font-weight: 800; line-height: 1;
        }
        .whatif-check-box.on { background: #2e6b35; border-color: #2e6b35; }
        .whatif-check-text { color: #1f2937; font-weight: 700; font-size: 1rem; }
        /* 체크박스 요소는 마크다운 글씨보다 위쪽에 붙어 그려져 옆 항목 이름과 높이가
           어긋나므로 위 여백으로 가운데를 맞춤 (왼쪽 보기 전용 상자와 같은 높이) */
        [class*="st-key-wfcheck_"] { padding-top: 16px; }
        [class*="st-key-wfcheck_"] label p { font-weight: 700; font-size: 1rem; color: #1f2937; }
        [class*="st-key-wfcheck_"] label span:first-child { transform: scale(1.15); }

        /* 같은 연령대 비교: 순위 문구를 내 값 표시 바로 위로 */
        .peer-gauge-wrap.peer-gauge-wrap-rank { padding-top: 46px; }
        .peer-mark-label .peer-mark-rank {
            display: block; color: #374151; font-size: .9rem; font-weight: 700;
        }
        .peer-mark-label .peer-mark-value { display: block; }
        .peer-mark-label { text-align: center; }
        .peer-mark-label.peer-mark-label-left { transform: translateX(-6px); text-align: left; }
        .peer-mark-label.peer-mark-label-right { transform: translateX(calc(-100% + 6px)); text-align: right; }
        .peer-ends {
            display: flex; justify-content: space-between; margin-top: 2px;
            font-size: .86rem; font-weight: 700;
        }
        .peer-end-risk { color: #c83e3e; }
        /* 위험한 쪽 바깥 25% 구간: 빨강 빗금 (색과 무늬를 함께 써 색약에서도 구분) */
        .peer-danger {
            position: absolute; top: 0; bottom: 0;
            background: repeating-linear-gradient(135deg, rgba(200, 62, 62, .30) 0 6px,
                                                   rgba(200, 62, 62, .16) 6px 12px);
        }
        /* 내 값이 위험한 쪽 바깥 25%에 들면 마커와 값 글씨를 빨강으로 */
        .peer-mark.danger { background: #c83e3e; }
        .peer-mark-label.danger, .peer-mark-label.danger .peer-mark-value { color: #c83e3e; }
        .peer-end-safe { color: #688e5d; }

        /* 시간별 그래프 아래 알림 단계 띠 범례 */
        .series-band-legend {
            display: flex; flex-wrap: wrap; gap: 6px 18px; margin: -10px 0 6px;
            font-size: .92rem; font-weight: 600; color: #374151;
        }
        .series-band-chip { display: inline-flex; align-items: center; gap: 6px; }
        .series-band-chip i {
            display: inline-block; width: 16px; height: 12px; border-radius: 3px;
        }
        /* 시간별 그래프 아래 띠 안내 문구 */
        .series-band-note { color: #667085; font-size: .9rem; font-weight: 600; margin: -6px 0 8px; line-height: 1.5; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def safe_html(text: object) -> str:
    return html.escape("" if text is None else str(text))


def scenario_desc_html(text: str) -> str:
    """시나리오 설명에서 대응 화살표(→) 뒷부분을 줄바꿈해 표시한다."""
    if "→" not in text:
        return safe_html(text)
    before, after = text.split("→", 1)
    return f"{safe_html(before.strip())}<br /><span class='scenario-arrow'>→ {safe_html(after.strip())}</span>"


def card(title: str, body: str, class_name: str = "soft") -> None:
    st.markdown(
        f"""
        <div class="safe-card {class_name}">
            <h4>{safe_html(title)}</h4>
            <div>{body}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_intro_page() -> None:
    logo_uri = _asset_data_uri("sookmyung_logo.webp", "image/webp")
    mountain_uri = _asset_data_uri("mountain.png", "image/png")
    logo_img = f'<img class="intro-logo" src="{logo_uri}" alt="Sookmyung logo" />' if logo_uri else ""
    mountain_style = f"--intro-mountain-url: url('{mountain_uri}');" if mountain_uri else ""

    # Introduction 화면은 전체 화면 클릭 이동을 사용하지 않습니다.
    # CTA 버튼만 시나리오 agent 화면으로 이동하도록 링크를 분리합니다.
    intro_html = (
        f'<section class="intro-root" style="{mountain_style}">'
        '<div class="intro-content">'
        '<div class="intro-brand">'
        f'{logo_img}'
        '<div class="intro-brand-copy">'
        '<div class="intro-lab-ko">숙명여자대학교 AGI 연구팀</div>'
        '<div class="intro-eyebrow-line">SOOKMYUNG WOMEN\'S UNIVERSITY AGI LAB</div>'
        '</div>'
        '</div>'
        '<h1 class="intro-title">산행안전 AI 시스템 개발 프로젝트</h1>'
        '<div class="intro-platform">'
        '<span class="green">오르다 AI</span>'
        '<span>—</span>'
        '<span>등산 <span class="orange">S·A·F·E</span> 플랫폼</span>'
        '</div>'
        '<p class="intro-desc">'
        '<span class="intro-desc-line">생체 데이터, 위치 데이터, 기상 정보를 기반으로 산행 중 위험 상황을 감지하고</span>'
        '<span class="intro-desc-line">휴식, 하산, 구조 대응을 지원하는 AI 검증 대시보드입니다.</span>'
        '</p>'
        '<a class="intro-link intro-cta" href="?page=scenario" target="_self" aria-label="시나리오 agent 화면으로 이동">AGI 산행 관제 시스템</a>'
        '<div class="intro-footer">'
        '<span><strong>CONSORTIUM</strong> 숙명여자대학교 AGI 연구팀 × iNavi Systems Consortium</span>'
        '<span><strong>COPYRIGHT</strong> © 2026 Sookmyung Women’s University AGI Lab. All rights reserved.</span>'
        f'{github_link_html()}'
        '</div>'
        '</div>'
        '</section>'
    )
    st.markdown(intro_html, unsafe_allow_html=True)


def _scenario_paper_card_html(
    *,
    code: str,
    title: str,
    href: str,
    paper_eyebrow: str,
    paper_desc: str,
    paper_meta: str,
    open_label: str,
    pill_label: str,
    pill_class: str,
    extra_class: str = "",
) -> str:
    """표지(코드, 제목, 상태 pill)와 hover 시 덮이는 종이(상세)로 구성된 카드 HTML을 반환한다.

    카드 전체가 링크로 동작하며, 종이 위에 상세 설명과 진행 상태, 열기 문구를 표기한다.
    """
    card_class = f"scenario-card {extra_class}".strip()
    return (
        f'<a class="{card_class}" href="{href}" target="_self" '
        f'aria-label="{safe_html(title)} 화면으로 이동">'
        '<div class="scenario-face">'
        f'<div class="scenario-code">{safe_html(code)}</div>'
        f'<div class="scenario-title">{safe_html(title)}</div>'
        f'<div class="scenario-status"><span class="safe-pill {pill_class}">{safe_html(pill_label)}</span></div>'
        '</div>'
        '<div class="scenario-paper">'
        '<span class="scenario-paper-ribbon"></span>'
        f'<div class="scenario-paper-code">{safe_html(paper_eyebrow)}</div>'
        f'<div class="scenario-paper-desc">{scenario_desc_html(paper_desc)}</div>'
        f'<div class="scenario-paper-meta">{safe_html(paper_meta)}</div>'
        f'<div class="scenario-paper-open">{safe_html(open_label)}</div>'
        '</div>'
        '</a>'
    )


def render_scenario_select_page() -> None:
    # 시나리오 페이지, monitor와 동일한 초록 hero 배너 + 겹치는 흰 요약 카드
    st.markdown(
        (
            '<div class="scenario-hero">'
            '<div class="scenario-hero-eyebrow">SAFE SCENARIOS</div>'
            '<h1 class="scenario-hero-title">시나리오 Agent</h1>'
            '<div class="scenario-hero-sub">'
            '카드에 마우스를 올리면 해당 시나리오 상세 설명 표시'
            '<br />카드를 누르면 해당 시나리오 대시보드로 바로 이동'
            '</div>'
            '</div>'
            '<div style="height:30px;"></div>'
        ),
        unsafe_allow_html=True,
    )

    # 산행 시작 시 코스 추천 (DTO-6) — 산행 중 시나리오와 성격이 달라 앞단에 별도 구획
    dto6_card = _scenario_paper_card_html(
        code="DTO-6",
        title="산행 시작 시 코스 추천",
        href="?page=dto6",
        paper_eyebrow="DTO-6 COURSE RECOMMENDATION",
        # 시나리오 카드 설명과 같은 길이감으로 한 줄 요약 (F1 카드 규격)
        paper_desc="개인 프로필 기반 적합도 산출 → 추천 코스 2건 반환",
        paper_meta="DTO-2 등산로망 파생 코스 398건 연동, safe-api 연결 자리",
        open_label="화면 열기 →",
        pill_label="시연 가능",
        pill_class="green",
    )
    st.markdown(
        (
            '<div class="panel-subsection first"><span>산행 전 코스 추천 (DTO-6)</span></div>'
            '<div class="panel-description">'
            '앱에서 산을 선택한 시점에 개인에게 맞는 코스를 1순위, 2순위로 반환하는 규격'
            '</div>'
            f'<div class="scenario-grid">{dto6_card}</div>'
            '<div style="height:34px;"></div>'
            '<div class="panel-subsection"><span>시나리오 9개 (DTO-5)</span></div>'
            '<div class="panel-description">'
            '산행 중 매 분 들어오는 워치, GPS, 환경 데이터로 위험을 판단하고 알림을 반환하는 시나리오 9종'
            '</div>'
        ),
        unsafe_allow_html=True,
    )

    cards: list[str] = []
    for code, title, desc, demo_ready in SCENARIOS:
        pill_label = "시연 가능" if demo_ready else "준비 중"
        pill_class = "green" if demo_ready else "gray"
        if demo_ready:
            # 세션 규모는 산출물에서 유도 (숫자를 박아두면 재생성 규모와 어긋남)
            from core.trainset import scenario_session_note

            paper_meta = f"{scenario_session_note(code)}, [1]부터 [7] 패널 시연 가능"
        else:
            paper_meta = "골격 화면 진입 가능, 데이터 연동 준비 중"
        cards.append(
            _scenario_paper_card_html(
                code=code,
                title=title,
                href=f"?page=dashboard&scenario={code}",
                paper_eyebrow=f"SCENARIO {code}",
                paper_desc=desc,
                paper_meta=paper_meta,
                open_label="문서 열기 →",
                pill_label=pill_label,
                pill_class=pill_class,
            )
        )
    st.markdown(f'<div class="scenario-grid">{"".join(cards)}</div>', unsafe_allow_html=True)

    # 시나리오 카드와 동일한 시각 언어의 실시간 모니터링 진입 카드 (연세이지 표지)
    monitor_card = _scenario_paper_card_html(
        code="LIVE",
        title="실시간 모니터링",
        href="?page=monitor",
        paper_eyebrow="LIVE MONITOR",
        paper_desc="산행 세션의 워치 유입값을 실시간 스트림으로 관찰 → 이벤트 주입과 알림 발송 로그로 위험 반응 확인",
        paper_meta="safe_db 실 세션 실시간 수신, 알림 발생 전 10분을 평소 산행과 비교",
        open_label="화면 열기 →",
        pill_label="BETA",
        pill_class="green",
        extra_class="monitor",
    )
    st.markdown(
        (
            '<div style="height:34px;"></div>'
            '<div class="panel-subsection"><span>실시간 위험 판단</span></div>'
            '<div class="panel-description">'
            '세션 유입값을 실시간 스트림으로 관찰하고 이벤트 주입으로 위험 반응을 확인하는 화면'
            '</div>'
            f'<div class="scenario-grid">{monitor_card}</div>'
        ),
        unsafe_allow_html=True,
    )


def render_pipeline_nav() -> None:
    st.markdown(
        """
        <div class="pipeline-strip">
            <div class="pipeline-step"><span>1</span>DTO-1 Input</div>
            <div class="pipeline-step"><span>2</span>Feature Engineering</div>
            <div class="pipeline-step"><span>3</span>Model Explanation</div>
            <div class="pipeline-step"><span>4</span>What-If Simulating</div>
            <div class="pipeline-step"><span>5</span>Meta Learning 개인화</div>
            <div class="pipeline-step"><span>6</span>DTO-5 Output</div>
            <div class="pipeline-step"><span>7</span>InferenceResult 저장</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# 마커 색 팔레트 (정상, 주의, 경고, 위험 톤 순서)
_RISK_MARKER_PALETTE = ("#16734f", "#8a5900", "#a8571a", "#7a1f1f")
# 기본 축 = F1 컷오프 (zones 미지정 시 기존 표시와 동일)
_DEFAULT_GAUGE_ZONES = [(0.50, "주의"), (0.65, "경고"), (0.85, "위험")]


def _risk_marker_color(score: float, zones: list[tuple[float, str]] | None = None) -> str:
    thresholds = [zone[0] for zone in (zones or _DEFAULT_GAUGE_ZONES)]
    zone_index = sum(1 for threshold in thresholds if score >= threshold)
    if len(thresholds) < 3 and zone_index > 0:
        # 구간이 3개 미만인 시나리오(F4 등)는 팔레트 끝쪽 톤으로 스케일 매칭
        zone_index = zone_index + (3 - len(thresholds))
    return _RISK_MARKER_PALETTE[min(zone_index, len(_RISK_MARKER_PALETTE) - 1)]


def _gauge_axis_html(zones: list[tuple[float, str]]) -> str:
    """컷오프 목록으로 게이지 축(구간 등급명 + 컷오프 눈금) HTML 조립"""
    boundaries = [0.0] + [zone[0] for zone in zones] + [1.0]
    names = ["정상"] + [zone[1] for zone in zones]
    parts: list[str] = []
    for index, name in enumerate(names):
        center = (boundaries[index] + boundaries[index + 1]) / 2 * 100
        parts.append(f'<span class="risk-label" style="left:{center:.1f}%;">{name}</span>')
    parts.append('<span class="risk-tick first" style="left:0%;">0.00</span>')
    for threshold, _name in zones:
        parts.append(f'<span class="risk-tick" style="left:{threshold * 100:.1f}%;">{threshold:.2f}</span>')
    parts.append('<span class="risk-tick last" style="left:100%;">1.00</span>')
    return '<div class="risk-axis">' + "".join(parts) + '</div>'


# 막대 구간 채움색 (CSS .risk-gauge 기본 그라데이션과 동일 톤 순서)
_GAUGE_FILL_PALETTE = ("#ddeee6", "#fbecc4", "#f9dcbc", "#eda6a6")


def _gauge_bar_style(zones: list[tuple[float, str]]) -> str:
    """컷오프 목록에 맞춘 막대 색 구간 그라데이션 inline style 생성.

    CSS 기본 그라데이션은 F1 경계(0.50/0.65/0.85) 고정이므로, 시나리오별
    zones가 오면 색 경계도 눈금과 같은 위치로 정렬한다. 구간이 3개인
    시나리오(F4 등)는 마커 색 규칙과 동일하게 뒤쪽 톤으로 스케일을 맞춘다.
    """
    thresholds = [zone[0] for zone in zones]
    boundaries = [0.0] + thresholds + [1.0]
    shift = (3 - len(thresholds)) if len(thresholds) < 3 else 0
    stops: list[str] = []
    for index in range(len(boundaries) - 1):
        palette_index = index if index == 0 else min(index + shift, len(_GAUGE_FILL_PALETTE) - 1)
        color = _GAUGE_FILL_PALETTE[palette_index]
        start = boundaries[index] * 100
        end = boundaries[index + 1] * 100
        stops.append(f"{color} {start:.1f}%, {color} {end:.1f}%")
    return f' style="background: linear-gradient(to right, {", ".join(stops)});"'


def render_risk_gauge(
    score: float,
    secondary_score: float | None = None,
    primary_label: str | None = None,
    secondary_label: str | None = None,
    zones: list[tuple[float, str]] | None = None,
) -> None:
    """위험도 색상 막대. secondary_score를 주면 비교 마커(원본 등)를 함께 표시한다.

    zones에 (컷오프, 등급명) 목록을 주면 시나리오별 축으로 그린다.
    미지정 시 기존 F1 축(0.50/0.65/0.85)과 동일하게 표시.

    HTML은 빈 줄 없이 한 덩어리로 조립한다. 중간에 빈 줄이 생기면
    마크다운이 HTML 블록을 끊고 뒤를 코드블록으로 렌더링하기 때문.
    """
    score = max(0.0, min(1.0, float(score or 0.0)))
    pct = score * 100
    marker_color = _risk_marker_color(score, zones)
    primary_suffix = f" {primary_label}" if primary_label else ""

    # 이중 마커일 때는 라벨을 2단 레인으로 분리해 겹침을 방지한다.
    #   윗줄(top:0) = 원본(보조), 아랫줄(top:26px) = 주입(주 값, 막대에 더 가깝게)
    # 글씨 크기는 동일하게 두고 보조는 투명도로만 구분한다.
    dual = secondary_score is not None
    labels: list[str] = []
    markers: list[str] = []
    if dual:
        sec = max(0.0, min(1.0, float(secondary_score or 0.0)))
        sec_pct = sec * 100
        sec_color = _risk_marker_color(sec, zones)
        sec_suffix = f" {secondary_label}" if secondary_label else ""
        labels.append(
            f'<div class="risk-marker-label" '
            f'style="left: calc({sec_pct:.1f}%); top: 0; color: {sec_color}; opacity: 0.7;">'
            f'{sec:.4f}{sec_suffix}</div>'
        )
        markers.append(
            f'<div class="risk-marker" '
            f'style="left: calc({sec_pct:.1f}% - 2px); background: {sec_color}; opacity: 0.55;"></div>'
        )
    primary_top = "26px" if dual else "0"
    labels.append(
        f'<div class="risk-marker-label" style="left: calc({pct:.1f}%); top: {primary_top}; color: {marker_color};">'
        f'{score:.4f}{primary_suffix}</div>'
    )
    markers.append(
        f'<div class="risk-marker" style="left: calc({pct:.1f}% - 2px); background: {marker_color};"></div>'
    )

    axis = _gauge_axis_html(zones or _DEFAULT_GAUGE_ZONES)
    # 시나리오별 zones가 오면 막대 색 경계도 눈금과 같은 위치로 정렬
    # (미지정 시 CSS 기본 그라데이션 유지 — F1 표시 불변)
    bar_style = _gauge_bar_style(zones) if zones else ""
    wrap_style = ' style="padding-top: 56px;"' if dual else ""
    html = (
        f'<div class="risk-gauge-wrap"{wrap_style}>'
        + "".join(labels)
        + f'<div class="risk-gauge"{bar_style}>' + "".join(markers) + '</div>'
        + axis
        + '</div>'
    )
    st.markdown(html, unsafe_allow_html=True)


def render_panel_selector(default: str = "전체 보기") -> str:
    return st.radio(
        "Panel Navigation",
        PANEL_OPTIONS,
        index=PANEL_OPTIONS.index(default) if default in PANEL_OPTIONS else 0,
        horizontal=True,
        label_visibility="collapsed",
    )
