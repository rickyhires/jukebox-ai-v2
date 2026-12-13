"""Streaming directory imports and scoped reads for the local operator."""
import csv
from datetime import date
import hashlib
import json

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from .domain import Directory, Job, Passage, Person


COLUMNS = (
    "person", "city", "history_complete", "tags", "contact_allowed",
    "job", "title", "employer", "started", "ended", "current",
    "evidence", "source", "observed", "body", "name",
)


def _flag(value):
    if value not in ("yes", "no", ""):
        raise ValueError("Expected yes, no or a blank flag.")
    return {"yes": True, "no": False, "": None}[value]


def _date(value):
    return date.fromisoformat(value) if value else None


def _rows(file, mapping):
    reader = csv.DictReader(file, strict=True)
    headers = reader.fieldnames or []
    names = [mapping.get(field, field) for field in COLUMNS]
    if (not mapping.keys() <= set(COLUMNS) or not set(mapping.values()) <= set(headers)
            or len(set(names)) != len(COLUMNS) or len(headers) != len(set(headers))
            or names[0] not in headers or not set(headers) <= set(names)):
        raise ValueError("Check the directory header and column mapping.")
    for line, row in enumerate(reader, 2):
        if None in row or any(v is None or "\0" in v for v in row.values()):
            raise ValueError(f"Malformed directory row {line}.")
        yield [row.get(name, "").strip() for name in names]


def _stage(conn, rows, as_of):
    conn.execute("""CREATE TEMP TABLE input_rows (
        person_key text, current_city text, history_complete bool, skill_tags text[], contact_allowed bool,
        job_key text, title text, employer_key text, started date, ended date, is_current bool,
        evidence_key text, source_ref text, observed_on date, body text, display_name text
    ) ON COMMIT DROP""")
    digest = hashlib.sha256()
    count = 0
    with conn.cursor().copy("COPY input_rows FROM STDIN") as stream:
        for count, fields in enumerate(rows, 1):
            if any("\0" in field for field in fields):
                raise ValueError(f"Malformed directory row {count+1}.")
            stream.write_row(_normalize(fields, as_of, digest, count+1))
    if count == 0:
        raise ValueError("Empty directory.")
    return count, digest.hexdigest()


def _normalize(fields, as_of, digest, line):
    # Retain the original fingerprint for directories without display names.
    digest.update(json.dumps(fields if fields[-1] else fields[:-1], ensure_ascii=False).encode())
    (person, city, complete, tags, contact, job, title, employer, start, end, current,
     key, ref, observed, body, name) = fields
    try:
        if not person:
            raise ValueError("Missing person.")
        skills = [t.strip() for t in tags.split("|")] if tags else None
        if skills and not all(skills):
            raise ValueError("Empty tag.")
        started = ended = active = None
        if any((job, title, employer, start, end, current)):
            if not all((job, title, employer)):
                raise ValueError("A job needs its ID, title and employer.")
            started, ended, active = _date(start), _date(end), _flag(current)
            if ((started and started > as_of) or (ended and ended > as_of)
                    or (started and ended and started >= ended) or (ended and active)):
                raise ValueError("Inconsistent employment dates or current status.")
        if any((key, ref, observed, body)):
            if not all((key, ref, observed, body)):
                raise ValueError("Evidence needs its ID, source, observation date and text.")
        return (person, city or None, bool(_flag(complete)), skills, _flag(contact),
                job or None, title or None, employer or None, started, ended, active,
                key or None, ref or None, _date(observed), body or None, name or None)
    except ValueError as exc:
        raise ValueError(f"Check directory row {line}. {exc}") from exc


# Values and identifiers below are fixed by the schema. User input only enters COPY and parameters.
_PARTS = (
    ("person", "person_key", "current_city,history_complete,skill_tags,contact_allowed,display_name"),
    ("employment", "person_key,job_key", "title,employer_key,started,ended,is_current"),
    ("evidence", "person_key,evidence_key", "job_key,source_ref,observed_on,body"),
)


def _deduplicate(conn):
    for table, keys, attrs in _PARTS:
        key = keys.split(",")[-1]
        # DISTINCT collapses repeated facts. A second value for a key fails the unique index.
        conn.execute(f"""CREATE TEMP TABLE staged_{table} ON COMMIT DROP AS
            SELECT DISTINCT {keys},{attrs} FROM input_rows WHERE {key} IS NOT NULL ORDER BY {keys}""")
        conn.execute(f"CREATE UNIQUE INDEX ON staged_{table} ({keys})")
    conn.execute("DROP TABLE input_rows")


def _write(conn, snapshot):
    # End each statement periodically to release pending foreign-key checks.
    for table, keys, attrs in _PARTS:
        columns = keys + "," + attrs
        last = None
        while True:
            params = (*last, snapshot) if last else (snapshot,)
            where = "" if not last else f"WHERE ({keys}) > (" + ",".join(["%s"] * len(last)) + ")"
            last = conn.execute(f"""
                WITH batch AS MATERIALIZED (
                    SELECT {columns} FROM staged_{table} {where} ORDER BY {keys} LIMIT 32768
                ), written AS (
                    INSERT INTO directory.{table} (snapshot_id,{columns})
                    SELECT %s,{columns} FROM batch
                )
                SELECT {keys} FROM batch ORDER BY {keys.replace(',', ' DESC,')} DESC LIMIT 1""",
                params).fetchone()
            if last is None:
                break


