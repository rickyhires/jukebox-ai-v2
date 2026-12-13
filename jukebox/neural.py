"""Compact sentence-level evidence network. Float weights and a train-only word association table."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re

VERSION = "jukebox/clause-v1"
HIDDEN = 24
WIDTH = 12
_WORD = re.compile(r"\w+(?:[+#]+|(?:[.-]\w+)*)")
_BREAK = re.compile(r"[;!?\n]|\.(?=\s|$)|\b(?:but|whereas|however|although)\b", re.I)
_STOP = set("""an a of the on from or and to with for in by at where using used us i we my was were had
have in as their is has our his her this that be which someone person need who candidates people team
find seeking candidate experience prefer preferred prioritise prioritize preference looking role required
should must needs work working please someone based""".split())


def _bag(text):
    return {t for t in _WORD.findall(text.casefold()) if not t.isnumeric()}


def _ratio(a, b):
    return len(a & b) / max(1, len(a))


def learn_vocabulary(groups):
    """Use only training passages. Estimate cross-term affinities from positive co-occurrence."""
    query_df, doc_df, paired = Counter(), Counter(), defaultdict(Counter)
    family_terms = defaultdict(set)
    for group in groups:
        q = _bag(group["brief"]) - _STOP
        seen = set()
        for r in group["rows"]:
            terms = _bag(r["text"])
            family_terms[group["family"]].update(terms)
            if r["grade"] >= 2:
                seen.update(terms)
        query_df.update(q)
        doc_df.update(seen)
        for t in q:
            paired[t].update(seen)
    # Very common cross-family terms can identify how a claim was made.
    count = Counter(t for terms in family_terms.values() for t in terms)
    common = sorted(t for t in count if count[t] >= max(3, len(family_terms) // 2) and t not in _STOP)
    table = {}
    for t in sorted(paired):
        if query_df[t] < 4 or query_df[t] > len(groups) * .35:
            continue
        candidates = {u: round(n / math.sqrt(query_df[t]*doc_df[u]), 5)
                      for u, n in paired[t].items()
                      if t != u and u not in _STOP and n >= 4 and doc_df[u] < len(groups)*.4}
        related = sorted(((-s, u) for u, s in candidates.items() if s >= .23))[:6]
        if related:
            table[t] = {u: -s for s, u in related}
    return common, table


def _prepare(brief, table):
    raw = _bag(brief)
    q = raw - _STOP
    names = {t.casefold() for t in _WORD.findall(brief) if t != t.lower()} & q
    return raw, q, names, [(t, table.get(t, {})) for t in sorted(q)]


def _inputs(query, passage, common):
    raw, q, names, affinities = query
    seen = _bag(passage)
    sentences = []
    for sentence in _BREAK.split(passage):
        terms = _bag(sentence)
        if not terms:
            continue
        content = terms - _STOP
        soft = [1. if t in terms else max((w for u,w in matches.items() if u in terms), default=0.)
                for t, matches in affinities]
        soft_avg = sum(soft) / max(1, len(q))
        values = [
            _ratio(raw, terms), _ratio(q, terms), _ratio(names, terms),
            _ratio(q - names, terms), _ratio(content, q), _ratio(q, seen),
            soft_avg, soft_avg - _ratio(q, terms), min(1., len(q & terms)/5),
            min(1., len(terms)/24), float(bool(names & terms)), float(bool(names)),
        ]
        sentences.append((values, [i for i, t in enumerate(common) if t in terms]))
    return sentences or [([0.] * WIDTH, [])]


@dataclass(frozen=True)
class ClauseRanker:
    common: list
    associations: dict
    weights: list
    bias: list
    output: list

    def score_many(self, brief, texts):
        query = _prepare(brief, self.associations)
        def sentence_score(x, active):
            values = [math.tanh(math.sumprod(w[:WIDTH], x) + b + sum(w[WIDTH+i] for i in active))
                      for w, b in zip(self.weights, self.bias)]
            return math.sumprod(values, self.output)
        return [max(sentence_score(x, a) for x, a in _inputs(query, text, self.common)) for text in texts]

    def score(self, brief, text):
        return self.score_many(brief, [text])[0]


def load(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.pop("format", None) != VERSION:
        raise ValueError("Unsupported clause network.")
    model = ClauseRanker(**data)
    arrays = [*model.weights, model.bias, model.output]
    if (len(model.weights) != HIDDEN or len(model.bias) != HIDDEN or len(model.output) != HIDDEN
            or any(len(w) != WIDTH + len(model.common) for w in model.weights)
            or not all(math.isfinite(v) for a in arrays for v in a)):
        raise ValueError("Invalid clause network parameters.")
    return model
