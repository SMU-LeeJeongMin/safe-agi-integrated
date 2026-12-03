"""쉼터 정박점이 어느 경로(db / json)로 읽히는지 확인 (SELECT 전용, 수정 없음)

대시보드가 쓰는 함수를 그대로 호출한다.
    쉼터        core.trainset._shelter_anchor        DB 우선, 실패하면 shelter_poi.json
    위험, 들머리  scenarios.scenario_kit._geo_anchors  JSON 유지

사용 (레포 루트에서)
    python DB_connect/shelter_check.py              # 쉼터가 db 경로여야 정상
    python DB_connect/shelter_check.py --offline    # DB 접속을 막고 json 대체를 확인

--offline 은 이 실행에서만 접속 주소를 닫힌 포트(127.0.0.1:1)로 바꾼다.
.env 파일은 고치지 않는다.

종료 코드: 0 = 기대한 결과, 2 = 기대와 다름
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (REPO_ROOT, REPO_ROOT / "Dashboard"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def main() -> int:
    parser = argparse.ArgumentParser(description="쉼터 정박점 읽기 경로 확인 (SELECT 전용)")
    parser.add_argument("--offline", action="store_true", help="DB 접속을 막고 json 대체를 확인")
    args = parser.parse_args()
    if args.offline:
        # load_dotenv 는 이미 있는 환경변수를 덮지 않으므로 이 값이 유지됨
        os.environ["SAFE_DB_HOST"] = "127.0.0.1"
        os.environ["SAFE_DB_PORT"] = "1"

    # streamlit 실행 환경 밖이라는 경고를 숨김 (anchor 로그는 남김)
    import streamlit  # noqa: F401
    for name in list(logging.root.manager.loggerDict):
        if name.startswith("streamlit"):
            logging.getLogger(name).disabled = True

    from core import trainset
    from scenarios import scenario_kit

    shelter = trainset._shelter_anchor()
    source = "db" if shelter.get("dir") == "db" else "json"
    hazard = scenario_kit._geo_anchors("hazard")
    trailhead = scenario_kit._geo_anchors("trailhead")

    def read(name: str):
        path = trainset.anchor_file(name)
        if path is None:
            return None, "(없음)"
        with open(path, encoding="utf-8") as handle:
            return json.load(handle), str(path.relative_to(REPO_ROOT))

    shelter_json, shelter_path = read("shelter_poi.json")
    _, hazard_path = read("hazard_poi.json")
    trail_json, trail_path = read("trailhead_poi.json")
    summits = len((trail_json or {}).get("summits", []))
    points = shelter.get("points", [])
    same = bool(shelter_json) and points == shelter_json["points"]

    print("=" * 62)
    print("정박점 읽기 경로" + ("  (--offline: DB 접속 차단)" if args.offline else ""))
    print("=" * 62)
    print(f"  쉼터       경로={source:<5} {len(points):>4}점   JSON 과 값 일치: {'예' if same else '아니오'}")
    print(f"             대체 파일 {shelter_path}")
    print(f"  위험 지점  경로=json  {len(hazard):>4}점   {hazard_path}")
    print(f"  들머리     경로=json  {len(trailhead):>4}점   {trail_path}")
    print(f"  정상       경로=json  {summits:>4}점   (화면에서 안 씀)")

    expected = "json" if args.offline else "db"
    ok = (source == expected and len(points) == 545 and len(hazard) == 55
          and len(trailhead) == 26 and summits == 19)
    print("=" * 62)
    print(f"판정: {'정상' if ok else '확인 필요'} (쉼터 기대 경로 {expected}, 545 / 55 / 26 / 19)")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
