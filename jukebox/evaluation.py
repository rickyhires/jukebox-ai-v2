"""Public fixture checks. The search engine never sees the answer key."""
from .ranking import ndcg10


def _refs(check):
    refs = set(check.refs)
    for child in check.children:
        refs.update(_refs(child))
    return refs


def score_search(results, gold):
    """Score fixed slots. Duplicate IDs consume a slot and earn no additional credit.

    The fixture specifies required record IDs, not semantic entailment of arbitrary prose.
    """
    ideal = [answer["grade"] for answer in gold.values()]
    if not ideal or any(type(g) is not int or not 0 <= g <= 3 for g in ideal):
        raise ValueError("Expected a graded answer key.")
    raw, cited, seen = [], [], set()
    for row in results[:10]:
        answer = gold.get(row.person) if row.person not in seen else None
        seen.add(row.person)
        raw.append(answer["grade"] if answer else 0)
        if not answer:
            cited.append(0)
            continue
        proof = {s.name: (s.strength, s.citation.key) for s in row.preferences if s.citation}
        valid = (row.checks.state == "yes" and set(answer["refs"]) <= _refs(row.checks)
                 and all(proof.get(name) == tuple(signal)
                         for name, signal in answer["signals"].items()))
        cited.append(answer["grade"] if valid else 0)
    useful = sum(g >= 2 for g in cited)
    available = min(10, sum(g >= 2 for g in ideal))
    return dict(ndcg10=ndcg10(raw, ideal), cited_ndcg10=ndcg10(cited, ideal),
                cited_precision10=useful / 10, yield10=useful / available if available else None,
                duplicates=len(raw)-len(seen))
