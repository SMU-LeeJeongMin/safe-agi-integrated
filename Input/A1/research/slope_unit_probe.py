"""
slope_unit.py — slope_deg 컬럼의 실제 단위 판정 프로브

[문제]
trail_links.slope_deg 는 이름이 _deg 이나 값이 도(度)라는 근거가 없음.
청계산 FLINK 원본 SLOP 필드는 평균 -2.1 / 최대 103 이며, 103 은 도로
해석하면 90° 초과로 물리적 불가능함. 후보는 셋:

    DEGREE      : 값이 그대로 도
    PERCENT     : 값이 백분율 기울기 (rise/run × 100)
    DECIDEGREE  : 값이 0.1도 단위

[현재 상태]
anchor_origin = [UNRESOLVED]

더미 레코드 1건(LNK_001)으로 PERCENT 정합이 나온 바 있으나, 시드 더미의
내부 정합성은 아이나비 실물 규격의 증거가 아니므로 판정 근거로 쓰지 않는다.
확정은 반드시 payload 실물 다표본 회귀로 한다.

[판정 방법]
링크마다 양 끝 노드의 고도차와 수평거리로 실측 기울기를 구한다.

    measured_ratio = (alt_end - alt_start) / horizontal_distance_m

각 후보 단위로 기록값을 기울기(ratio)로 환산한다.

    DEGREE     -> tan(radians(v))
    PERCENT    -> v / 100
    DECIDEGREE -> tan(radians(v / 10))

환산값과 measured_ratio 의 원점 통과 회귀 기울기가 1.0 에 가장 가깝고
잔차가 최소인 후보를 채택한다. 표본 수가 충분하면(청계산 913링크) 좌표
절삭 노이즈는 상쇄된다.

[주의]
- 수평거리는 length_m(폴리라인 실연장)이 아니라 양끝 노드 직선거리를 쓴다.
  경사는 통상 기울기 정의상 수평 투영 거리를 분모로 하기 때문임. 다만
  아이나비가 length_m 을 분모로 썼을 가능성도 있어 두 방식 모두 계산해
  비교한다(denominator='straight' | 'length').
- 부호가 있는 값이므로 절댓값을 취하지 않고 부호째로 회귀한다. 방향
  규약(시작→끝 기준인지) 검증까지 겸한다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal, Sequence

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "..", "scenario_pipeline"))
from geo_engine import m_per_deg_lat, m_per_deg_lon  # noqa: E402


def planar_distance_m(lat1, lon1, lat2, lon2):
    """국소 평면 근사 거리(m). 두 점 평균 위도로 축척을 잡는다."""
    mid = 0.5 * (lat1 + lat2)
    dy = (lat2 - lat1) * float(m_per_deg_lat(mid))
    dx = (lon2 - lon1) * float(m_per_deg_lon(mid))
    return math.hypot(dx, dy)

SlopeUnit = Literal["DEGREE", "PERCENT", "DECIDEGREE"]
Denominator = Literal["straight", "length"]

CANDIDATES: tuple[SlopeUnit, ...] = ("DEGREE", "PERCENT", "DECIDEGREE")


def recorded_to_ratio(value: float, unit: SlopeUnit) -> float:
    """기록값을 무차원 기울기(rise/run)로 환산."""
    if unit == "PERCENT":
        return value / 100.0
    if unit == "DEGREE":
        return math.tan(math.radians(value))
    if unit == "DECIDEGREE":
        return math.tan(math.radians(value / 10.0))
    raise ValueError(f"알 수 없는 단위: {unit}")


def ratio_to_degrees(ratio: float) -> float:
    """무차원 기울기를 도로 변환. 단위 확정 후 파이프라인 표준 출력용."""
    return math.degrees(math.atan(ratio))


@dataclass
class LinkSample:
    """회귀 입력 1건."""

    link_id: str
    start_lat: float
    start_lon: float
    start_alt: float
    end_lat: float
    end_lon: float
    end_alt: float
    recorded_slope: float
    length_m: float | None = None

    def horizontal_m(self, denominator: Denominator) -> float:
        if denominator == "length" and self.length_m:
            return float(self.length_m)
        return planar_distance_m(
            self.start_lat, self.start_lon, self.end_lat, self.end_lon
        )

    def measured_ratio(self, denominator: Denominator) -> float | None:
        run = self.horizontal_m(denominator)
        if run <= 0.0:
            return None
        return (self.end_alt - self.start_alt) / run


@dataclass
class FitResult:
    """단위 후보 1개에 대한 적합 결과."""

    unit: SlopeUnit
    denominator: Denominator
    n: int
    slope: float          # 원점 통과 회귀 기울기 (1.0 이 이상적)
    r_squared: float
    median_abs_rel_err: float
    outlier_frac: float   # 상대오차 50% 초과 비율

    def score(self) -> float:
        """작을수록 좋음. 기울기 1.0 이탈 + 잔차 종합."""
        return abs(math.log(self.slope)) if self.slope > 0 else float("inf")


@dataclass
class ProbeReport:
    fits: list[FitResult] = field(default_factory=list)
    n_input: int = 0
    n_usable: int = 0
    n_zero_run: int = 0
    n_flat: int = 0

    def best(self) -> FitResult | None:
        valid = [f for f in self.fits if f.n > 0 and f.slope > 0]
        if not valid:
            return None
        return min(valid, key=lambda f: f.score())

    def verdict(self) -> str:
        b = self.best()
        if b is None:
            return "UNRESOLVED — 유효 표본 없음"
        # 차선 후보는 '다른 단위' 중 최선으로 잡는다. 같은 단위의 다른 분모는
        # 경쟁자가 아니라 동일 결론의 변형이므로 제외해야 함 — 포함시키면
        # PERCENT/straight 와 PERCENT/length 가 서로를 깎아 판정이 영구히
        # 불충분으로 남는다.
        others = [f for f in self.fits if f.unit != b.unit and f.slope > 0]
        margin = min((abs(math.log(f.slope)) for f in others), default=0.0)
        # 채택 후보의 기울기가 1.0 에서 15% 이내이고,
        # 차선 후보보다 배수 이상 우수해야 확정으로 본다.
        if abs(math.log(b.slope)) < math.log(1.15) and margin > math.log(2.0):
            return f"{b.unit} (denominator={b.denominator}) — CONFIRMED 후보"
        return f"{b.unit} 우세하나 판정 불충분 — PROVISIONAL 유지"


def _fit_through_origin(
    xs: Sequence[float], ys: Sequence[float]
) -> tuple[float, float]:
    """y = k·x 원점 통과 최소자승. 반환 (k, r_squared)."""
    sxx = sum(x * x for x in xs)
    if sxx == 0.0:
        return 0.0, 0.0
    k = sum(x * y for x, y in zip(xs, ys)) / sxx
    ss_res = sum((y - k * x) ** 2 for x, y in zip(xs, ys))
    y_mean = sum(ys) / len(ys)
    ss_tot = sum((y - y_mean) ** 2 for y in ys)
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return k, r2


def _median(vals: list[float]) -> float:
    if not vals:
        return float("nan")
    s = sorted(vals)
    m = len(s) // 2
    return s[m] if len(s) % 2 else 0.5 * (s[m - 1] + s[m])


def probe(
    samples: Sequence[LinkSample],
    *,
    min_run_m: float = 5.0,
    min_abs_slope: float = 1e-9,
) -> ProbeReport:
    """단위 후보별 적합을 돌려 판정 리포트를 만든다.

    min_run_m: 수평거리가 이보다 짧은 링크는 제외. 좌표 절삭 오차가
        상대적으로 커져 회귀를 오염시킴.
    min_abs_slope: 기록값이 0 에 가까운 평탄 링크는 제외. 모든 단위
        후보에서 0 으로 환산되어 판별력이 없음.
    """
    report = ProbeReport(n_input=len(samples))

    for denominator in ("straight", "length"):
        xs_by_unit: dict[SlopeUnit, list[float]] = {u: [] for u in CANDIDATES}
        ys: list[float] = []
        usable = 0
        zero_run = 0
        flat = 0

        for s in samples:
            run = s.horizontal_m(denominator)  # type: ignore[arg-type]
            if run < min_run_m:
                zero_run += 1
                continue
            if abs(s.recorded_slope) <= min_abs_slope:
                flat += 1
                continue
            measured = s.measured_ratio(denominator)  # type: ignore[arg-type]
            if measured is None:
                zero_run += 1
                continue
            ys.append(measured)
            for u in CANDIDATES:
                xs_by_unit[u].append(recorded_to_ratio(s.recorded_slope, u))
            usable += 1

        if denominator == "straight":
            report.n_usable = usable
            report.n_zero_run = zero_run
            report.n_flat = flat

        for u in CANDIDATES:
            xs = xs_by_unit[u]
            if not xs:
                report.fits.append(
                    FitResult(u, denominator, 0, 0.0, 0.0, float("nan"), 1.0)  # type: ignore[arg-type]
                )
                continue
            k, r2 = _fit_through_origin(xs, ys)
            rel = [
                abs(y - x) / abs(x) for x, y in zip(xs, ys) if abs(x) > 1e-12
            ]
            outliers = sum(1 for r in rel if r > 0.5) / len(rel) if rel else 1.0
            report.fits.append(
                FitResult(
                    unit=u,
                    denominator=denominator,  # type: ignore[arg-type]
                    n=len(xs),
                    slope=k,
                    r_squared=r2,
                    median_abs_rel_err=_median(rel),
                    outlier_frac=outliers,
                )
            )

    return report


def samples_from_payload(payload: dict) -> list[LinkSample]:
    """stg_dto2_raw.payload 에서 회귀 표본 추출.

    payload 최상위 키: links, nodes, version, gpx_file, mountain_id,
    coord_system, mountain_name (확인됨).

    하위 필드명은 실물 미확인 상태이므로 후보 이름을 순차 시도한다.
    실물 확인 후 이 부분은 고정 키로 단순화할 것.
    """
    node_index: dict[str, tuple[float, float, float]] = {}
    for n in payload.get("nodes") or []:
        nid = _first(n, "node_id", "id", "NODE_ID")
        lat = _first(n, "lat", "latitude", "NODE_Y", "y")
        lon = _first(n, "lon", "lng", "longitude", "NODE_X", "x")
        alt = _first(n, "altitude_m", "alt", "ele", "NODE_Z", "z")
        if nid is None or lat is None or lon is None:
            continue
        node_index[str(nid)] = (float(lat), float(lon), float(alt or 0.0))

    out: list[LinkSample] = []
    for l in payload.get("links") or []:
        sid = _first(l, "start_node_id", "start_node", "F_NODE", "from")
        eid = _first(l, "end_node_id", "end_node", "T_NODE", "to")
        slope = _first(l, "slope_deg", "slope", "SLOP")
        if sid is None or eid is None or slope is None:
            continue
        s = node_index.get(str(sid))
        e = node_index.get(str(eid))
        if s is None or e is None:
            continue
        out.append(
            LinkSample(
                link_id=str(_first(l, "link_id", "id", "LINK_ID") or ""),
                start_lat=s[0], start_lon=s[1], start_alt=s[2],
                end_lat=e[0], end_lon=e[1], end_alt=e[2],
                recorded_slope=float(slope),
                length_m=_maybe_float(_first(l, "length_m", "length", "LENGTH")),
            )
        )
    return out


def _first(d: dict, *keys):
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return None


def _maybe_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def format_report(report: ProbeReport) -> str:
    lines = [
        "slope_deg 단위 판정 프로브",
        f"  입력 {report.n_input} / 사용 {report.n_usable} "
        f"(짧은구간 제외 {report.n_zero_run}, 평탄 제외 {report.n_flat})",
        "",
        f"  {'단위':<11}{'분모':<10}{'n':>6}{'기울기':>10}{'R²':>8}"
        f"{'중위상대오차':>12}{'이상치비':>9}",
    ]
    for f in sorted(report.fits, key=lambda x: (x.denominator, x.unit)):
        lines.append(
            f"  {f.unit:<11}{f.denominator:<10}{f.n:>6}{f.slope:>10.4f}"
            f"{f.r_squared:>8.3f}{f.median_abs_rel_err:>12.3f}"
            f"{f.outlier_frac:>9.2f}"
        )
    lines += ["", f"  판정: {report.verdict()}"]
    return "\n".join(lines)
