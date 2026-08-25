# -*- coding: utf-8 -*-
"""
build_age_risk_table.py — 연령 위험표를 **점유율이 아니라 사고율로** 만든다
============================================================================

A1 의 마지막 폴백이 `age_risk` 였다. 종전 값은 회의록에서 모양만 따온
`AGE_RISK_FALLBACK`(=`PLACEHOLDER:shape_from_meeting_note`) 이었다.

## 왜 점유율을 그대로 쓰면 안 되나

공개 통계가 주는 것은 **사고자 중 각 연령대가 몇 %인가**(점유율)다.
그걸 그대로 위험 가중으로 쓰면 **사람이 많고 산에 많이 가는 연령대가
자동으로 위험해진다.** 50대가 위험한 것이 아니라 50대가 많이 갈 뿐일 수 있다.

위험은 비율이다.

        사고율 ∝ 사고 점유율 ÷ 노출 점유율
        노출  = 연령대 인구 × 그 연령대의 등산 참여율

분모를 빼면 무엇이 달라지는지는 `test_age_risk_anchor.py` 가 결함 주입으로
보여 준다 — 70대의 가중이 0.54 → 0.35 로 내려가고 20대가 0.25 → 0.79 로 올라간다.
**둘 다 라벨에 들어가는 값이다.**

## 재료 — 셋 다 공표 통계이고, 셋 다 여기 출처가 적혀 있다

  ① 사고 점유율   서울시 소방재난본부 산악사고 구조인원 (2017–2019 · 연중)
  ② 등산 참여율   산림청 등산·숲길체험 국민의식 실태조사 2022 (만19~79세 n=1,800)
  ③ 연령대 인구   행정안전부 주민등록 인구통계 (2025-12-31)

## 등급이 MEASURED 가 아닌 이유

우리가 관측한 것이 하나도 없다. 셋 다 남이 공표한 집계를 **결합**한 값이라
`EXTERNAL_ANCHORED` 다. 파일이 있다고 `MEASURED` 라고 부르지 않는다 —
그 실수를 이 사이클에 이미 한 번 했다(F4·E2 정점·F3 지형차폐).
그래서 이 파일은 **자기 등급을 자기가 들고 다닌다**(`anchor_origin` 키).

## 이 정박점이 틀리는 방향 — 숨기지 않는다

  🔴 **고령층 위험을 낮게 잡는 쪽으로 틀린다.** 세 가지가 겹친다.
     · 참여율 조사는 만 79세까지인데 인구 '70대 이상' 에는 80대+ 가 들어간다.
       그들에게도 91% 참여를 적용하므로 분모가 부풀고 위험이 내려간다.
     · '월 1회 이상' 은 빈도이지 산행 시간·난이도가 아니다. 고령층이 쉬운
       코스를 택하면 실제 노출은 더 작고 위험은 더 커야 한다.
     · 사고 원인이 섞여 있다(실족추락 1,136 · 일반조난 584 · 개인질환 310).
       A1 은 추락 축인데 표는 전체 원인이다.
  🟡 사고는 서울 관할(2017–2019), 인구는 전국(2025) 이다. 연령 '모양' 만
     쓰므로 치명적이지 않으나 일치하지 않는다.
  🟡 60대와 70대+ 의 참여율은 조사가 '60대 이상' 하나로만 준다. 같은 값을
     두 대역에 적용했다 — 이것이 위 첫 번째 편향의 원인이다.

되돌리려면 `USE_EXPOSURE_DENOMINATOR = False` 로 두고 다시 만들면 점유율
그대로가 나온다. 테스트가 두 경로를 함께 못질하므로 조용히 바뀌지 않는다.
"""
from __future__ import annotations
import sys
import argparse, json, os

HERE = os.path.dirname(os.path.abspath(__file__))

