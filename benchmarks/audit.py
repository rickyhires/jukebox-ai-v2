"""Separate out-of-template check. Re-evaluate all frozen models and the post-study rule."""
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from .evaluate import canonical, load_models, predict, metrics, summarize, write
from jukebox.attribution import CheckedRanker
from jukebox.models import RUN

ROOT = Path(__file__).parent
AUDIT = ROOT / "runs" / "challenge-1"


def audit():
    groups = json.loads((ROOT / "challenge.json").read_text(encoding="utf8"))
    assert len(groups) == 20 and all(len(g["rows"]) == 12 for g in groups)
    assert len({r["id"] for g in groups for r in g["rows"]}) == 240
    models = load_models(RUN, True)
    base = next(m for k, _, m in models if k == "clause")
    models.append(("checked", "Clause network + attribution check", CheckedRanker(base)))
    for _, _, m in models:
        predict(m, "Experience designing a network", ["I designed hardware."] * 12)
    results = []
    for g in groups:
        detail = dict(g, models={})
        for key, _, model in models:
            values = predict(model, g["brief"], [r["text"] for r in g["rows"]])
            grades = [r["grade"] for r in g["rows"]]
            detail["models"][key] = values | metrics(grades, values["order"])
        results.append(detail)
    summary = dict(run="challenge-1", counts={"test": len(groups)}, pool_size=12, cost_usd=0,
                   dataset_sha256=sha256(canonical(groups)).hexdigest(), models=summarize(results, models),
                   scope="Independent AI-authored fictional passages. Diagnostic only. No tuning on this set.")
    AUDIT.mkdir(exist_ok=False)
    write(AUDIT/"summary.json", summary)
    (AUDIT/"predictions.ndjson").write_bytes(b"".join(map(canonical, results)))
    print([(r["key"],round(r["ndcg10"],4)) for r in summary["models"]])


if __name__ == "__main__":
    audit()
