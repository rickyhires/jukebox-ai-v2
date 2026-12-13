"""Fit and retain both CPU rankers before any test-set scoring."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from jukebox import efficient, ranking
from .corpus import iter_groups


def fit(path):
    path.mkdir(exist_ok=False, parents=True)
    train, dev = list(iter_groups("train")), list(iter_groups("dev"))
    start = perf_counter()
    model, history = efficient.train(train, dev)
    history["seconds"] = perf_counter()-start
    model.save(path / "efficient.json")
    (path / "history.json").write_text(json.dumps(history, indent=2), encoding="utf8")
    print({k: v for k, v in history.items() if k != "trace"}, flush=True)
    start = perf_counter()
    groups = [[dict(query=g["brief"], passage=r["text"], grade=r["grade"], split="train")
               for r in g["rows"]] for g in train]
    params = dict(steps=4000, seed=314)
    linear = ranking.train(groups, **params)
    (path / "linear.json").write_text(json.dumps(dict(weights=linear.weights, params=params,
        seconds=perf_counter()-start, features=ranking.FEATURES), indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    fit(parser.parse_args().path)
