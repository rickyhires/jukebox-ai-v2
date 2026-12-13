"""Loopback web entry point for the single-operator Jukebox workspace."""
import argparse
import csv
import getpass
from dataclasses import asdict
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import re
from urllib.parse import unquote
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from tools.database import ROOT, opened, connect
from . import experiments, models as ranking_models, projects
from .directory import COLUMNS, import_rows, read_directory
from .rules import experience
from .plan import validate
from .query import search_counts, search_snapshot
from .search import Budget

BUILD = ROOT / "frontend" / "dist"
LIMIT = 10 * 1024 * 1024


def roster(conn, snapshot, keys):
    if not keys:
        return []
    directory = read_directory(conn, snapshot, allowed=keys)
    labels = dict(conn.execute("""SELECT person_key,display_name FROM directory.person
                              WHERE snapshot_id=%s AND searchable AND person_key=ANY(%s)""",
                               (snapshot, keys)).fetchall())
    people = []
    for p in directory.people:
        months, complete, _ = experience(p, directory.as_of)
        job = next((j for j in p.jobs if j.current), None)
        people.append(dict(key=p.key, name=labels.get(p.key) or p.key, city=p.city,
                           title=job.title if job else None, employer=job.employer if job else None,
                           contact=p.contact_allowed, tags=p.tags or [], months=months,
                           complete=complete, evidence=len(p.passages)))
    order = {k: i for i, k in enumerate(keys)}
    return sorted(people, key=lambda p: order[p["key"]])


def page(conn, snapshot, data):
    query = data.get("query", "").strip().casefold()
    cursor = data.get("after")
    experience_order = data.get("order") == "Experience"
    params = {"snapshot": snapshot}
    sort = "-coalesce(t.months,0)" if experience_order else "directory.fold(coalesce(p.display_name,p.person_key))"
    join = "LEFT JOIN directory.tenure t USING(snapshot_id,person_key)" if experience_order else ""
    scope = "p.snapshot_id=%(snapshot)s AND p.searchable"
    if query:
        params["like"] = "%" + query.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
        # Split the role and profile searches so each can use its own trigram index.
        join += """ JOIN (
                SELECT person_key FROM directory.person WHERE snapshot_id=%(snapshot)s AND searchable
                  AND directory.profile_text(display_name,person_key,current_city,skill_tags)
                      LIKE %(like)s ESCAPE '!'
                UNION
                SELECT person_key FROM directory.employment WHERE snapshot_id=%(snapshot)s AND is_current
                  AND directory.fold(title || ' ' || employer_key) LIKE %(like)s ESCAPE '!'
            ) found ON found.person_key=p.person_key"""
    if cursor is not None:
        if (not isinstance(cursor, list) or len(cursor) != 2 or not isinstance(cursor[1], str)
                or type(cursor[0]) is not (int if experience_order else str)):
            raise ValueError("Invalid directory cursor.")
        params.update(pos=cursor[0], key=cursor[1])
        scope += f" AND ({sort},p.person_key)>(%(pos)s,%(key)s)"
    rows = conn.execute(f"""SELECT {sort},p.person_key FROM directory.person p {join}
        WHERE {scope} ORDER BY 1,2 LIMIT 16""", params).fetchall()
    return dict(people=roster(conn, snapshot, [r[1] for r in rows[:15]]),
                next=list(rows[14]) if len(rows) > 15 else None)


