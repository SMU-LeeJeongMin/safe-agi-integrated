# DB에 있는 것 / DB에 없는 것 — 전달 방법 (2026-08-23)

앞서 요청한 7건 중 **DB에서 나오는 건 3건뿐**입니다. 나머지 4건은 외부 조달이라
DB를 아무리 뒤져도 안 나옵니다. 먼저 이 구분부터.

## DB에서 나오는 것 (3건)

| # | 항목 | 근거 테이블(추정) | 푸는 것 |
|---|---|---|---|
| 7 | 등산로 난이도·경사 | `trail_links` × `trail_nodes` × `mountains` | F4 `trail_difficulty`·`slope` |
| 3 | 낙상 충격 임계 | `activity_samples` 가속도 컬럼 | E1 `E1_impact` |
| 6 | 연령대별 사고 비율 | `users.age_group` + 사고/구조 테이블(있다면) | A1·A5 `age_risk` |

`db_adapter.py:164`에 "가속도만 있고 위치 없는 실내/터널 구간"이라 적혀 있어
`activity_samples`에 가속도 컬럼이 **있는 것으로 보입니다.** 확인이 필요합니다.

`A2_sighting`은 DB에 출몰 테이블이 없는 것으로 이미 확인됐습니다
(`adapters/wildlife.py` 도입부) → 공공데이터포털.

## DB에 없는 것 (4건 — 외부 조달)

| # | 항목 | 조달처 |
|---|---|---|
| 1 | 북한산 POI `poi_1787.*` | 청계산 `poi_1961.shp`와 같은 출처 (shapefile) |
| 2 | 야생동물 출몰 좌표 | 공공데이터포털 — ASF 발생현황 · 야생동물구조센터 · 로드킬 (활용신청 불필요) |
| 4 | 극한기상 + 낙뢰 | 기상청 ASOS / ERA5 (Open-Meteo Archive) |
| 5 | 일몰·시민박명 | KASI 천문연구원 API 키 |

#2는 `extract_anchor.py --source wildlife` 어댑터가 **이미 만들어져 있습니다.**
파일 3개만 받아 오면 바로 돌아갑니다.

---

# 그래서 어떻게 전달하면 되나

**파일을 손으로 뽑아 보내지 마세요.** 컬럼명을 제가 추측해서 쿼리를 쓰면
반드시 틀립니다(공공데이터에서 이미 두 번 겪었습니다 — `poi_1961.dbf`의
`XCRD`가 위도였던 건이 그 예). 순서는 **조사 먼저, 추출 나중**입니다.

## 1단계 — 스키마 조사만 (지금 해줄 것)

원천 데이터도, 개인정보도 담기지 않습니다. 테이블·컬럼·타입·널률·행수만 나옵니다.

### 방법 A — Python (권장)

```bash
# 프로젝트 루트에 .env 가 있는 상태에서
cd Input/anchors
python db_probe.py
```

산출물 2개를 그대로 보내주세요:

- `db_schema_probe.json`
- `db_schema_probe.md`

### 방법 B — Python이 안 되면 SQL만 (pgAdmin / DBeaver / psql)

```bash
psql -h <host> -U <user> -d safe_db -f db_probe.sql --csv -o db_schema_probe.csv
```

pgAdmin·DBeaver면 `db_probe.sql` 내용을 붙여 실행 → 결과 그리드 CSV 내보내기.
`db_schema_probe.csv` 한 개만 보내주시면 됩니다.

## 2단계 — 추출 (조사 결과 보고 제가 씀)

스키마가 확정되면 항목별 추출 스크립트를 `Input/anchors/adapters/`에
`wildlife`·`weather`와 같은 규격으로 붙입니다. 그때는 실행 한 줄이고,
산출물은 `*_anchor.json` + `dist_summary_*.csv` 형태로 규격이 이미 정해져 있습니다.

---

## 안전 사항

- 두 스크립트 모두 **SELECT만** 발행하고 커넥션마다
  `default_transaction_read_only=on`을 강제합니다 (`db_adapter.make_engine`과 동일 경로).
- 접속정보는 `.env`에서만 읽습니다. **비밀번호를 CLI 인자로 받지 않습니다**
  (셸 히스토리 노출 방지).
- 개인정보 후보 컬럼(name/phone/email/addr/birth/uuid/token/memo/desc …)은
  표본값을 **아예 읽지 않습니다.** 그 외 컬럼도 고유값 40개 이하일 때만
  범주 목록을 담습니다 (코드값 확인용).
- 🔴 `SAFE_DB_PASSWORD`가 공개 저장소에 평문으로 커밋돼 있습니다.
  **조사 전에 비밀번호를 먼저 교체하고 새 값으로 `.env`를 만드시는 걸 권합니다.**
  스크립트는 새 비밀번호든 옛 비밀번호든 그대로 동작합니다.
