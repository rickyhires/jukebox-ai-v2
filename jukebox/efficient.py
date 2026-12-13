"""Small pairwise boosted passage ranker. Inference uses only the standard library.

Scores are relative priorities for a human reader. No learned score establishes a
fact, confirms eligibility or overrides a permission. Training needs NumPy.
"""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re

from .ranking import coverage, ndcg10, words


FORMAT = "jukebox/efficient-v1"
_BINS = 32
_DEPTH = 3
_RATE = 0.18
_L2 = 1.0
_MAX_TREES = 64
_STOP = frozenset("""
a an the my we i they he she our his her their this that which whom who someone
person professional people candidate candidates looking find wanted seeking need
should must has have had can could would be been were are was is do did done
for at to in on as by from about and or of across through into with within using
use used uses via work worked working experience experienced background projects
project please prefer preferred preferably ideally required able ability skills
""".split())

# Shared English action families normalize common paraphrases. Final ordering and
# interactions are learned from pairwise grades. Keep distinct technologies separate.
_FAMILIES = (
    "own owns owning owner owned ownership accountable responsible responsibility",
    "lead leads leader leaders led leading leadership direct directed directing manage managed managing "
    "oversaw oversee spearheaded headed drove drive ran coordinated",
    "deliver shipped delivered delivery delivering launched rolled release released deploying "
    "deployed deploy deployment productionized",
    "build built building implementation implement implemented implementing developed created "
    "wrote coded designed architected engineered authored",
    "assist assists assisted assisting helped help support supported supporting collaborated "
    "contributed contributing partnered participated",
    "observe observed shadowed shadow attended watched exposure familiar familiarity learned "
    "studied training course workshop certification explored",
    "plan planned planning proposed proposal intended future potential scheduled prospective",
    "migrate migrated migrating migration moved moving transferred transition transitioned",
    "improve improved improving improvements optimization optimized optimizing enhanced",
    "reduce reduced reducing decrease decreased cut lowered",
    "increase increased increasing grow grew raised boosted",
    "mentor mentors mentoring mentored coach coached coaching trained",
    "automate automated automation automating",
    "test tests tested testing validation validate validated",
    "operate operations operated maintaining maintained maintain",
    "analyze analyzed analysing analyzing analysis analytics",
    "report reporting reports reported",
    "produce production live prod",
    "prototype prototypes prototyped piloted pilot poc sandbox demo experiment trial",
    "customer client customers clients",
    "enterprise corporate enterprises",
    "healthcare health clinical hospital hospitals medical",
    "finance banking financial bank banks fintech",
    "kubernetes k8s",
    "postgres postgresql",
    "javascript js",
    "node.js nodejs",
)
_ALIASES = {token: family.split()[0] for family in _FAMILIES for token in family.split()}
_DIRECT = frozenset(("own", "lead", "deliver", "build"))
_CUES = _DIRECT | {"assist", "observe", "plan"}
_BOUNDARY = re.compile(r"[;!?\n]|\.(?=\s|$)|\b(?:but|whereas|while|however|although|instead)\b", re.I)
_DENIAL = re.compile(r"\b(?:no|never|neither|without|unable|cannot|not(?!\s+only)|lacked|denied)\b|n['’]t\b", re.I)
_OTHER = re.compile(
    r"\b(?:another|other|separate|different|unrelated|elsewhere|someone else|my colleague|"
    r"my manager|our team|their team|the team|by others|on behalf of)\b", re.I)
_PROPER = re.compile(r"\b[A-Z][a-z]*[A-Z0-9][A-Za-z0-9.]*|[a-zA-Z]+[+#]+|\b[A-Z][a-z]+\b")


def _concept(term):
    if term in _ALIASES:
        return _ALIASES[term]
    if term.endswith("ies") and len(term) > 5:
        return term[:-3] + "y"
    if term.endswith("s") and len(term) > 4 and not term.endswith(("ss", "us", "is")):
        return term[:-1]
    return term


def _terms(text):
    return tuple(t for token in words(text) for t in token.split("-") if t and t not in _STOP)


def _pairs(tokens):
    return set(zip(tokens, tokens[1:]))


def _labels(text):
    return {_concept(t) for t in _terms(text)}


@dataclass
class _Brief:
    terms: set
    concepts: set
    topic: set
    named: set
    pairs: set
    prefixes: set

    @classmethod
    def parse(cls, text):
        terms = _terms(text)
        concepts = tuple(map(_concept, terms))
        topic = set(concepts) - _CUES
        named = _labels(" ".join(_PROPER.findall(text))) & topic
        return cls(set(terms), set(concepts), topic, named, _pairs(concepts), {t[:5] for t in terms})


