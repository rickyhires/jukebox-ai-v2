-- Current-role substring lookup should not force a scan of all people.
CREATE INDEX role_lookup ON directory.employment USING gin
    (directory.fold(title || ' ' || employer_key) gin_trgm_ops) WHERE is_current;
