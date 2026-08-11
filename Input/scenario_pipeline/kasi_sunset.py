# -*- coding: utf-8 -*-
"""
kasi_sunset.py — 일몰·시민박명 정박점 공급자 (F3)
==================================================
F3 의 정박점은 한국천문연구원(KASI) 출몰시각정보 API 다. 이 파일은 **정박점 교체
지점을 1곳으로 고정**하기 위한 공급자(provider) 계층이다.

  PlaceholderSunsetProvider  현재 활성. 대표값 범위 추첨(합성 데이터용).
  KasiSunsetProvider         API 연결 시 활성. 키만 넣으면 교체 완료.

세션 synth 는 provider.dark_eff_clock_min(...) 하나만 호출하므로, 전환 시
scenario_synth.py 를 수정하지 않는다.

────────────────────────────────────────────────────────────
API 정보 (조사분)
  출처   : 한국천문연구원 / 공공데이터포털
           https://www.data.go.kr/data/15012688/openapi.do
  엔드포인트: apis.data.go.kr/B090041/openapi/service/RiseSetInfoService
             · getLCRiseSetInfo  (경위도 기준)  ← F3 가 쓸 것
             · getAreaRiseSetInfo (지역명 기준)
  파라미터 : serviceKey, locdate(YYYYMMDD), longitude, latitude, dnYn
  형식     : REST / XML   트래픽: 개발계정 일 10,000건   라이선스: 제한 없음

⚠️ 응답 필드명은 **미검증**이다. 실제 응답 1건을 받기 전까지 FIELD_MAP 을 사실로
   취급하지 말 것. verify_response() 에 XML 을 넣으면 기대 필드 유무를 즉시
   알려주므로, 키 발급 후 그 결과로 FIELD_MAP 을 확정한다.

시각 정의 (f3_params 참조)
  min_to_sunset = (시민박명 종료 − 지형차폐보정) − 현재시각
  일몰 직후 바로 암흑이 아니므로 sunset 이 아니라 **시민박명 종료**를 쓴다.
  천문학적 출몰시각은 지형 차폐를 반영하지 않으므로 보정을 뺀다.
"""
from __future__ import annotations
import json
import os
import xml.etree.ElementTree as ET

KASI_BASE = ("http://apis.data.go.kr/B090041/openapi/service/"
             "RiseSetInfoService/getLCRiseSetInfo")

# ⚠️ [미검증] 실제 응답 1건으로 확정할 것. 값 형식은 "HHMM" 문자열로 관측되며
#    공백이 섞여 오는 사례가 보고돼 있어 strip 후 파싱한다.
FIELD_MAP = {
    "sunset": "sunset",          # 일몰
    "twilight_end": "civile",    # 시민박명 저녁(종료)  ← 가장 불확실한 항목
    "sunrise": "sunrise",
    "twilight_begin": "civilm",  # 시민박명 아침(시작)
    "locdate": "locdate",
}
FIELD_MAP_STATUS = "UNVERIFIED (실제 응답 1건 대조 전)"


# ══════════════════════════════════════════════════════════
#  파싱
# ══════════════════════════════════════════════════════════
def parse_hhmm(v):
    """'1932' 또는 ' 1932 ' → 자정 기준 분(1172.0). 빈값/결측은 None."""
    if v is None:
        return None
    t = str(v).strip().replace(":", "")
    if not t or not t.isdigit() or len(t) not in (3, 4):
        return None
    t = t.zfill(4)
    return float(int(t[:2]) * 60 + int(t[2:]))


def parse_riseset_xml(xml_text):
    """KASI XML → {sunset, twilight_end, ...} (자정 기준 분). 필드 없으면 키 부재."""
    root = ET.fromstring(xml_text)
    item = root.find(".//item")
    if item is None:
        raise ValueError("KASI 응답에 <item> 없음 — 키·파라미터 확인 필요\n"
                         f"{xml_text[:400]}")
    out = {}
    for logical, tag in FIELD_MAP.items():
        el = item.find(tag)
        if el is None:
            continue
        out[logical] = (el.text if logical == "locdate"
                        else parse_hhmm(el.text))
    return out


