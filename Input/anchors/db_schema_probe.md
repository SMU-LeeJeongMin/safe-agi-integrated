# safe_db 스키마 조사 (schema=public)

- 서버: `PostgreSQL 18.6 (Ubuntu 18.6-0ubuntu0.26.04.1) on x86_64-pc-linux-gnu, compiled `
- 테이블 24개
- 필터: (전체)

## 테이블 요약

| 테이블 | 행수 | 컬럼수 |
|---|---:|---:|
| `accident_history` | 0 | 6 |
| `activity_samples` | 2199614 | 10 |
| `biometric_batches` | 30421 | 9 |
| `emergency_triggers` | 1436 | 10 |
| `environment_logs` | 0 | 9 |
| `heart_rate_intervals` | 93886 | 7 |
| `hiking_sessions` | 47337 | 18 |
| `inference_alerts` | 0 | 13 |
| `inference_results` | 0 | 19 |
| `mountains` | 123 | 6 |
| `pois` | 16000 | 8 |
| `reference_distributions` | 190 | 21 |
| `result_jobs` | 2 | 21 |
| `session_biometric_summary` | 444 | 8 |
| `session_events` | 1 | 7 |
| `session_feedback` | 2 | 6 |
| `session_gps_tracks` | 89829743 | 6 |
| `spo2_intervals` | 62 | 7 |
| `step_intervals` | 69446 | 7 |
| `stg_dto2_raw` | 120 | 3 |
| `stg_poi_raw` | 15998 | 10 |
| `trail_links` | 1 | 12 |
| `trail_nodes` | 2 | 6 |
| `users` | 69813 | 11 |

## `accident_history`  (0행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `accident_id` | integer |  | 0 |  |
| `mountain_id` | character varying |  | 0 |  |
| `accident_type` | character varying |  | 0 |  |
| `occurrence_date` | timestamp without time zone |  | 0 |  |
| `location_lat` | double precision |  | 0 |  |
| `location_lng` | double precision |  | 0 |  |

## `activity_samples`  (2199614행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `sample_id` | bigint | 0.0% | 20000 |  |
| `batch_id` | bigint | 0.0% | 393 |  |
| `session_id` | character varying | 0.0% | 2 | 48314027da385ee06fc97a3c9c602539, 4a8dc37f6c3e9e702dbf6bbd32bcc435, cabad2c5d5fc4b565e5485a3a5b7e4ce, sess_20260401_001 |
| `ts` | timestamp without time zone | 0.0% | 18382 |  |
| `acc_x` | double precision | 0.0% | 8120 |  |
| `acc_y` | double precision | 0.0% | 19245 |  |
| `acc_z` | double precision | 0.0% | 19946 |  |
| `gps_lat` | double precision | 0.0% | 1545 |  |
| `gps_lon` | double precision | 0.0% | 837 |  |
| `env` | character varying | 0.0% | 2 | real |

## `biometric_batches`  (30421행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `batch_id` | bigint | 0.0% | 20000 |  |
| `session_id` | character varying | 0.0% | 524 |  |
| `batch_seq` | integer | 100.0% | 0 |  |
| `channel` | character varying | 0.0% | 2 | emergency, normal |
| `batch_start` | timestamp without time zone | 4.9% | 18245 |  |
| `batch_end` | timestamp without time zone | 4.9% | 18434 |  |
| `raw_payload` | json |  |  |  |
| `received_at` | timestamp without time zone | 0.0% | 20000 |  |
| `env` | character varying | 0.0% | 3 | dev, real, unknown |

## `emergency_triggers`  (1436행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `trigger_id` | bigint | 0.0% | 1436 |  |
| `session_id` | character varying | 0.0% | 105 |  |
| `trigger_type` | character varying | 0.0% | 3 | T-1, T-2, T-3 |
| `trigger_ts` | timestamp without time zone | 0.0% | 1434 |  |
| `trigger_value` | double precision | 0.0% | 225 |  |
| `gps_lat` | double precision | 0.0% | 308 |  |
| `gps_lon` | double precision | 0.0% | 313 |  |
| `raw_payload` | json |  |  |  |
| `received_at` | timestamp without time zone | 0.0% | 1436 |  |
| `env` | character varying | 0.0% | 2 | dev, unknown |

## `environment_logs`  (0행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `env_id` | bigint |  | 0 |  |
| `session_id` | character varying |  | 0 |  |
| `recorded_at` | timestamp without time zone |  | 0 |  |
| `temperature` | double precision |  | 0 |  |
| `humidity` | double precision |  | 0 |  |
| `cellular_signal` | integer |  | 0 |  |
| `precipitation_mm` | double precision |  | 0 |  |
| `lightning_detected` | boolean |  | 0 |  |
| `env` | character varying |  | 0 |  |