FEATURES = (
    "term_recall", "term_precision", "concept_recall", "topic_recall", "named_recall",
    "prefix_recall", "ordered_pairs", "request_leadership", "request_delivery",
    "clause_topic", "affirmed_topic", "direct_topic", "ownership_topic",
    "delivery_topic", "assisted_topic", "indirect_topic", "negated_topic",
    "third_party_topic", "trial_topic", "live_topic", "direct_named", "negated_named",
    "dispersed_topic", "missing_direct_topic", "ownership", "delivery", "assist",
    "observe", "plan", "negation", "third_party", "trial", "live",
)


def _features(q, text):
    terms = _terms(text)
    tokens = tuple(map(_concept, terms))
    raw, concepts = set(terms), set(tokens)
    topic = coverage(q.topic, concepts)
    best = affirmed = direct = owned = delivered = assisted = indirect = negated = 0.
    attributed = trial = live = direct_named = negated_named = 0.
    has_negation = has_other = False
    for clause in _BOUNDARY.split(text):
        if not clause.strip():
            continue
        labels = _labels(clause)
        overlap = coverage(q.topic, labels)
        best = max(best, overlap)
        if _DENIAL.search(clause):
            has_negation = True
            negated = max(negated, overlap)
            negated_named = max(negated_named, coverage(q.named, labels))
            continue
        if _OTHER.search(clause):
            has_other = True
            attributed = max(attributed, overlap)
            continue
        affirmed = max(affirmed, overlap)
        if "prototype" in labels:
            trial = max(trial, overlap)
        if "produce" in labels:
            live = max(live, overlap)
        if labels & {"observe", "plan"}:
            indirect = max(indirect, overlap)
        elif "assist" in labels:
            assisted = max(assisted, overlap)
        elif labels & _DIRECT:
            direct = max(direct, overlap)
            direct_named = max(direct_named, coverage(q.named, labels))
            if labels & {"own", "lead"}:
                owned = max(owned, overlap)
            if labels & {"deliver", "build"}:
                delivered = max(delivered, overlap)
    return (
        coverage(q.terms, raw), coverage(raw, q.terms), coverage(q.concepts, concepts),
        topic, coverage(q.named, concepts), coverage(q.prefixes, {t[:5] for t in terms}),
        coverage(q.pairs, _pairs(tokens)), bool(q.concepts & {"own", "lead"}),
        bool(q.concepts & {"deliver", "build"}), best, affirmed, direct, owned, delivered,
        assisted, indirect, negated, attributed, trial, live, direct_named, negated_named,
        topic - best, topic - direct, bool(concepts & {"own", "lead"}),
        bool(concepts & {"deliver", "build"}), "assist" in concepts, "observe" in concepts,
        "plan" in concepts, has_negation, has_other, "prototype" in concepts, "produce" in concepts,
    )


def _tree(node, depth=0):
    if type(node) in (float, int) and -1 <= node <= 1:
        return float(node)
    if depth >= _DEPTH or not isinstance(node, list) or len(node) != 4:
        raise ValueError("Invalid tree structure.")
    index, threshold, left, right = node
    if (type(index) is not int or not 0 <= index < len(FEATURES)
            or type(threshold) is not float or not 0 < threshold < 1):
        raise ValueError("Invalid split.")
    return (index, threshold, _tree(left, depth+1), _tree(right, depth+1))


def _value(node, features):
    while isinstance(node, tuple):
        index, threshold, left, right = node
        node = left if features[index] < threshold else right
    return node


def _predict(trees, features):
    total = features[0]  # Start from lexical recall and learn corrections.
    for tree in trees:
        total += _value(tree, features)
    return total


@dataclass(frozen=True)
class Ranker:
    trees: tuple

    def score(self, brief, text):
        return _predict(self.trees, _features(_Brief.parse(brief), text))

    def score_many(self, brief, texts):
        query = _Brief.parse(brief)
        return [_predict(self.trees, _features(query, text)) for text in texts]

    def save(self, path):
        payload = {"format": FORMAT, "features": FEATURES, "trees": self.trees}
        Path(path).write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False), encoding="utf8")


def load(path):
    with Path(path).open("rb") as file:
        raw = file.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError("Ranker file exceeds expected size.")
    obj = json.loads(raw)
    if (not isinstance(obj, dict) or obj.get("format") != FORMAT or obj.get("features") != list(FEATURES)
            or not isinstance(obj.get("trees"), list) or not 1 <= len(obj["trees"]) <= _MAX_TREES):
        raise ValueError("Missing or incompatible efficient ranker.")
    return Ranker(tuple(_tree(t) for t in obj["trees"]))


def _matrix(groups, split, seen):
    import numpy as np

    rows, grades, spans = [], [], []
    for group in groups:
        if group.get("split", split) != split or group["id"] in seen:
            raise ValueError("Wrong split or repeated brief ID.")
        seen.add(group["id"])
        start = len(rows)
        query = _Brief.parse(group["brief"])
        for row in group["rows"]:
            if row.get("split", split) != split or type(row["grade"]) is not int or not 0 <= row["grade"] <= 3:
                raise ValueError("Check split and grade.")
            rows.append(_features(query, row["text"]))
            grades.append(row["grade"])
        if not group["rows"] or (split == "train" and len(set(grades[start:])) < 2):
            raise ValueError("Empty group or missing distinct training grades.")
        spans.append((start, len(rows)))
    if not spans:
        raise ValueError(f"Empty {split} split.")
    return np.asarray(rows, dtype=np.float64), grades, spans


