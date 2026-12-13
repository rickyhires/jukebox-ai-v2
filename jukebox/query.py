"""Bounded, snapshot-scoped retrieval. Python rechecks the selected profiles before scoring."""
from dataclasses import replace

from .directory import read_directory
from .plan import validate
from .ranking import words
from .search import Budget, search


class Eligibility:
    """Compile validated rules to nullable booleans. Only constants become SQL identifiers."""

    def __init__(self, snapshot, condition):
        self.params = {"snapshot": snapshot}
        self.joins = {}
        self.condition = self.compile(condition) if condition else "TRUE"

    def bind(self, value):
        key = f"v{len(self.params)}"
        self.params[key] = value
        return f"%({key})s"

    def choices(self, values):
        return self.bind([v.strip().casefold() for v in values]) + "::text[]"

    def compile(self, node):
        op, value = next(iter(node.items()))
        if op in ("all", "any"):
            joiner = " AND " if op == "all" else " OR "
            return "(" + joiner.join(self.compile(item) for item in value) + ")"
        if op == "not":
            return f"(NOT ({self.compile(value)}))"
        if op == "city":
            return f"(directory.fold(p.current_city)=ANY({self.choices(value)}))"
        if op == "tag":
            return f"({self.bind(value.strip().casefold())}=ANY(directory.fold_tags(p.skill_tags)))"
        if op == "contact_allowed":
            return f"(p.contact_allowed={self.bind(value)})"
        if op == "min_months":
            self.joins["tenure"] = """LEFT JOIN directory.tenure t
                ON t.snapshot_id=p.snapshot_id AND t.person_key=p.person_key"""
            return f"""(CASE WHEN coalesce(t.months,0)>={self.bind(value)} THEN TRUE
                WHEN p.history_complete AND t.dated IS NOT FALSE THEN FALSE END)"""
        if op != "job":
            raise ValueError("Invalid condition.")
        alias = f"job{len(self.joins)}"
        filters = ["j.snapshot_id=%(snapshot)s", "(started IS NULL OR started<=s.as_of)"]
        for field, column in (("titles", "title"), ("employers", "employer_key")):
            if field in value:
                filters.append(f"directory.fold(j.{column})=ANY({self.choices(value[field])})")
        status = "TRUE"
        if value.get("when", "any") != "any":
            status = "(CASE WHEN ended<=s.as_of THEN FALSE ELSE is_current END)"
            if value["when"] == "past":
                status = "NOT " + status
        self.joins[alias] = f"""LEFT JOIN (
            SELECT j.person_key, bool_or({status}) AS matched, bool_or(({status}) IS NULL) AS uncertain
            FROM directory.employment j JOIN directory.snapshot s ON s.id=j.snapshot_id
            WHERE {' AND '.join(filters)} GROUP BY j.person_key
        ) {alias} ON {alias}.person_key=p.person_key"""
        return f"""(CASE WHEN {alias}.matched THEN TRUE
            WHEN p.history_complete AND {alias}.uncertain IS NOT TRUE THEN FALSE END)"""

    @property
    def relation(self):
        return f"""FROM directory.person p {' '.join(self.joins.values())}
                   WHERE p.snapshot_id=%(snapshot)s AND p.searchable"""

    def counts(self, conn):
        if self.condition == "TRUE":
            total = conn.execute("SELECT count(*) " + self.relation, self.params).fetchone()[0]
            return dict(visible=total, confirmed=total, excluded=0, unverified=0)
        counts = dict(conn.execute(f"SELECT {self.condition},count(*) {self.relation} GROUP BY 1",
                                   self.params).fetchall())
        return dict(visible=sum(counts.values()), confirmed=counts.get(True, 0),
                    unverified=counts.get(None, 0), excluded=counts.get(False, 0))


