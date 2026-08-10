# -*- coding: utf-8 -*-
"""
scenario_synth.py — 5개 시나리오 통합 세션 합성
================================================
하나의 GPS 궤적 위에서 F1·A1·F4·A2·E1 신호를 **모두** 채운다.
아키타입이 어느 시나리오를 '발동'시킬지 정하고, 나머지 신호는 정상 baseline 을
유지한다. 덕분에 specs 를 어떻게 조합해도 같은 세션 CSV 를 쓸 수 있다.

  build_windows_to_csv(sessions.csv, out.csv, specs=(F1, A1, F4, A2, E1))

공간 신호(A1)와 지형·고도는 a1_session_synth 를 그대로 재사용한다(중복 구현 금지).

정박점 상태
  A1 : PLACEHOLDER (청계산 POI CATE_CD 재검증 대기)
  F4 : slope=DEM 대체, fitness_level=PENDING(국민체력100 확인 대기)
  A2 : PENDING (야생동물 출몰 데이터 미확보) — 구조 검증용
  E1 : PENDING×2 (낙상 실측 없음 + 앱 응답 로그 없음) — 구조 검증용
모두 out/*_meta.json 의 anchor_origin 에 기록된다.

사용:
  python scenario_synth.py --sessions 400 --out out/all_sessions.csv
"""
from __future__ import annotations
import argparse, csv, json, os, sys
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
from geo_engine import (haversine_m, slope_deg_from_track, nearest_hazard,
                        point_to_polyline_dist_m, approaching_flag_from_dist,
                        accident_density, age_risk_weight)
import a1_session_synth as A1S
import a1_params as AP
import f4_params as FP
import a2_params as AP2
import e1_params as EP

# ── 아키타입: 어느 시나리오를 발동시키는가 ────────────────
ARCHETYPES = [
    # 이름,                비율,  발동 시나리오, A1 최근접 목표거리(m)
    ("on_trail",           0.28, None,  None),
    ("viewpoint_peek",     0.15, "A1",  (34.0, 52.0)),
    ("off_trail_approach", 0.10, "A1",  (14.0, 28.0)),
    ("overload_course",    0.17, "F4",  None),
    ("wildlife_zone",      0.15, "A2",  None),
    ("fall_unresponsive",  0.15, "E1",  None),
]

# 전 시나리오 신호 (엔진이 스펙 합집합으로 골라 쓴다)
DYN = ["hr_mean_bpm", "hr_ratio_maxhr", "hr_z_personal", "spo2_min_pct",
       "steps_1min", "speed_mean_mpm",
       "dist_to_hazard_m", "off_trail_dist_m", "slope_deg", "approaching_flag",
       "accident_density",
       "remaining_dist_m", "trail_difficulty",
       "dist_to_sighting_m", "motion_anomaly",
       "impact_g", "impact_peak_g", "impact_recency_min",
       "no_motion_dur_min", "no_response_dur_min"]
CTX = ["cumulative_min", "heat_index", "accident_prior", "age_risk_weight",
       "fitness_level", "past_load",
       "sighting_recency_h", "animal_risk_grade", "hour_of_day"]
META = ["session_id", "minute_idx", "persona_name", "age", "gender", "situation",
        "active_scenario", "user_lat", "user_lon", "altitude_m", "hazard_type",
        "label_origin", "param_versions"]

ANCHORS = {
    "A1_hazard_poi": "PLACEHOLDER (청계산 POI CATE_CD 재검증 대기)",
    "A1_accident": "PLACEHOLDER (사고데이터 33,053행 좌표 로딩 대기)",
    "A1_age_risk": "PLACEHOLDER (연령대별 실족·추락 비율 유도 대기)",
    "F4_slope": "PLACEHOLDER:DEM 대체 고도장 (Copernicus DEM 연결 시 교체)",
    "F4_fitness_level": "PENDING (국민체력100 체력분포 확인 대기)",
    "F4_trail_difficulty": "PENDING (trail_links×trail_nodes×mountains 유도 대기)",
    "A2_sighting": "PENDING (야생동물 출몰 데이터 미확보 — 구조 검증용)",
    "A2_animal_grade": "PENDING (동물 위험등급 safe_db 부재 — 외부 확보 필요)",
    "E1_impact": "PENDING (낙상 실측 없음, 공개 낙상 3종 상업 라이선스 제외)",
    "E1_no_response": "PENDING (앱 응답 로그 없음 — iNavi 필수)",
}