def bootstrap(conn, requested=None):
    revision, state = conn.execute("SELECT revision,state FROM workbench.browser").fetchone()
    sources = [dict(id=id, name=name, revision=rev, date=cutoff) for id, name, rev, cutoff in conn.execute(
        """SELECT id,source_key,revision,as_of FROM directory.snapshot
           WHERE mapping->>'format'='directory-v1' ORDER BY created_at DESC""")]
    snapshot = UUID(requested) if requested else sources[0]["id"] if sources else None
    if requested and not any(item["id"] == snapshot for item in sources):
        raise ValueError("This directory is no longer available. Refresh the workspace.")
    models = [dict(id=key, created=created, metrics=metrics) for key, created, metrics in conn.execute(
        """SELECT id,created_at,metrics FROM learning.run WHERE model_id=%s
           AND status='completed' ORDER BY created_at DESC""", (experiments.MODEL,))]
    data = dict(sources=sources, snapshot=snapshot, projects=[], people=[], total=0, events=[], owner=getpass.getuser(),
                revision=revision, state=state, models=models, columns=COLUMNS, benchmark=ranking_models.overview())
    if not snapshot:
        return data
    data["total"] = conn.execute("""SELECT count(*) FROM directory.person
        WHERE snapshot_id=%s AND searchable""", (snapshot,)).fetchone()[0]
    data["people"] = page(conn, snapshot, {})["people"]
    by_name = {}
    for name, version, plan, when in conn.execute("""
        SELECT project,version,plan,created_at FROM workbench.strategy
        WHERE snapshot_id=%s ORDER BY created_at DESC,version DESC""", (snapshot,)):
        project = by_name.setdefault(name, dict(name=name, version=version, plan=plan, updated=when,
                                                 history=[], saved=[], skipped=[]))
        project["history"].append(dict(version=version, plan=plan, date=when))
    # Replay only visible identities. A skip doesn't remove a previously saved person.
    membership = {name: set() for name in by_name}
    for name, key, action, when in conn.execute("""
        SELECT project,person_key,action,reviewed_at FROM workbench.review
        JOIN directory.person USING(snapshot_id,person_key)
        WHERE snapshot_id=%s AND searchable ORDER BY id""", (snapshot,)):
        data["events"].append(dict(project=name, key=key, action=action, date=when))
        if action == "save":
            membership[name].add(key)
        elif action == "remove":
            membership[name].discard(key)
        else:
            by_name[name]["skipped"].append(key)
    for name, saved in membership.items():
        by_name[name]["saved"] = sorted(saved)
    data["projects"] = list(by_name.values())
    # Saved profiles and local hidden entries are independent of the directory's first page.
    extras = {k for saved in membership.values() for k in saved}
    for name in by_name:
        key = json.dumps([str(snapshot), name], ensure_ascii=False, separators=(",", ":"))
        extras.update(state.get("meta", {}).get(key, {}).get("hidden", []))
    extras.difference_update(p["key"] for p in data["people"])
    data["people"].extend(roster(conn, snapshot, sorted(extras)))
    return data


def file_rows(data):
    if "stream" in data:
        stream = data["stream"]
        sample = stream.peek(16384)[:16384].decode("utf-8-sig", errors="ignore")
        file = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
    else:
        text = data["text"].lstrip("\ufeff")
        sample = text[:16384]
        file = io.StringIO(text, newline="")
    if not sample.strip():
        raise ValueError("Choose a nonempty UTF-8 file.")
    try:
        delimiter = csv.Sniffer().sniff(sample.splitlines()[0], delimiters=",;\t").delimiter
    except csv.Error:
        delimiter = ","
    reader = csv.reader(file, delimiter=delimiter, strict=True)
    headers = [v.strip() for v in next(reader)]
    if not headers or not all(headers) or len(set(headers)) != len(headers):
        raise ValueError("Use distinct, nonempty column headers.")
    return headers, reader


def preview_file(data):
    headers, reader = file_rows(data)
    first = next(reader, None)
    if first is None or len(first) != len(headers):
        raise ValueError("Include a header and at least one complete data row.")
    return dict(headers=headers, sample=[v[0] + "•••" if v else "—" for v in first])


def publish(conn, data):
    headers, reader = file_rows(data)
    mapping = data["mapping"]
    if (not isinstance(mapping, dict) or not set(mapping) <= set(COLUMNS)
            or "person" not in mapping or not set(mapping.values()) <= set(headers)
            or len(set(mapping.values())) != len(mapping)):
        raise ValueError("Map a unique column to each field, including the person ID.")
    indices = [headers.index(mapping[field]) if field in mapping else None for field in COLUMNS]

    def rows():
        for row in reader:
            if not row:
                continue
            if len(row) != len(headers):
                raise ValueError(f"Check the number of fields on row {reader.line_num}.")
            yield [row[i].strip() if i is not None else "" for i in indices]

    with conn.transaction():
        stats = import_rows(conn, rows(), source=data["name"].strip(), revision=data["revision"].strip(),
                            as_of=date.fromisoformat(data["date"]), publish=data["publish"] is True, report=True)
        if not any(stats[k] for k in ("cities", "tags", "with_jobs", "evidence")):
            raise ValueError("Include at least one searchable location, job, skill or evidence excerpt.")
        return stats


