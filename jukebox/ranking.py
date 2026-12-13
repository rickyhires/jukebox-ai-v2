"""Local passage relevance. A score orders excerpts and cannot establish a fact."""
from collections import defaultdict
from dataclasses import dataclass
import hashlib
import math
import random
import re
from statistics import fmean
from typing import Protocol


class Scorer(Protocol):
    def score(self, query: str, passage: str) -> float: ...


def words(text):
    return tuple(re.findall(r"\w+(?:[+#]+|(?:[.-]\w+)*)", text.casefold()))


def coverage(query, passage):
    return len(query & passage) / max(1, len(query))


class Lexical:
    def score(self, query, passage):
        return coverage(set(words(query)), set(words(passage)))


FEATURES = ("term_recall", "term_precision", "prefix_recall", "bigram_recall",
            "trigram_cosine", "opening_term")
BASELINE = (1.0, 0.0, 0.0, 0.0, 0.0, 0.0)


def features(query, passage):
    q, p = words(query), words(passage)
    a, b = set(q), set(p)
    qa, pb = ({token[:5] for token in terms} for terms in (a, b))
    ga, gb = ({token[i:i+3] for token in terms for i in range(len(token)-2)}
              for terms in (a, b))
    return (
        coverage(a, b), coverage(b, a), coverage(qa, pb),
        coverage(set(zip(q, q[1:])), set(zip(p, p[1:]))),
        len(ga & gb) / math.sqrt(max(1, len(ga) * len(gb))),
        float(bool(q and p and q[0] == p[0])),
    )


@dataclass(frozen=True)
class LinearRanker:
    weights: tuple[float, ...]

    def __post_init__(self):
        if (len(self.weights) != len(FEATURES)
                or any(type(w) not in (int, float) or not math.isfinite(w) for w in self.weights)):
            raise ValueError("Invalid passage model weights.")

    def score(self, query, passage):
        return math.sumprod(self.weights, features(query, passage))


def train(groups, *, seed=314, steps=400, rate=0.08, decay=0.01):
    """Sample one brief and two distinct grades uniformly per pairwise logistic update."""
    batches = []
    for group in groups:
        grades = defaultdict(list)
        for row in group:
            if row["split"] != "train":
                raise ValueError("Only training rows may update weights.")
            grades[row["grade"]].append(features(row["query"], row["passage"]))
        if len(grades) < 2:
            raise ValueError("Need a pair of distinct grades per brief.")
        batches.append(grades)
    if not batches:
        raise ValueError("Missing training groups.")
    rng = random.Random(seed)
    weights = list(BASELINE)
    for _ in range(steps):
        grades = rng.choice(batches)
        low, high = sorted(rng.sample(sorted(grades), 2))
        diff = [a-b for a, b in zip(rng.choice(grades[high]), rng.choice(grades[low]))]
        margin = math.sumprod(weights, diff)
        scale = 1 / (1 + math.exp(min(700, margin)))
        for i, delta in enumerate(diff):
            weights[i] += rate * (scale * delta - decay * weights[i])
    return LinearRanker(tuple(weights))


def ndcg10(grades, ideal):
    def gain(values):
        return sum((2**g - 1) / math.log2(i+2) for i, g in enumerate(values[:10]))
    denominator = gain(sorted(ideal, reverse=True))
    return gain(grades) / denominator if denominator else 0.0


def validation_score(model: Scorer, groups):
    """Mean per-brief passage nDCG. Tie-breaking mirrors the Colab notebook."""
    scores = []
    for group in groups:
        if any(row["split"] != "validation" for row in group):
            raise ValueError("Expected only validation groups.")
        ranked = sorted(group, key=lambda r: (
            -model.score(r["query"], r["passage"]),
            hashlib.sha256(r["passage"].encode()).digest(),
        ))
        scores.append(ndcg10([r["grade"] for r in ranked], [r["grade"] for r in group]))
    return fmean(scores)
