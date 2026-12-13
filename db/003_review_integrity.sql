-- Treat evidence and briefs as versioned records. A correction gets a new key or snapshot.
CREATE FUNCTION learning.protect_revision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Write a new revision rather than editing reviewed inputs in place';
END $$;
CREATE TRIGGER evidence_version BEFORE UPDATE OF body, source_ref, observed_on, job_key,
    person_key, snapshot_id, evidence_key ON directory.evidence
    FOR EACH ROW EXECUTE FUNCTION learning.protect_revision();
CREATE TRIGGER brief_version BEFORE UPDATE ON learning.brief
    FOR EACH ROW EXECUTE FUNCTION learning.protect_revision();
CREATE TRIGGER employment_version BEFORE UPDATE ON directory.employment
    FOR EACH ROW EXECUTE FUNCTION learning.protect_revision();
CREATE TRIGGER snapshot_version BEFORE UPDATE OF source_key, revision, mapping, as_of
    ON directory.snapshot FOR EACH ROW EXECUTE FUNCTION learning.protect_revision();

-- Never let the run ledger prevent source deletion.
ALTER TABLE learning.run DROP CONSTRAINT run_snapshot_id_fkey,
    ADD FOREIGN KEY(snapshot_id) REFERENCES directory.snapshot ON DELETE CASCADE;
