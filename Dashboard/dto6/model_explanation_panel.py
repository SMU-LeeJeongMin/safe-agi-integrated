# DTO-6 [4] Model Explanation Panel
# 상단 추천 결과 카드, 적합도 산출 단계, 코스별 적합도 비교를 표기
# 가중치는 실선택 이력 학습값(choice_v1) — 근거와 CI는 spec.SCORE_WEIGHTS 주석 참조
# 국립공원공단 등급제 대조는 [3] official_check_panel로 분리함

from __future__ import annotations

from html import escape
import plotly.graph_objects as go
import streamlit as st

from components.panel_kit import render_panel_banner
from dto6 import profile, spec
from dto6.panel_common import HAZARD_COLOR_RGB, RANK_COLORS_HEX, _subsection

# 선행 판정을 벗어난 항목의 글씨색 — Course Map Panel의 코스 위 위험 지점 마커와 같은 색
HAZARD_COLOR_HEX = "#%02x%02x%02x" % tuple(HAZARD_COLOR_RGB)

# ── [4] Model Explanation Panel ───────────────────────────


def _render_top_pick_cards(scored: list[dict]) -> None:
    """추천 결과 요약 카드. 1순위는 진초록 강조, 2순위는 연초록

    실시간 모니터링 위험 점수 카드(model3-card)와 동일 규격
    """
    picks = spec.top_courses(scored)
    if not picks:
        return
    cards = []
    for rank, course in enumerate(picks, start=1):
        highlight = " highlight" if rank == 1 else ""
        desc = (
            f"맞춤 점수 {course['score']:.2f}, 거리 {int(course['distance_m']):,} m, "
            f"예상 소요 {int(course['est_min'])}분, 난이도 {int(course['difficulty'])} "
            f"({spec.DIFFICULTY_LABELS.get(int(course['difficulty']), '-')})"
        )
        cards.append(
            f'<div class="model3-card{highlight}">'
            f'<div class="model3-name">{rank}순위 추천</div>'
            f'<div class="model3-value text">{escape(str(course["name"]))}</div>'
            f'<div class="model3-desc">{escape(desc)}</div>'
            '</div>'
        )
    _subsection(
        "추천 결과",
        f"이 산의 코스 {len(scored)}건 중 이 사람에게 가장 잘 맞는 {len(picks)}건입니다. "
        "아래는 이 순서로 추천한 이유입니다.",
        first=True,
    )
    st.markdown(
        f'<div class="model3-grid" style="grid-template-columns: repeat({len(cards)}, minmax(0, 1fr));">'
        + "".join(cards) + '</div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)


# 열 머리글 i에 표기하는 계산식
_ITEM_FORMULAS = {
    "fit_time": (
        "예상 소요가 확보 시간 이내면 0.55 + 0.45 × (예상 소요 ÷ 확보 시간), "
        "초과하면 1 - 2 × 초과율"
    ),
    "popularity": "(코스 인기도 - 전체 p5) ÷ (전체 p95 - 전체 p5). 0~1로 절단",
}

_SCORE_FORMULA = " + ".join(
    f"{spec.SCORE_WEIGHTS[key]:.2f} × {spec.SCORE_ITEM_LABELS[key]}"
    for key in spec.SCORE_WEIGHTS
) + (
    ". 가중치는 실사용 등산 세션의 코스 선택 이력(184건, 113명)을 조건부 로짓으로 "
    "학습한 두 계수의 비율 그대로임 (2026-08-24). "
    "체력은 위 안전 기준 확인에서 이미 거르고, 경사는 코스 난이도를 "
    "국립공원공단 경사도 기준으로 재산출할 때 이미 반영되므로 점수에는 넣지 않음. "
    "응답 score는 추천 순위와 크기 순서가 항상 일치하도록 상한 보정을 적용한 값 "
    "(앱이 score로 재정렬해도 순위가 유지되게 하는 처리)"
)

# 선행 판정 열 i 문구
_SAFETY_COLUMN_TIP = ("점수를 매기기 전에 먼저 확인하는 안전 기준. 체력, 시간, 난이도, 하산 시각 "
                      "네 가지 중 하나라도 넘으면 점수와 상관없이 추천 순위가 뒤로 감 "
                      "(추천에서 빠지는 것은 아님). 각 기준 값은 위 카드 참조")

# 난이도 열 i 문구
#   등급을 매긴 기준 자체는 [3] 패널이 이미 적고 있으므로 여기서는 되풀이하지 않고
#   "왜 점수 항목에 없는가"만 밝힌 뒤 [3]으로 보냄
_DIFFICULTY_COLUMN_TIP = (
    "경사도가 이미 이 등급 안에 들어 있어 점수 항목으로 따로 넣지 않음. "
    "등급을 매긴 기준과 국립공원공단 실측 점수 대조는 Official Difficulty Check Panel 참조"
)


def _rank_reason(course: dict, user: profile.UserProfile,
                 group_position: int, group_size: int, rank: int = 0) -> str:
    """순위 사유 문장. 정렬 축(선행 판정, 선호 차, 그룹 내 종합 점수)의 판정값에서 생성"""
    over = int(course["difficulty"]) - float(user.pref_difficulty)
    gap = abs(over)
    # 경력별 선행 판정 범위 (spec.safety_bounds와 동일 판정)
    load_lim, time_lim, gap_allow = spec.safety_bounds(user)
    capacity = max(1.0, float(user.load_capacity_km))
    available = max(1.0, float(user.available_min))
    pref = float(user.pref_difficulty)
    # 벗어난 항목은 spec.safety_checks 하나에서만 받아 표 열, 카드와 어긋나지 않게 함
    failed = spec.safety_checks(course, user)

    # 사유는 반드시 명사로 끝나는 구로 적음
    #   종전에는 "위험" 같은 받침 있는 낱말에 "라서"를 붙여 "위험라서"가 됐음.
    #   명사구로 적고 "때문에"로 맺으면 받침 유무와 무관하게 문장이 성립함
    # 배수 대신 실제 값으로 적음 — "1.3배"보다 "13.8 km까지"가 바로 읽힘
    causes = []
    if failed["load"]:
        causes.append(f"평지 환산 거리 {float(course['load_km']):.1f} km 코스로 "
                      f"체력 허용 범위 {load_lim * capacity:.1f} km를 벗어남")
    if failed["time"]:
        causes.append(f"예상 소요 {int(course['est_min'])}분으로 "
                      f"시간 허용 범위 {time_lim * available:.0f}분을 벗어남")
    if failed["grade"]:
        causes.append(f"난이도 {int(course['difficulty'])}등급으로 "
                      f"난이도 허용 범위 {pref + gap_allow:.0f}등급을 벗어남")
    sunset_remain = getattr(user, "sunset_remain_min", None)
    if failed["sunset"]:
        causes.append(
            f"예상 소요 {int(course['est_min'])}분이 일몰까지 남은 "
            f"{max(sunset_remain or 0.0, 0):.0f}분보다 길어 어두워진 뒤 하산"
        )

    if causes:
        joined = ", ".join(causes)
        if rank == 1:
            # 모든 코스가 범위를 벗어난 경우. 1위인데 뒤로 내렸다고 하면 모순이라
            #   위험이 가장 적은 코스라는 뜻으로 적음
            head = (f"{joined} 때문에 안전 기준을 넘었으나, 이 산의 다른 코스가 모두 "
                    f"범위를 벗어나 그중 위험이 가장 적은 코스")
        else:
            head = f"{joined} 때문에 안전을 위해 추천 순위를 뒤로 내린 코스"
    elif gap <= spec.DIFF_GAP_BAND and gap >= 0.5:
        direction = "어려운" if over > 0 else "쉬운"
        head = (f"선호보다 {gap:.0f}등급 {direction} 코스이나 동급 밴드"
                f"(등급 차 {spec.DIFF_GAP_BAND} 이하) 안이라 종합 점수로 경쟁")
    elif gap < 0.5:
        head = "선호한 난이도와 꼭 맞는 코스"
    else:
        direction = "어려운" if over > 0 else "쉬운"
        head = f"선호보다 {gap:.0f}등급 {direction} 코스"

    parts = [head]
    if group_size > 1:
        parts.append(f"같은 조건의 후보 {group_size}개 중 종합 점수 {group_position + 1}위")
    return ". ".join(parts)


def _render_safety_gate(scored: list[dict], user: profile.UserProfile) -> None:
    """안전 선행 판정 카드 4장

    점수를 매기기 전에 코스를 먼저 거르는 기준이 무엇이고, 이 사용자의 설문
    응답에서 기준값이 얼마로 잡혔으며, 이 산의 코스 몇 개가 걸렸는지 표기함.
    체력 적합 점수를 score에서 뺀 뒤 체력이 어디서 판단되는지 남기는 자리이며,
    판정값은 정렬과 같은 spec.safety_checks를 읽음
    """
    if not scored:
        return
    load_lim, time_lim, gap_allow = spec.safety_bounds(user)
    capacity = max(1.0, float(user.load_capacity_km))
    available = max(1.0, float(user.available_min))
    remain = getattr(user, "sunset_remain_min", None)

    if remain is None:
        sunset_value = "미적용"
        sunset_desc = "요청 시각을 기준으로 한 일몰 정보가 없어 이 항목은 쓰이지 않음"
    else:
        remain_txt = (f"{int(remain // 60)}시간 {int(remain % 60)}분"
                      if remain >= 60 else f"{max(int(remain), 0)}분")
        sunset_value = f"{remain_txt} 남음"
        sunset_desc = "예상 소요가 이보다 길면 어두워진 뒤에 내려오게 됨"

    pref = float(user.pref_difficulty)
    # 등급 폭은 한글 수사로 적음 ("1등급 위까지"보다 "한 등급 위까지"가 읽기 쉬움)
    grade_words = {1: "한", 2: "두", 3: "세", 4: "네"}
    grade_desc = (f"선호한 {pref:.0f}등급 그대로이며 여유 폭 없음"
                  if gap_allow <= 0
                  else f"선호한 {pref:.0f}등급에 여유 폭 "
                       f"{grade_words.get(gap_allow, gap_allow)} 등급을 더한 값")
    items = [
        ("체력 허용 범위", f"평지 {load_lim * capacity:.1f} km까지",
         f"평소 감당해 온 평지 환산 거리 {capacity:.1f} km에 "
         f"여유 폭 {(load_lim - 1) * 100:.0f}%를 더한 값"),
        ("시간 허용 범위", f"{time_lim * available:.0f}분까지",
         f"확보한 산행 시간 {int(available)}분에 "
         f"여유 폭 {(time_lim - 1) * 100:.0f}%를 더한 값"),
        ("난이도 허용 범위", f"{pref + gap_allow:.0f}등급까지",
         grade_desc),
        ("하산 시각", sunset_value, sunset_desc),
    ]
    cards = "".join(
        '<div class="model3-card">'
        f'<div class="model3-name">{escape(name)}</div>'
        f'<div class="model3-value text">{escape(value)}</div>'
        f'<div class="model3-desc">{escape(desc)}</div>'
        '</div>'
        for name, value, desc in items
    )
    _subsection(
        "안전 선행 판정",
        "점수를 매기기 전에 이 사람에게 무리인 코스인지 먼저 확인합니다. 체력, 시간, 난이도, "
        "해 지기 전 하산 네 가지 기준을 모두 지키는 코스가 먼저 추천되고, 하나라도 넘는 "
        "코스는 순위가 뒤로 밀립니다.",
    )
    st.markdown(
        '<div class="model3-grid" style="grid-template-columns: repeat(4, minmax(0, 1fr));">'
        + cards + '</div>',
        unsafe_allow_html=True,
    )
    # 판정에 걸리는 두 값이 코스 feature에서 어떻게 나오는지 바로 밑에 붙임
    #   공식이 [2] 패널에만 있으면 판정과 공식을 보려고 화면을 오가야 함
    # 글씨 규격
    #   제목    종전 story 블록과 같은 초록 #2e6b35, 굵기 500
    #   식 두 줄 진한 회색 #667085 (읽어야 하는 본문이라 밑 설명보다 진하게)
    #   밑 설명  소제목 밑 설명 문구(.panel-description)와 같은 회색 #98a2b3
    st.markdown(
        '<div class="safe-card" style="margin-top:12px">'
        '<div style="color:#2e6b35;font-weight:500;font-size:1.06rem;'
        'line-height:1.45;margin-bottom:10px">'
        '판정에 쓰는 두 값을 만드는 식</div>'
        '<div style="font-family:ui-monospace,SFMono-Regular,Menlo,monospace;'
        'font-size:.95rem;font-weight:500;line-height:1.9;color:#667085">'
        '평지 환산 거리 = 코스 거리(km) + 누적 상승(m) ÷ 100<br>'
        f'예상 소요&nbsp;&nbsp;&nbsp;&nbsp; = 평지 환산 거리 × 개인 소요 계수 '
        f'{float(user.minutes_per_load_km):.1f}분/km'
        '</div>'
        '<div style="margin-top:10px;color:#98a2b3;font-size:1rem;line-height:1.65">'
        '상승 100m를 평지 1km로 세는 등산 거리 환산 관례이며, 소요 계수는 safe_db 등산 세션 '
        '2,457건 실측값입니다. 다만 위 여유 폭 자체는 실측이 아닌 설계값입니다. '
        'DTO-4 등반 이력에 mountain_id와 경력 구분이 채워지면, 같은 경력대 사용자가 평소 대비 '
        '어디까지 실제로 감당했는지의 분포에서 이 값을 다시 잡을 수 있습니다.'
        '</div></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)


def _render_score_matrix(scored: list[dict], user: profile.UserProfile) -> None:
    """코스 × 항목 점수 매트릭스와 순위 사유

    Streamlit 기본 표 스타일(회색 테두리)을 피하려고 table 태그 대신
    div 그리드로 그림. 머리글은 [3] 카드와 같은 연초록 알약, 몸통은
    선 없는 카드 하나. 굵은 글씨는 머리글, 코스명, score에만 씀
    """
    def group_key(c: dict):
        over = int(c["difficulty"]) - float(user.pref_difficulty)
        unsafe = any(spec.safety_checks(c, user).values())
        # 정렬과 동일하게 동급 밴드 적용 (spec.rank_courses의 gap 계산과 일치)
        return (unsafe, max(0.0, abs(over) - spec.DIFF_GAP_BAND))

    positions: dict[str, tuple[int, int]] = {}
    seen: dict[tuple, int] = {}
    for c in scored:
        key = group_key(c)
        seen[key] = seen.get(key, 0) + 1
        positions[str(c["course_id"])] = (seen[key] - 1, 0)
    totals = dict(seen)
    for c in scored:
        pos, _ = positions[str(c["course_id"])]
        positions[str(c["course_id"])] = (pos, totals[group_key(c)])

    item_keys = list(spec.SCORE_WEIGHTS)

    columns = "48px 1.2fr 100px 1.5fr 0.95fr 0.95fr 74px 3.0fr"

    def tip_html(tooltip: str | None) -> str:
        if not tooltip:
            return ""
        return (
            ' <span class="dto1-tooltip" aria-label="설명 보기">i'
            f'<span class="dto1-tooltip-text">{escape(tooltip)}</span></span>'
        )

    def head(label: str, tooltip: str | None = None, align: str = "center") -> str:
        return (
            f'<div style="color:#2e6b35;'
            f'font-weight:800;padding:12px 10px;text-align:{align};'
            f'white-space:nowrap;'
            f'display:flex;align-items:center;justify-content:'
            f'{"flex-start" if align == "left" else "center"};gap:2px">'
            f'{escape(label)}{tip_html(tooltip)}</div>'
        )

    header_cells = (
        head("순위")
        + head("코스", align="left")
        + head("난이도", _DIFFICULTY_COLUMN_TIP)
        + head("안전 기준", _SAFETY_COLUMN_TIP)
        + "".join(head(spec.SCORE_ITEM_LABELS[key], _ITEM_FORMULAS.get(key))
                  for key in item_keys)
        + head("맞춤 점수", _SCORE_FORMULA)
        + head("순위 사유", "안전 기준, 원하는 난이도와의 차이, 맞춤 점수로 "
                          "자동으로 만든 문장", align="left")
    )

    cell_base = "padding:14px 10px;display:flex;align-items:center;justify-content:center"
    # 안전 기준을 넘은 행은 연한 빨강 바탕 (1027 보고서 피드백 2번, 11/30 교수님 의견)
    #   진한 빨강은 위험 알림 색과 겹치므로 연하게 씀. 추천에서 빠진 것이 아니라
    #   순위만 뒤로 밀린 코스라는 점은 구분선 문구로 밝힘
    unsafe_bg = "background:#fdecec"
    body_cells = ""
    divider_done = False
    for rank, c in enumerate(scored, start=1):
        pos, size = positions[str(c["course_id"])]
        # 안전 기준: 넘은 항목이 없으면 기준 안, 있으면 넘은 항목을 나열
        #   두 개 이상이면 쉼표에서 줄을 바꿈 (한 항목이 줄 중간에서 끊기지 않게)
        failed = [spec.SAFETY_CHECK_SHORT[key].replace(" 벗어남", "")
                  for key, over in spec.safety_checks(c, user).items() if over]
        row_bg = f";{unsafe_bg}" if failed else ""
        if failed and not divider_done and rank > 1:
            body_cells += (
                '<div style="grid-column:1 / -1;margin:6px 0 0;padding:10px 14px;'
                'border-top:1.5px dashed #e3a5a5;color:#b42318;font-size:.95rem;'
                'font-weight:600">아래 코스는 체력, 시간, 난이도, 하산 시각 중 안전 기준을 넘어서 '
                '순위가 뒤로 밀린 코스 (추천에서 빠진 것은 아님)</div>'
            )
        if failed:
            divider_done = True
        item_html = "".join(
            f'<div style="{cell_base}{row_bg}">{c["items"][key]:.2f}</div>' for key in item_keys
        )
        gate_html = ("기준 초과<br>" + ",<br>".join(escape(text) for text in failed)
                     if failed else "기준 안")  # 예: 기준 초과 / 체력, / 시간
        gate_color = HAZARD_COLOR_HEX if failed else "#4b5563"
        body_cells += (
            f'<div style="{cell_base};color:#2e6b35{row_bg}">{rank}</div>'
            f'<div style="{cell_base};justify-content:flex-start;font-weight:700;'
            f'white-space:nowrap{row_bg}">{escape(str(c["name"]))}</div>'
            f'<div style="{cell_base}{row_bg}">{int(c["difficulty"])}</div>'
            f'<div style="{cell_base};color:{gate_color};line-height:1.45;'
            f'text-align:center{row_bg}">{gate_html}</div>'
            + item_html +
            f'<div style="{cell_base};font-weight:800;color:#2e6b35{row_bg}">{c["score"]:.2f}</div>'
            f'<div style="{cell_base};justify-content:flex-start;color:#1f2937;'
            f'font-size:1rem;line-height:1.5;text-align:left{row_bg}">'
            f'{escape(_rank_reason(c, user, pos, size, rank))}</div>'
        )

    st.markdown(
        (
            '<div style="background:#e9ecdf;border-radius:12px">'
            f'<div style="display:grid;grid-template-columns:{columns};'
            'column-gap:8px;align-items:stretch">'
            f'{header_cells}</div></div>'
            '<div style="background:#ffffff;border-radius:14px;margin-top:10px;'
            'padding:6px 0">'
            f'<div style="display:grid;grid-template-columns:{columns};'
            f'column-gap:8px;align-items:stretch">{body_cells}</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )


def render_model_panel(scored: list[dict], user: profile.UserProfile) -> None:
    render_panel_banner(
        4,
        "Model Explanation Panel",
        "체력이나 시간에 무리인 코스는 뒤로 보내고, 나머지 코스를 맞춤 점수 순으로 정렬해 추천 순서를 정하는 과정",
    )
    _render_top_pick_cards(scored)
    _render_safety_gate(scored, user)

    _subsection(
        "적합도 계산 단계",
        "안전 기준 안에 든 코스끼리 맞춤 점수로 순서를 정합니다. 맞춤 점수는 시간이 "
        "알맞은지와 사람들이 많이 다니는 길인지를 합친 점수입니다. 체력과 경사는 앞 단계와 "
        "난이도 등급에 이미 들어 있어 점수에 다시 넣지 않습니다.",
    )
    _render_score_matrix(scored, user)

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    _subsection(
        "코스별 적합도 비교",
        "같은 산의 전체 코스를 추천 순위대로 늘어놓아 코스끼리 맞춤 점수가 얼마나 "
        "차이 나는지 보여 줍니다.",
    )
    _render_score_compare_bar(scored)


def _render_score_compare_bar(scored: list[dict]) -> None:
    """코스별 적합도 가로 막대.

    실시간 모니터링 [1] 알림 로그의 "발송 전 10분 평균 비교" 막대와 동일 규격
    (cornerradius 14, 막대 안 오른쪽 끝 흰 글씨, 회색 축 글씨, 세로 격자만)
    """
    rows = list(reversed(scored))  # 가로 막대는 아래에서 위로 그려지므로 1위가 맨 위
    cats = [course["name"] for course in rows]
    vals = [course["score"] for course in rows]
    colors = [
        RANK_COLORS_HEX[min(len(scored) - 1 - index, 3)]
        if len(scored) - 1 - index < 3
        else "#c3cfa8"
        for index in range(len(rows))
    ]
    texts = [f"{course['score']:.2f}    " for course in rows]
    figure = go.Figure(go.Bar(
        x=vals, y=cats, orientation="h",
        marker={"color": colors, "cornerradius": 14},
        text=texts,
        textposition="inside",
        insidetextanchor="end",
        insidetextfont={"size": 15, "color": "#ffffff"},
        constraintext="none",
        hovertemplate="%{y} 맞춤 점수 %{x:.2f}<extra></extra>",
    ))
    # 제목은 소제목(코스별 적합도 비교)과 중복되므로 그래프 안에는 넣지 않음
    figure.update_layout(
        height=max(240, 56 * len(rows) + 40),
        margin={"l": 8, "r": 8, "t": 16, "b": 8},
        plot_bgcolor="#ffffff", showlegend=False, font={"size": 16},
    )
    figure.update_yaxes(tickfont={"size": 15})
    figure.update_xaxes(
        range=[0.0, 1.08],
        gridcolor="#eef1ee", zeroline=False,
        tickfont={"size": 14, "color": "#8a8f8a"}, nticks=5,
        title_text="맞춤 점수(score)", title_font={"size": 14, "color": "#8a8f8a"},
    )
    st.plotly_chart(figure, use_container_width=True, config={"displayModeBar": False})
