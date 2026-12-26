"""Historical NBA 2024-25: download -> bronze -> silver -> gold. Idempotent."""
import csv, hashlib, os, tarfile, urllib.request
from pathlib import Path
import psycopg, logging, pyarrow.parquet as pq, pyarrow.csv as pc, pyarrow as pa
log=logging.getLogger("sportspulse")
NEW=["pbp","possessions","lineup_stats"]
RAW = Path("data/raw")
NAMES = [
    "nbastats_2024",
    "shotdetail_2024",
    "nbastatsv3_2024",
    "pbpstats_2024"
]
BASE = "https://github.com/shufinskiy/nba_data/raw/main/datasets/"

def dsn():
    if os.getenv("DATABASE_URL"): return os.environ["DATABASE_URL"]
    import pgserver
    return pgserver.get_server(os.getenv("PGDATA", "pgdata"), cleanup_mode=None).get_uri()

def download(name):
    RAW.mkdir(parents=True, exist_ok=True)
    arc = RAW / f"{name}.tar.xz"
    if not arc.exists():
        part = arc.with_suffix(".part")          # only complete files get the final name
        urllib.request.urlretrieve(BASE + arc.name, part); part.rename(arc)
    if not (RAW / f"{name}.csv").exists():
        with tarfile.open(arc) as t: t.extractall(RAW, filter="data")
    return hashlib.sha256(arc.read_bytes()).hexdigest()

def bronze(cur, name, sha):
    path = RAW / f"{name}.csv"
    with path.open(encoding="utf-8") as f: cols = next(csv.reader(f))
    cur.execute(f"CREATE TABLE IF NOT EXISTS bronze_{name} ({','.join(c.lower()+' text' for c in cols)})")
    cur.execute(f"TRUNCATE bronze_{name}")
    with cur.copy(f"COPY bronze_{name} FROM STDIN (FORMAT csv, HEADER)") as cp, path.open("rb") as f:
        while chunk := f.read(1 << 20): cp.write(chunk)
    cur.execute(f"INSERT INTO ingestion_jobs(dataset,source,sha256,rows) SELECT %s,%s,%s,count(*) FROM bronze_{name}",
                (name, BASE + name + ".tar.xz", sha))

def parquet_bronze(cur):
    """Load 2025-26 files. Unchanged files (same SHA-256) are skipped."""
    shas={n:hashlib.sha256((RAW/f"{n}_regular_2026.parquet").read_bytes()).hexdigest() for n in NEW}
    done={r[0] for r in cur.execute("SELECT sha256 FROM ingestion_jobs").fetchall()}
    if set(shas.values())<=done: log.info("2025-26 unchanged, skipped"); return False
    for n in NEW:
        f=pq.ParquetFile(RAW/f"{n}_regular_2026.parquet"); cols=f.schema_arrow.names
        need={"game_id","season"}
        if not need<=set(cols): raise ValueError(f"{n}: missing columns {need-set(cols)}")
        cur.execute(f"DROP TABLE IF EXISTS bronze_{n}_2026")
        cur.execute(f"CREATE TABLE bronze_{n}_2026 ({','.join(chr(34)+c.lower()+chr(34)+' text' for c in cols)})")
        with cur.copy(f"COPY bronze_{n}_2026 FROM STDIN (FORMAT csv)") as cp:
            for b in f.iter_batches(50000):
                out=pa.BufferOutputStream(); pc.write_csv(b,out,pc.WriteOptions(include_header=False)); cp.write(out.getvalue().to_pybytes())
        cur.execute("INSERT INTO ingestion_jobs(dataset,source,sha256,rows) VALUES(%s,%s,%s,%s)",
                    (n+"_2026","github.com/ramirobentes/nba_data",shas[n],f.metadata.num_rows))
        log.info("bronze %s rows=%s",n,f.metadata.num_rows)
    return True

def run(url=None):
    url=url or dsn()
    sql=lambda n:Path(f"sql/{n}.sql").read_text(encoding="utf-8")
    with psycopg.connect(url,autocommit=True) as c:
        c.execute(sql("schema")); rid=c.execute("INSERT INTO pipeline_runs DEFAULT VALUES RETURNING id").fetchone()[0]
    try:
        with psycopg.connect(url) as con, con.cursor() as cur:   # one transaction
            for n in NAMES: bronze(cur, n, download(n))
            cur.execute(sql("transform"))
            if parquet_bronze(cur): cur.execute(sql("transform_2026"))
            cur.execute(sql("gold")); cur.execute(sql("quality"))
        status,err="success",None
    except Exception as e:
        status,err="failed",str(e); log.exception("pipeline failed"); raise
    finally:
        with psycopg.connect(url) as c: c.execute("UPDATE pipeline_runs SET status=%s,error=%s,finished_at=now() WHERE id=%s",(status,err,rid))

if __name__ == "__main__": logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s"); run(); print("loaded")
