"""
실 safe_db read 어댑터 (Phase 2 신규)
=====================================
기존 biometric.py(삼성헬스 zip 입력) → 실 DB read 입력으로 교체.

2층 구조 유지:
  [DB read] → (이 모듈: db_adapter) → [표준 중간형식] → (build_features) → [20컬럼]

표준 중간형식(build_from_series 입력 규격, 삼성헬스 어댑터와 동일):
  hr_series   : [(datetime, hr_bpm)]
  spo2_series : [(datetime, spo2_pct)]
  step_series : [(datetime, steps)]
  gps_series  : [(datetime, lat, lon, alt)]   # alt는 None
  session_meta: dict (uuid, age_group, gender, hr_rest 실측, t_end 등)

Phase 1 발견 → Phase 2 반영 사항
- interval == 시점 데이터: HR/SpO2/step 모두 start_time == end_time.
  구간가중 평균 대신 시점값으로 취급(resample_1min이 시점값 단순평균 처리).
- SpO2 0건 세션 정상: spo2_series=[] → spo2_min_pct=null → grade='미측정'.
- hiking_sessions.end_time null 가능: cumulative_min은 activity 마지막 ts로 계산.
- GPS 속도 컬럼 없음: activity_samples.gps_lat/lon → build_features가 haversine/분 계산.
- users.age_group/gender null 정상: PERSONA 상수 fallback.
- session_biometric_summary.hr_rest 있으면 개인 baseline 실측 우선.
- ts는 timestamp without time zone: naive 그대로 반환. 해석은 resample.to_utc 단일 지점에서
  하며 **원천은 UTC로 확정**됐다(시 분포 역판정). 롤백은 SAFE_TS_TZ=kst.

매핑표 (Phase 1 확정):
  DTO-1 개념        실 테이블                        컬럼
  ----------------  -------------------------------  -----------------------------
  uuid/세션          hiking_sessions                  session_id
  heart_rates       heart_rate_intervals             start_time, value_bpm
  blood_oxygens     spo2_intervals                   start_time, value_pct
  steps             step_intervals                   start_time, value_steps
  samples.gps       activity_samples                 ts, gps_lat, gps_lon
  x_profile         users                            age_group, gender
  개인 baseline      session_biometric_summary        hr_rest, hr_mean, hr_max
  세션 시간          hiking_sessions                  start_time, end_time
"""
from datetime import datetime, timedelta
from sqlalchemy import create_engine, text
from features.baseline_reference import get_baseline


def _as_dt(v):
    """
    ts / start_time 컬럼을 datetime으로 정규화.
    실 DB(psycopg2)는 timestamp without time zone → datetime 반환하지만,
    드라이버/문자열 저장 경우를 대비해 방어적으로 파싱. tz 정보는 부여하지 않음
    (naive 유지 — 해석은 resample.to_utc 단일 지점. 원천 UTC 확정, 롤백 SAFE_TS_TZ=kst).
    """
    if v is None or isinstance(v, datetime):
        return v
    s = str(v).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s[:26] if "." in s else s[:19], fmt)
        except ValueError:
            continue
    return None


# ── 세션 길이 상한 (2026-08-23 db_probe3 발견) ────────────────────────────
# 🔴 실측에 **7.9일짜리 세션**이 있다.
#     917b927c…  심박 12,946건  2026-08-12 04:10 → 2026-08-20 02:07  span 11,397분
#
# 원인: hiking_sessions.end_time 이 실세션 전량 null 이라 아래 '마지막 ts' 폴백이
#       **상시 경로**인데, 그 폴백은 신호가 끊긴 뒤 며칠 지나 다시 들어와도
#       하나의 세션으로 묶는다. 세션 경계가 데이터에 없다.
#
# 그대로 두면: cumulative_min = 11,397 → rest_due_90min 이 126회 발동하고,
#             hr_overload_5min·누적 축이 전부 무의미해진다. F1 판정이 붕괴한다.
#
# 처리 원칙 — **버리지 않고 자른다.**
#   세션 앞부분은 정상적인 산행일 가능성이 높다. 통째로 버리면 귀한 실측이 사라지고,
#   통째로 쓰면 판정이 깨진다. 그래서 **시작 시각부터 상한까지만** 취하고
#   잘라냈다는 사실을 meta 에 남긴다(조용한 절단 금지).
#
# 상한 근거: 국내 당일 산행의 현실적 상한. 종주·백패킹은 이 파이프라인의 대상이
#   아니며(F3 는 '당일 일몰 전 하산'을 전제한다), 실측 세션의 span 분포도
#   34.5분 ~ 356.8분(5.9시간)이 정상 대역이고 11,397분이 유일한 이상치였다.
#   ⚠️ 이 값은 [PROJECT_DERIVED] 다. 종주 세션을 다루게 되면 재검토 대상.
SESSION_MAX_MIN = 720.0        # 12시간
SESSION_MIN_MIN = 5.0          # 이보다 짧으면 1분 격자가 의미 없다


