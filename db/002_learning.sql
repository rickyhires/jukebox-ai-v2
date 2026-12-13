CREATE SCHEMA learning;
REVOKE ALL ON SCHEMA learning FROM PUBLIC;

-- Stable family keys allow related briefs to stay in a single split.
CREATE TABLE learning.brief (
    snapshot_id uuid REFERENCES directory.snapshot ON DELETE CASCADE,
    brief_key text,
    family_key text NOT NULL,
    query_text text NOT NULL,
    plan jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(plan) = 'object'),
    rubric_version text NOT NULL,
    PRIMARY KEY(snapshot_id, brief_key)
);

-- Reviewed outcomes and permission to export are separate from ordinary search.
-- Training text is independently prepared and must be explicitly approved.
CREATE TABLE learning.judgment (
    snapshot_id uuid,
    brief_key text,
    person_key text,
    evidence_key text NOT NULL,
    split text NOT NULL CHECK (split IN ('train','validation','test')),
    state text NOT NULL CHECK (state IN ('graded','unknown','skipped','disputed')),
    grade smallint CHECK (grade BETWEEN 0 AND 3),
    reviewer_key text NOT NULL,
    reviewed_at timestamptz NOT NULL DEFAULT now(),
    approved_query text,
    approved_passage text,
    export_approved boolean NOT NULL DEFAULT false,
    PRIMARY KEY(snapshot_id, brief_key, person_key),
    FOREIGN KEY(snapshot_id, brief_key) REFERENCES learning.brief(snapshot_id, brief_key) ON DELETE CASCADE,
    FOREIGN KEY(snapshot_id, person_key, evidence_key) REFERENCES directory.evidence ON DELETE CASCADE,
    CHECK ((state = 'graded') = (grade IS NOT NULL)),
    CHECK (NOT export_approved OR
          (state = 'graded' AND split <> 'test'
           AND coalesce(length(trim(approved_query)), 0) > 0
           AND coalesce(length(trim(approved_passage)), 0) > 0))
);
CREATE INDEX judgment_person ON learning.judgment(snapshot_id, person_key);
CREATE INDEX judgment_split ON learning.judgment(snapshot_id, split);

-- These keys are for local split checks. The exporter replaces them with batch-local IDs.
CREATE VIEW learning.colab_ready AS
SELECT j.snapshot_id, j.brief_key, b.family_key, j.person_key, j.split,
       j.approved_query, j.approved_passage, j.grade, b.rubric_version
FROM learning.judgment j
JOIN learning.brief b USING (snapshot_id, brief_key)
JOIN directory.visible_evidence e USING (snapshot_id, person_key, evidence_key)
JOIN directory.person p USING (snapshot_id, person_key)
JOIN directory.snapshot s ON s.id = j.snapshot_id
WHERE s.training_allowed AND s.colab_allowed AND p.training_allowed
  AND j.export_approved AND j.split IN ('train','validation') AND j.state = 'graded';

CREATE TABLE learning.run (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    snapshot_id uuid NOT NULL REFERENCES directory.snapshot,
    dataset_sha256 text NOT NULL CHECK (dataset_sha256 ~ '^[a-f0-9]{64}$'),
    model_id text NOT NULL,
    base_revision text NOT NULL,
    parameters jsonb NOT NULL,
    metrics jsonb,
    artifact_sha256 text CHECK (artifact_sha256 ~ '^[a-f0-9]{64}$'),
    status text NOT NULL CHECK (status IN ('prepared','completed','rejected','retired')),
    created_at timestamptz NOT NULL DEFAULT now()
);
