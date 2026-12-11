-- Run as the schema administrator after migrations. No credentials in this file.
-- PostgreSQL roles are cluster-wide; choose a dedicated development database.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'retail_api') THEN
        CREATE ROLE retail_api NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END $$;
ALTER ROLE retail_api NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO retail_api;
GRANT SELECT ON organizations, memberships, stores, cameras, detection_events,
    pos_transactions, video_jobs, store_assignments, camera_calibrations TO retail_api;
GRANT INSERT ON stores, cameras, detection_events, pos_transactions,
    store_assignments, camera_calibrations TO retail_api;
GRANT DELETE ON store_assignments TO retail_api;
