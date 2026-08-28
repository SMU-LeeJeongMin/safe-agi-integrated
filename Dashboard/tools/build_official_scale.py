# 공식 척도 코스 난이도 산출 전처리 (국립공원공단 등급제 이식)
#
# 목적: 코스 난이도를 공단 등급제 척도(점수 1~5 연속값)에 정렬해
#       "임의 정의"가 아니라 "국가기관 공식 기준의 적용값"으로 만들기
#
# 산출 사슬 (공식 데이터 사용 지점을 명시)
#   ① 경사 기준 점수  공단 등급구분표(2018-10-01)의 계곡 및 사면부 경사도 컷
#                     8% / 12% / 25% / 32%를 DTO-2 고도 프로파일에 적용.
#                     25m 구간 점수(1~5)의 길이 가중 평균 → knps_slope_score
#   ② 교정            공단 탐방로 공간데이터와 선형 매칭된 코스(official_knps.json)의
#                     실측 점수에 ①을 최소제곱 정렬 (배율과 절편)
#   ③ 최종값          매칭 코스는 공단 실측 점수 그대로(source=official),
#                     나머지는 ②의 교정 추정치(source=estimated)
#   ④ 계단 밀도       공단 탐방로상 시설계단 CSV 좌표를 코스 50m 이내 배정한 개수/km.
#                     공원 권역만 좌표가 있어 표기용 참고 feature (난이도 미반영)
#
# 검증 실측 (2026-08-23, 매칭 53건)
#   knps_slope_score vs 공단 실측 스피어만 +0.664 (기존 hard4_frac은 +0.496)
#   교정 후 MAE 0.21점. 계단 밀도는 추가 설명력이 미미해 난이도에 넣지 않음
#
# 실행: python Dashboard/tools/build_official_scale.py [계단CSV]
#   선행: build_official_ref.py (매칭표), 참조표 assets/courses
# 산출: Dashboard/assets/courses/official_scale.json
# DB 무수정 원칙 유지. 앱은 산출 JSON만 읽음

from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
COURSE_DIR = REPO_ROOT / "Dashboard" / "assets" / "courses"
OUT_PATH = COURSE_DIR / "official_scale.json"

SAMPLE_M = 25.0   # 고도 프로파일 재표본 간격
STAIR_SNAP_M = 50.0

# 공단 등급구분표 계곡 및 사면부 경사도 컷 (%)
SLOPE_CUTS_PCT = (8.0, 12.0, 25.0, 32.0)

# 등거리 원통 투영 (계단 좌표 배정용)
LAT0 = 36.5
M_PER_DEG_LAT = 110_540.0
M_PER_DEG_LON = 111_320.0 * math.cos(math.radians(LAT0))


def slope_score(pct: float) -> int:
    """경사 %를 공단 등급구분표 1~5점으로 변환"""
    return 1 + sum(pct > cut for cut in SLOPE_CUTS_PCT)


