"""Lock the hybrid before a fresh, independently authored transfer check.

The public generated edition is reused here only as a regression check.
"""
import json
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from .evaluate import canonical, load_models, metrics, predict, summarize, write, read
from .report import render
from jukebox.attribution import CheckedRanker
from jukebox.hybrid import Hybrid
from jukebox.models import RUN

ROOT = Path(__file__).parent


def run(fresh):
    output = ROOT/"runs"/("transfer-1" if fresh else "regression-1")
    output.mkdir(exist_ok=False)
    if fresh:
        groups = read(ROOT/"transfer.json")
        assert len(groups) == 24 and all(len(g["rows"]) == 12 for g in groups)
        assert len({r["id"] for g in groups for r in g["rows"]}) == 288
    else:
        groups = [json.loads(s) for s in (RUN/"test.ndjson").read_bytes().splitlines()]
    models = load_models(RUN, fresh)
    if not fresh:
        models.append(("minilm", "MiniLM L6 · int8", None))
    base = next(m for k, _, m in models if k == "clause")
    models += [("checked", "Clause + attribution", CheckedRanker(base)),
               ("hybrid", "Vocabulary hybrid", Hybrid(base))]
    for _, _, model in models:
        if model:
            predict(model, "Experience designing a network", ["I designed hardware."]*12)
    results = []
    for group in groups:
        detail = dict(group, models=dict(group.get("models", {})))
        grades = [r["grade"] for r in group["rows"]]
        for key, _, model in models:
            if key in detail["models"]:
                continue
            values = predict(model, group["brief"], [r["text"] for r in group["rows"]])
            detail["models"][key] = values | metrics(grades, values["order"])
        results.append(detail)
    summary = dict(run=output.name, counts=dict(test=len(groups)), pool_size=len(groups[0]["rows"]),
                   created_utc=datetime.now(timezone.utc).isoformat(), cost_usd=0, challenger="hybrid",
                   dataset_sha256=sha256(canonical(groups)).hexdigest() if fresh else read(RUN/"summary.json")["split_hashes"]["test"],
                   models=summarize(results, models), scope="Independent synthetic transfer check" if fresh else
                   "Regression only. Six original runs reused unchanged. Test results known before this change.")
    write(output/"summary.json", summary)
    (output/"predictions.ndjson").write_bytes(b"".join(map(canonical, results)))
    print([(m["key"], round(m["ndcg10"],4), round(m["mrr"],4)) for m in summary["models"]])


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["transfer","regression"])
    run(parser.parse_args().kind == "transfer")