def _truncate_series(series, t_end, key=lambda x: x[0]):
    """t_end 이후 표본을 잘라낸다. 시간순 정렬 전제."""
    if t_end is None:
        return series
    return [x for x in series if key(x) is not None and key(x) <= t_end]


def apply_session_span_policy(hr, spo2, step, gps, meta):
    """세션 길이 상한을 적용하고 결과를 meta 에 기록한다.

    meta["span_policy"] 로 무슨 일이 있었는지 남긴다 — 조용히 자르면
    '왜 이 세션만 짧지?' 를 나중에 추적할 수 없다.
    """
    t0, t1 = meta.get("start_time"), meta.get("end_time")
    if t0 is None or t1 is None:
        meta["span_policy"] = {"action": "none", "reason": "시각 미확정"}
        return hr, spo2, step, gps, meta

    span = (t1 - t0).total_seconds() / 60.0
    meta["span_min_raw"] = round(span, 1)

    if span > SESSION_MAX_MIN:
        cut = t0 + timedelta(minutes=SESSION_MAX_MIN)
        n_before = (len(hr), len(spo2), len(step), len(gps))
        hr = _truncate_series(hr, cut)
        spo2 = _truncate_series(spo2, cut)
        step = _truncate_series(step, cut)
        gps = _truncate_series(gps, cut)
        meta["end_time"] = cut
        meta["span_policy"] = {
            "action": "truncated",
            "reason": f"span {span:.0f}분 > 상한 {SESSION_MAX_MIN:.0f}분",
            "cut_at": str(cut),
            "dropped": {"hr": n_before[0] - len(hr), "spo2": n_before[1] - len(spo2),
                        "step": n_before[2] - len(step), "gps": n_before[3] - len(gps)},
            "note": "end_time null → '마지막 ts' 폴백이 여러 날을 한 세션으로 묶은 사례",
        }
    elif span < SESSION_MIN_MIN:
        meta["span_policy"] = {
            "action": "too_short",
            "reason": f"span {span:.1f}분 < 하한 {SESSION_MIN_MIN:.0f}분",
            "note": "1분 격자가 의미 없다. 호출부가 건너뛸지 판단한다(여기서 버리지 않는다).",
        }
    else:
        meta["span_policy"] = {"action": "ok", "span_min": round(span, 1)}
    return hr, spo2, step, gps, meta


# ── 접속 (read-only 전용). 접속정보는 .env(환경변수)에서 로드. ──────────────
# 필요한 키: SAFE_DB_HOST / PORT / NAME / USER / PASSWORD (.env.example 참고)
# read-only 보장: SELECT만 발행하며, 세션을 default_transaction_read_only로 강제.
def make_engine(url=None, *, host=None, port=None,
                db=None, user=None, pw=None):
    # 접속정보는 코드에 하드코딩하지 않고 .env(환경변수)에서 읽는다.
    # (GitHub 노출 방지. .env는 .gitignore로 커밋 차단)
    import os
    from dotenv import load_dotenv
    load_dotenv()  # 프로젝트 루트의 .env 로드

    host = host or os.environ.get("SAFE_DB_HOST")
    port = port or os.environ.get("SAFE_DB_PORT", "5432")
    db   = db   or os.environ.get("SAFE_DB_NAME", "safe_db")
    user = user or os.environ.get("SAFE_DB_USER")
    pw   = pw   or os.environ.get("SAFE_DB_PASSWORD")

    if url is None:
        if not all([host, user, pw]):
            raise RuntimeError(
                "DB 접속정보 없음. 프로젝트 루트에 .env를 만들고 "
                "SAFE_DB_HOST/USER/PASSWORD를 설정하세요 (.env.example 참고).")
        url = f"postgresql+psycopg2://{user}:{pw}@{host}:{port}/{db}"

    # 라이브 무변경 방어: 커넥션마다 read-only 트랜잭션 강제
    eng = create_engine(url, connect_args={"options": "-c default_transaction_read_only=on"})
    return eng


