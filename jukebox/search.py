"""Search one frozen, scoped directory. Models only order evidence within hard boundaries."""
from dataclasses import dataclass, replace
import math
import re
from typing import Callable

from .domain import Directory, Job, Passage
from .plan import validate
from .ranking import Lexical, Scorer, words
from .retrieval import retrieve
from .rules import Check, evaluate


@dataclass(frozen=True)
class Budget:
    pool: int = 200
    assess: int = 30
    display: int = 10
    passages: int = 4

    def __post_init__(self):
        if (any(type(n) is not int for n in (self.pool, self.assess, self.display, self.passages))
                or not 1 <= self.display <= self.pool or not 0 <= self.assess <= self.pool
                or self.passages < 1):
            raise ValueError("Check pool, assessment and display limits.")


@dataclass(frozen=True)
class Signal:
    name: str
    strength: str
    citation: Passage | None


@dataclass(frozen=True)
class Result:
    person: str
    city: str | None
    tags: tuple[str, ...] | None
    contact_allowed: bool | None
    jobs: tuple[Job, ...]
    checks: Check
    preferences: tuple[Signal, ...]
    excerpt: Passage | None
    model_score: float | None


@dataclass(frozen=True)
class Search:
    snapshot: str
    as_of: str
    plan: dict
    counts: dict
    results: tuple[Result, ...]
    unverified: dict[str, Check]
    model_status: str


def _contains(tokens, phrase):
    pattern = words(phrase)
    return bool(pattern) and any(tokens[i:i+len(pattern)] == pattern for i in range(len(tokens)))


def evidence_signal(pref, passages):
    """Literal signals for human inspection. Never join words across records or sentences."""
    partial = None
    for passage in passages:
        for sentence in re.split(r"[!?;\n]|\.(?:\s|$)", passage.body):
            tokens = words(sentence)
            if set(tokens) & {"no", "never", "not", "without"} or re.search(r"n['’]t\b", sentence, re.I):
                continue
            if not all(_contains(tokens, term) for term in pref.get("context", ())):
                continue
            if any(_contains(tokens, phrase) for phrase in pref["strong"]):
                return Signal(pref["name"], "strong", passage)
            if any(_contains(tokens, phrase) for phrase in pref.get("partial", ())):
                partial = passage
    return Signal(pref["name"], "partial" if partial else "unknown", partial)


def _best(model, brief, passages):
    best, winner = -math.inf, None
    for passage in passages:
        score = model.score(brief, passage.body)
        if type(score) not in (float, int) or not math.isfinite(score):
            raise ValueError("Invalid model score.")
        if score > best:
            best, winner = score, passage
    return best, winner


def search(directory: Directory, plan, *, budget=Budget(), scorer: Scorer | None = None,
           dense: Callable | None = None) -> Search:
    """A dense callback receives eligible IDs only. Unknown rows never reach a scorer."""
    validate(plan)
    eligible, unknown, checks = {}, {}, {}
    for person in directory.people:
        check = evaluate(person, directory.as_of, plan.get("require"))
        if check.state == "yes":
            eligible[person.key] = person
            checks[person.key] = check
        elif check.state == "unknown":
            unknown[person.key] = check

    semantic = dense(tuple(eligible)) if dense and eligible else ()
    order = retrieve(eligible.values(), plan["brief"], dense=semantic,
                     include_all="require" in plan or bool(plan.get("preferences")))
    pool = order[:budget.pool]
    priorities = plan.get("preferences", [])
    ranked = []
    excerpts = {}
    lexical = Lexical()
    for key in pool:
        person = eligible[key]
        signals = tuple(evidence_signal(pref, person.passages) for pref in priorities)
        excerpts[key] = sorted(
            person.passages, key=lambda p: -lexical.score(plan["brief"], p.body)
        )[:budget.passages]
        excerpt = excerpts[key][0] if excerpts[key] else None
        if excerpt and not lexical.score(plan["brief"], excerpt.body):
            excerpt = None
        ranked.append(Result(key, person.city, person.tags, person.contact_allowed, person.jobs,
                             checks[key], signals, excerpt, None))

    levels = {"strong": 2, "partial": 1, "unknown": 0}

    def rubric(row):
        return tuple(-levels[s.strength] for s in row.preferences)

    # Stable sorting preserves retrieval order on ties. An optional model only
    # reorders assessed positions within the same explicit preference band.
    ranked.sort(key=rubric)
    assessed = 0
    status = "off"
    if scorer is not None:
        status = "complete"
        pending = []
        for i, row in enumerate(ranked):
            passages = excerpts[row.person]
            if not passages:
                continue
            if assessed == budget.assess:
                status = "budget_limited"
                break
            try:
                score, excerpt = _best(scorer, plan["brief"], passages)
            except (OSError, ValueError, RuntimeError):
                status = "failed_using_baseline"
                pending.clear()
                break
            pending.append((i, replace(row, model_score=score, excerpt=excerpt)))
            assessed += 1
        reranked = sorted((row for _, row in pending), key=lambda r: (rubric(r), -r.model_score))
        for (i, _), row in zip(pending, reranked):
            ranked[i] = row

    results = tuple(ranked[:budget.display])
    counts = dict(visible=len(directory.people), confirmed=len(eligible), unverified=len(unknown),
                  excluded=len(directory.people)-len(eligible)-len(unknown),
                  retrieved=len(order), pooled=len(pool), model_assessed=assessed, displayed=len(results))
    return Search(str(directory.snapshot), directory.as_of.isoformat(), plan, counts, results,
                  dict(list(unknown.items())[:budget.display]), status)
