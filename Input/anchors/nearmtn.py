import os, sys, json
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "F1")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "F1", "data_adapters")))
from db_adapter import make_engine
from sqlalchemy import text

SQL = """
WITH sess AS (
  SELECT h.session_id, count(*) AS n_hr
  FROM heart_rate_intervals h
  WHERE h.env='real' AND h.value_bpm>0
  GROUP BY 1 HAVING count(*)>=250 ORDER BY 2 DESC LIMIT 20),
cen AS (
  SELECT s.session_id, s.n_hr, avg(a.gps_lat) AS lat, avg(a.gps_lon) AS lon,
         count(*) AS n_gps
  FROM sess s JOIN activity_samples a
    ON a.session_id=s.session_id AND a.gps_lat IS NOT NULL
  GROUP BY 1,2)
SELECT c.session_id, c.n_hr,
       round(c.lat::numeric,4) AS lat, round(c.lon::numeric,4) AS lon,
       m.mountain_name AS nearest_mtn,
       round((6371000*2*asin(sqrt(
         power(sin(radians(p.lat-c.lat)/2),2) +
         cos(radians(c.lat))*cos(radians(p.lat))*
         power(sin(radians(p.lon-c.lon)/2),2))))::numeric,0) AS dist_m
FROM cen c
CROSS JOIN LATERAL (
  SELECT pp.mountain_id, pp.lat, pp.lon FROM pois pp
  ORDER BY power(pp.lat-c.lat,2)+power(pp.lon-c.lon,2) LIMIT 1) p
LEFT JOIN mountains m ON m.mountain_id=p.mountain_id
ORDER BY c.n_hr DESC
"""
with make_engine().connect() as c:
    rows = [dict(r._mapping) for r in c.execute(text(SQL))]
print(f"{'session':10} {'n_hr':>6} {'lat':>9} {'lon':>10}  {'최근접 산':<10} {'거리m':>9}")
for r in rows:
    print(f"{r['session_id'][:8]:10} {r['n_hr']:6} {r['lat']:>9} {r['lon']:>10}  "
          f"{str(r['nearest_mtn'] or '?'):<10} {r['dist_m']:>9}")
d = [float(r['dist_m']) for r in rows]
for lim in (500, 1000, 3000, 10000):
    print(f"  {lim:>6}m 이내: {sum(1 for x in d if x<=lim):2}/{len(d)}")
json.dump(rows, open("near_mtn.json","w",encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
