"""Build a portable comparison without changing any frozen runs."""
import json
from .report import render
from jukebox.models import RUN, overview


def records(path):
    with path.open("rb") as source:
        return [json.loads(line) for line in source]


def build():
    summary = json.loads((RUN / "summary.json").read_bytes())
    cases = records(RUN / "test.ndjson")
    extra = []
    for study in overview()["studies"][1:]:
        directory = RUN.parent / study["run"]
        data = json.loads((directory / "summary.json").read_bytes())
        details = records(directory / "predictions.ndjson")
        entry = dict(title=study["title"], summary=data, focus=data.get("challenger", "clause"))
        if study["run"] == "regression-1":
            # Only store the two extra rankers. Verify every reused prediction first.
            additions = {}
            for original, current in zip(cases, details, strict=True):
                new = {k: v for k, v in current["models"].items() if k not in original["models"]}
                if current != original | {"models": original["models"] | new}:
                    raise ValueError("Regression does not match original test")
                additions[current["id"]] = new
            entry["additions"] = additions
        else:
            entry["details"] = details
        extra.append(entry)
    if len(extra) != 3:
        raise ValueError("All three follow-up studies are required")
    return render(summary, cases, RUN.parent / "comparison.html", studies=extra)


if __name__ == "__main__":
    print(build())