# ── 세션 신호 read ───────────────────────────────────────────────────────
def load_session(engine, session_id):
    """
    session_id 하나의 모든 신호를 표준 중간형식으로 반환.
    반환: (hr_series, spo2_series, step_series, gps_series, session_meta)
    """
    with engine.connect() as conn:
        meta = _load_meta(conn, session_id)
        hr = _load_hr(conn, session_id)
        spo2 = _load_spo2(conn, session_id)
        step = _load_step(conn, session_id)
        gps = _load_gps(conn, session_id)
        # end_time이 null이면 activity 마지막 ts로 세션 종료 시각 확정
        # ⚠️ 실세션은 end_time 이 전량 null 이라 이 폴백이 상시 경로다.
        #    폴백은 며칠 끊겼다 재개된 신호도 한 세션으로 묶으므로
        #    바로 아래 상한 정책을 반드시 통과시킨다.
        if meta.get("end_time") is None and gps:
            meta["end_time"] = gps[-1][0]
            meta["end_time_source"] = "fallback:gps_last_ts"
        elif meta.get("end_time") is None and hr:
            meta["end_time"] = hr[-1][0]
            meta["end_time_source"] = "fallback:hr_last_ts"
        else:
            meta["end_time_source"] = "hiking_sessions.end_time"
    hr, spo2, step, gps, meta = apply_session_span_policy(hr, spo2, step, gps, meta)
    return hr, spo2, step, gps, meta


def _load_meta(conn, sid):
    row = conn.execute(text("""
        SELECT s.session_id, s.user_id, s.start_time, s.end_time,
               u.age_group, u.gender,
               b.hr_rest, b.hr_mean, b.hr_max, b.spo2_mean, b.steps_total
        FROM hiking_sessions s
        LEFT JOIN users u ON u.user_id = s.user_id
        LEFT JOIN session_biometric_summary b ON b.session_id = s.session_id
        WHERE s.session_id = :sid
    """), {"sid": sid}).mappings().first()
    if row is None:
        raise ValueError(f"세션 없음: {sid}")
    d = dict(row)
    d["start_time"] = _as_dt(d.get("start_time"))
    d["end_time"] = _as_dt(d.get("end_time"))
    return d


def _load_hr(conn, sid):
    """heart_rate_intervals → [(ts, bpm)]. 시점값(start==end) 취급."""
    rows = conn.execute(text("""
        SELECT start_time, value_bpm FROM heart_rate_intervals
        WHERE session_id = :sid AND value_bpm > 0
        ORDER BY start_time
    """), {"sid": sid}).all()
    return [(_as_dt(r[0]), float(r[1])) for r in rows]


def _load_spo2(conn, sid):
    """spo2_intervals → [(ts, pct)]. 0건이면 [] (정상 케이스)."""
    rows = conn.execute(text("""
        SELECT start_time, value_pct FROM spo2_intervals
        WHERE session_id = :sid AND value_pct > 0
        ORDER BY start_time
    """), {"sid": sid}).all()
    return [(_as_dt(r[0]), float(r[1])) for r in rows]


