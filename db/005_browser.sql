-- Optional display label, never used for identity or ranking.
ALTER TABLE directory.person ADD COLUMN display_name text;

-- One local operator. Guard drafts and settings against stale writes from another tab.
CREATE TABLE workbench.browser (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    revision bigint NOT NULL DEFAULT 0,
    state jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(state) = 'object')
);
INSERT INTO workbench.browser DEFAULT VALUES;
