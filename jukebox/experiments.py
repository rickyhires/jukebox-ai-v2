"""Fit from the same permission-checked cohort as Colab. No uploads or active model."""
from collections import defaultdict
import json

from psycopg.types.json import Jsonb

from tools.lab import pack
from .ranking import FEATURES, Lexical, LinearRanker, train, validation_score


MODEL = "local/pairwise-linear"
REVISION = "1"


def fit(conn, snapshot, *, demo=False):
    raw, digest = pack(conn, snapshot, demo=demo)
    splits = {"train": defaultdict(list), "validation": defaultdict(list)}
    for row in json.loads(raw)["rows"]:
        splits[row["split"]][row["group"]].append(row)
    train_groups = list(splits["train"].values())
    validation = list(splits["validation"].values())
    settings = dict(seed=314, steps=400, rate=0.08, decay=0.01)
    ranker = train(train_groups, **settings)
    params = dict(settings, features=FEATURES, weights=ranker.weights, fictional=demo)
    metrics = dict(train_briefs=len(train_groups), validation_briefs=len(validation),
                   lexical_ndcg10=validation_score(Lexical(), validation),
                   learned_ndcg10=validation_score(ranker, validation))
    run = conn.execute("""
        INSERT INTO learning.run
          (snapshot_id,dataset_sha256,model_id,base_revision,parameters,metrics,status)
        VALUES (%s,%s,%s,%s,%s,%s,'completed') RETURNING id""",
        (snapshot, digest, MODEL, REVISION, Jsonb(params), Jsonb(metrics))).fetchone()[0]
    return run, metrics


def load(conn, run):
    row = conn.execute("""
        SELECT snapshot_id,dataset_sha256,parameters FROM learning.run
        WHERE id=%s AND model_id=%s AND base_revision=%s AND status='completed'""",
        (run, MODEL, REVISION)).fetchone()
    if not row:
        raise ValueError("Missing, retired or incompatible local ranker.")
    snapshot, digest, params = row
    _, current = pack(conn, snapshot, demo=params["fictional"])
    if current != digest or params["features"] != list(FEATURES):
        raise ValueError("Training permissions, examples or features changed. Review this run.")
    return LinearRanker(tuple(params["weights"]))
