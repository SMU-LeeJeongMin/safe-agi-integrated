"""실행 환경 대조 스크립트 (지도 렌더 차이 원인 추적용)

지도가 PC에 따라 다르게 그려질 때, 코드가 아니라 실행 환경이 다른 것이
원인인 경우가 대부분임. 두 PC에서 이 스크립트를 돌려 출력을 나란히 비교할 것

    python Dashboard/tools/env_check.py

핵심 확인 사항
  streamlit  지도를 실제로 그리는 deck.gl 번들은 pydeck이 아니라 streamlit
             프론트엔드에 들어 있음. 같은 JSON을 넘겨도 streamlit 버전이
             다르면 sizeMaxPixels, radiusMaxPixels 같은 크기 제한 속성의
             처리가 달라져 마커가 미터 단위로 확대되어 보일 수 있음
  pillow     panel_kit._triangle_icon이 PNG 마커를 만들 때 import함.
             requirements.txt에 선언되어 있지 않아 없는 환경이 생길 수 있고,
             없으면 지도 전체가 st.map 폴백으로 떨어짐
  pydeck     레이어 JSON 생성기. 버전이 낮으면 일부 속성명 변환이 빠짐
"""

from __future__ import annotations

import importlib
import platform
import sys

# (모듈명, 표시명, 필요 최소 버전 안내)
TARGETS = [
    ("streamlit", "streamlit", "1.45.1 기준으로 검증함"),
    ("pydeck", "pydeck", "0.9.3 기준으로 검증함"),
    ("PIL", "pillow", "마커 PNG 생성에 필요. 없으면 지도가 폴백으로 떨어짐"),
    ("pandas", "pandas", "2.3.3 기준으로 검증함"),
    ("plotly", "plotly", "6.9.0 기준으로 검증함"),
    ("shapefile", "pyshp", "등산로망 shp 읽기"),
    ("sklearn", "scikit-learn", "accident_cluster.py 앵커 생성에만 필요"),
    ("sqlalchemy", "sqlalchemy", "safe_db 연결"),
    ("psycopg2", "psycopg2", "safe_db 연결"),
    ("dotenv", "python-dotenv", "safe_db 접속 정보(.env) 로드. 없으면 실시간 모드 연결 실패"),
]


def _version(module_name: str) -> str:
    """모듈 버전 문자열 또는 미설치 표시"""
    try:
        module = importlib.import_module(module_name)
    except Exception as exc:  # ImportError 외에 로딩 실패도 포함
        return f"미설치 ({type(exc).__name__})"
    for attr in ("__version__", "VERSION", "version"):
        value = getattr(module, attr, None)
        if isinstance(value, str):
            return value
    return "설치됨 (버전 표기 없음)"


def _marker_probe() -> str:
    """지도 마커 아이콘 생성이 이 환경에서 되는지 확인"""
    try:
        from PIL import Image, ImageDraw
    except Exception as exc:
        return f"실패 — pillow 없음 ({type(exc).__name__}). 지도가 st.map 폴백으로 떨어짐"
    try:
        canvas = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        ImageDraw.Draw(canvas).polygon([(16, 3), (30, 29), (2, 29)], fill=(46, 107, 53, 235))
        return "정상 — PNG 세모 마커 생성 가능"
    except Exception as exc:
        return f"실패 — {type(exc).__name__}: {exc}"


def _pydeck_probe() -> str:
    """크기 제한 속성이 레이어 JSON에 실제로 실리는지 확인"""
    try:
        import pydeck as pdk
    except Exception as exc:
        return f"실패 — pydeck 없음 ({type(exc).__name__})"
    try:
        layer = pdk.Layer(
            "ScatterplotLayer",
            data=[{"lon": 127.0, "lat": 37.5, "size": 75}],
            get_position="[lon, lat]",
            get_radius="size",
            radius_units="meters",
            radius_min_pixels=6,
            radius_max_pixels=16,
        )
        spec = layer.to_json() if hasattr(layer, "to_json") else {}
        text = str(spec)
        missing = [k for k in ("radiusUnits", "radiusMinPixels", "radiusMaxPixels") if k not in text]
        if missing:
            return "이상 — 레이어 JSON에 " + ", ".join(missing) + " 누락. 마커가 미터 단위로 확대될 수 있음"
        return "정상 — radiusUnits, radiusMinPixels, radiusMaxPixels 모두 전달됨"
    except Exception as exc:
        return f"실패 — {type(exc).__name__}: {exc}"


def main() -> None:
    print("=" * 62)
    print("실행 환경 대조")
    print("=" * 62)
    print(f"python      {sys.version.split()[0]}")
    print(f"platform    {platform.platform()}")
    print(f"executable  {sys.executable}")
    print("-" * 62)
    for module_name, label, note in TARGETS:
        print(f"{label:<14} {_version(module_name):<28} {note}")
    print("-" * 62)
    print(f"마커 생성    {_marker_probe()}")
    print(f"레이어 JSON  {_pydeck_probe()}")
    print("=" * 62)
    print("두 PC 출력에서 값이 다른 줄만 보면 됨")


if __name__ == "__main__":
    main()