def main() -> None:
    with open(COURSE_DIR / "courses.json", encoding="utf-8") as fh:
        course_data = json.load(fh)
    courses = course_data["courses"]
    lines = np.load(COURSE_DIR / "course_lines.npz")
    off, alt, cum = lines["off"], lines["alt"], lines["cum_m"]
    lat_all, lon_all = lines["lat"], lines["lon"]

    try:
        with open(COURSE_DIR / "official_knps.json", encoding="utf-8") as fh:
            official = json.load(fh)["courses"]
    except FileNotFoundError:
        raise SystemExit("official_knps.json이 없음. build_official_ref.py를 먼저 실행")

    # ① 경사 기준 점수 (전 코스)
    slope_scores: dict[str, float] = {}
    samples_xy: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for index, course in enumerate(courses):
        start, end = int(off[index]), int(off[index + 1])
        a, d = alt[start:end], cum[start:end]
        if len(a) < 3 or d[-1] <= 0:
            continue
        targets = np.arange(0.0, float(d[-1]), SAMPLE_M)
        alt_i = np.interp(targets, d, a)
        seg_pct = np.abs(np.diff(alt_i)) / SAMPLE_M * 100.0
        slope_scores[str(course["course_id"])] = float(
            np.mean([slope_score(p) for p in seg_pct]))
        samples_xy[str(course["course_id"])] = (
            np.interp(targets, d, lon_all[start:end]) * M_PER_DEG_LON,
            np.interp(targets, d, lat_all[start:end]) * M_PER_DEG_LAT,
        )

    # ② 교정: 매칭 코스의 공단 실측 점수에 최소제곱 정렬
    matched_ids = [cid for cid, item in official.items()
                   if item.get("matched") and cid in slope_scores]
    y = np.array([official[cid]["official_score"] for cid in matched_ids])
    x = np.array([slope_scores[cid] for cid in matched_ids])
    design = np.vstack([x, np.ones(len(x))]).T
    (gain, bias), *_ = np.linalg.lstsq(design, y, rcond=None)
    mae = float(np.mean(np.abs(design @ np.array([gain, bias]) - y)))

    # ④ 계단 밀도 (인자로 계단 CSV를 받았을 때만)
    stairs_per_km: dict[str, float] = {}
    if len(sys.argv) > 1:
        pts = []
        with open(sys.argv[1], encoding="cp949", newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader)
            idx = {name: i for i, name in enumerate(header)}
            for row in reader:
                try:
                    pts.append((float(row[idx["X좌표"]]) * M_PER_DEG_LON,
                                float(row[idx["Y좌표"]]) * M_PER_DEG_LAT))
                except (TypeError, ValueError, KeyError):
                    continue
        pts_arr = np.array(pts) if pts else np.empty((0, 2))
        for cid, (xs, ys) in samples_xy.items():
            if not len(pts_arr):
                break
            box = ((pts_arr[:, 0] > xs.min() - 500) & (pts_arr[:, 0] < xs.max() + 500) &
                   (pts_arr[:, 1] > ys.min() - 500) & (pts_arr[:, 1] < ys.max() + 500))
            count = 0
            for sx, sy in pts_arr[box]:
                if np.min((xs - sx) ** 2 + (ys - sy) ** 2) <= STAIR_SNAP_M ** 2:
                    count += 1
            stairs_per_km[cid] = round(count / (SAMPLE_M * len(xs) / 1000.0), 2)

    # ③ 최종값 합성
    results: dict[str, dict] = {}
    for cid, raw in slope_scores.items():
        item = official.get(cid) or {}
        if item.get("matched"):
            value, source = float(item["official_score"]), "official"
        else:
            value, source = float(gain * raw + bias), "estimated"
        results[cid] = {
            "scale_score": round(value, 2),
            "source": source,
            "knps_slope_score": round(raw, 3),
        }
        if cid in stairs_per_km:
            results[cid]["stairs_per_km"] = stairs_per_km[cid]

    # 표기 등급용 5분위 컷 두 벌
    #   scale_cuts  실측 + 추정 합성 점수의 5분위. 교정 MAE(0.21점)가 컷 간격보다
    #               커서 순위 기준으로는 부적합 (북한산 등급이 4,4,3,4,3으로 압축됨)
    #   slope_cuts  공단 경사 기준 원점수의 5분위. 변별력이 유지되어 순위 기준으로 권장
    #               (북한산 5,4,3,4,3. 공단 실측과 스피어만 +0.664)
    def quantile_cuts(raw_values: list[float]) -> list[float]:
        values = sorted(raw_values)

        def quantile(p: float) -> float:
            pos = p * (len(values) - 1)
            low, high = int(pos), min(int(pos) + 1, len(values) - 1)
            return values[low] + (values[high] - values[low]) * (pos - low)

        return [round(quantile(q), 4) for q in (0.2, 0.4, 0.6, 0.8)]

    scale_cuts = quantile_cuts([r["scale_score"] for r in results.values()])
    slope_cuts = quantile_cuts([r["knps_slope_score"] for r in results.values()])

    payload = {
        "meta": {
            "source": "공단 등급구분표 경사도 기준(2018-10-01) + DTO-2 고도 프로파일, "
                      "공단 탐방로 공간데이터 실측 점수(매칭 코스)",
            "calibration": {"gain": round(float(gain), 4), "bias": round(float(bias), 4),
                            "mae": round(mae, 3), "n_matched": len(matched_ids)},
            "slope_cuts_pct": list(SLOPE_CUTS_PCT),
            "scale_cuts": scale_cuts,
            "slope_cuts": slope_cuts,
            "official_count": sum(1 for r in results.values() if r["source"] == "official"),
            "estimated_count": sum(1 for r in results.values() if r["source"] == "estimated"),
            "validation": "knps_slope_score vs 공단 실측 스피어만 +0.664 (53건, 2026-08-23)",
        },
        "courses": results,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)

    print(f"코스 {len(results)}건 산출 — 공단 실측 {payload['meta']['official_count']}건, "
          f"교정 추정 {payload['meta']['estimated_count']}건")
    print(f"교정: scale = {gain:.3f} × 경사점수 + {bias:.3f} (MAE {mae:.3f}점)")
    print(f"5분위 컷: {scale_cuts}")
    print(f"저장: {OUT_PATH}")


if __name__ == "__main__":
    main()
