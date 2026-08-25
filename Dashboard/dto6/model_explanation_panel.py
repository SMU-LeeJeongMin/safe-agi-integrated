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
from dto6.panel_common import RANK_COLORS_HEX, _subsection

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
            f"적합도 {course['score']:.2f}, 거리 {int(course['distance_m']):,} m, "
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
        f"이 산의 코스 {len(scored)}건 중 적합도 상위 {len(picks)}건입니다. "
        "아래 단계가 이 순위를 만든 과정입니다.",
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
    "체력은 위 선행 판정이 통과 여부로 이미 거르고, 경사는 코스 난이도를 "
    "국립공원공단 경사도 기준으로 재산출할 때 이미 반영되므로 점수에는 넣지 않음. "
    "응답 score는 추천 순위와 크기 순서가 항상 일치하도록 상한 보정을 적용한 값 "
    "(앱이 score로 재정렬해도 순위가 유지되게 하는 처리)"
)

# 선행 판정 열 i 문구
_SAFETY_COLUMN_TIP = ("점수를 매기기 전에 먼저 거르는 판정. 네 가지 허용 범위 중 하나라도 "
                      "벗어나면 점수와 무관하게 추천 순위 뒤로 감. 각 범위의 값은 위 카드 참조")

# 난이도 열 i 문구
#   등급을 매긴 기준 자체는 [3] 패널이 이미 적고 있으므로 여기서는 되풀이하지 않고
#   "왜 점수 항목에 없는가"만 밝힌 뒤 [3]으로 보냄
_DIFFICULTY_COLUMN_TIP = (
    "경사도가 이미 이 등급 안에 들어 있어 점수 항목으로 따로 넣지 않음. "
    "등급을 매긴 기준과 국립공원공단 실측 점수 대조는 [3] Official Difficulty Panel 참조"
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
            head = (f"{joined} 때문에 선행 판정을 벗어났으나, 이 산의 다른 코스가 모두 "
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

    # 기준별로 걸린 코스 수 집계 (정렬과 같은 판정 함수)
    counts = {key: 0 for key in spec.SAFETY_CHECK_LABELS}
    passed = 0
    for course in scored:
        failed = spec.safety_checks(course, user)
        for key, over in failed.items():
            counts[key] += int(over)
        passed += int(not any(failed.values()))

    def count_text(key: str) -> str:
        blocked = counts[key]
        return "벗어난 코스 없음" if blocked == 0 else f"이 산의 코스 {blocked}개가 벗어남"

    if remain is None:
        sunset_value = "미적용"
        sunset_desc = "요청 시각을 기준으로 한 일몰 정보가 없어 이 항목은 쓰이지 않음"
    else:
        remain_txt = (f"{int(remain // 60)}시간 {int(remain % 60)}분"
                      if remain >= 60 else f"{max(int(remain), 0)}분")
        sunset_value = f"{remain_txt} 남음"
        sunset_desc = ("예상 소요가 이보다 길면 어두워진 뒤에 내려오게 됨. "
                       f"{count_text('sunset')}")

    pref = float(user.pref_difficulty)
    # 등급 폭은 한글 수사로 적음 ("1등급 위까지"보다 "한 등급 위까지"가 읽기 쉬움)
    grade_words = {1: "한", 2: "두", 3: "세", 4: "네"}
    grade_desc = (f"선호한 {pref:.0f}등급까지만"
                  if gap_allow <= 0
                  else f"선호한 {pref:.0f}등급에서 {grade_words.get(gap_allow, gap_allow)} 등급 위까지")
    items = [
        ("체력 허용 범위", f"평지 {load_lim * capacity:.1f} km까지",
         f"평소 감당해 온 평지 환산 거리 {capacity:.1f} km에서 "
         f"{(load_lim - 1) * 100:.0f}% 넉넉하게 잡은 값. {count_text('load')}"),
        ("시간 허용 범위", f"{time_lim * available:.0f}분까지",
         f"확보한 산행 시간 {int(available)}분에서 "
         f"{(time_lim - 1) * 100:.0f}% 넉넉하게 잡은 값. {count_text('time')}"),
        ("난이도 허용 범위", f"{pref + gap_allow:.0f}등급까지",
         f"{grade_desc} 받아들임. {count_text('grade')}"),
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
        f"점수를 매기기 전에 코스를 먼저 거르는 단계입니다. 아래 네 가지 중 하나라도 "
        f"벗어나면 점수와 무관하게 추천 순위 뒤로 갑니다. 앞의 세 범위는 설문의 등산 경력 "
        f"응답에 따라 넓어지거나 좁아집니다. "
        f"이 산의 코스 {len(scored)}건 중 {passed}건이 네 가지를 모두 통과했습니다.",
    )
    st.markdown(
        '<div class="model3-grid" style="grid-template-columns: repeat(4, minmax(0, 1fr));">'
        + cards + '</div>',
        unsafe_allow_html=True,
    )
    # 판정에 걸리는 두 값이 코스 feature에서 어떻게 나오는지 바로 밑에 붙임
    #   공식이 [2] 패널에만 있으면 판정과 공식을 보려고 화면을 오가야 함
    st.markdown(
        '<div class="safe-card" style="margin-top:12px">'
        '<div style="color:#2e6b35;font-weight:800;font-size:.98rem;margin-bottom:8px">'
        '판정에 쓰는 두 값을 만드는 식</div>'
        '<div style="font-family:ui-monospace,SFMono-Regular,Menlo,monospace;'
        'font-size:.95rem;line-height:1.9;color:#1f2937">'
        '평지 환산 거리 = 코스 거리(km) + 누적 상승(m) ÷ 100<br>'
        f'예상 소요&nbsp;&nbsp;&nbsp;&nbsp; = 평지 환산 거리 × 개인 소요 계수 '
        f'{float(user.minutes_per_load_km):.1f}분/km'
        '</div>'
        '<div style="margin-top:8px;color:#6b7280;font-size:.92rem;line-height:1.6">'
        '상승 100m를 평지 1km로 세는 등산 거리 환산 관례이며, 소요 계수는 safe_db 등산 세션 '
        '2,457건 실측값입니다. 코스별 원본 feature는 [2] Course Feature Panel 참조'
        '</div></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)


def _render_sunset_notice(scored: list[dict], user: profile.UserProfile) -> None:
    """일몰 컷에 걸린 코스가 있으면 그 사실을 표 위에 먼저 알림

    늦은 오후에 조회하면 예상 소요가 일몰까지 남은 시간을 넘는 코스가 모두
    후순위로 밀려, 설문을 어떻게 바꿔도 짧은 코스 하나만 1위로 올라옴.
    이것은 안전 가드가 의도대로 동작한 결과이나 화면에 사유가 드러나지 않아
    추천이 고정된 것처럼 보임. 그래서 몇 개가 왜 밀렸는지 먼저 밝힘
    """
    remain = getattr(user, "sunset_remain_min", None)
    if remain is None:
        return
    blocked = [c for c in scored if float(c["est_min"]) > remain]
    if not blocked:
        return
    remain_txt = (f"{int(remain // 60)}시간 {int(remain % 60)}분"
                  if remain >= 60 else f"{max(int(remain), 0)}분")
    names = ", ".join(str(c["name"]) for c in blocked)
    st.markdown(
        '<div class="safe-card" style="margin-bottom:14px;background:#fbf2ec">'
        '<b style="color:#c2703d;font-size:1.02rem;font-weight:800;">'
        '요청 시각 때문에 후순위로 밀린 코스가 있습니다</b>'
        '<div style="margin-top:6px;color:#1f2937;font-size:.98rem;line-height:1.6">'
        f'지금 요청 시각을 기준으로 일몰까지 {remain_txt} 남았습니다. '
        f'예상 소요가 이 시간을 넘는 코스 {len(blocked)}개'
        f'({escape(names)})는 어두워진 뒤에 하산하게 되므로 안전 판정에서 뒤로 갑니다. '
        '이 상태에서는 설문 응답을 바꿔도 순위가 거의 바뀌지 않습니다. '
        '다른 코스를 보시려면 왼쪽에서 요청 시각을 앞당겨 주십시오.'
        '</div></div>',
        unsafe_allow_html=True,
    )


def _render_score_matrix(scored: list[dict], user: profile.UserProfile) -> None:
    """코스 × 항목 점수 매트릭스와 순위 사유

    Streamlit 기본 표 스타일(회색 테두리)을 피하려고 table 태그 대신
    div 그리드로 그림. 머리글은 [3] 카드와 같은 연초록 알약, 몸통은
    선 없는 카드 하나. 굵은 글씨는 머리글, 코스명, score에만 씀
    """
    _render_sunset_notice(scored, user)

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

    columns = "48px 1.2fr 100px 1.3fr 0.95fr 0.95fr 74px 3.2fr"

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
        + head("선행 판정", _SAFETY_COLUMN_TIP)
        + "".join(head(spec.SCORE_ITEM_LABELS[key], _ITEM_FORMULAS.get(key))
                  for key in item_keys)
        + head("score", _SCORE_FORMULA)
        + head("순위 사유", "정렬 축(선행 판정, 선호 난이도 근접, 종합 점수)의 "
                          "판정값에서 자동 생성되는 문장", align="left")
    )

    cell_base = "padding:14px 10px;display:flex;align-items:center;justify-content:center"
    body_cells = ""
    for rank, c in enumerate(scored, start=1):
        pos, size = positions[str(c["course_id"])]
        item_html = "".join(
            f'<div style="{cell_base}">{c["items"][key]:.2f}</div>' for key in item_keys
        )
        # 선행 판정: 넘은 기준이 없으면 통과, 있으면 그 기준의 축약 표기를 나열
        failed = [spec.SAFETY_CHECK_SHORT[key]
                  for key, over in spec.safety_checks(c, user).items() if over]
        gate_text = ", ".join(failed) if failed else "통과"
        gate_color = "#b4643a" if failed else "#4b5563"
        body_cells += (
            f'<div style="{cell_base};color:#2e6b35">{rank}</div>'
            f'<div style="{cell_base};justify-content:flex-start;font-weight:700;'
            f'white-space:nowrap">{escape(str(c["name"]))}</div>'
            f'<div style="{cell_base}">{int(c["difficulty"])}</div>'
            f'<div style="{cell_base};color:{gate_color};line-height:1.45;'
            f'text-align:center">{escape(gate_text)}</div>'
            + item_html +
            f'<div style="{cell_base};font-weight:800;color:#2e6b35">{c["score"]:.2f}</div>'
            f'<div style="{cell_base};justify-content:flex-start;color:#1f2937;'
            f'font-size:1rem;line-height:1.5;text-align:left">'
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
        "코스를 안전 선행 판정으로 먼저 거른 뒤, 남은 코스의 순서를 적합도 점수로 정하는 과정을 보여주는 panel",
    )
    _render_top_pick_cards(scored)
    _render_safety_gate(scored, user)

    _subsection(
        "적합도 계산 단계",
        "선행 판정을 통과한 코스들 사이의 순서를 정하는 단계입니다. "
        "체력과 경사는 앞 단계와 난이도 산출이 이미 반영하므로 점수에 다시 넣지 않습니다.",
    )
    _render_score_matrix(scored, user)

    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    _subsection(
        "코스별 적합도 비교",
        f"같은 산의 전체 코스를 추천 순위 순으로 늘어놓아 상위 {spec.RETURN_TOP_N}건이 "
        "어느 정도 차이로 선정되었는지 확인합니다.",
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
        hovertemplate="%{y} 적합도 %{x:.2f}<extra></extra>",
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
        title_text="적합도(score)", title_font={"size": 14, "color": "#8a8f8a"},
    )
    st.plotly_chart(figure, use_container_width=True, config={"displayModeBar": False})
