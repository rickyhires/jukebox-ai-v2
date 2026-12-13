"""Local search and model workbench. Run with python -m jukebox."""
import argparse
import csv
from dataclasses import asdict
from datetime import date
import json
from pathlib import Path
from uuid import UUID

import psycopg

from tools.database import opened
from . import experiments, models, projects
from .demo import demo, summary
from .directory import import_csv
from .plan import draft, read_json
from .query import search_snapshot
from .search import Budget


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    actions = root.add_subparsers(dest="command", required=True)
    walk = actions.add_parser("demo", help="Run the fictional search and CPU model, then roll back.")
    walk.add_argument("--json", action="store_true")

    ingest = actions.add_parser("import", help="Preview a directory CSV. Publish explicitly to keep it.")
    ingest.add_argument("file", type=Path)
    ingest.add_argument("--source", required=True)
    ingest.add_argument("--revision", required=True)
    ingest.add_argument("--as-of", required=True, type=date.fromisoformat)
    ingest.add_argument("--mapping", type=Path, help="JSON mapping canonical names to file headers.")
    ingest.add_argument("--publish", action="store_true")

    query = actions.add_parser("search", help="Run a plan, keyword query or saved project.")
    query.add_argument("snapshot", type=UUID)
    source = query.add_mutually_exclusive_group(required=True)
    source.add_argument("--plan", type=Path)
    source.add_argument("--query", help="Keywords only. Use a reviewed plan for mandatory conditions.")
    source.add_argument("--project")
    query.add_argument("--version", type=int)
    query.add_argument("--model", help="clause, checked, hybrid, trees, linear, lexical or a local training run UUID.")
    query.add_argument("--pool", type=int, default=Budget.pool)
    query.add_argument("--assess", type=int, default=Budget.assess)
    query.add_argument("--display", type=int, default=Budget.display)
    query.add_argument("--passages", type=int, default=Budget.passages,
                       help="Maximum model-scored excerpts per person.")

    save = actions.add_parser("save-plan", help="Append a project version or restore an earlier one.")
    change = save.add_mutually_exclusive_group(required=True)
    change.add_argument("--plan", type=Path)
    change.add_argument("--restore", type=int)
    save.add_argument("--expected", type=int, default=0, help="Current version. Use 0 for new projects.")

    review = actions.add_parser("review", help="Record a human shortlist action.")
    listing = actions.add_parser("shortlist", help="Read current shortlist as JSON.")
    for action in (save, review, listing):
        action.add_argument("snapshot", type=UUID)
        action.add_argument("project")
    review.add_argument("version", type=int)
    review.add_argument("person")
    review.add_argument("action", choices=("save", "remove", "skip"))
    review.add_argument("--reviewer", required=True)

    fit = actions.add_parser("train", help="Train a CPU passage ranker on an approved review cohort.")
    fit.add_argument("snapshot", type=UUID, help="Reviewed cohort UUID from tools/import_reviews.py.")
    return root


def execute(conn, args):
    if args.command == "demo":
        report = demo(conn)
        return report if args.json else summary(report)
    if args.command == "import":
        mapping = read_json(args.mapping) if args.mapping else None
        with args.file.open(encoding="utf-8-sig", newline="") as file:
            info = import_csv(conn, file, source=args.source, revision=args.revision,
                              as_of=args.as_of, mapping=mapping, publish=args.publish, report=True)
        return dict(published=args.publish, snapshot=info["snapshot"], visible=info["people"],
                    with_city=info["cities"], with_jobs=info["with_jobs"],
                    with_passages=info["with_passages"], complete_history=info["complete_history"])
    snapshot = args.snapshot
    if args.command == "search":
        version = None
        if args.project is not None:
            version, plan = projects.get_plan(conn, snapshot, args.project, args.version)
        else:
            if args.version is not None:
                raise ValueError("Use --version with --project.")
            plan = read_json(args.plan) if args.plan else draft(args.query)
        budget = Budget(args.pool, args.assess, args.display, args.passages)
        scorer = models.load(conn, args.model)
        result = search_snapshot(conn, snapshot, plan, budget=budget, scorer=scorer)
        return dict(project=args.project, version=version, model=args.model, **asdict(result))
    if args.command == "save-plan":
        plan = (read_json(args.plan) if args.plan else
                projects.get_plan(conn, snapshot, args.project, args.restore)[1])
        version = projects.save_plan(conn, snapshot, args.project, plan, expected=args.expected)
        return dict(project=args.project, version=version)
    if args.command == "review":
        event = projects.review(conn, snapshot, args.project, args.version, args.person,
                                args.action, args.reviewer)
        return dict(review=event, action=args.action)
    if args.command == "shortlist":
        return projects.shortlist(conn, snapshot, args.project)
    if args.command == "train":
        run, metrics = experiments.fit(conn, snapshot)
        return dict(run=run, validation=metrics, active=False)
    raise ValueError("Unknown command.")


def main():
    cli = parser()
    args = cli.parse_args()
    preview = args.command == "import" and not args.publish
    try:
        with opened() as conn, conn.transaction(force_rollback=preview):
            if args.command in ("search", "shortlist", "train"):
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            output = execute(conn, args)
    except (ValueError, OSError, csv.Error) as exc:
        cli.error(str(exc))
    except psycopg.Error as exc:
        cli.error(f"Database operation failed ({exc.sqlstate}). Check the local cluster and inputs.")
    print(output if isinstance(output, str) else json.dumps(output, default=str, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