def vocabulary(conn, snapshot, brief):
    # Return just the vocabulary in this brief. No dependence on the current contacts page.
    validate({"brief": brief})
    clean = " ".join(re.sub(r"[,:;!?]|\.(?=\s|$)", " ", brief.casefold()).split())
    rows = conn.execute("""
        WITH terms AS (
            SELECT DISTINCT 'city' AS kind,current_city AS value FROM directory.person
              WHERE snapshot_id=%(snapshot)s AND searchable AND current_city IS NOT NULL
            UNION ALL
            SELECT DISTINCT 'tags',unnest(skill_tags) FROM directory.person
              WHERE snapshot_id=%(snapshot)s AND searchable AND skill_tags IS NOT NULL
            UNION ALL
            SELECT DISTINCT k,v FROM directory.employment j JOIN directory.person p USING(snapshot_id,person_key)
              CROSS JOIN LATERAL (VALUES ('title',title),('employer',employer_key)) AS fields(k,v)
              WHERE snapshot_id=%(snapshot)s AND p.searchable AND j.is_current
        ) SELECT kind,value FROM terms WHERE strpos(%(brief)s,
            ' ' || btrim(regexp_replace(regexp_replace(directory.fold(value),
                '[,:;!?]|[.](?=[[:space:]]|$)',' ','g'),'[[:space:]]+',' ','g')) || ' ')>0
        ORDER BY kind,value""", {"snapshot": snapshot, "brief": " " + clean + " "})
    result = {"city": [], "title": [], "employer": [], "tags": []}
    for kind, value in rows:
        result[kind].append(value)
    return result


def dispatch(conn, route, data):
    if route == "workspace":
        return bootstrap(conn, data.get("snapshot"))
    if route == "model-preview":
        brief, passages, key = data["brief"], data["passages"], data["model"]
        validate({"brief": brief})
        if (not isinstance(key, str) or (key not in ranking_models.BUNDLED and key not in ("checked", "hybrid")) or not isinstance(passages, list)
                or not 2 <= len(passages) <= 10
                or not all(isinstance(t, str) and 0 < len(t.strip()) <= 2000 for t in passages)):
            raise ValueError("Choose a local model and 2 to 10 short excerpts.")
        from .ranking import Lexical
        def order(scorer):
            return sorted(range(len(passages)), key=lambda i: -scorer.score(brief, passages[i]))
        return dict(baseline=order(Lexical()), ranked=order(ranking_models.load(conn, key)))
    if route == "headers":
        return preview_file(data)
    if route == "import":
        return publish(conn, data)
    if route == "state":
        if not isinstance(data["state"], dict):
            raise ValueError("Invalid workspace settings.")
        row = conn.execute("""UPDATE workbench.browser SET revision=revision+1,state=%s
                              WHERE revision=%s RETURNING revision""",
                           (Jsonb(data["state"]), data["revision"])).fetchone()
        if not row:
            raise ValueError("This workspace changed in another window. Refresh and try again.")
        return dict(revision=row[0])
    snapshot = UUID(data["snapshot"])
    if not conn.execute("""SELECT 1 FROM directory.snapshot
                           WHERE id=%s AND mapping->>'format'='directory-v1'""", (snapshot,)).fetchone():
        raise ValueError("Choose a published directory first.")
    if route == "vocabulary":
        return vocabulary(conn, snapshot, data["brief"])
    if route == "people":
        return page(conn, snapshot, data)
    if route == "person":
        people = read_directory(conn, snapshot, allowed=[data["key"]]).people
        if not people:
            raise ValueError("This profile is no longer available.")
        return asdict(people[0]) | dict(summary=roster(conn, snapshot, [data["key"]])[0])
    if route == "counts":
        return dict(counts=search_counts(conn, snapshot, data["plan"]))
    if route == "search":
        plan = data["plan"]
        model = ranking_models.load(conn, data.get("model"))
        result = search_snapshot(conn, snapshot, plan, budget=Budget(display=200), scorer=model)
        keys = [r.person for r in result.results] + list(result.unverified)
        return asdict(result) | dict(people=roster(conn, snapshot, keys))
    if route == "plan":
        name = data["project"].strip()
        if not name or len(name) > 120:
            raise ValueError("Choose a project name of up to 120 characters.")
        version = projects.save_plan(conn, snapshot, name, data["plan"], expected=data["expected"])
        return dict(version=version)
    if route == "review":
        keys = data["keys"]
        if not isinstance(keys, list) or not 1 <= len(keys) <= 200:
            raise ValueError("Select between one and 200 profiles.")
        for key in dict.fromkeys(keys):
            projects.review(conn, snapshot, data["project"], data["version"], key, data["action"], "local")
        return dict(success=True)
    raise ValueError("Unknown workspace operation.")


