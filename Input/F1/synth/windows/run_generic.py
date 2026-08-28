import sys, os
sys.path.insert(0, os.path.dirname(os.getcwd()))
from window_features_generic import build_windows_to_csv
from scenario_spec import F1
import hashlib, os

build_windows_to_csv("../sessions/synth_sessions.csv", "window_dataset_generic.csv", specs=[F1])

def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

new = "window_dataset_generic.csv"
old = "window_dataset.csv"   # 기존 파일 경로가 다르면 여기 수정
print("생성:", new, os.path.getsize(new), "bytes")
print("new md5:", md5(new))
if os.path.exists(old):
    print("old md5:", md5(old))
    print("동일 여부:", md5(new) == md5(old))
else:
    print(f"기존 {old} 없음 — 경로 확인 후 수동 비교")