def _load_step(conn, sid):
    """step_intervals → [(분버킷 ts, 그 분의 걸음)].

    🔴 **구간 길이가 한 규격이 아니다** (2026-08-23 실측):

        구간 60초   13,209건 · 걸음 p50  52 · max   161   → 분당 걸음
        구간 ~600초    443건 · 걸음 p50 990 · max 1,777   → 10분치 합계

    종전 구현은 `start_time` 만 반환했고 상류가 1분 버킷에 **합산**했다.
    그러면 600초치 990걸음이 **한 분에 통째로** 들어간다. 실측에서
    `steps_1min` 최대 **3,990**(분당 3,990걸음 = 초당 66걸음, 물리적 불가)이
    나온 원인이 이것이다. 누적값이어서가 아니라 **구간 길이를 무시**해서다.

    → 구간을 **걸친 분들에 안분(按分)** 한다. 600초·990걸음이면 10개 분에
      99걸음씩. 겹치는 시간 비율로 나누므로 총합이 보존된다.

    ⚠️ 안분은 '그 10분 동안 고르게 걸었다'는 가정이다. 원천이 10분 합계만
      주므로 그 안의 분포는 복원할 수 없다 — 균등이 최소가정이다.
    """
    rows = conn.execute(text("""
        SELECT start_time, end_time, value_steps FROM step_intervals
        WHERE session_id = :sid AND value_steps IS NOT NULL
        ORDER BY start_time
    """), {"sid": sid}).all()
    return distribute_step_intervals(
        [(_as_dt(r[0]), _as_dt(r[1]), float(r[2])) for r in rows])


def distribute_step_intervals(rows, max_span_min=120.0):
    """[(start, end, steps)] → [(분버킷, 그 분의 걸음)]. 겹친 시간 비율로 안분.

    분리해 둔 이유: DB 없이 검증할 수 있어야 한다(test_step_interval).

    max_span_min: 이보다 긴 구간은 안분하지 않고 **버린다**. 세션 경계가
      깨진 기록(며칠짜리 구간)이 전 구간에 걸음을 퍼뜨리는 것을 막는다.
    """
    from collections import defaultdict
    out = defaultdict(float)
    for st, en, steps in rows:
        if st is None or steps is None or steps <= 0:
            continue
        if en is None or en <= st:
            out[st.replace(second=0, microsecond=0)] += steps      # 시점값
            continue
        span = (en - st).total_seconds()
        if span > max_span_min * 60.0:
            continue                                               # 비정상 구간 제외
        cur = st
        while cur < en:
            bucket = cur.replace(second=0, microsecond=0)
            nxt = min(bucket + timedelta(minutes=1), en)
            out[bucket] += steps * ((nxt - cur).total_seconds() / span)
            cur = nxt
    return [(k, round(v, 2)) for k, v in sorted(out.items())]


def _load_gps(conn, sid):
    """
    activity_samples → [(ts, lat, lon, None)].
    속도 컬럼 없음 → build_features의 gps_speed_1min이 haversine/분으로 산출.
    gps_lat/lon null 샘플은 제외(가속도만 있고 위치 없는 실내/터널 구간).
    """
    rows = conn.execute(text("""
        SELECT ts, gps_lat, gps_lon FROM activity_samples
        WHERE session_id = :sid AND gps_lat IS NOT NULL AND gps_lon IS NOT NULL
        ORDER BY ts
    """), {"sid": sid}).all()
    return [(_as_dt(r[0]), float(r[1]), float(r[2]), None) for r in rows]


def resolve_baseline(session_meta, persona=None):
    """
    개인 baseline 결정:
      1) session_biometric_summary.hr_rest 실측 있으면 우선 사용
      2) 없으면 get_baseline(age_band, gender)로 국건영 연령대별 기준
         (프로필 null이면 성인 전체통계 fallback)
    반환: dict(resting_hr, hr_std, max_hr, is_fallback, source)
    """
    age = session_meta.get("age_group")
    gender = session_meta.get("gender")
    ref = get_baseline(age, gender)

    hr_rest = session_meta.get("hr_rest")
    if hr_rest is not None and hr_rest > 0:
        return {
            "resting_hr": float(hr_rest), "hr_std": ref["resting_std"],
            "max_hr": ref["max_hr"], "is_fallback": ref["is_fallback"],
            "source": "session_biometric_summary.hr_rest(실측)",
        }
    return {
        "resting_hr": ref["resting_hr"], "hr_std": ref["resting_std"],
        "max_hr": ref["max_hr"], "is_fallback": ref["is_fallback"],
        "source": ref["resting_source"],
    }


def resolve_profile(session_meta, persona=None):
    """age_group/gender를 null 그대로 반환 (PERSONA 대체 안 함)."""
    return session_meta.get("age_group"), session_meta.get("gender")