class Upload(io.RawIOBase):
    """Expose exactly one HTTP body to the CSV reader without buffering the whole upload."""

    def __init__(self, source, length):
        self.source, self.remaining = source, length

    def readable(self):
        return True

    def readinto(self, buffer):
        if not self.remaining:
            return 0
        n = self.source.readinto(memoryview(buffer)[:self.remaining])
        if not n:
            raise ValueError("Incomplete file upload.")
        self.remaining -= n
        return n


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never log profile data or query strings.

    def allowed(self):
        host = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host") == host and self.headers.get("Origin", "http://" + host) == "http://" + host

    def reply(self, code, body, mime="application/json", *, report=False):
        if not isinstance(body, bytes):
            body = json.dumps(body, default=str, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if report:
            from benchmarks.report import SCRIPT_HASH
            original = "'sha256-iQd2LZPVuPXOMhvYmWGRr7naLNlcEruq0o2rNUSiKII='"
            policy = f"default-src 'none'; style-src 'unsafe-inline'; script-src {SCRIPT_HASH} {original}; "
        else:
            policy = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        self.send_header("Content-Security-Policy", policy +
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.allowed():
            return self.reply(403, {})
        name = self.path.split("?")[0].lstrip("/") or "index.html"
        if name == "benchmarks/evidence-1":
            file = ranking_models.RUN.parent / "comparison.html"
            if not file.is_file():
                file = ranking_models.RUN / "report.html"
            if file.is_file():
                return self.reply(200, file.read_bytes(), "text/html; charset=utf-8", report=True)
            return self.reply(404, {})
        file = (BUILD / name).resolve()
        if not file.is_relative_to(BUILD.resolve()) or not file.is_file():
            return self.reply(404, {})
        mime = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
                ".woff2": "font/woff2", ".html": "text/html; charset=utf-8"}
        self.reply(200, file.read_bytes(), mime.get(file.suffix, "application/octet-stream"))

    def do_POST(self):
        upload = self.path == "/api/import" and self.headers.get("Content-Type") == "application/octet-stream"
        if (not self.allowed() or not self.path.startswith("/api/")
                or (not upload and self.headers.get("Content-Type") != "application/json")
                or self.headers.get("Transfer-Encoding") or self.headers.get("X-Jukebox") != "workspace"):
            return self.reply(403, {})
        try:
            length = int(self.headers["Content-Length"])
            if length <= 0:
                raise ValueError("Empty request.")
            if upload:
                data = json.loads(unquote(self.headers["X-Directory"]))
                data["stream"] = io.BufferedReader(Upload(self.rfile, length), buffer_size=65536)
            else:
                if length > LIMIT:
                    raise ValueError("Keep JSON requests under 10 MB. Upload directory files as binary.")
                data = json.loads(self.rfile.read(length))
                if isinstance(data, dict) and "stream" in data:
                    raise ValueError("Upload directory files as binary.")
            with connect() as conn, conn.transaction():
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                result = dispatch(conn, self.path[5:], data)
        except (ValueError, csv.Error) as exc:
            return self.reply(400, dict(error=str(exc)))
        except (TypeError, KeyError, AttributeError, StopIteration, RecursionError):
            return self.reply(400, dict(error="Check the supplied fields."))
        except psycopg.errors.DiskFull:
            return self.reply(507, dict(error="Database disk space exhausted. Free space before retrying."))
        except psycopg.Error:
            return self.reply(409, dict(error="Could not apply this change. Reload and try again."))
        self.reply(200, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8740)
    args = parser.parse_args()
    if not (BUILD / "index.html").exists():
        parser.error("Run npm ci --prefix frontend and npm run build --prefix frontend first.")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server, opened():
        print(f"Jukebox is ready at http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
