"""Validate a reviewed, minimized CSV locally. Only --commit-approved persists it."""
import argparse
import csv
from datetime import date
from pathlib import Path

import psycopg

from database import opened
from lab import pack

FIELDS = ("split", "family", "brief_key", "person_key", "query", "grade", "passage",
          "reviewer_key", "allow_export")


def import_reviews(c, file, *, source, revision, as_of, rubric):
    """Caller controls the transaction. The file contains pre-reviewed text only."""
    if any(not v.strip() for v in (source, revision, rubric)):
        raise ValueError("Supply the source, revision and rubric identifiers.")
    reader = csv.DictReader(file)
    if reader.fieldnames != list(FIELDS):
        raise ValueError("Expected header " + ",".join(FIELDS))
    snapshot = c.execute("""INSERT INTO directory.snapshot
        (source_key, revision, as_of, mapping, training_allowed, colab_allowed)
        VALUES (%s, %s, %s, '{"format":"reviewed-v1"}', true, true) RETURNING id""",
        (source, revision, as_of)).fetchone()[0]
    briefs, reviewed = {}, set()
    for i, row in enumerate(reader, 1):
        if i > 50000:
            raise ValueError("Use a smaller reviewed cohort. Limit is 50,000 rows.")
        if None in row or any(not (v or "").strip() or "\0" in v for v in row.values()):
            raise ValueError(f"Row {i} has missing, extra or invalid fields.")
        split, family, brief, person, query, grade, passage, reviewer, approval = (
            row[key].strip() for key in FIELDS
        )
        if (split not in ("train", "validation", "test") or grade not in ("0", "1", "2", "3")
                or approval not in ("yes", "no") or (split == "test" and approval != "no")):
            raise ValueError(f"Check split, grade and allow_export on row {i}.")
        if len(query) > 16000 or len(passage) > 16000:
            raise ValueError(f"Shorten the reviewed text on row {i}.")
        if (brief, person) in reviewed:
            raise ValueError(f"Duplicate person within brief on row {i}.")
        reviewed.add((brief, person))
        if brief not in briefs:
            c.execute("""INSERT INTO learning.brief
                (snapshot_id,brief_key,family_key,query_text,rubric_version)
                VALUES (%s,%s,%s,%s,%s)""", (snapshot, brief, family, query, rubric))
            briefs[brief] = (family, query)
        elif briefs[brief] != (family, query):
            raise ValueError(f"Inconsistent family or question on row {i}.")
        allowed = approval == "yes"
        c.execute("""INSERT INTO directory.person AS p(snapshot_id,person_key,training_allowed)
                     VALUES (%s,%s,%s) ON CONFLICT (snapshot_id,person_key)
                     DO UPDATE SET training_allowed=p.training_allowed OR EXCLUDED.training_allowed""",
                  (snapshot, person, allowed))
        evidence = f"review-{i}"
        c.execute("""INSERT INTO directory.evidence
            (snapshot_id,person_key,evidence_key,source_ref,observed_on,body)
            VALUES (%s,%s,%s,%s,%s,%s)""", (snapshot, person, evidence, evidence, as_of, passage))
        c.execute("""INSERT INTO learning.judgment
            (snapshot_id,brief_key,person_key,evidence_key,split,state,grade,reviewer_key,
             approved_query,approved_passage,export_approved)
            VALUES (%s,%s,%s,%s,%s,'graded',%s,%s,%s,%s,%s)""",
            (snapshot, brief, person, evidence, split, int(grade), reviewer,
             query if allowed else None, passage if allowed else None, allowed))
    # Both dry runs and committed imports must pass the same export preflight.
    _, digest = pack(c, snapshot)
    return snapshot, digest, len(reviewed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--source", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--rubric", required=True)
    parser.add_argument("--commit-approved", action="store_true",
                        help="Store reviewed rows and authorize training and Colab for rows marked yes.")
    args = parser.parse_args()
    try:
        with args.file.open(encoding="utf-8-sig", newline="") as fh, opened() as c:
            with c.transaction(force_rollback=not args.commit_approved):
                snapshot, digest, count = import_reviews(c, fh, source=args.source, revision=args.revision,
                                                         as_of=args.as_of, rubric=args.rubric)
    except psycopg.errors.UniqueViolation:
        parser.error("Duplicate source revision or identifier. Check your local inputs.")
    except psycopg.Error as exc:
        parser.error(f"Database rejected the import ({exc.sqlstate}). No rows committed.")
    except (ValueError, csv.Error, OSError) as exc:
        parser.error(str(exc))
    print(count, "reviewed rows checked. Export SHA-256", digest)
    if args.commit_approved:
        print("Saved locally. Snapshot", snapshot)
    else:
        print("Dry run rolled back. No file exported.")


if __name__ == "__main__":
    main()