def _pairs_by_grade(grades, spans):
    """Weight by gain difference and give every brief equal total influence."""
    import numpy as np

    gains = 2. ** np.asarray(grades) - 1.
    highs, lows, weights = [], [], []
    for start, end in spans:
        gain = gains[start:end]
        hi, lo = np.where(gain[:, None] > gain[None, :])
        delta = gain[hi] - gain[lo]
        highs.append(start + hi)
        lows.append(start + lo)
        weights.append(delta * (end-start) / delta.sum())
    return np.concatenate(highs), np.concatenate(lows), np.concatenate(weights)


def _fit_tree(bins, gradient, curvature, rng, minimum):
    """Fit a regularized Newton tree to the diagonal of the pairwise loss Hessian."""
    import numpy as np

    update = np.empty(len(bins))
    # Random subspaces reduce dependence on any one surface feature.
    selected = rng.choice(len(FEATURES), size=int(.85*len(FEATURES)), replace=False)

    def build(ids, depth):
        g, h = gradient[ids], curvature[ids]
        sg, sh = g.sum(), h.sum()
        if depth < _DEPTH and len(ids) >= 2*minimum:
            best = sg**2 / (sh+_L2)
            split = None
            for index in selected:
                values = bins[ids, index]
                if values.min() == values.max():
                    continue
                count = np.bincount(values, minlength=_BINS).cumsum()[:-1]
                a = np.bincount(values, weights=g, minlength=_BINS).cumsum()[:-1]
                b = np.bincount(values, weights=h, minlength=_BINS).cumsum()[:-1]
                gain = a**2 / (b+_L2) + (sg-a)**2 / (sh-b+_L2)
                gain[(count < minimum) | (count > len(ids)-minimum)] = -1
                cut = gain.argmax()
                if gain[cut] > best + 1e-9:
                    best = gain[cut]
                    split = int(index), int(cut)+1
            if split:
                index, cut = split
                mask = bins[ids, index] < cut
                return (index, cut/_BINS, build(ids[mask], depth+1), build(ids[~mask], depth+1))
        leaf = _RATE * max(-2., min(2., float(sg / (sh+_L2))))
        update[ids] = leaf
        return leaf

    tree = build(np.arange(len(bins)), 0)
    return tree, update


def train(groups, dev, *, seed=314, rounds=48, patience=8):
    """Train on within-brief preference pairs. Select the earliest best dev nDCG@10."""
    import numpy as np

    if not 1 <= rounds <= _MAX_TREES or patience < 1:
        raise ValueError("Check round and patience settings.")
    seen = set()
    x, y, spans = _matrix(groups, "train", seen)
    vx, vy, valid = _matrix(dev, "dev", seen)
    hi, lo, weight = _pairs_by_grade(y, spans)
    scores, dev_scores = x[:, 0].copy(), vx[:, 0].copy()
    bins = np.minimum(x*_BINS, _BINS-1).astype(np.uint8)
    rng = np.random.default_rng(seed)

    def validation():
        total = 0.
        for start, end in valid:
            order = np.argsort(-dev_scores[start:end], kind="stable")[:10]
            total += ndcg10([vy[start+i] for i in order], vy[start:end])
        return total / len(valid)

    trees, trace = [], []
    best, selected = -math.inf, 0
    initial = validation()
    for step in range(1, rounds+1):
        prob = 1 / (1 + np.exp(scores[hi] - scores[lo]))
        residual = weight*prob
        hessian = residual*(1-prob)
        gradient = np.bincount(hi, residual, len(x)) - np.bincount(lo, residual, len(x))
        curvature = np.bincount(hi, hessian, len(x)) + np.bincount(lo, hessian, len(x))
        tree, update = _fit_tree(bins, gradient, curvature, rng, min(30, max(1, len(x)//1000)))
        trees.append(tree)
        scores += update
        dev_scores += np.fromiter((_value(tree, v) for v in vx), dtype=float)
        metric = validation()
        loss = float(np.average(np.logaddexp(0, scores[lo]-scores[hi]), weights=weight))
        trace.append(dict(round=step, train_pair_loss=loss, dev_ndcg10=metric))
        if metric > best:
            best, selected = metric, step
        elif step-selected >= patience:
            break
    history = dict(seed=seed, max_rounds=rounds, patience=patience, depth=_DEPTH, rate=_RATE,
                   l2=_L2, bins=_BINS, train_groups=len(spans), dev_groups=len(valid),
                   train_rows=len(y), dev_rows=len(vy), train_pairs=len(hi),
                   initial_dev_ndcg10=initial, best_round=selected, best_dev_ndcg10=best, trace=trace)
    return Ranker(tuple(trees[:selected])), history