# ══════════════════════════════════════════════════════════
#  ① 사고 점유율 — 서울시 소방재난본부
# ══════════════════════════════════════════════════════════
# 최근 3년(2017–2019) 산악사고 구조활동 4,089건 중 구조인원 2,826명.
# 아래 6개 대역 합 2,597명 = 91.9%. 나머지 229명(10대 이하·80대 이상 등)은
# 대역이 공표되지 않아 제외한다 — **없는 값을 만들지 않는다.**
# 출처: 서울시 소방재난본부 2020-09-09 발표
#       https://news.seoul.go.kr/safe/archives/505680
ACCIDENT_COUNT = {
    "20-29": 300, "30-39": 214, "40-49": 429,
    "50-59": 835, "60-69": 563, "70-79": 256,
}
ACCIDENT_SOURCE = ("서울시 소방재난본부 산악사고 구조인원 2017–2019(연중) "
                   "총 2,826명 중 대역 공표분 2,597명(91.9%)")
ACCIDENT_URL = "https://news.seoul.go.kr/safe/archives/505680"

# ══════════════════════════════════════════════════════════
#  ② 등산 참여율 — 산림청
# ══════════════════════════════════════════════════════════
# '한 달에 한 번 이상(두 달에 한두 번 포함)' 등산·숲길 체험. 만19~79세 n=1,800.
# ⚠️ 조사가 '60대 이상' 하나로 주므로 60-69 와 70-79 에 같은 값이 들어간다.
PARTICIPATION = {
    "20-29": 0.59, "30-39": 0.70, "40-49": 0.71,
    "50-59": 0.85, "60-69": 0.91, "70-79": 0.91,
}
PARTICIPATION_SOURCE = ("산림청 등산·숲길체험 국민의식 실태조사 2022 "
                        "(만19~79세 n=1,800 · 월1회 이상)")
PARTICIPATION_URL = "https://www.incheontoday.com/news/articleView.html?idxno=226739"

# ══════════════════════════════════════════════════════════
#  ③ 연령대 인구 — 행정안전부 주민등록 인구통계
# ══════════════════════════════════════════════════════════
# 2025-12-31 기준 총 51,117,378명. 아래는 공표된 **구성비(%)** 다.
# ⚠️ '70대 이상' 에는 80대+ 가 포함된다. 참여율 조사(≤79세)와 어긋난다.
POP_SHARE_PCT = {
    "20-29": 11.12, "30-39": 13.06, "40-49": 14.83,
    "50-59": 16.89, "60-69": 15.50, "70-79": 13.76,
}
POP_TOTAL = 51_117_378
POP_SOURCE = "행정안전부 주민등록 인구통계 2025-12-31 (총 51,117,378명 · 구성비)"
POP_URL = "https://jumin.mois.go.kr/"

BANDS = tuple(ACCIDENT_COUNT.keys())

# 노출 분모를 쓰는가. False 로 두면 **점유율 그대로** — 결함 주입 경로다.
USE_EXPOSURE_DENOMINATOR = True

GRADE = "EXTERNAL_ANCHORED"


def _shares(d):
    """값 묶음을 합 1.0 의 점유율로."""
    tot = float(sum(d.values()))
    if tot <= 0:
        raise ValueError("합이 0 인 분포로는 점유율을 만들 수 없다")
    return {k: v / tot for k, v in d.items()}


def build_table(use_denominator=None):
    """연령대별 **상대 사고율** 을 돌려준다.

    반환값은 정규화하지 않은 비(比)다. 정규화(최대=1)는 소비 지점인
    geo_engine.age_risk_weight 가 한다 — 두 군데서 나누지 않는다.
    """
    use = USE_EXPOSURE_DENOMINATOR if use_denominator is None else bool(use_denominator)
    acc = _shares(ACCIDENT_COUNT)
    if not use:
        # 결함 주입 경로: 노출을 무시하면 '많이 가는 연령대' 가 위험해진다.
        return {b: round(acc[b], 6) for b in BANDS}
    exposure = {b: POP_SHARE_PCT[b] * PARTICIPATION[b] for b in BANDS}
    exp = _shares(exposure)
    return {b: round(acc[b] / exp[b], 6) for b in BANDS}


