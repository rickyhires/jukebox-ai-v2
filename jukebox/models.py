"""Allowlisted CPU checkpoints. No third-party model files or outbound requests at runtime."""
from hashlib import sha256
import json
from uuid import UUID

from tools.database import ROOT
from . import efficient, experiments, neural
from .attribution import CheckedRanker
from .hybrid import Hybrid
from .ranking import LinearRanker

EDITION = "evidence-1"
RUN = ROOT / "benchmarks" / "runs" / EDITION
BUNDLED = {
    "clause": ("Clause network", "clause.json", "88386dc978b11f26ef45375453d46e5362eea64e574d144ef1d8c147999e20a7"),
    "trees": ("Boosted trees", "efficient.json", "78fcdfbd381e32418c39fbeb0cb4d955667ada31886cf680d40b0d5dba9bf397"),
    "linear": ("Pairwise linear", "linear.json", "b4599d9998bbaf24678d542314ec258890a413c6b0c59ac23ce3e8b4cdacccd3"),
}


def load(conn, key):
    if not key or key == "lexical":
        return None
    if key == "hybrid":
        return Hybrid(load(conn, "clause"))
    if key == "checked":
        return CheckedRanker(load(conn, "clause"))
    if key not in BUNDLED:
        return experiments.load(conn, UUID(str(key)))
    _, name, digest = BUNDLED[key]
    file = RUN / name
    if not file.is_file() or sha256(file.read_bytes()).hexdigest() != digest:
        raise ValueError("Packaged model is missing or changed. Reselect keyword matching.")
    if key == "clause":
        return neural.load(file)
    if key == "trees":
        return efficient.load(file)
    return LinearRanker(tuple(json.loads(file.read_bytes())["weights"]))


def overview():
    """Publish only aggregate metrics from the released fictional edition."""
    file = RUN / "summary.json"
    if not file.is_file():
        return None
    summary = json.loads(file.read_bytes())
    studies = []
    for slug, title, note in (
        ("evidence-1", "Generated test", "Held-out briefs from the same fictional generator used for training."),
        ("challenge-1", "Independent challenge", "Separately written fictional cases. These results informed the hybrid design."),
        ("transfer-1", "Fresh transfer test", "New fictional briefs written separately. The hybrid was frozen before scoring."),
        ("regression-1", "Regression check", "The original 900 cases reused to measure later changes. These cases were already known."),
    ):
        source = RUN.parent / slug / "summary.json"
        if source.is_file():
            data = json.loads(source.read_bytes())
            studies.append(dict(title=title, note=note, run=slug, models=data["models"],
                                briefs=data["counts"]["test"], pool=data["pool_size"]))
    return {k: summary[k] for k in ("run", "counts", "pool_size", "models", "champion", "cost_usd")} | {
        "available": ["lexical", *BUNDLED, "checked", "hybrid"], "studies": studies,
    }
