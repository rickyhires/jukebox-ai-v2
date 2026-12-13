"""Single-user PostgreSQL for local development. Only touches the project cluster."""
from contextlib import contextmanager
import hashlib
import importlib.util
from pathlib import Path
import os
import secrets
import subprocess

import psycopg

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
DATA = LOCAL / "pgdata"
SECRET = LOCAL / "postgres.secret"
BIN = Path(importlib.util.find_spec("embedded_postgres").origin).parent / "pginstall" / "bin"
PORT = 55438
OWNER = "local_owner"
DB = "people_dev"


def pg(program, *args, check=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    exe = BIN / (program + (".exe" if os.name == "nt" else ""))
    return subprocess.run([exe, *args], stdin=subprocess.DEVNULL, env=env, check=check,
                          creationflags=flags, stdout=subprocess.DEVNULL)


def running():
    if not (DATA / "PG_VERSION").is_file():
        return False
    code = pg("pg_ctl", "-D", DATA, "status", check=False).returncode
    if code not in (0, 3):
        raise RuntimeError(f"pg_ctl status exited {code}")
    return code == 0


def init():
    LOCAL.mkdir(mode=0o700, exist_ok=True)
    if not (DATA / "PG_VERSION").exists():
        if not SECRET.exists():
            with open(os.open(SECRET, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                f.write(secrets.token_urlsafe(36) + "\n")
        pg("initdb", "-D", DATA, "-U", OWNER, "--pwfile", SECRET, "--auth=scram-sha-256",
           "--encoding=UTF8", "--locale=C", "--no-instructions")
    if not SECRET.is_file():
        raise RuntimeError("Missing local password. Restore it before starting the cluster.")


def start():
    init()
    if running():
        return False
    opts = (f"-h 127.0.0.1 -p {PORT} -c max_connections=12 -c shared_buffers=16MB "
            "-c work_mem=1MB -c maintenance_work_mem=16MB -c max_parallel_workers=0 "
            "-c max_parallel_workers_per_gather=0 -c autovacuum_max_workers=1 "
            "-c jit=off -c log_statement=none -c log_min_error_statement=panic")
    if os.name != "nt":
        opts += " -c unix_socket_directories=''"
    pg("pg_ctl", "-D", DATA, "-l", LOCAL / "postgres.log", "-o", opts, "-w", "start")
    return True


def stop():
    if running():
        pg("pg_ctl", "-D", DATA, "-m", "fast", "-w", "stop")


def connect(dbname=DB):
    return psycopg.connect(host="127.0.0.1", port=PORT, dbname=dbname, user=OWNER,
                           password=SECRET.read_text().strip(), sslmode="disable",
                           connect_timeout=5, autocommit=True, application_name="people-lab")


def migrate(conn):
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(429935612)")
        conn.execute("""CREATE TABLE IF NOT EXISTS public.schema_migrations (
                        name text PRIMARY KEY, sha256 text NOT NULL,
                        applied_at timestamptz NOT NULL DEFAULT now())""")
        saved = dict(conn.execute("SELECT name,sha256 FROM public.schema_migrations").fetchall())
        for file in sorted((ROOT / "db").glob("[0-9]*.sql")):
            sql = file.read_text(encoding="utf-8")
            digest = hashlib.sha256(sql.encode()).hexdigest()
            if file.name in saved:
                if saved[file.name] != digest:
                    raise RuntimeError(f"Applied migration changed: {file.name}. Add a new one.")
                continue
            conn.execute(sql)
            conn.execute("INSERT INTO public.schema_migrations(name,sha256) VALUES (%s,%s)",
                         (file.name, digest))


@contextmanager
def opened(*, keep=False):
    started = start()
    success = False
    try:
        with connect("postgres") as admin:
            if not admin.execute("SELECT 1 FROM pg_database WHERE datname=%s", (DB,)).fetchone():
                admin.execute("CREATE DATABASE people_dev")
        with connect() as conn:
            migrate(conn)
            yield conn
        success = True
    finally:
        if started and not (keep and success):
            stop()
