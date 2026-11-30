# 배포판(Streamlit Cloud)용 학습셋 스냅샷 생성 스크립트
#
# 배경
#   정본 학습셋(Input/scenario_pipeline/out_bukhan)은 .gitignore 대상이라
#   배포판에는 올라가지 않음. 배포판은 clone 직후 정박점 파일 없이 학습셋을
#   자동 생성하므로 PC판과 수치가 달라지는 문제가 있었음 (A5 미감지 등)
#
# 동작
#   out_bukhan 의 산출물을 Dashboard/assets/trainset_bukhan 으로 복사함
#     all_sessions.csv        세션 신호 (원본 그대로 복사)
#     all_windows_w1.csv      train_ready.csv 중 window_size == 1 행만 원문 그대로 추출
#                             (대시보드는 분 단위 라벨만 읽으므로 1/3/5/10/13 창 전체가 불필요.
#                              train_ready.csv 는 100MB 를 넘어 GitHub 단일 파일 한도 초과)
#     dataset_manifest.json   스냅샷 낡음 판정용 매니페스트 (있으면 복사)
#                             core/trainset.pipeline_manifest 가 읽음
#   정박점은 화면 표시에 필요한 5종만 Dashboard/assets/anchors_bukhan 으로 복사함
#     shelter_poi.json      F1, F2 추천 쉼터 (safe_db pois 쉼터 코드 8종)
#     trailhead_poi.json    F3, F4 지도 들머리 지점
#     hazard_poi.json       A1 지도 위험 지점
#     relief_wave.json      고도 툴팁의 기복 파장 정박 문장 (좌표 없음)
#     descent_ratio.json    F3 툴팁의 하산 속도비 정박 문장 (좌표 없음)
#   사고 좌표 계열(accident_points, accident_cluster_anchor)은 복사하지 않음
#     (재배포 금지 규약 유지, 배포판 A5 지도는 반경 원 표시)
#

# 사용 (레포 루트에서)
#   python Dashboard/tools/snapshot_trainset.py
#   정본 학습셋을 다시 만든 뒤에는 이 스크립트를 다시 실행하고 스냅샷 폴더를 커밋할 것

from __future__ import annotations

import csv
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "Input" / "scenario_pipeline" / "out_bukhan"
DST_DIR = REPO_ROOT / "Dashboard" / "assets" / "trainset_bukhan"
COPY_AS_IS = ("all_sessions.csv", "dataset_manifest.json")
ANCHOR_SRC_DIR = REPO_ROOT / "Input" / "scenario_pipeline" / "data_bukhan"
ANCHOR_DST_DIR = REPO_ROOT / "Dashboard" / "assets" / "anchors_bukhan"
ANCHOR_FILES = ("shelter_poi.json", "trailhead_poi.json", "hazard_poi.json",
                "relief_wave.json", "descent_ratio.json")


def _extract_w1(src: Path, dst: Path) -> int:
    """train_ready.csv 에서 window_size == 1 행만 원문 그대로 기록. 기록 행 수 반환"""
    count = 0
    with open(src, encoding="utf-8", newline="") as fin, \
            open(dst, "w", encoding="utf-8", newline="") as fout:
        header_line = fin.readline()
        header = next(csv.reader([header_line]))
        if "window_size" not in header:
            raise SystemExit(f"window_size 컬럼 없음: {src}")
        ws_idx = header.index("window_size")
        fout.write(header_line)
        for line in fin:
            fields = next(csv.reader([line]))
            try:
                if float(fields[ws_idx]) == 1.0:
                    fout.write(line)
                    count += 1
            except (ValueError, IndexError):
                continue
    return count


def main() -> None:
    if not SRC_DIR.is_dir():
        sys.exit(f"정본 학습셋 폴더 없음: {SRC_DIR}")
    DST_DIR.mkdir(parents=True, exist_ok=True)
    for name in COPY_AS_IS:
        src = SRC_DIR / name
        if src.is_file():
            shutil.copy2(src, DST_DIR / name)
            print(f"복사: {name}")
    labels = SRC_DIR / "train_ready.csv"
    if not labels.is_file():
        labels = SRC_DIR / "all_windows_w1.csv"
    if not labels.is_file():
        sys.exit("라벨 CSV 없음 (train_ready.csv 또는 all_windows_w1.csv)")
    rows = _extract_w1(labels, DST_DIR / "all_windows_w1.csv")
    print(f"추출: all_windows_w1.csv ({rows}행, 원본 {labels.name})")
    print(f"완료: {DST_DIR}")

    # 정박점 5종 (사고 좌표 계열 제외)
    ANCHOR_DST_DIR.mkdir(parents=True, exist_ok=True)
    for name in ANCHOR_FILES:
        src = ANCHOR_SRC_DIR / name
        if src.is_file():
            shutil.copy2(src, ANCHOR_DST_DIR / name)
            print(f"정박점 복사: {name}")
        else:
            print(f"정박점 없음(건너뜀): {name}")
    print(f"완료: {ANCHOR_DST_DIR}")


if __name__ == "__main__":
    main()