def build_payload(use_denominator=None):
    use = USE_EXPOSURE_DENOMINATOR if use_denominator is None else bool(use_denominator)
    table = build_table(use)
    if use:
        origin = (f"{GRADE}:연령 사고율 = 사고 점유율 ÷ 노출 점유율 "
                  f"(노출 = 인구 x 등산 참여율). "
                  f"{ACCIDENT_SOURCE} / {PARTICIPATION_SOURCE} / {POP_SOURCE}. "
                  "🔴 고령층 위험을 낮게 잡는 쪽으로 틀린다 — 참여율 조사가 79세까지라 "
                  "80대+ 노출이 부풀고, '월1회' 는 산행 시간·난이도를 담지 않으며, "
                  "사고 원인에 개인질환·조난이 섞여 있다")
    else:
        origin = ("OUTCOME_PROXY:사고 점유율 그대로(노출 분모 미적용) — "
                  "인구가 많고 산에 많이 가는 연령대가 자동으로 위험해진다. "
                  "결함 주입/롤백 경로이며 기본값이 아니다")
    return {
        "table": table,
        "anchor_origin": origin,
        "grade": GRADE if use else "OUTCOME_PROXY",
        "bands": list(BANDS),
        "use_exposure_denominator": use,
        "inputs": {
            "accident_count": dict(ACCIDENT_COUNT),
            "accident_source": ACCIDENT_SOURCE, "accident_url": ACCIDENT_URL,
            "participation": dict(PARTICIPATION),
            "participation_source": PARTICIPATION_SOURCE,
            "participation_url": PARTICIPATION_URL,
            "population_share_pct": dict(POP_SHARE_PCT),
            "population_total": POP_TOTAL,
            "population_source": POP_SOURCE, "population_url": POP_URL,
        },
        "coverage_note": ("공표 대역 6개(20~79세)만 쓴다. 서울 통계 2,826명 중 "
                          "2,597명(91.9%). 10대 이하·80대 이상은 대역이 공표되지 "
                          "않아 표에 없다 — 없는 값을 만들지 않는다"),
    }


# ══════════════════════════════════════════════════════════
#  Windows 파이프 자기방어 — 감싸 실행이 아니어도 죽지 않는다
# ══════════════════════════════════════════════════════════
# 🔴 [14차, 세 번째] 11차에 `build_anchor_sets._child_env()` 로 자식의
#    PYTHONIOENCODING 을 고정했다. 그런데 그건 **부르는 쪽**의 방어라,
#    이 스크립트를 직접 파이프로 돌리면(테스트·리다이렉트) 그대로 죽는다.
#
#      UnicodeEncodeError: 'cp949' codec can't encode character '\u26a0'
#
#    출력이 죽는 것과 계산이 틀린 것은 다르지만, **사람이 결과를 못 본다**는
#    점에서는 같다. 부르는 쪽에 기대지 않고 여기서도 막는다.
def _utf8_stdout():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


_utf8_stdout()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "data"))
    ap.add_argument("--no-denominator", action="store_true",
                    help="노출 분모 없이 점유율 그대로 (결함 주입 확인용)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    payload = build_payload(use_denominator=not a.no_denominator)
    p = os.path.join(a.out, "age_risk_table.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=True)

    mx = max(payload["table"].values())
    print(f"wrote data → {p}")
    print(f"  등급 {payload['grade']} · 노출 분모 "
          f"{'적용' if payload['use_exposure_denominator'] else '미적용'}")
    print("  대역      사고점유%  노출점유%   상대사고율  정규가중")
    acc = _shares(ACCIDENT_COUNT)
    exp = _shares({b: POP_SHARE_PCT[b] * PARTICIPATION[b] for b in BANDS})
    for b in BANDS:
        print(f"  {b:<9} {acc[b]*100:8.2f}  {exp[b]*100:9.2f}  "
              f"{payload['table'][b]:10.3f}  {payload['table'][b]/mx:8.3f}")
    print("  ⚠️ 고령층 위험을 낮게 잡는 쪽으로 틀린다 (참여율 조사 ≤79세 · "
          "빈도만 반영 · 원인 혼합)")


if __name__ == "__main__":
    main()