## `heart_rate_intervals`  (93886행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `interval_id` | bigint | 0.0% | 20000 |  |
| `batch_id` | bigint | 0.0% | 226 |  |
| `session_id` | character varying | 0.0% | 39 | 02773fe160b48dca6600b564c7d75db2, 0660ddfd25a1cb805ed28db23a0c038d, 12a88399726055211da8cc0eebc10701, 12f6709e25ab487b9a9b1c7faa968c49, 19f0ee4e41aa373e48de7b9280a9ad3a, 21c6ca89146ea8b15e07e006b7d63338, 3415a4be27b0cf4c87980caea918632d, 343292809f42996c8c86af7b7fe4740a, 3cf97170ca2364e8d3d2a8091538edbf, 41fb1beeabf6de5fc578e9012bec129b, 45b04cb210e73cfbfe844004e7682c40, 46989273b666a0114104b996861f1b29 … |
| `start_time` | timestamp without time zone | 0.0% | 19297 |  |
| `end_time` | timestamp without time zone | 0.0% | 19296 |  |
| `value_bpm` | integer | 0.2% | 140 |  |
| `env` | character varying | 0.0% | 3 | dev, real, unknown |

## `hiking_sessions`  (47337행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `session_id` | character varying | 0.0% | 19965 |  |
| `user_id` | character varying | 0.0% | 2268 |  |
| `mountain_id` | character varying | 34.8% | 4 | 1788, 1961, MNTN_001, null |
| `start_time` | timestamp without time zone | 0.0% | 19723 |  |
| `end_time` | timestamp without time zone | 2.1% | 19218 |  |
| `start_lat` | double precision | 100.0% | 0 |  |
| `start_lng` | double precision | 100.0% | 0 |  |
| `total_distance_m` | integer | 2.1% | 10427 |  |
| `total_ascent_m` | integer | 32.7% | 1195 |  |
| `selected_course_id` | character varying | 69.4% | 24 | COURSE_003, TR00000007, TR00000013, TR00000014, TR00000015, TR00000016, TR00000017, TR00000021, TR00000023, TR00000024, TR00000031, TR00000032 … |
| `completed` | boolean | 0.0% | 2 | false, true |
| `stamp_acquired` | boolean | 0.0% | 2 | false, true |
| `source` | character varying | 0.0% | 2 | history, realtime |
| `raw_payload` | json |  |  |  |
| `created_at` | timestamp without time zone | 0.0% | 20000 |  |
| `env` | character varying | 0.0% | 3 | dev, real, unknown |
| `category` | integer | 4.7% | 2 | 1, 2 |
| `exercise_type` | integer | 35.1% | 3 | 20, 21, 22 |

## `inference_alerts`  (0행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `alert_id` | bigint |  | 0 |  |
| `result_id` | bigint |  | 0 |  |
| `session_id` | character varying |  | 0 |  |
| `alert_type` | character varying |  | 0 |  |
| `alert_level` | integer |  | 0 |  |
| `title` | character varying |  | 0 |  |
| `message` | character varying |  | 0 |  |
| `location_lat` | double precision |  | 0 |  |
| `location_lon` | double precision |  | 0 |  |
| `location_poi_id` | integer |  | 0 |  |
| `detour_available` | boolean |  | 0 |  |
| `created_at` | timestamp without time zone |  | 0 |  |
| `env` | character varying |  | 0 |  |

## `inference_results`  (0행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `result_id` | bigint |  | 0 |  |
| `session_id` | character varying |  | 0 |  |
| `uuid` | character varying |  | 0 | [생략: 개인정보 후보 컬럼] |
| `ts` | timestamp without time zone |  | 0 |  |
| `user_lat` | double precision |  | 0 |  |
| `user_lon` | double precision |  | 0 |  |
| `e1_biometric` | double precision |  | 0 |  |
| `e2_combined` | double precision |  | 0 |  |
| `risk_representative` | double precision |  | 0 |  |
| `fatigue_state` | character varying |  | 0 |  |
| `fatigue_confidence` | double precision |  | 0 |  |
| `nearest_shelter` | json |  |  |  |
| `descent_required` | boolean |  | 0 | [생략: 개인정보 후보 컬럼] |
| `descent_reason` | character varying |  | 0 | [생략: 개인정보 후보 컬럼] |
| `remaining_daylight_min` | integer |  | 0 |  |
| `course_recommendation` | json |  |  |  |
| `raw_payload` | json |  |  |  |
| `created_at` | timestamp without time zone |  | 0 |  |
| `env` | character varying |  | 0 |  |

