"""Exact lexical retrieval and an optional single-space pgvector channel."""
import json
import math

from .ranking import words


def lexical_scores(people, brief):
    query = set(words(brief))
    scores = {}
    for person in people:
        tokens = set()
        for field in (person.city or "", *(person.tags or ())):
            tokens.update(words(field))
        for job in person.jobs:
            tokens.update(words(job.title))
            tokens.update(words(job.employer))
        for passage in person.passages:
            tokens.update(words(passage.body))
        scores[person.key] = len(query & tokens) / max(1, len(query))
    return scores


def vector_order(conn, snapshot, eligible, encoder, vector):
    """Only callers with a query vector in this exact encoder space enable this route."""
    if (not vector or any(type(x) not in (float, int) or not math.isfinite(x) for x in vector)
            or not any(vector)):
        raise ValueError("Expected a finite nonzero query vector.")
    shape = conn.execute("SELECT dimensions FROM directory.encoder WHERE encoder_key=%s",
                         (encoder,)).fetchone()
    if not shape or shape[0] != len(vector):
        raise ValueError("Unknown encoder or mismatched vector dimensions.")
    return [row[0] for row in conn.execute("""
        SELECT person_key FROM directory.embedding
        JOIN directory.visible_evidence USING(snapshot_id,person_key,evidence_key)
        WHERE snapshot_id=%s AND encoder_key=%s AND person_key=ANY(%s::text[])
        GROUP BY person_key
        ORDER BY min(embedding <=> %s::vector), person_key""",
        (snapshot, encoder, list(eligible), json.dumps(vector)))]


def retrieve(people, brief, *, dense=(), include_all=True):
    """Fuse once per eligible person per route. Zero-overlap rows get no lexical vote."""
    scores = lexical_scores(people, brief)
    text = sorted((key for key, score in scores.items() if score), key=lambda k: (-scores[k], k))
    semantic = list(dict.fromkeys(key for key in dense if key in scores))
    if not semantic:
        return text + (sorted(scores.keys() - set(text)) if include_all else [])
    fused = {key: 0.0 for key in scores} if include_all else {}
    for channel in (text, semantic):
        for rank, key in enumerate(channel, 1):
            fused[key] = fused.get(key, 0.0) + 1 / (60 + rank)
    return sorted(fused, key=lambda key: (-fused[key], key))
