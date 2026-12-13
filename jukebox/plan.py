"""The editable boundary shared by manual plans and future brief interpreters."""
import json
from typing import Protocol


class Planner(Protocol):
    def propose(self, brief: str) -> dict: ...


def draft(brief: str, planner: Planner | None = None):
    """A planner receives only the brief. Callers review any proposed constraints before search."""
    proposal = validate(planner.propose(brief) if planner else {"brief": brief})
    if proposal["brief"] != brief:
        raise ValueError("A draft must preserve the original brief.")
    return proposal


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field {key}.")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_object)


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 16000 and "\0" not in value


def _terms(value):
    return isinstance(value, list) and bool(value) and all(_text(v) for v in value)


def _validate_condition(node, depth=0):
    if not isinstance(node, dict) or len(node) != 1 or depth > 12:
        raise ValueError("Each condition needs one operator. Nest at most 12 levels.")
    op, value = next(iter(node.items()))
    if op in ("all", "any"):
        if not isinstance(value, list) or not value:
            raise ValueError(f"{op} needs a non-empty list of conditions.")
        for part in value:
            _validate_condition(part, depth + 1)
    elif op == "not":
        _validate_condition(value, depth + 1)
    elif op == "job":
        if (not isinstance(value, dict) or not value or value.keys() - {"titles", "employers", "when"}
                or value.get("when", "any") not in ("current", "past", "any")
                or any(not _terms(value[k]) for k in ("titles", "employers") if k in value)):
            raise ValueError("Check job titles, employers and time scope.")
    elif op == "city" and _terms(value):
        return
    elif op == "tag" and _text(value):
        return
    elif op == "min_months" and type(value) is int and value >= 0:
        return
    elif op == "contact_allowed" and type(value) is bool:
        return
    else:
        raise ValueError(f"Unsupported or malformed condition {op}.")


def validate(plan):
    if (not isinstance(plan, dict) or plan.keys() - {"brief", "require", "preferences"}
            or not _text(plan.get("brief"))):
        raise ValueError("Supply a brief and optional require and preferences fields.")
    if "require" in plan:
        _validate_condition(plan["require"])
    preferences = plan.get("preferences", [])
    if not isinstance(preferences, list):
        raise ValueError("Preferences must be an ordered list.")
    seen = set()
    for pref in preferences:
        if (not isinstance(pref, dict) or pref.keys() - {"name", "context", "strong", "partial"}
                or not _text(pref.get("name")) or not _terms(pref.get("strong"))
                or any(not _terms(pref[k]) for k in ("context", "partial") if k in pref)):
            raise ValueError("A preference needs a name, strong phrases and optional context and partial phrases.")
        name = pref["name"].strip().casefold()
        if name in seen:
            raise ValueError("Repeated preference name.")
        seen.add(name)
    return plan