def verify_response(xml_text):
    """
    실제 응답으로 FIELD_MAP 을 검증한다. 키 발급 직후 1회 실행할 것.
    반환: (ok, 리포트 문자열)
    """
    root = ET.fromstring(xml_text)
    item = root.find(".//item")
    if item is None:
        return False, "<item> 없음 — 인증키/파라미터 오류 가능"
    present = {el.tag: (el.text or "").strip() for el in item}
    lines = [f"응답 필드 {len(present)}종: {', '.join(sorted(present))}", ""]
    ok = True
    for logical, tag in FIELD_MAP.items():
        if tag in present:
            lines.append(f"  o {logical:<14} ← {tag} = {present[tag]!r}")
        else:
            ok = False
            cand = [t for t in present if logical[:4] in t or t[:4] in logical]
            lines.append(f"  x {logical:<14} ← {tag} 없음"
                         + (f"  (후보: {', '.join(cand)})" if cand else ""))
    lines.append("")
    lines.append("→ 전부 o 이면 FIELD_MAP_STATUS 를 'VERIFIED'로 바꾸고 날짜를 적을 것."
                 if ok else
                 "→ x 항목의 실제 태그명으로 FIELD_MAP 을 수정할 것.")
    return ok, "\n".join(lines)


# ══════════════════════════════════════════════════════════
#  공급자
# ══════════════════════════════════════════════════════════
class SunsetProvider:
    """세션 synth 가 보는 유일한 인터페이스."""

    anchor_origin = "UNDEFINED"

    def sunset_clock_min(self, rng, lat, lon, date=None):
        raise NotImplementedError

    def twilight_end_clock_min(self, rng, lat, lon, date=None):
        raise NotImplementedError

    def dark_eff_clock_min(self, rng, lat, lon, date=None):
        """실효 암전 시각(자정 기준 분) = 시민박명 종료 − 지형차폐보정."""
        import f3_params as F3P
        return (self.twilight_end_clock_min(rng, lat, lon, date)
                - F3P.terrain_shade_min(lat, lon))


class PlaceholderSunsetProvider(SunsetProvider):
    """
    ⚠️ PLACEHOLDER. 계절 테이블이 아니라 대표값 범위 추첨이다.
    KASI 연결 전까지의 합성 데이터용. rng 소비량을 KasiSunsetProvider 와
    다르게 두지 않기 위해 추첨은 sunset 1회로만 한다.
    """

    anchor_origin = ("PLACEHOLDER (KASI 미연결 — 수도권 하절기~초가을 대표 범위 추첨, "
                     "시민박명 종료는 일몰+상수 근사)")

    def sunset_clock_min(self, rng, lat, lon, date=None):
        import f3_params as F3P
        return float(rng.uniform(*F3P.SUNSET_CLOCK_MIN_RANGE))

    def twilight_end_clock_min(self, rng, lat, lon, date=None):
        import f3_params as F3P
        return self.sunset_clock_min(rng, lat, lon, date) + F3P.CIVIL_TWILIGHT_MIN


