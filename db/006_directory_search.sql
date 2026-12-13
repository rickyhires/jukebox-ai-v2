-- Keep the same field boundaries and punctuation as the lexical ranker.
CREATE FUNCTION directory.fold(value text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
RETURN casefold(btrim(value) COLLATE pg_unicode_fast) COLLATE "C";

CREATE FUNCTION directory.fold_tags(tags text[]) RETURNS text[]
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
RETURN ARRAY(SELECT directory.fold(t) FROM unnest(tags) AS t);

CREATE FUNCTION directory.tokens(value text) RETURNS text[]
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
RETURN ARRAY(SELECT DISTINCT m[1] FROM regexp_matches(directory.fold(value) COLLATE pg_unicode_fast,
    '\w+(?:[+#]+|(?:[.-]\w+)*)', 'g') AS m);

CREATE FUNCTION directory.profile_text(label text, key text, city text, tags text[]) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
RETURN directory.fold(coalesce(label,'') || ' ' || key || ' ' || coalesce(city,'') || ' ' ||
                      coalesce(array_to_string(tags,' '),''));

CREATE FUNCTION directory.attributes(city text, tags text[]) RETURNS text[]
LANGUAGE sql IMMUTABLE PARALLEL SAFE
RETURN directory.tokens(coalesce(city,'') || ' ' || coalesce(array_to_string(tags,' '),''));

CREATE INDEX profile_page ON directory.person
    (snapshot_id, directory.fold(coalesce(display_name,person_key)),person_key) WHERE searchable;
CREATE INDEX profile_lookup ON directory.person USING gin
    (directory.profile_text(display_name,person_key,current_city,skill_tags) gin_trgm_ops) WHERE searchable;
CREATE INDEX profile_tokens ON directory.person USING gin
    (directory.attributes(current_city,skill_tags)) WHERE searchable;
CREATE INDEX role_tokens ON directory.employment USING gin
    (directory.tokens(title || ' ' || employer_key));
CREATE INDEX passage_tokens ON directory.evidence USING gin
    (directory.tokens(body)) WHERE searchable;
CREATE INDEX role_title ON directory.employment (snapshot_id,directory.fold(title),person_key);
CREATE INDEX role_employer ON directory.employment (snapshot_id,directory.fold(employer_key),person_key);

-- Convert half-open job intervals to occupied calendar months before merging overlaps.
CREATE FUNCTION directory.month_index(day date) RETURNS int
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
RETURN extract(year FROM day)::int * 12 + extract(month FROM day)::int;

CREATE VIEW directory.tenure AS
SELECT snapshot_id, person_key, dated,
       (SELECT coalesce(sum(upper(r)-lower(r)),0) FROM unnest(periods) AS r) AS months
FROM (
    SELECT snapshot_id, person_key,
           bool_and(started IS NOT NULL AND (ended IS NOT NULL OR is_current IS TRUE)) AS dated,
           range_agg(int4range(directory.month_index(started),
                      directory.month_index(least(as_of,ended-1))+1))
               FILTER (WHERE started IS NOT NULL AND (ended IS NOT NULL OR is_current IS TRUE)) AS periods
    FROM directory.employment j JOIN directory.snapshot s ON s.id=j.snapshot_id
    WHERE started IS NULL OR started<=as_of
    GROUP BY snapshot_id, person_key
) AS history;
