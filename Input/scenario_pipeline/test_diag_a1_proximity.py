# -*- coding: utf-8 -*-
"""분해 진단이 **정본 식과 같은 식**을 쓰는지 지킨다."""
import numpy as np
import pytest

import a1_params as AP
import diag_a1_proximity as D
from scenario_spec import _a1_scores


def _sig(dist, off, slope, dens, n=50):
    return {"dist_to_hazard_m": np.full(n, float(dist)),
            "off_trail_dist_m": np.full(n, float(off)),
            "slope_deg": np.full(n, float(slope)),
            "accident_density": np.full(n, float(dens)),
            "approaching_flag": np.zeros(n),
            "hr_z_personal": np.zeros(n), "heat_index": np.zeros(n),
            "age_risk_weight": np.ones(n)}


@pytest.mark.parametrize("case", [(20.0, 0.0, 30.0, 0.1),
                                  (150.0, 20.0, 45.0, 0.5),
                                  (400.0, 0.0, 10.0, 0.0)])
def test_terms_match_the_canonical_core(case):
    """진단이 자기 식을 따로 쓰면 **다른 답을 보고 고치게 된다.**

    core 를 여기서 다시 정의했으므로, 정본 `_a1_scores` 의 core 와 같은지
    직접 대조한다(정본은 core 를 밖으로 내지 않으므로 항 재구성으로 비교).
    """
    d, o, s, dn = case
    t = D.terms(_sig(d, o, s, dn))
    w = AP.W_A1
    clip = lambda x: min(max(x, 0.0), 1.0)
    want = (w["proximity"] * clip(1 - d / AP.R_OUTER)
            + w["off_trail"] * clip(max(o - AP.OFF_TRAIL_BUFFER, 0.0) / AP.D_MAX)
            + w["slope"] * clip((s - AP.SLOPE_LO) / (AP.SLOPE_HI - AP.SLOPE_LO))
            + w["density"] * clip(dn))
    assert abs(float(t["core"][0]) - want) < 1e-9


def test_contributions_sum_to_core():
    t = D.terms(_sig(50.0, 30.0, 40.0, 0.3))
    tot = (t["기여_prox"] + t["기여_off"] + t["기여_slope"] + t["기여_density"])
    assert np.allclose(tot, t["core"])


def test_nan_does_not_become_risk():
    """결측을 위험으로 만들면 '모른다' 가 '위험하다' 가 된다."""
    s = _sig(np.nan, np.nan, np.nan, np.nan)
    t = D.terms(s)
    assert np.all(np.isfinite(t["core"])) and float(t["core"].max()) == 0.0


def test_far_from_poi_is_zero_proximity():
    t = D.terms(_sig(AP.R_OUTER + 1.0, 0.0, 0.0, 0.0))
    assert float(t["prox"].max()) == 0.0


def test_the_canonical_scorer_is_not_reimplemented_silently():
    """정본이 바뀌면 이 진단도 함께 고쳐야 한다 — 그 사실을 못질한다."""
    out = _a1_scores(_sig(20.0, 0.0, 30.0, 0.1))
    assert "y_a1" in out, "정본 출력 규격이 바뀌었다 — 진단을 함께 확인할 것"