def _lexical(single):
    # Keep evidence separate so a permission change or a future observation can never add a vote.
    parts = []
    for table, tokens, scope in (
        ("person", "directory.attributes(current_city,skill_tags)", "searchable"),
        ("employment", "directory.tokens(title || ' ' || employer_key)", "TRUE"),
        ("evidence", "directory.tokens(body)", """searchable AND observed_on<=
            (SELECT as_of FROM directory.snapshot WHERE id=%(snapshot)s)"""),
    ):
        token = "1" if single else f"unnest({tokens})"
        parts.append(f"""SELECT person_key,{token} AS token FROM directory.{table}
            WHERE snapshot_id=%(snapshot)s AND {scope} AND {tokens} && %(tokens)s::text[]""")
    if single:
        return f"SELECT DISTINCT person_key,1 AS hits FROM ({' UNION ALL '.join(parts)}) terms"
    return f"""SELECT person_key, count(DISTINCT token) AS hits FROM (
            {' UNION ALL '.join(parts)}
        ) terms WHERE token=ANY(%(tokens)s::text[]) GROUP BY person_key"""


def _candidates(conn, snapshot, plan, budget):
    rules = Eligibility(snapshot, plan.get("require"))
    tokens = sorted(set(words(plan["brief"])))
    params = rules.params | dict(tokens=tokens, pool=budget.pool, display=budget.display)
    lexical = _lexical(len(tokens) == 1)
    if "require" not in plan and not plan.get("preferences"):
        # Keyword-only queries require a hit. Take the count before applying the ranking budget.
        counts = rules.counts(conn)
        rows = conn.execute(f"""
            SELECT p.person_key,count(*) OVER () FROM directory.person p
            JOIN ({lexical}) score ON score.person_key=p.person_key
            WHERE p.snapshot_id=%(snapshot)s AND p.searchable
            ORDER BY score.hits DESC,p.person_key LIMIT %(pool)s""", params).fetchall()
        counts["retrieved"] = rows[0][1] if rows else 0
        return counts, [r[0] for r in rows]

    # Compute each job and calendar rule once. Only keys and nullable verdicts spill to disk.
    # A hard filter or rubric permits zero-overlap people after the lexical hits.
    total, yes, unknown, confirmed_keys, unknown_keys = conn.execute(f"""
        WITH classified AS MATERIALIZED (
            SELECT p.person_key,{rules.condition} AS verdict {rules.relation}
        )
        SELECT count(*),count(*) FILTER (WHERE verdict),count(*) FILTER (WHERE verdict IS NULL),
               ARRAY(SELECT person_key FROM classified LEFT JOIN ({lexical}) score USING(person_key)
                     WHERE verdict ORDER BY hits DESC NULLS LAST,person_key LIMIT %(pool)s),
               ARRAY(SELECT person_key FROM classified WHERE verdict IS NULL
                     ORDER BY person_key LIMIT %(display)s)
        FROM classified""", params).fetchone()
    counts = dict(visible=total, confirmed=yes, unverified=unknown, excluded=total-yes-unknown, retrieved=yes)
    return counts, confirmed_keys + unknown_keys


def search_counts(conn, snapshot, plan):
    """Preview exact match counts without loading, explaining or ranking profiles."""
    validate(plan)
    rules = Eligibility(snapshot, plan.get("require"))
    counts = rules.counts(conn)
    if "require" in plan or plan.get("preferences"):
        return counts | {"retrieved": counts["confirmed"]}
    params = rules.params | dict(tokens=sorted(set(words(plan["brief"]))))
    # A keyword-only brief needs at least one distinct hit, independent of term frequency.
    total = conn.execute(f"""SELECT count(*) FROM directory.person p JOIN ({_lexical(True)}) score
        USING(person_key) WHERE p.snapshot_id=%(snapshot)s AND p.searchable""", params).fetchone()[0]
    return counts | {"retrieved": total}


def search_snapshot(conn, snapshot, plan, *, budget=Budget(), scorer=None):
    validate(plan)
    counts, keys = _candidates(conn, snapshot, plan, budget)
    scoped = read_directory(conn, snapshot, allowed=keys)
    result = search(scoped, plan, budget=budget, scorer=scorer)
    return replace(result, counts=result.counts | counts)