## `mountains`  (123행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `mountain_id` | character varying | 0.0% | 123 |  |
| `mountain_name` | character varying | 0.0% | 120 | [생략: 개인정보 후보 컬럼] |
| `data_version` | character varying | 0.8% | 3 | 2026.04, 2026.08, string |
| `coord_system` | character varying | 0.0% | 1 | WGS84 |
| `gpx_file` | character varying | 2.4% | 120 | [생략: 개인정보 후보 컬럼] |
| `updated_at` | timestamp without time zone | 0.0% | 4 | 2026-06-10 10:21:50.396134, 2026-07-22 06:03:59.819868, 2026-07-29 00:28:35.718386, 2026-08-13 01:33:18.07332 |

## `pois`  (16000행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `poi_id` | integer | 0.0% | 16000 |  |
| `mountain_id` | character varying | 0.0% | 121 |  |
| `poi_name` | character varying | 0.0% | 4625 | [생략: 개인정보 후보 컬럼] |
| `cate_cd` | character varying | 0.0% | 32 | 100000, 100100, 100200, 100300, 100400, 200000, 200200, 300000, 300100, 300200, 300300, 300700 … |
| `lat` | double precision | 0.0% | 15472 |  |
| `lon` | double precision | 0.0% | 14878 |  |
| `altitude_m` | double precision | 0.0% | 1422 |  |
| `description` | character varying | 77.6% | 2152 | [생략: 개인정보 후보 컬럼] |

## `reference_distributions`  (190행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `dist_id` | bigint | 0.0% | 190 |  |
| `dataset` | character varying | 0.0% | 4 | KNHANES, Non-EEG, PAMAP2, WristPPG |
| `variable` | character varying | 0.0% | 14 | heart_rate, heart_rate_interp, HE_BMI, HE_dbp, HE_DM_HbA1c, HE_HCHOL, HE_HP, HE_ht, HE_mPLS, HE_sbp, HE_TG, HE_wc … |
| `condition_key` | character varying | 0.0% | 4 | [생략: 개인정보 후보 컬럼] |
| `condition_value` | character varying | 0.0% | 25 | 10s|F, 10s|M, 20s|F, 20s|M, 30s|F, 30s|M, 40s|F, 40s|M, 50s|F, 50s|M, 60s|F, 60s|M … |
| `n` | integer | 0.0% | 149 |  |
| `mean` | double precision | 0.0% | 187 |  |
| `std` | double precision | 25.3% | 135 |  |
| `min` | double precision | 25.3% | 110 |  |
| `p05` | double precision | 25.3% | 117 |  |
| `p25` | double precision | 25.3% | 113 |  |
| `p50` | double precision | 25.3% | 114 |  |
| `p75` | double precision | 25.3% | 117 |  |
| `p95` | double precision | 25.3% | 129 |  |
| `max` | double precision | 25.3% | 125 |  |
| `missing_rate` | double precision | 100.0% | 0 |  |
| `unit` | character varying | 0.0% | 8 | %, bpm, cm, kg, kg/m2, mg/dL, mmHg, prevalence |
| `layer` | character varying | 0.0% | 2 | MEASURED_SENSOR, SURVEY |
| `license` | character varying | 0.0% | 4 | KNHANES(공식공개), Non-EEG(ODC-By 1.0), PAMAP2(CC BY 4.0), WristPPG(ODC-By 1.0) |
| `source_file` | character varying | 0.0% | 4 | [생략: 개인정보 후보 컬럼] |
| `imported_at` | timestamp without time zone | 0.0% | 4 | 2026-08-03 20:33:22.683322, 2026-08-03 20:33:22.717634, 2026-08-03 20:33:22.728618, 2026-08-03 20:33:22.739558 |