def _session_sighting(rng, lat, lon, active):
    """
    A2 출몰 지점을 '이 세션 경로가 출몰 구역을 지나는가'로 모델링한다.
    출몰 데이터는 지점 정보이므로, 경로가 구역을 통과할 때만 근접 신호가 뜬다.
      · A2 발동  : 주행 구간 안쪽 한 지점 근처에 배치 → 통과 시 등급 상승 프로파일
      · 그 외    : R_SIGHT_OUTER 밖에 배치 → 세션 전체 prox = 0
    ⚠️ 출몰 데이터 확보 전 대체 정박점.
    """
    if active == "A2":
        t = int(rng.integers(len(lat) // 4, len(lat) * 3 // 4))
        # 경로에서 얼마나 떨어진 구역인지 스윕 → 주의/경고/위험이 골고루 나온다
        off_m = float(rng.uniform(15.0, 430.0))
        ang = rng.uniform(0, 2 * np.pi)
        slat = lat[t] + off_m * np.cos(ang) / 111_320.0
        slon = lon[t] + off_m * np.sin(ang) / (111_320.0 * np.cos(np.radians(lat[t])))
    else:
        # 경로에서 확실히 먼 곳(2~5km) — 출몰 구역 미통과
        d = float(rng.uniform(2000.0, 5000.0))
        ang = rng.uniform(0, 2 * np.pi)
        slat = lat[0] + d * np.cos(ang) / 111_320.0
        slon = lon[0] + d * np.sin(ang) / (111_320.0 * np.cos(np.radians(lat[0])))
    return np.array([slat]), np.array([slon])


def _fitness_level(rng, age, past_load):
    """
    ⚠️ PENDING 대체 유도: 국민체력100 체력분포 확인 전까지 연령 감쇠 + 개인차.
    확인 후 이 함수만 교체하면 된다(정박점 교체 지점 1곳으로 고정).
    """
    age_term = np.clip(1.05 - (age - 20) * 0.0085, 0.30, 1.0)
    return float(np.clip(age_term + rng.normal(0, 0.12) - 0.10 * past_load, 0.05, 1.0))


def build_sessions(n_sessions=400, n_min=45, out_csv="out/all_sessions.csv",
                   data_dir="data", seed=20260804):
    rng = np.random.default_rng(seed)
    ctx = A1S.load_geo_context(data_dir)
    trail_lon0 = float(ctx["trail_lon"][0])
    probs = np.array([a[1] for a in ARCHETYPES], float); probs /= probs.sum()

    cols = META + DYN + CTX
    os.makedirs(os.path.dirname(out_csv) or ".", exist_ok=True)
    counts = {a[0]: 0 for a in ARCHETYPES}
    pv = (f"{AP.A1_PARAM_VERSION}|{FP.F4_PARAM_VERSION}|"
          f"{AP2.A2_PARAM_VERSION}|{EP.E1_PARAM_VERSION}")

    with open(out_csv, "w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=cols); w.writeheader()
        for sid in range(n_sessions):
            arch = ARCHETYPES[int(rng.choice(len(ARCHETYPES), p=probs))]
            name, _, active, target_rng = arch
            counts[name] += 1
            age = int(rng.integers(20, 80))
            gender = "M" if rng.random() < 0.62 else "F"
            hour = int(rng.integers(6, 20)) if active != "A2" else \
                int(rng.choice([5, 6, 17, 18, 19, 20, 21]))

            # ── 궤적 (A1 아키타입만 이탈) ──
            lat, lon = A1S.build_track(rng, ctx, (name, 0.0, target_rng), n_min)
            alt = A1S.altitude_field(lat, lon, ctx["hz_lat"], ctx["hz_lon"], trail_lon0)

            # ── A1 공간 신호 ──
            dist, _, hztype = nearest_hazard(lat, lon, ctx["hz_lat"], ctx["hz_lon"],
                                             ctx["hz_type"])
            off = point_to_polyline_dist_m(lat, lon, ctx["trail_lat"], ctx["trail_lon"])
            slope = slope_deg_from_track(lat, lon, alt)
            appr = approaching_flag_from_dist(dist)
            dens = accident_density(lat, lon, ctx["acc_lat"], ctx["acc_lon"],
                                    radius_m=A1S.ACC_RADIUS_M,
                                    cap=A1S.ACC_DENSITY_CAP)
            agew = float(age_risk_weight(age, ctx["age_risk_table"])[0])

            # ── F4 신호 ──
            past_load = float(np.clip(rng.beta(2, 4) + (0.25 if active == "F4" else 0), 0, 1))
            fitness = _fitness_level(rng, age, past_load)
            if active == "F4":
                fitness = float(np.clip(fitness * rng.uniform(0.35, 0.60), 0.05, 1.0))
            # 잔여거리: 코스 총연장에서 진행분을 뺀다
            total = float(rng.uniform(3200, 6500)) * (1.25 if active == "F4" else 1.0)
            prog = np.concatenate([[0.0], np.cumsum(
                haversine_m(lat[:-1], lon[:-1], lat[1:], lon[1:]))])
            remaining = np.clip(total - prog, 0, None)
            base_diff = rng.uniform(0.20, 0.55)
            if active == "F4":
                base_diff = rng.uniform(0.65, 0.95)
            trail_diff = np.clip(base_diff + 0.25 * np.clip(
                (slope - FP.SLOPE_LO) / (FP.SLOPE_HI - FP.SLOPE_LO), 0, 1), 0, 1)

            # ── A2 신호 ──
            sight_lat, sight_lon = _session_sighting(rng, lat, lon, active)
            d_sight, _, _ = nearest_hazard(lat, lon, sight_lat, sight_lon)
            if active == "A2":
                recency = float(rng.uniform(1.0, 60.0))
                grade = float(rng.uniform(0.35, 1.0))
            else:
                recency = float(rng.uniform(40.0, 200.0))
                grade = float(rng.uniform(0.05, 0.45))
            motion_anom = np.abs(rng.normal(0, 0.45, n_min))
            if active == "A2":
                # 출몰 반경 근처에서 이상행동(급정지·회피) 발생
                near = np.clip(1.0 - d_sight / AP2.R_SIGHT_OUTER, 0, 1) ** 2
                motion_anom += near * rng.uniform(1.8, 3.4)

            # ── E1 신호 ──
            impact = np.zeros(n_min)
            no_motion = np.zeros(n_min)
            no_resp = np.zeros(n_min)
            n_eff = n_min          # E1 은 구조 요청 발동 직후 세션이 끝난다
            if active == "E1":
                t_fall = int(rng.integers(20, max(n_min - 8, 21)))
                impact[t_fall] = float(rng.uniform(2.8, 5.5))
                k = n_min - t_fall
                no_motion[t_fall:] = np.minimum(np.arange(k), 14.0)
                lag = int(rng.integers(1, 4))
                if t_fall + lag < n_min:
                    no_resp[t_fall + lag:] = np.minimum(
                        np.arange(n_min - t_fall - lag), 12.0)
                # E-Call(구조 요청)이 나가면 세션 종료 → 종단 상태가 데이터를 잠식하지 않음
                n_eff = min(n_min, t_fall + lag + int(EP.T3_NO_RESPONSE_MIN) + 2)
            else:
                impact += np.abs(rng.normal(0, 0.18, n_min))
                # 정상 휴식으로 인한 짧은 무움직임
                if rng.random() < 0.45:
                    t0 = int(rng.integers(5, n_min - 4))
                    no_motion[t0:t0 + int(rng.integers(1, 3))] = rng.uniform(1, 2.5)

            # 충격 래치 — 순간 g 를 유효창 동안 유지 (규칙이 아니라 신호로 지속성 표현)
            impact_peak = np.zeros(n_min)
            impact_recency = np.full(n_min, 999.0)
            hit = np.where(impact >= EP.IMPACT_G_THRESHOLD)[0]
            for h in hit:
                span = slice(h, min(n_min, h + int(EP.IMPACT_LATCH_MIN) + 1))
                impact_peak[span] = np.maximum(impact_peak[span], impact[h])
                impact_recency[span] = np.minimum(
                    impact_recency[span], np.arange(span.stop - h, dtype=float))

            # ── 생체 (접근·부하·낙상 반응 통합) ──
            hr, hr_z, maxhr = A1S.build_biometrics(rng, age, dist, off, n_min)
            if active == "F4":
                hr = np.minimum(hr + 14.0 * np.clip(trail_diff, 0, 1), maxhr * 0.98)
                hr_z = hr_z + 1.4 * np.clip(trail_diff, 0, 1)
            if active == "A2":
                hr = np.minimum(hr + 12.0 * np.clip(motion_anom / 3.0, 0, 1), maxhr * 0.98)
                hr_z = hr_z + 1.6 * np.clip(motion_anom / 3.0, 0, 1)
            if active == "E1":
                hr_z = hr_z + 3.2 * (no_motion > 0)
                hr = np.minimum(hr + 18.0 * (no_motion > 0), maxhr * 0.99)

            heat = float(rng.uniform(18, 34))
            spo2 = np.clip(98.0 - 2.4 * np.clip(hr_z / 6.0, 0, 1)
                           + rng.normal(0, 0.6, n_min), 86, 100)
            if active == "F4":
                spo2 = np.clip(spo2 - rng.uniform(1.5, 4.5), 84, 100)
            speed = np.concatenate([[0.0], haversine_m(lat[:-1], lon[:-1],
                                                       lat[1:], lon[1:])])
            speed = np.where(no_motion > 0, 0.0, speed)
            steps = np.clip(speed * rng.uniform(1.5, 1.9) + rng.normal(0, 6, n_min), 0, None)
            acc_prior = float(np.clip(dens.mean() * 1.2, 0, 1))

            for t in range(n_eff):
                w.writerow({
                    "session_id": sid, "minute_idx": t,
                    "persona_name": f"s_{sid:04d}", "age": age, "gender": gender,
                    "situation": name, "active_scenario": (active or "none"),
                    "user_lat": round(float(lat[t]), 7),
                    "user_lon": round(float(lon[t]), 7),
                    "altitude_m": round(float(alt[t]), 2),
                    "hazard_type": (hztype[t] if hztype is not None else ""),
                    "label_origin": "SCENARIO_VIRTUAL", "param_versions": pv,
                    "hr_mean_bpm": round(float(hr[t]), 2),
                    "hr_ratio_maxhr": round(float(min(hr[t] / maxhr, 1.2)), 4),
                    "hr_z_personal": round(float(hr_z[t]), 4),
                    "spo2_min_pct": round(float(spo2[t]), 2),
                    "steps_1min": round(float(steps[t]), 1),
                    "speed_mean_mpm": round(float(speed[t]), 2),
                    "dist_to_hazard_m": round(float(dist[t]), 2),
                    "off_trail_dist_m": round(float(off[t]), 2),
                    "slope_deg": round(float(slope[t]), 3),
                    "approaching_flag": float(appr[t]),
                    "accident_density": round(float(dens[t]), 4),
                    "remaining_dist_m": round(float(remaining[t]), 1),
                    "trail_difficulty": round(float(trail_diff[t]), 4),
                    "dist_to_sighting_m": round(float(d_sight[t]), 2),
                    "motion_anomaly": round(float(motion_anom[t]), 4),
                    "impact_g": round(float(impact[t]), 4),
                    "impact_peak_g": round(float(impact_peak[t]), 4),
                    "impact_recency_min": round(float(impact_recency[t]), 2),
                    "no_motion_dur_min": round(float(no_motion[t]), 2),
                    "no_response_dur_min": round(float(no_resp[t]), 2),
                    "cumulative_min": t,
                    "heat_index": round(heat, 2),
                    "accident_prior": round(acc_prior, 4),
                    "age_risk_weight": round(agew, 4),
                    "fitness_level": round(fitness, 4),
                    "past_load": round(past_load, 4),
                    "sighting_recency_h": round(recency, 2),
                    "animal_risk_grade": round(grade, 4),
                    "hour_of_day": hour,
                })

    meta = {"n_sessions": n_sessions, "n_min": n_min, "seed": seed,
            "archetype_counts": counts, "param_versions": pv,
            "a1_profile": AP.A1_PROFILE,
            "label_origin": "SCENARIO_VIRTUAL", "anchor_origin": ANCHORS,
            "ready_for_training": ["F1", "A1", "F4"],
            "structural_only": ["A2", "E1"]}
    json.dump(meta, open(os.path.splitext(out_csv)[0] + "_meta.json", "w",
                         encoding="utf-8"), ensure_ascii=False, indent=2)
    return out_csv, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", type=int, default=400)
    ap.add_argument("--minutes", type=int, default=45)
    ap.add_argument("--out", default="out/all_sessions.csv")
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--seed", type=int, default=20260804)
    a = ap.parse_args()
    path, meta = build_sessions(a.sessions, a.minutes, a.out, a.data_dir, a.seed)
    print(f"wrote {path}")
    print(f"  archetypes: {meta['archetype_counts']}")
    print(f"  학습 가능: {meta['ready_for_training']} / 구조 검증만: {meta['structural_only']}")


if __name__ == "__main__":
    main()
