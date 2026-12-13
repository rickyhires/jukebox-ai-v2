"""Conservative English evidence check for claim ownership. Never modifies eligibility."""
import re

# Deliberately narrow. "I led another team" is different from "another team led".
_INDIRECT = re.compile(
    r"\b(?:my (?:colleague|manager|peer)|a colleague|an? vendor|their team|another team|someone else|"
    r"a different team|the vendor|the supplier|our partner|the client|a teammate)\s+"
    r"(?:\w+ly\s+)?(?:led|managed|was|were|ran|built|did|delivered|oversaw|owned|implemented|"
    r"developed|completed|performed|conducted|created|handled|shipped|rolled|drove)\b"
    r"|\b(?:led|managed|owned|run|implemented|built|delivered|performed|handled)\s+by\s+"
    r"(?:others|another|the vendor|my |a different)"
    r"|\b(?:never|did not|didn't|was not|wasn't|have not|haven't|had not|hadn't|"
    r"no experience|without experience|no direct|never personally|not responsible)\b(?!\s+only)"
    r"|\b(?:hope to|want to|plan to|aspire to|looking to|attended a|job posting|job description)\b",
    re.I,
)
_BREAK = re.compile(r"[;!?\n]|\.(?=\s|$)|\b(?:but|whereas|however|although)\b", re.I)


class CheckedRanker:
    """Rank affirmative clauses. Keep fully discounted people reviewable at the end of a tie."""
    def __init__(self, base):
        self.base = base

    def score_many(self, brief, texts):
        kept = ["; ".join(s.strip() for s in _BREAK.split(t) if s.strip() and not _INDIRECT.search(s))
                for t in texts]
        scores = self.base.score_many(brief, kept)
        # The finite lower bound follows from the tanh output head.
        floor = -sum(abs(v) for v in self.base.output) - 1
        return [s if t else floor for t, s in zip(kept, scores)]

    def score(self, brief, text):
        return self.score_many(brief, [text])[0]