## `result_jobs`  (2행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `job_id` | bigint | 0.0% | 2 | 1, 2 |
| `env` | character varying | 0.0% | 1 | dev |
| `session_id` | character varying | 0.0% | 1 | sess_test_001 |
| `user_id` | character varying | 0.0% | 1 | 999001 |
| `batch_id` | bigint | 0.0% | 2 | 7554, 7555 |
| `channel` | character varying | 0.0% | 2 | emergency, normal |
| `priority` | integer | 0.0% | 2 | 0, 10 |
| `loc_lat` | double precision | 0.0% | 2 | 37.5665, 37.567 |
| `loc_lon` | double precision | 0.0% | 2 | 126.978, 126.9785 |
| `inference_status` | character varying | 0.0% | 1 | done |
| `inference_error` | text | 100.0% | 0 |  |
| `inferred_at` | timestamp without time zone | 0.0% | 2 | 2026-07-28 03:56:08.366147, 2026-07-28 03:56:58.417597 |
| `result_payload` | json |  |  |  |
| `send_status` | character varying | 0.0% | 1 | sent |
| `send_http_status` | integer | 0.0% | 1 | 200 |
| `send_error` | text | 100.0% | 0 |  |
| `sent_at` | timestamp without time zone | 0.0% | 2 | 2026-07-28 03:56:08.636245, 2026-07-28 03:56:58.449708 |
| `attempts` | integer | 0.0% | 1 | 0 |
| `next_retry_at` | timestamp without time zone | 100.0% | 0 |  |
| `created_at` | timestamp without time zone | 0.0% | 2 | 2026-07-28 03:56:08.348533, 2026-07-28 03:56:58.400332 |
| `updated_at` | timestamp without time zone | 0.0% | 2 | 2026-07-28 03:56:08.63625, 2026-07-28 03:56:58.449712 |

## `session_biometric_summary`  (444행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `summary_id` | bigint | 0.0% | 444 |  |
| `session_id` | character varying | 0.0% | 444 |  |
| `hr_mean` | integer | 0.0% | 90 |  |
| `hr_max` | integer | 0.0% | 102 |  |
| `hr_rest` | integer | 99.8% | 1 | 68 |
| `spo2_mean` | integer | 98.2% | 3 | 96, 97, 98 |
| `steps_total` | integer | 0.0% | 432 |  |
| `env` | character varying | 0.0% | 3 | dev, real, unknown |

## `session_events`  (1행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `event_id` | bigint | 0.0% | 1 | 1 |
| `session_id` | character varying | 0.0% | 1 | sess_hist_001 |
| `ts` | timestamp without time zone | 0.0% | 1 | 2026-01-01 10:15:00 |
| `event_type` | character varying | 0.0% | 1 | rest |
| `poi_id` | integer | 0.0% | 1 | 10001 |
| `duration_min` | integer | 0.0% | 1 | 12 |
| `env` | character varying | 0.0% | 1 | unknown |

## `session_feedback`  (2행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `feedback_id` | bigint | 0.0% | 2 | 1, 2 |
| `session_id` | character varying | 0.0% | 2 | sess_20260101_001, sess_hist_001 |
| `difficulty_rating` | integer | 50.0% | 1 | 3 |
| `satisfaction` | integer | 50.0% | 1 | 4 |
| `fatigue_level` | integer | 50.0% | 1 | 3 |
| `env` | character varying | 0.0% | 2 | dev, unknown |

## `session_gps_tracks`  (89829743행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `track_id` | bigint | 0.0% | 20000 |  |
| `session_id` | character varying | 0.0% | 19 | 07f57b6b987a458f82a707a7a735e6d1, 2a1e26573988416ab04c762e1eaf5a94, 4b49839807b4460a880552971df0cfce, 5acdb28a727d42b8b59a9ec15b251d48, 5b891d1970854365a19309571f1ef80b, 72e66a30a2ce4d2d8dc463d8dd58d65f, 74602a040a8140f187a79d0393d6f1b0, 757c992c08a34c9590f396adf3318ac2, 9587de74abdc4f58b0f4b8a2944e1800, abf7499c844149b58918acd6818d1a60, d8c0dd0034ef455e924fee2d250be4a8, f42ff113a7104839a6f066fa00349768 |
| `ts` | timestamp without time zone | 0.0% | 8546 |  |
| `lat` | double precision | 0.0% | 16020 |  |
| `lon` | double precision | 0.0% | 12185 |  |
| `env` | character varying | 0.0% | 1 | dev |

## `spo2_intervals`  (62행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `interval_id` | bigint | 0.0% | 62 |  |
| `batch_id` | bigint | 0.0% | 62 |  |
| `session_id` | character varying | 0.0% | 17 | 02773fe160b48dca6600b564c7d75db2, 12f6709e25ab487b9a9b1c7faa968c49, 21c6ca89146ea8b15e07e006b7d63338, 34952772ac9fc013e2ccdd4ab7c9761a, 625bb0c6533ab6e3d8b0d725ae97f27c, 848ada1798ada9804015039cfea7c923, 84a35fe4d271ce50904d200bec06efa9, 8ac53de5657c1dd0e1db551f4797936a, 956966ee95dc5f50db62bf674fbaaab6, 97d67527cd4562da24c276c5e571cfc1, 9918985c3c54941999c0f96d0603cbfa, a0c370a6b98b5a46a5dcce9071d4ad59 … |
| `start_time` | timestamp without time zone | 0.0% | 51 |  |
| `end_time` | timestamp without time zone | 0.0% | 51 |  |
| `value_pct` | integer | 0.0% | 19 | 100, 70, 71, 72, 75, 82, 85, 88, 89, 90, 91, 92 … |
| `env` | character varying | 0.0% | 2 | dev, unknown |

