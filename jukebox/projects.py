"""Local role versions and shortlist events. Reviews have no training side effects."""
from psycopg.types.json import Jsonb

from .directory import read_directory
from .plan import validate
from .rules import evaluate
from .search import search


def save_plan(conn, snapshot, project, plan, *, expected=0):
    """Compare and append. A previous plan can be restored as a new version."""
    validate(plan)
    if not project.strip():
        raise ValueError("Give the project a name.")
    with conn.transaction():
        if not conn.execute("SELECT id FROM directory.snapshot WHERE id=%s FOR UPDATE",
                            (snapshot,)).fetchone():
            raise ValueError("Unknown directory snapshot.")
        latest = conn.execute("""
            SELECT coalesce(max(version),0) FROM workbench.strategy
            WHERE snapshot_id=%s AND project=%s""", (snapshot, project)).fetchone()[0]
        if latest != expected:
            raise ValueError(f"Project is at version {latest}. Check changes before saving.")
        conn.execute("""
            INSERT INTO workbench.strategy(snapshot_id,project,version,plan) VALUES (%s,%s,%s,%s)""",
            (snapshot, project, latest + 1, Jsonb(plan)))
        return latest + 1


def get_plan(conn, snapshot, project, version=None):
    row = conn.execute("""
        SELECT version,plan FROM workbench.strategy
        WHERE snapshot_id=%s AND project=%s AND (%s::int IS NULL OR version=%s)
        ORDER BY version DESC LIMIT 1""", (snapshot, project, version, version)).fetchone()
    if not row:
        raise ValueError("Unknown project or strategy version.")
    return row[0], validate(row[1])


def review(conn, snapshot, project, version, person, action, reviewer, *, allowed=None):
    if action not in ("save", "remove", "skip") or not reviewer.strip():
        raise ValueError("Check review action and reviewer.")
    with conn.transaction():
        _, plan = get_plan(conn, snapshot, project, version)
        if allowed is not None and person not in allowed:
            raise ValueError("Person unavailable.")
        directory = read_directory(conn, snapshot, allowed=[person])
        if not directory.people:
            raise ValueError("Person unavailable.")
        if action == "save" and not search(directory, plan).results:
            raise ValueError("Only confirmed matches can be saved.")
        return conn.execute("""
            INSERT INTO workbench.review(snapshot_id, project, version, person_key, action, reviewer)
            VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
            (snapshot, project, version, person, action, reviewer)).fetchone()[0]


def shortlist(conn, snapshot, project, *, allowed=None):
    """Recheck current visibility and requirements. A skip leaves membership unchanged."""
    version, plan = get_plan(conn, snapshot, project)
    scope = None if allowed is None else list(allowed)
    saved = dict(conn.execute("""
        SELECT person_key,version FROM (
            SELECT DISTINCT ON (person_key) person_key,version,action
            FROM workbench.review JOIN directory.person USING(snapshot_id,person_key)
            WHERE snapshot_id=%s AND project=%s AND searchable AND action <> 'skip'
              AND (%s::text[] IS NULL OR person_key=ANY(%s::text[]))
            ORDER BY person_key, id DESC
        ) latest WHERE action='save'""", (snapshot, project, scope, scope)).fetchall())
    directory = read_directory(conn, snapshot, allowed=saved)
    return [dict(person=p.key, saved_version=saved[p.key], current_version=version,
                 requirements=evaluate(p, directory.as_of, plan.get("require")).state,
                 contact_allowed=p.contact_allowed)
            for p in directory.people]
