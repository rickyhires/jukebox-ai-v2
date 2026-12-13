-- Keep search permissions, outreach and explicit reviews independent of learning.
ALTER TABLE directory.person
    ADD COLUMN history_complete boolean NOT NULL DEFAULT false,
    ADD COLUMN skill_tags text[],
    ADD COLUMN contact_allowed boolean;

CREATE SCHEMA workbench;
REVOKE ALL ON SCHEMA workbench FROM PUBLIC;

-- A project is local to one directory revision. Its latest plan is the default.
CREATE TABLE workbench.strategy (
    snapshot_id uuid REFERENCES directory.snapshot ON DELETE CASCADE,
    project text CHECK (length(trim(project)) > 0),
    version integer CHECK (version > 0),
    plan jsonb NOT NULL CHECK (jsonb_typeof(plan) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(snapshot_id, project, version)
);
CREATE TRIGGER strategy_version BEFORE UPDATE ON workbench.strategy
    FOR EACH ROW EXECUTE FUNCTION learning.protect_revision();

-- Record a human action, never the rendered evidence or a derived training grade.
CREATE TABLE workbench.review (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_id uuid NOT NULL,
    project text NOT NULL,
    version integer NOT NULL,
    person_key text NOT NULL,
    action text NOT NULL CHECK (action IN ('save','remove','skip')),
    reviewer text NOT NULL CHECK (length(trim(reviewer)) > 0),
    reviewed_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(snapshot_id, project, version) REFERENCES workbench.strategy ON DELETE CASCADE,
    FOREIGN KEY(snapshot_id, person_key) REFERENCES directory.person ON DELETE CASCADE
);
CREATE INDEX latest_review ON workbench.review (snapshot_id, project, person_key, id DESC);
