"""A rollback-only walkthrough of the separate directory and learning fixtures."""
from dataclasses import asdict
from datetime import date
from uuid import uuid4

from tools.database import ROOT
from tools.lab import load_demo
from . import experiments, projects
from .directory import import_csv, read_directory
from .evaluation import score_search
from .plan import read_json
from .search import search


def demo(conn):
    examples = ROOT / "examples"
    with conn.transaction(force_rollback=True):
        with (examples / "directory.csv").open(encoding="utf-8", newline="") as file:
            snapshot = import_csv(conn, file, source="fictional", revision=str(uuid4()),
                                  as_of=date(2026, 9, 30))
        directory = read_directory(conn, snapshot)
        plan = read_json(examples / "role.json")
        version = projects.save_plan(conn, snapshot, "platform", plan)
        first = search(directory, plan)
        scores = score_search(first.results, read_json(examples / "answers.json"))
        if first.results:
            projects.review(conn, snapshot, "platform", version, first.results[0].person,
                            "save", "fixture-reviewer")
        revised = dict(plan, preferences=plan["preferences"][::-1])
        projects.save_plan(conn, snapshot, "platform", revised, expected=version)
        _, restored = projects.get_plan(conn, snapshot, "platform", version)
        projects.save_plan(conn, snapshot, "platform", restored, expected=2)
        shorter = read_json(examples / "role.json")
        shorter["require"]["all"][2]["min_months"] = 48

        run, metrics = experiments.fit(conn, load_demo(conn), demo=True)
        experimental = search(directory, plan, scorer=experiments.load(conn, run))

        def order(result):
            return [row.person for row in result.results]

        return dict(search=asdict(first), scores=scores, mentoring_first=order(search(directory, revised)),
                    restored=order(search(directory, restored)), four_years=order(search(directory, shorter)),
                    shortlist=projects.shortlist(conn, snapshot, "platform"),
                    passage_validation=metrics, experimental_order=order(experimental),
                    experimental_assessments=experimental.counts["model_assessed"])


def summary(report):
    result = report["search"]
    counts = result["counts"]
    lines = [
        f"Fictional directory | {result['as_of']} | {counts['visible']} people",
        f"{counts['confirmed']} confirmed, {counts['unverified']} unverified, {counts['excluded']} excluded",
        "",
    ]
    for i, row in enumerate(result["results"], 1):
        evidence = ", ".join(f"{signal['name']} {signal['strength']} [{signal['citation']['key']}]"
                             for signal in row["preferences"] if signal["citation"])
        contact = " | do not contact" if row["contact_allowed"] is False else ""
        lines.append(f"{i}. {row['person']} | {evidence}{contact}")
    for key, checks in result["unverified"].items():
        missing = ", ".join(c["detail"] or c["rule"] for c in checks["children"] if c["state"] == "unknown")
        lines.append(f"   {key} | unverified | {missing}")
    metrics = report["passage_validation"]
    lines += [
        "",
        "Mentoring first     " + " > ".join(report["mentoring_first"]),
        "Restored priorities " + " > ".join(report["restored"]),
        "Four-year minimum   " + " > ".join(report["four_years"]),
        "Saved for review    " + ", ".join(row["person"] for row in report["shortlist"]),
        "",
        f"Public case | cited nDCG@10 {report['scores']['cited_ndcg10']:.3f}"
        f" | useful per 10 slots {report['scores']['cited_precision10']*10:.0f}",
        f"Passage validation on {metrics['validation_briefs']} fictional briefs"
        f" | lexical {metrics['lexical_ndcg10']:.3f} | learned {metrics['learned_ndcg10']:.3f}",
        "Experiment only. Demo records, model and reviews rolled back.",
    ]
    return "\n".join(lines)
