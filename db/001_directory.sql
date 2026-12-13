-- One local development cluster per operator. No user-facing role uses the owner.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE SCHEMA directory;
REVOKE ALL ON SCHEMA directory FROM PUBLIC;

CREATE TABLE directory.snapshot (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_key text NOT NULL,
    revision text NOT NULL,
    as_of date NOT NULL,
    mapping jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(mapping) = 'object'),
    training_allowed boolean NOT NULL DEFAULT false,
    colab_allowed boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(source_key, revision)
);

CREATE TABLE directory.person (
    snapshot_id uuid REFERENCES directory.snapshot ON DELETE CASCADE,
    person_key text,
    current_city text,
    searchable boolean NOT NULL DEFAULT true,
    training_allowed boolean NOT NULL DEFAULT false,
    PRIMARY KEY(snapshot_id, person_key)
);

-- A role, its employer and its dates live on the same row.
-- End dates are exclusive. A missing end date alone does not establish current work.
CREATE TABLE directory.employment (
    snapshot_id uuid,
    person_key text,
    job_key text,
    title text NOT NULL,
    employer_key text NOT NULL,
    started date,
    ended date,
    is_current boolean,
    PRIMARY KEY(snapshot_id, person_key, job_key),
    FOREIGN KEY(snapshot_id, person_key) REFERENCES directory.person ON DELETE CASCADE,
    CHECK (ended > started),
    CHECK (is_current IS NOT TRUE OR ended IS NULL)
);
CREATE INDEX employment_scope ON directory.employment (snapshot_id, employer_key, is_current);
CREATE INDEX employment_title ON directory.employment USING gin(title gin_trgm_ops);

CREATE TABLE directory.evidence (
    snapshot_id uuid,
    person_key text,
    evidence_key text,
    job_key text,
    source_ref text NOT NULL,
    observed_on date NOT NULL,
    body text NOT NULL CHECK (length(trim(body)) > 0),
    searchable boolean NOT NULL DEFAULT true,
    terms tsvector GENERATED ALWAYS AS (to_tsvector('simple', body)) STORED,
    PRIMARY KEY(snapshot_id, person_key, evidence_key),
    FOREIGN KEY(snapshot_id, person_key) REFERENCES directory.person ON DELETE CASCADE,
    FOREIGN KEY(snapshot_id, person_key, job_key) REFERENCES directory.employment ON DELETE CASCADE
);
CREATE INDEX evidence_terms ON directory.evidence USING gin(terms);
CREATE INDEX evidence_role ON directory.evidence (snapshot_id, person_key, job_key);

CREATE TABLE directory.encoder (
    encoder_key text PRIMARY KEY,
    model_id text NOT NULL,
    revision text NOT NULL,
    preprocessing text NOT NULL,
    dimensions integer NOT NULL CHECK (dimensions BETWEEN 1 AND 16000),
    UNIQUE(encoder_key, dimensions),
    UNIQUE(model_id, revision, preprocessing, dimensions)
);

-- One exact vector space per encoder version. Add partial ANN indexes only after profiling.
CREATE TABLE directory.embedding (
    snapshot_id uuid,
    person_key text,
    evidence_key text,
    encoder_key text,
    dimensions integer NOT NULL,
    embedding vector NOT NULL,
    PRIMARY KEY(snapshot_id, encoder_key, person_key, evidence_key),
    FOREIGN KEY(snapshot_id, person_key, evidence_key) REFERENCES directory.evidence ON DELETE CASCADE,
    FOREIGN KEY(encoder_key, dimensions) REFERENCES directory.encoder(encoder_key, dimensions),
    CHECK (vector_dims(embedding) = dimensions AND vector_norm(embedding) > 0)
);

CREATE VIEW directory.visible_evidence AS
SELECT e.snapshot_id, e.person_key, e.job_key, e.evidence_key, e.source_ref,
       e.observed_on, e.body, e.terms
FROM directory.evidence e
JOIN directory.person p USING (snapshot_id, person_key)
JOIN directory.snapshot s ON s.id = e.snapshot_id
WHERE e.searchable AND p.searchable AND e.observed_on <= s.as_of;
