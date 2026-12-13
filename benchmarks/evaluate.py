"""Paired offline model study. Preserve row-level rankings, latencies and validation choices."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import importlib.metadata
import json
import math
from pathlib import Path
import platform
from random import Random
from statistics import fmean, median
from time import perf_counter

from jukebox import efficient, neural, ranking
from .corpus import VERSION, iter_groups, SPLIT_SIZES
from .minilm import MiniLM, BASE, FILES, REVISION
from .report import render

N_BOOT = 5000
SEED = 314


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                       separators=(",", ":")) + "\n").encode("utf8")


def write(path, data):
    with path.open("xb") as file:
        file.write(canonical(data))


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


class BM25:
    """Okapi BM25 with nonnegative Robertson IDF calculated over the supplied pool."""
    def score_many(self, query, texts):
        docs = [Counter(ranking.words(t)) for t in texts]
        df = Counter(t for doc in docs for t in doc)
        avg = fmean(d.total() for d in docs) or 1
        idf = {t: math.log1p((len(docs)-df[t]+.5)/(df[t]+.5)) for t in sorted(set(ranking.words(query)))}
        return [sum(w*(d[t]*2.2)/(d[t]+1.2*(.25+.75*d.total()/avg)) for t,w in idf.items() if t in d)
                for d in docs]


def load_models(path, pretrained):
    models = [
        ("lexical", "Keyword overlap", ranking.Lexical()),
        ("bm25", "BM25", BM25()),
        ("linear", "Pairwise linear", ranking.LinearRanker(tuple(read(path/"linear.json")["weights"]))),
        ("trees", "Boosted trees", efficient.load(path/"efficient.json")),
        ("clause", "Clause network", neural.load(path/"clause.json")),
    ]
    if pretrained:
        models.append(("minilm", "MiniLM L6 · int8", MiniLM()))
    return models


def predict(model, brief, texts):
    start = perf_counter()
    scores = (model.score_many(brief, texts) if hasattr(model, "score_many")
              else [model.score(brief, t) for t in texts])
    if len(scores) != len(texts) or any(not math.isfinite(s) for s in scores):
        raise ValueError("Incomplete or invalid model output")
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    return dict(scores=scores, order=order, ms=(perf_counter()-start)*1000)


def metrics(grades, order):
    if sorted(order) != list(range(len(grades))):
        raise ValueError("Ranking must include each passage exactly once")
    labels = [grades[i] for i in order]
    return dict(ndcg10=ranking.ndcg10(labels, grades),
                precision10=sum(g >= 2 for g in labels[:10])/10,
                mrr=next((1/i for i,g in enumerate(labels,1) if g >= 2), 0.))


def paired_ci(differences):
    """Resample role families as blocks. Each family contributes equal weight."""
    rng = Random(SEED)
    means = [fmean(differences[k]) for k in sorted(differences)]
    samples = sorted(fmean(rng.choices(means, k=len(means))) for _ in range(N_BOOT))
    return [samples[int(.025*N_BOOT)], samples[math.ceil(.975*N_BOOT)-1]]


def summarize(details, models):
    out = []
    for key, label, _ in models:
        rows = [d["models"][key] for d in details]
        diffs = defaultdict(list)
        for d, r in zip(details, rows):
            diffs[d["family"]].append(r["ndcg10"] - d["models"]["lexical"]["ndcg10"])
        times = sorted(r["ms"] for r in rows)
        change = [v for group in diffs.values() for v in group]
        out.append(dict(key=key, label=label, delta=fmean(change), ci=paired_ci(diffs),
                        p50_ms=median(times), p95_ms=times[math.ceil(len(times)*.95)-1],
                        wins=sum(v>1e-10 for v in change), losses=sum(v< -1e-10 for v in change),
                        **{metric: fmean(r[metric] for r in rows) for metric in ("ndcg10", "precision10", "mrr")}))
    return out


def score_split(path, split, models, groups):
    details = []
    with (path / f"{split}.ndjson").open("xb") as file:
        for i, g in enumerate(groups):
            texts = [r["text"] for r in g["rows"]]
            grades = [r["grade"] for r in g["rows"]]
            results = {}
            offset = i % len(models)
            for key, _, model in models[offset:] + models[:offset]:
                record = predict(model, g["brief"], texts)
                results[key] = record | metrics(grades, record["order"])
            entry = dict(g, models=results)
            details.append(entry)
            file.write(canonical(entry))
            if (i+1) % 100 == 0:
                file.flush()
                print(split, i+1, flush=True)
    return details


def evaluate(path, pretrained=True):
    started = datetime.now(timezone.utc).isoformat()
    models = load_models(path, pretrained)
    history = read(path/"clause_history.json")
    if any((path/file).exists() for file in ("dev.ndjson","test.ndjson","selection.json","summary.json")):
        raise FileExistsError("Keep prior runs intact. Choose a fresh run directory.")
    combined = sha256()
    digests = {}
    def corpus(split):
        groups = list(iter_groups(split))
        raw = b"".join(map(canonical, groups))
        combined.update(raw)
        digests[split] = sha256(raw).hexdigest()
        if split != "test" and history[split+"_sha256"] != digests[split]:
            raise ValueError("Training and benchmark corpora differ")
        return groups
    warm = corpus("train")[0]
    for _, _, model in models:
        for _ in range(3):
            predict(model, warm["brief"], [row["text"] for row in warm["rows"]])
    dev = summarize(score_split(path, "dev", models, corpus("dev")), models)
    # Only a frozen CPU contender usable in the app can ship, with an interactive time budget.
    eligible = [m for m in dev if m["key"] in ("lexical", "linear", "trees", "clause")
                and m["p95_ms"] <= 100]
    winner = max(eligible, key=lambda m: m["ndcg10"])["key"]
    selection = dict(champion=winner, dev=dev, split_hashes=dict(digests),
                     rule="Highest development nDCG@10 among built-in CPU rankers at p95 <= 100 ms per pool")
    write(path/"selection.json", selection)
    print("Frozen selection", winner, [(m["key"], round(m["ndcg10"],4)) for m in dev], flush=True)
    test = score_split(path, "test", models, corpus("test"))
    summary = dict(run=path.name, edition=VERSION, created_utc=started, counts=SPLIT_SIZES, pool_size=30,
                   dataset_sha256=combined.hexdigest(), split_hashes=digests, cost_usd=0.,
                   models=summarize(test, models), champion=winner,
                   bootstrap=dict(unit="family", samples=N_BOOT, seed=SEED, confidence=.95),
                   python=platform.python_version(), system=platform.system(), architecture=platform.machine(),
                   packages={k: importlib.metadata.version(k) for k in
                             (["numpy","onnxruntime","tokenizers"] if pretrained else ["numpy"])},
                   pretrained=dict(base=BASE, revision=REVISION, sha256=FILES) if pretrained else None)
    write(path/"summary.json", summary)
    render(summary, test, path/"report.html")
    entries = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(path.iterdir()) if p.is_file()}
    write(path/"sha256.json", entries)
    print(json.dumps(summary["models"], indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--skip-pretrained", action="store_true")
    args = parser.parse_args()
    evaluate(args.path, not args.skip_pretrained)