def statistics(conn, snapshot, as_of):
    staged = snapshot is None
    prefix = "staged_" if staged else "directory."
    people = "TRUE" if staged else "p.snapshot_id=%(id)s AND p.searchable"
    scope = "" if staged else "JOIN directory.person p USING(snapshot_id,person_key) WHERE " + people
    visible = "WHERE" if staged else scope + " AND r.searchable AND"
    row = conn.execute(f"""
        WITH jobs AS (
            SELECT person_key, bool_or(is_current) AS active,
                   bool_and(started IS NOT NULL AND (ended IS NOT NULL OR is_current IS TRUE)) AS dated
            FROM {prefix}employment r {scope} GROUP BY person_key
        ), passages AS (
            SELECT person_key,count(*) AS excerpts FROM {prefix}evidence r
            {visible} observed_on <= %(cutoff)s GROUP BY person_key
        )
        SELECT count(*), count(current_city), count(skill_tags), count(*) FILTER (WHERE active),
               count(*) FILTER (WHERE history_complete AND dated IS NOT FALSE),
               coalesce(sum(excerpts),0)::bigint, count(j.person_key), count(excerpts),
               count(*) FILTER (WHERE history_complete)
        FROM {prefix}person p LEFT JOIN jobs j USING(person_key)
        LEFT JOIN passages USING(person_key) WHERE {people}""",
        {"id": snapshot, "cutoff": as_of}).fetchone()
    return dict(zip(("people", "cities", "tags", "jobs", "complete", "evidence",
                     "with_jobs", "with_passages", "complete_history"), row))


def import_rows(conn, rows, *, source, revision, as_of, mapping=None, publish=True, report=False):
    """Validate on disk. Identical replays never restore withdrawn records."""
    if not source.strip() or not revision.strip():
        raise ValueError("Source and revision are required.")
    with conn.transaction():
        count, digest = _stage(conn, rows, as_of)
        manifest = {"format": "directory-v1", "columns": mapping or {}, "sha256": digest}
        prior = conn.execute("""
            SELECT id,as_of,mapping FROM directory.snapshot WHERE source_key=%s AND revision=%s""",
            (source, revision)).fetchone()
        if prior:
            if prior[1:] != (as_of, manifest):
                raise ValueError("Source revision already exists with different inputs. Use a new revision.")
            snapshot = prior[0]
            conn.execute("DROP TABLE input_rows")
            stats = statistics(conn, snapshot, as_of) if report else {}
        else:
            try:
                _deduplicate(conn)
            except UniqueViolation as exc:
                raise ValueError("Conflicting rows for the same key.") from exc
            stats = statistics(conn, None, as_of) if report else {}
            snapshot = None
            if publish:
                snapshot = conn.execute("""
                    INSERT INTO directory.snapshot(source_key,revision,as_of,mapping)
                    VALUES (%s,%s,%s,%s) RETURNING id""",
                    (source, revision, as_of, Jsonb(manifest))).fetchone()[0]
                _write(conn, snapshot)
                if count >= 100_000:
                    for table, _, _ in _PARTS:
                        conn.execute(f"ANALYZE directory.{table}")
            conn.execute("DROP TABLE staged_person,staged_employment,staged_evidence")
        if report:
            return dict(rows=count, snapshot=snapshot if publish else None, **stats)
        return snapshot


def import_csv(conn, file, *, source, revision, as_of, mapping=None, publish=True, report=False):
    if mapping is None:
        mapping = {}
    if not isinstance(mapping, dict) or not all(isinstance(v, str) and v for v in mapping.values()):
        raise ValueError("Map canonical column names to CSV headers.")
    return import_rows(conn, _rows(file, mapping), source=source, revision=revision, as_of=as_of,
                       mapping=mapping, publish=publish, report=report)


def read_directory(conn, snapshot, *, allowed=None):
    """Read people, roles and visible evidence in one statement without a job × passage join."""
    scope = None if allowed is None else list(allowed)
    rows = conn.execute("""
        WITH people AS MATERIALIZED (
            SELECT * FROM directory.person
            WHERE snapshot_id=%(snapshot)s AND searchable
              AND (%(scope)s::text[] IS NULL OR person_key=ANY(%(scope)s::text[]))
        ), jobs AS (
            SELECT j.person_key, jsonb_agg(jsonb_build_array(job_key,title,employer_key,
                   started,ended,is_current) ORDER BY job_key) AS records
            FROM directory.employment j JOIN people USING(snapshot_id,person_key)
            GROUP BY j.person_key
        ), passages AS (
            SELECT e.person_key, jsonb_agg(jsonb_build_array(evidence_key,job_key,source_ref,
                   observed_on,body) ORDER BY evidence_key) AS records
            FROM directory.visible_evidence e JOIN people USING(snapshot_id,person_key)
            GROUP BY e.person_key
        )
        SELECT s.as_of,p.person_key,p.current_city,p.history_complete,p.skill_tags,
               p.contact_allowed,j.records,e.records
        FROM directory.snapshot s LEFT JOIN people p ON p.snapshot_id=s.id
        LEFT JOIN jobs j ON p.person_key=j.person_key
        LEFT JOIN passages e ON p.person_key=e.person_key
        WHERE s.id=%(snapshot)s AND s.mapping->>'format' IS DISTINCT FROM 'reviewed-v1'
        ORDER BY p.person_key""",
        {"snapshot": snapshot, "scope": scope}).fetchall()
    if not rows:
        raise ValueError("Unknown directory snapshot.")
    people = []
    for _, key, city, complete, tags, contact, jobs, passages in rows:
        if key is None:
            continue
        people.append(Person(
            key, city, complete, None if tags is None else tuple(tags), contact,
            tuple(Job(k, t, e, _date(a), _date(b), c) for k, t, e, a, b, c in jobs or ()),
            tuple(Passage(k, j, ref, _date(d), body) for k, j, ref, d, body in passages or ()),
        ))
    return Directory(snapshot, rows[0][0], tuple(people))
