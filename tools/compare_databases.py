"""Synthetic shortlist benchmark. Run as a module in its own process."""
import argparse
from contextlib import closing, contextmanager
import csv
from pathlib import Path
import shutil
import socket
import sqlite3
import statistics
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from tools import database as db


@contextmanager
def scratch():
    root = db.ROOT / ".local"
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root, prefix="scale-") as tmp:
        path = Path(tmp).resolve()
        assert path.parent == root.resolve()
        yield path


@contextmanager
def isolated_pg(path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    old = db.LOCAL, db.DATA, db.SECRET, db.PORT
    db.LOCAL, db.DATA, db.SECRET, db.PORT = path, path / "pgdata", path / "postgres.secret", port
    try:
        with db.opened() as conn:
            yield conn
    finally:
        db.LOCAL, db.DATA, db.SECRET, db.PORT = old


def fixture(path, n):
    with (path / "people.csv").open("w", newline="") as people, (path / "roles.csv").open("w", newline="") as roles:
        for i in range(1, n + 1):
            term = "cutover" if i % 997 == 0 else "deployment"
            tech = "kubernetes" if i % 3 else "linux"
            people.write(f"{i},{i % 41},{i % 193},{int(i % 53 != 0)},built {tech} {term} automation\n")
            roles.write(f"{i},1,{i % 13},{i % 23}\n")
            if i % 5 == 0:
                roles.write(f"{i},2,{(i + 1) % 13},{(i + 1) % 23}\n")


def compare(engine, conn, path, n, repetitions):
    pg, lite = engine == "postgres", engine == "sqlite"
    if pg:
        version = conn.execute("show server_version").fetchone()[0]
        conn.execute("SET maintenance_work_mem='96MB'")
        conn.execute("SET work_mem='16MB'")
    elif lite:
        version = sqlite3.sqlite_version
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA cache_size=-65536")
    else:
        version = conn.execute("SELECT version()").fetchone()[0]
        conn.execute("SET threads=2")
        conn.execute("SET memory_limit='512MB'")
    print(engine, version, flush=True)
    start = perf_counter()
    conn.execute("BEGIN")
    conn.execute("CREATE TABLE people(id INTEGER PRIMARY KEY, city INTEGER, months INTEGER, visible INTEGER, body TEXT)")
    conn.execute("CREATE TABLE roles(person INTEGER, job INTEGER, title INTEGER, employer INTEGER, PRIMARY KEY(person,job))")
    for table in ("people", "roles"):
        source = path / (table + ".csv")
        if pg:
            with conn.cursor().copy(f"COPY {table} FROM STDIN WITH (FORMAT CSV)") as out, source.open("rb") as file:
                while block := file.read(1024 * 1024):
                    out.write(block)
        elif lite:
            with source.open(newline="") as file:
                params = "?,?,?,?,?" if table == "people" else "?,?,?,?"
                conn.executemany(f"INSERT INTO {table} VALUES ({params})", csv.reader(file))
        else:
            filename = str(source).replace("'", "''")
            conn.execute(f"COPY {table} FROM '{filename}' (FORMAT CSV, HEADER FALSE)")
    conn.execute("COMMIT")
    loaded = perf_counter()
    print("load seconds", round(loaded-start, 2), flush=True)
    conn.execute("CREATE INDEX filters ON people(city,months,visible,id)")
    conn.execute("CREATE INDEX same_role ON roles(title,employer,person)")
    if pg:
        conn.execute("CREATE INDEX terms ON people USING gin(to_tsvector('simple',body))")
        text = "to_tsvector('simple',body) @@ to_tsquery('simple','cutover & kubernetes')"
    elif lite:
        conn.execute("CREATE VIRTUAL TABLE terms USING fts5(body,content='people',content_rowid='id')")
        conn.execute("INSERT INTO terms(terms) VALUES ('rebuild')")
        conn.commit()
        text = "id IN (SELECT rowid FROM terms WHERE terms MATCH 'cutover AND kubernetes')"
    else:
        # Exact match on our controlled lowercase, space-separated vocabulary.
        text = "body LIKE '% cutover %' AND body LIKE '% kubernetes %'"
    if pg:
        conn.execute("VACUUM ANALYZE people")
        conn.execute("VACUUM ANALYZE roles")
    else:
        conn.execute("ANALYZE")
    print("index + analyze seconds", round(perf_counter()-loaded, 2), flush=True)
    results = {}
    for name, sql in {
        "filter": """SELECT count(*) FROM people p JOIN roles r ON p.id=r.person
                    WHERE visible=1 AND city=7 AND months>=48 AND title=2 AND employer=5""",
        "terms": f"SELECT count(*) FROM people WHERE visible=1 AND {text}",
        "page": f"SELECT id FROM people WHERE visible=1 AND id>{n*9//10} ORDER BY id LIMIT 50",
        "facets": "SELECT city,count(*) FROM people WHERE visible=1 GROUP BY city ORDER BY city",
    }.items():
        expected = conn.execute(sql).fetchall()
        measurements = []
        for _ in range(repetitions):
            start = perf_counter()
            rows = conn.execute(sql).fetchall()
            measurements.append(1000*(perf_counter()-start))
            assert rows == expected
        results[name] = expected
        print(name, expected[0], "median ms", round(statistics.median(measurements), 3), flush=True)
    changes = []
    for i in range(1, repetitions+1):
        key = i * 997
        start = perf_counter()
        conn.execute("BEGIN")
        conn.execute(f"UPDATE people SET visible=0 WHERE id={key}")
        conn.execute("COMMIT")
        changes.append(1000*(perf_counter()-start))
        assert not conn.execute(f"SELECT id FROM people WHERE id={key} AND visible=1").fetchall()
    print("single commit median ms", round(statistics.median(changes), 3), flush=True)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--people", type=int, default=2_000_000)
    parser.add_argument("--repetitions", type=int, default=9)
    parser.add_argument("--engines", nargs="+", choices=("postgres", "sqlite", "duckdb"),
                        default=["sqlite", "duckdb", "postgres"])
    args = parser.parse_args()
    if args.people < 997 * args.repetitions or args.repetitions < 1:
        parser.error("Need at least 997 people per repetition.")
    sys.path.insert(0, str(db.LOCAL / "bench-packages"))
    if "duckdb" in args.engines:
        import duckdb
    with scratch() as data:
        if shutil.disk_usage(data).free < args.people * 1300 + 500_000_000:
            raise RuntimeError("Insufficient scratch space for the requested comparison.")
        fixture(data, args.people)
        expected = None
        for engine in args.engines:
            with scratch() as path:
                if engine == "postgres":
                    context = isolated_pg(path)
                elif engine == "sqlite":
                    context = closing(sqlite3.connect(path / "test.sqlite"))
                else:
                    context = closing(duckdb.connect(str(path / "test.duckdb")))
                with context as conn:
                    rows = compare(engine, conn, data, args.people, args.repetitions)
                    if expected is not None and rows != expected:
                        raise ValueError("Engines returned different results.")
                    expected = rows
    print("Results verified.")


if __name__ == "__main__":
    main()
