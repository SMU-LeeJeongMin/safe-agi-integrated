import os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "F1")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "F1", "data_adapters")))
from db_adapter import make_engine
from sqlalchemy import text
SQL = """
SELECT m.mountain_name,
  count(*) FILTER (WHERE p.cate_cd='700910') AS cliff,
  count(*) FILTER (WHERE p.cate_cd='700920') AS rockfall,
  count(*) FILTER (WHERE p.cate_cd='700950') AS ice,
  count(*) FILTER (WHERE p.cate_cd='700940') AS steep,
  count(*) FILTER (WHERE p.cate_cd='700930') AS wildlife,
  count(*) AS n_poi_total
FROM pois p LEFT JOIN mountains m ON m.mountain_id=p.mountain_id
WHERE m.mountain_name IN ('관악산','지리산','한라산','화왕산','수리산','광교산','내연산','북한산','청계산')
GROUP BY 1 ORDER BY 2+3+4+5 DESC
"""
with make_engine().connect() as c:
    rows=[dict(r._mapping) for r in c.execute(text(SQL))]
print(f"{'산':8} {'절벽':>5} {'낙석':>5} {'결빙':>5} {'급경사':>6} {'야생동물':>8} {'전체POI':>8}  위험합")
for r in rows:
    hz=r['cliff']+r['rockfall']+r['ice']+r['steep']
    print(f"{r['mountain_name']:8} {r['cliff']:5} {r['rockfall']:5} {r['ice']:5} "
          f"{r['steep']:6} {r['wildlife']:8} {r['n_poi_total']:8}  {hz:5}"
          + ("   <- 위험 POI 없음" if hz==0 else ""))
