"""Combine exact recall and the checked neural ranker in proportion to known query vocabulary."""
import math
import re

from .attribution import CheckedRanker, _BREAK, _INDIRECT
from .neural import _bag, _STOP
from .ranking import words, coverage

_AGENCY = re.compile(r"\b(?:own(?:ed|ership)?|ran|led|lead|drove|headed|directed|spearheaded|"
                     r"managed|oversaw|accountable|responsible|in charge)\b", re.I)
_SUPPORT = re.compile(r"\b(?:assisted|helped|shadowed|observed|attended|studied|trained in|"
                      r"supported|course|tutorial|exposure|familiar with)\b", re.I)


class Hybrid:
    """Fixed policy. No access to candidate IDs, rubric labels or the rest of the result set."""
    def __init__(self, network):
        self.checked = CheckedRanker(network)

    def score_many(self, brief, texts):
        query = set(words(brief))
        content = _bag(brief) - _STOP
        known = sum(t in self.checked.base.associations for t in content) / max(1, len(content))
        # Preserve a lexical signal even where the model saw all the query terms in training.
        weight = .75 * min(1., known / .6) ** 2
        neural = self.checked.score_many(brief, texts)
        def blend(text, logit):
            affirmative = [s for s in _BREAK.split(text) if s.strip() and not _INDIRECT.search(s)]
            if not affirmative:
                return -1.
            evidence = " ".join(affirmative)
            exact = coverage(query, set(words(evidence)))
            topical = coverage(content, _bag(evidence))
            lexical = .65 * exact + .35 * topical
            # Only credit responsibility where the same clause also mentions a relevant topic.
            if _AGENCY.search(brief):
                if any(_AGENCY.search(s) and (_bag(s) & content) - {"lead","led","owned"}
                       for s in affirmative):
                    lexical += .12
                elif _SUPPORT.search(evidence):
                    lexical -= .08
            return (1-weight)*lexical + weight * (1 + math.tanh(logit / 6.)) / 2
        return [blend(t, s) for t,s in zip(texts, neural)]

    def score(self, brief, text):
        return self.score_many(brief, [text])[0]