class KasiSunsetProvider(SunsetProvider):
    """
    KASI API 기반. 좌표·날짜별 실값을 쓰고 결과를 캐시한다(일 10,000건 제한).
    service_key 미지정 시 환경변수 KASI_SERVICE_KEY 를 읽는다.

    ⚠️ 활성화 전 verify_response() 로 FIELD_MAP 을 확정해야 한다.
    """

    anchor_origin = "MEASURED:KASI getLCRiseSetInfo"

    def __init__(self, service_key=None, cache_path="data/kasi_cache.json",
                 grid_deg=0.05):
        self.key = service_key or os.environ.get("KASI_SERVICE_KEY")
        self.cache_path = cache_path
        self.grid_deg = grid_deg      # 좌표 격자화 — 캐시 적중률 확보
        self._cache = {}
        if cache_path and os.path.exists(cache_path):
            self._cache = json.load(open(cache_path, encoding="utf-8"))

    def _cache_key(self, lat, lon, date):
        g = self.grid_deg
        return f"{date}|{round(float(lat) / g) * g:.3f}|{round(float(lon) / g) * g:.3f}"

    def _fetch(self, lat, lon, date):
        if not self.key:
            raise RuntimeError(
                "KASI service_key 없음 — 환경변수 KASI_SERVICE_KEY 를 설정하거나 "
                "PlaceholderSunsetProvider 를 쓰십시오.")
        from urllib.parse import urlencode
        from urllib.request import urlopen
        q = urlencode({"serviceKey": self.key, "locdate": date,
                       "longitude": f"{float(lon):.5f}",
                       "latitude": f"{float(lat):.5f}", "dnYn": "Y"})
        with urlopen(f"{KASI_BASE}?{q}", timeout=10) as r:
            return parse_riseset_xml(r.read().decode("utf-8"))

    def _get(self, lat, lon, date):
        if date is None:
            raise ValueError("KasiSunsetProvider 는 date(YYYYMMDD)가 필요합니다.")
        k = self._cache_key(lat, lon, date)
        if k not in self._cache:
            self._cache[k] = self._fetch(lat, lon, date)
            if self.cache_path:
                os.makedirs(os.path.dirname(self.cache_path) or ".", exist_ok=True)
                json.dump(self._cache, open(self.cache_path, "w", encoding="utf-8"),
                          ensure_ascii=False, indent=1)
        return self._cache[k]

    def sunset_clock_min(self, rng, lat, lon, date=None):
        return float(self._get(lat, lon, date)["sunset"])

    def twilight_end_clock_min(self, rng, lat, lon, date=None):
        d = self._get(lat, lon, date)
        te = d.get("twilight_end")
        if te is None:
            # 필드 부재 시 조용히 일몰로 대체하지 않는다 — F3 판정이 보수적으로 기운다
            raise KeyError(
                "KASI 응답에 시민박명 종료 필드가 없음. FIELD_MAP['twilight_end'] "
                f"(현재 {FIELD_MAP['twilight_end']!r}) 를 verify_response() 로 확정할 것.")
        return float(te)


# 현재 활성 공급자 — **정박점 교체 지점**
ACTIVE_PROVIDER = PlaceholderSunsetProvider()


# ══════════════════════════════════════════════════════════
#  오프라인 자기검사 (네트워크 없이 파서 회귀 확인)
# ══════════════════════════════════════════════════════════
# ⚠️ 이 픽스처는 **조사한 필드명으로 구성한 가상 응답**이다. 실응답이 아니므로
#    "파서가 동작한다"만 증명하고 "필드명이 맞다"는 증명하지 않는다.
FIXTURE_XML = """<response><body><items><item>
<locdate>20260811</locdate><location>서울특별시</location>
<longitude>127.0</longitude><latitude>37.5</latitude>
<sunrise>0546</sunrise><suntransit>1231</suntransit><sunset> 1917 </sunset>
<civilm>0518</civilm><civile>1945</civile>
<moonrise>2103</moonrise><moonset>0812</moonset>
</item></items></body></response>"""


def _selftest():
    d = parse_riseset_xml(FIXTURE_XML)
    assert d["sunset"] == 19 * 60 + 17, d
    assert d["twilight_end"] == 19 * 60 + 45, d
    assert d["twilight_end"] - d["sunset"] == 28
    assert parse_hhmm(" 0546 ") == 346
    assert parse_hhmm("") is None and parse_hhmm(None) is None
    ok, rep = verify_response(FIXTURE_XML)
    print(rep)
    print(f"\nFIELD_MAP 상태: {FIELD_MAP_STATUS}")
    print(f"픽스처 시민박명−일몰 = {d['twilight_end'] - d['sunset']:.0f}분 "
          f"(f3_params.CIVIL_TWILIGHT_MIN 근사값의 타당성 참고)")
    assert ok
    print("\n[PASS] 파서·검증기 오프라인 자기검사 통과 (필드명은 여전히 미검증)")


if __name__ == "__main__":
    _selftest()