## `step_intervals`  (69446행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `interval_id` | bigint | 0.0% | 20000 |  |
| `batch_id` | bigint | 0.0% | 3803 |  |
| `session_id` | character varying | 0.0% | 111 |  |
| `start_time` | timestamp without time zone | 0.0% | 15079 |  |
| `end_time` | timestamp without time zone | 0.0% | 16499 |  |
| `value_steps` | integer | 0.0% | 481 |  |
| `env` | character varying | 0.0% | 3 | dev, real, unknown |

## `stg_dto2_raw`  (120행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `file_name` | text | 0.0% | 120 | [생략: 개인정보 후보 컬럼] |
| `loaded_at` | timestamp without time zone | 0.0% | 1 | 2026-08-13 01:14:15.365085 |
| `payload` | jsonb | 0.0% | 120 |  |

## `stg_poi_raw`  (15998행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `src_file` | text | 0.0% | 119 | [생략: 개인정보 후보 컬럼] |
| `poi_id` | text | 0.0% | 15998 |  |
| `poi_nm` | text | 0.0% | 4623 |  |
| `cate_cd` | text | 0.0% | 31 | 100000, 100100, 100200, 100300, 100400, 200000, 200200, 300000, 300100, 300200, 300300, 300700 … |
| `xcrd` | text | 0.0% | 14876 |  |
| `ycrd` | text | 0.0% | 15470 |  |
| `mntn_nm` | text | 0.0% | 117 |  |
| `tour_id` | text | 0.0% | 119 |  |
| `elev` | text | 0.0% | 1421 |  |
| `descr` | text | 77.6% | 2150 | [생략: 개인정보 후보 컬럼] |

## `trail_links`  (1행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `link_id` | character varying | 0.0% | 1 | LNK_001 |
| `mountain_id` | character varying | 0.0% | 1 | MNTN_001 |
| `start_node_id` | character varying | 0.0% | 1 | ND_001 |
| `end_node_id` | character varying | 0.0% | 1 | ND_002 |
| `length_m` | double precision | 0.0% | 1 | 85.3 |
| `slope_deg` | double precision | 0.0% | 1 | 12.4 |
| `course_type` | character varying | 0.0% | 1 | 1 |
| `popular` | character varying | 0.0% | 1 | 30 |
| `legal` | character varying | 0.0% | 1 | 1 |
| `surface` | character varying | 0.0% | 1 | 2 |
| `difficulty` | integer | 0.0% | 1 | 2 |
| `geometry` | json |  |  |  |

## `trail_nodes`  (2행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `node_id` | character varying | 0.0% | 2 | ND_001, ND_002 |
| `mountain_id` | character varying | 0.0% | 1 | MNTN_001 |
| `lat` | double precision | 0.0% | 2 | 37.441, 37.4415 |
| `lon` | double precision | 0.0% | 2 | 127.056, 127.0565 |
| `altitude_m` | double precision | 0.0% | 2 | 312, 320 |
| `node_type` | character varying | 0.0% | 1 | 1 |

## `users`  (69813행)

| 컬럼 | 타입 | 널률 | 고유 | 값 |
|---|---|---:|---:|---|
| `user_id` | character varying | 0.0% | 20000 |  |
| `age_group` | character varying | 100.0% | 2 | 20s, 50s |
| `gender` | character varying | 0.2% | 4 | F, M, male, U |
| `hiking_experience_years` | integer | 0.0% | 3 | 0, 3, 5 |
| `fitness_level` | integer | 0.0% | 4 | 0, 1, 2, 3 |
| `chronic_conditions` | json |  |  |  |
| `total_sessions` | integer | 0.0% | 77 |  |
| `preferred_difficulty` | integer | 100.0% | 4 | 1, 2, 4, 5 |
| `created_at` | timestamp without time zone | 0.0% | 19999 |  |
| `updated_at` | timestamp without time zone | 0.0% | 19999 |  |
| `env` | character varying | 0.0% | 3 | dev, real, unknown |
