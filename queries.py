import re
from pathlib import Path
import pipeline, psycopg
from psycopg.rows import dict_row
TEXT=Path(__file__).with_name("sql").joinpath("analytics.sql").read_text(encoding="utf-8")
Q={m[0]:m[1].strip().rstrip(";") for m in re.findall(r"^-- (\w+)\n(.*?)(?=^-- |\Z)",TEXT,re.M|re.S)}
URL=None
def run(name,season=2026,q=""):
    global URL
    URL=URL or pipeline.dsn()
    with psycopg.connect(URL,row_factory=dict_row,options="-c default_transaction_read_only=on") as c:
        return c.execute(Q[name],{"season":season,"q":q}).fetchall()
