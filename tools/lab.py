"""Local setup, rollback-only smoke test, and explicit export of approved examples."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import uuid

if __package__:
    from .database import LOCAL, ROOT, opened, running, stop, PORT
else:
    from database import LOCAL, ROOT, opened, running, stop, PORT

CONTACT = re.compile(r"@|(?:https?://|www\.)|(?:\d[\s().+-]*){8,}", re.I)


def summary(c):
    extensions = dict(c.execute("SELECT extname,extversion FROM pg_extension").fetchall())
    if not {"vector", "pg_trgm"} <= extensions.keys():
        raise RuntimeError("Check pgvector and pg_trgm installation.")
    v = c.execute("SHOW server_version").fetchone()[0]
    print(f"people_dev on 127.0.0.1:{PORT} | PostgreSQL {v} | pgvector {extensions['vector']}")


def load_demo(c):
    snapshot = c.execute("""INSERT INTO directory.snapshot
        (source_key,revision,as_of,training_allowed,colab_allowed)
        VALUES ('fictional',gen_random_uuid()::text,'2026-10-01',true,true) RETURNING id""").fetchone()[0]
    with (ROOT / "examples/reviewed.csv").open(encoding="utf8", newline="") as data:
        for idx, row in enumerate(csv.DictReader(data)):
            person = f"demo-{idx:02}"
            family = row["family"]
            c.execute("""INSERT INTO directory.person(snapshot_id,person_key,training_allowed)
                VALUES (%s,%s,true)""", (snapshot, person))
            c.execute("""INSERT INTO directory.employment
                (snapshot_id,person_key,job_key,title,employer_key)
                VALUES (%s,%s,'job',%s,'fictional')""", (snapshot, person, family))
            c.execute("""INSERT INTO directory.evidence(snapshot_id,person_key,evidence_key,
                job_key,source_ref,observed_on,body)
                VALUES (%s,%s,'e1','job','private-source-marker','2026-09-01',%s)""",
                (snapshot, person, row["passage"]))
            c.execute("""INSERT INTO learning.brief
                (snapshot_id,brief_key,family_key,query_text,rubric_version)
                VALUES (%s,%s,%s,%s,'toy-v1') ON CONFLICT DO NOTHING""",
                (snapshot, family, family, row["query"]))
            c.execute("""INSERT INTO learning.judgment
                (snapshot_id,brief_key,person_key,evidence_key,split,state,grade,
                 reviewer_key,approved_query,approved_passage,export_approved)
                VALUES (%s,%s,%s,'e1',%s,'graded',%s,'fixture-author',%s,%s,true)""",
                (snapshot, family, person, row["split"], int(row["grade"]), row["query"], row["passage"]))
    return snapshot


def pack(c, snapshot, *, demo=False):
    # Deny overlaps even when the duplicate record is in the hidden test split.
    # An operator must additionally check aliases and near duplicates across releases.
    overlaps = c.execute("""WITH membership AS (
          SELECT j.split, j.person_key, b.family_key, lower(trim(b.query_text)) AS q,
                 lower(trim(e.body)) AS body, lower(trim(j.approved_query)) AS aq,
                 lower(trim(j.approved_passage)) AS ap
          FROM learning.judgment j
          JOIN learning.brief b USING(snapshot_id,brief_key)
          JOIN directory.evidence e USING(snapshot_id,person_key,evidence_key)
          WHERE j.snapshot_id=%s)
        SELECT 1 FROM membership, LATERAL (VALUES
           ('person',person_key),('role',family_key),('query',q),('text',body),
           ('query',aq),('text',ap)) AS k(kind,key)
        WHERE key IS NOT NULL AND key != ''
        GROUP BY kind,key HAVING count(DISTINCT split)>1 LIMIT 1""", (snapshot,)).fetchone()
    if overlaps:
        raise ValueError("Split overlap. Inspect person, family, query and evidence membership locally.")
    groups, seen, queries, rubrics = {}, {}, {}, set()
    for key, split, query, passage, grade, rubric in c.execute("""
        SELECT brief_key,split,approved_query,approved_passage,grade,rubric_version
        FROM learning.colab_ready WHERE snapshot_id=%s
        ORDER BY brief_key, person_key""", (snapshot,)):
        if any(len(text) > 16000 for text in (query, passage)):
            raise ValueError("Shorten the approved text for the notebook.")
        if any(CONTACT.search(text) for text in (query, passage)):
            raise ValueError("Possible contact detail in approved text. Review locally.")
        for kind, text in (("query", query), ("passage", passage)):
            norm = " ".join(text.casefold().split())
            if not norm or seen.setdefault((kind, norm), split) != split:
                raise ValueError("Empty text or approved text overlaps splits.")
        if queries.setdefault(key, query) != query:
            raise ValueError("Inconsistent approved query for one brief.")
        groups.setdefault((key, split), []).append((passage, grade))
        rubrics.add(rubric)
    if {split for _, split in groups} != {"train", "validation"} or len(rubrics) != 1:
        raise ValueError("Need approved train and validation groups from one rubric.")
    rows = []
    for n, ((key, split), examples) in enumerate(groups.items()):
        if len({grade for _, grade in examples}) < 2:
            raise ValueError("Each brief needs at least two grades for preference learning.")
        if len({" ".join(p.casefold().split()) for p, _ in examples}) != len(examples):
            raise ValueError("Duplicate passage within a brief.")
        for text, grade in examples:
            rows.append(dict(group=n, split=split, query=queries[key], passage=text, grade=grade))
    if len(rows) > 50000:
        raise ValueError("Select a smaller cohort. Notebook limit is 50,000 passages.")
    body = dict(format=1, fictional=demo, rows=rows)
    encoded = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return encoded, hashlib.sha256(encoded).hexdigest()


def write_pack(payload):
    encoded, digest = payload
    folder = LOCAL / "exports"
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / f"pairs-{digest}.json"
    if target.exists():
        if target.read_bytes() != encoded:
            raise ValueError("Unexpected file at dataset path.")
    else:
        with target.open("xb") as f:
            f.write(encoded)
    print(f"Review before uploading: {target}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "start", "stop", "status", "demo", "export"])
    parser.add_argument("--snapshot", type=uuid.UUID, help="One approved source snapshot")
    args = parser.parse_args()
    if args.action == "status":
        print("running" if running() else "stopped")
        return
    if args.action == "stop":
        stop()
        return
    if (args.action == "export") != bool(args.snapshot):
        parser.error("Use --snapshot UUID exactly for the export action.")
    with opened(keep=args.action == "start") as c:
        summary(c)
        if args.action == "demo":
            with c.transaction(force_rollback=True):
                payload = pack(c, load_demo(c), demo=True)
            write_pack(payload)
            print("Fictional rows rolled back. No model or network required.")
        if args.action == "export":
            with c.transaction():
                c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                payload = pack(c, args.snapshot)
            write_pack(payload)


if __name__ == "__main__":
    main()
