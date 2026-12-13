"""Three-valued, model-independent eligibility on one person's records."""
from dataclasses import dataclass
from datetime import date, timedelta

from .domain import Person


@dataclass(frozen=True)
class Check:
    rule: str
    state: str
    refs: tuple[str, ...] = ()
    detail: str = ""
    children: tuple["Check", ...] = ()


def _month(day):
    return day.year * 12 + day.month


def experience(person: Person, cutoff: date):
    """Union of occupied calendar months. Undated jobs cannot increase the lower bound."""
    intervals = []
    complete = person.history_complete
    refs = []
    for job in person.jobs:
        if job.started and job.started > cutoff:
            continue
        if job.started is None or (job.ended is None and job.current is not True):
            complete = False
            continue
        last = min(cutoff, job.ended - timedelta(days=1)) if job.ended else cutoff
        intervals.append((_month(job.started), _month(last) + 1))
        refs.append(job.key)
    total = end = 0
    for a, b in sorted(intervals):
        total += max(0, b - max(a, end))
        end = max(end, b)
    return total, complete, tuple(refs)


def _one_of(value, choices):
    return any(value.strip().casefold() == choice.strip().casefold() for choice in choices)


def _job(person, cutoff, scope):
    when = scope.get("when", "any")
    uncertain = not person.history_complete
    matches = []
    for job in person.jobs:
        if job.started and job.started > cutoff:
            continue
        if "titles" in scope and not _one_of(job.title, scope["titles"]):
            continue
        if "employers" in scope and not _one_of(job.employer, scope["employers"]):
            continue
        current = False if job.ended and job.ended <= cutoff else job.current
        if when != "any" and current is None:
            uncertain = True
        elif when == "any" or current == (when == "current"):
            matches.append(job.key)
    state = "yes" if matches else "unknown" if uncertain else "no"
    return Check("job", state, tuple(matches), when)


def evaluate(person: Person, cutoff: date, condition) -> Check:
    """Evaluate a validated plan. True, false and unknown stay distinct under negation."""
    if condition is None:
        return Check("unfiltered", "yes")
    op, target = next(iter(condition.items()))
    if op in ("all", "any"):
        parts = tuple(evaluate(person, cutoff, sub) for sub in target)
        states = {part.state for part in parts}
        decisive, fallback = ("no", "yes") if op == "all" else ("yes", "no")
        state = decisive if decisive in states else "unknown" if "unknown" in states else fallback
        return Check(op, state, children=parts)
    if op == "not":
        child = evaluate(person, cutoff, target)
        return Check(op, {"yes": "no", "no": "yes", "unknown": "unknown"}[child.state],
                     children=(child,))
    if op == "job":
        return _job(person, cutoff, target)
    if op == "min_months":
        months, complete, refs = experience(person, cutoff)
        state = "yes" if months >= target else "no" if complete else "unknown"
        detail = f"{months} recorded months" if complete else (
            f"at least {months} recorded months" if months else "missing work dates or history"
        )
        return Check(op, state, refs, f"{detail}, {target} months required")
    if op == "city":
        match = None if not person.city else _one_of(person.city, target)
    elif op == "tag":
        match = None if person.tags is None else _one_of(target, person.tags)
    elif op == "contact_allowed":
        match = None if person.contact_allowed is None else person.contact_allowed == target
    else:
        raise ValueError(f"Unsupported rule {op}.")
    return Check(op, {True: "yes", False: "no", None: "unknown"}[match], (person.key,))
