"""Record a private notebook result against a still-approved local training export."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import uuid

from psycopg.types.json import Jsonb

from database import opened
from lab import pack

SCORES = ("validation_passage_ndcg10_before", "validation_passage_ndcg10_after")
MODEL = "cross-encoder/ms-marco-MiniLM-L6-v2"
REVISION = "233902d25c440f23af6f7d6e94d2946bac0bee0a"


def record(c, snapshot, result):
    if not isinstance(result, dict) or result.get("fictional") is not False:
        raise ValueError("Only non-demo exports can enter the run ledger.")
    if result.get("base") != MODEL or result.get("revision") != REVISION:
        raise ValueError("Unexpected model or revision.")
    if result.get("mode") not in ("head", "fine_tune") or result.get("objective") != "pairwise_softplus":
        raise ValueError("Unrecognized training recipe.")
    for key, cap in (("steps", 1000), ("pairs_per_batch", 16), ("max_tokens", 512)):
        if type(result.get(key)) != int or not 1 <= result[key] <= cap:
            raise ValueError(f"Invalid {key} in the run report.")
    for key in SCORES:
        if type(result.get(key)) not in (int, float) or not 0 <= result[key] <= 1:
            raise ValueError("Expected both validation scores between zero and one.")
    for key in ("lr", "training_and_validation_seconds", "weight_decay"):
        if type(result.get(key)) not in (int, float) or not math.isfinite(result[key]) or result[key] < 0:
            raise ValueError(f"Missing or invalid {key}.")
    if type(result.get("seed")) != int:
        raise ValueError("Expected a numeric seed.")
    for key in ("optimizer", "gpu", "torch", "transformers"):
        if not isinstance(result.get(key), str) or not 1 <= len(result[key]) <= 128:
            raise ValueError(f"Missing or invalid {key}.")
    _, digest = pack(c, snapshot)
    if digest != result.get("dataset_sha256"):
        raise ValueError("Snapshot no longer matches the training data. Check revision and permissions.")
    report_hash = hashlib.sha256(json.dumps(result, sort_keys=True, allow_nan=False).encode()).hexdigest()
    prior = c.execute("""SELECT id FROM learning.run WHERE snapshot_id=%s
                      AND parameters->>'report_sha256'=%s""", (snapshot, report_hash)).fetchone()
    if prior:
        return prior[0]
    params = {k: result[k] for k in ("mode", "seed", "steps", "pairs_per_batch", "max_tokens", "lr",
              "optimizer", "objective", "weight_decay", "gpu", "torch", "transformers")}
    params["report_sha256"] = report_hash
    metrics = {k: result[k] for k in (*SCORES, "training_and_validation_seconds")}
    return c.execute("""INSERT INTO learning.run
        (snapshot_id,dataset_sha256,model_id,base_revision,parameters,metrics,status)
        VALUES (%s,%s,%s,%s,%s,%s,'completed') RETURNING id""",
        (snapshot, digest, MODEL, REVISION, Jsonb(params), Jsonb(metrics))).fetchone()[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=uuid.UUID, required=True)
    parser.add_argument("report", type=Path, help="A run.json from the notebook")
    args = parser.parse_args()
    try:
        with args.report.open("rb") as fh:
            data = fh.read(32769)
        if len(data) > 32768:
            raise ValueError("Run report too large.")
        result = json.loads(data)
        with opened() as c, c.transaction():
            c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
            run_id = record(c, args.snapshot, result)
        print("Recorded experimental metrics only. Run ID", run_id)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
