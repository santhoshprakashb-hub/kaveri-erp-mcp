-- The MCP server connects as kaveri_app: no table ownership, no BYPASSRLS.
-- It can read college data, add audit rows and add reminder drafts. Nothing else.
-- The password here is for local development only; docker-compose and CI
-- use the same value. Change it anywhere the database is reachable.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kaveri_app') THEN
        CREATE ROLE kaveri_app LOGIN PASSWORD 'kaveri_app_dev' NOSUPERUSER NOBYPASSRLS;
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO kaveri_app;
GRANT SELECT ON colleges, departments, students, terms, attendance,
                fee_invoices, fee_payments, exam_results, reminder_drafts
             TO kaveri_app;
GRANT INSERT ON audit_log, reminder_drafts TO kaveri_app;
GRANT USAGE ON SEQUENCE audit_log_id_seq, reminder_drafts_id_seq TO kaveri_app;

-- Key lookup goes through a function, so the app role never reads api_keys.
CREATE FUNCTION resolve_api_key(p_key_hash text)
RETURNS TABLE (college_id int, college_code text, college_name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT c.id, c.code, c.name
    FROM api_keys k JOIN colleges c ON c.id = k.college_id
    WHERE k.key_hash = p_key_hash AND k.revoked_at IS NULL
$$;
REVOKE ALL ON FUNCTION resolve_api_key(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION resolve_api_key(text) TO kaveri_app;

-- The tenant for the current transaction. Unset means no college: every
-- policy below then matches nothing, so a forgotten SET fails closed.
CREATE FUNCTION current_college() RETURNS int
LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('app.college_id', true), '')::int
$$;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['departments', 'students', 'attendance', 'fee_invoices',
                             'fee_payments', 'exam_results', 'reminder_drafts', 'audit_log']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (college_id = current_college()) '
            'WITH CHECK (college_id = current_college())', t);
    END LOOP;
END $$;

ALTER TABLE colleges ENABLE ROW LEVEL SECURITY;
ALTER TABLE colleges FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON colleges USING (id = current_college());
