import psycopg, pipeline, queries
from fastapi.testclient import TestClient
from api import app
def snap(u):
    with psycopg.connect(u) as c:
        return [c.execute(f"select season,count(*) from {t} join games using(game_id) group by 1 order by 1").fetchall() for t in ("shots","game_events","possessions","lineup_stints")]
def test_seasons_and_idempotency():
    u=pipeline.dsn(); pipeline.run(u); a=snap(u); pipeline.run(u)
    assert a==snap(u)
    assert a[0][0]==(2025,219527) and a[1][0]==(2025,574358)
    assert a[1][1]==(2026,622187) and a[2]==[(2026,247585)] and a[3]==[(2026,79202)]
def test_no_error_checks_fail():
    assert not [r for r in queries.run("quality") if r["status"]=="error"]
def test_api():
    c=TestClient(app)
    for n in queries.Q:
        r=c.get(f"/api/{n}",params={"q":"James"}); assert r.status_code==200 and r.json(),n
    assert c.get("/api/nope").status_code==404
