-- Run after migrations as a trusted DBA. Do not grant the worker role to the API.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'retail_worker') THEN
        CREATE ROLE retail_worker NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END $$;
ALTER ROLE retail_worker NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO retail_worker;
GRANT SELECT ON stores, cameras, camera_calibrations, video_jobs, detection_events TO retail_worker;
GRANT INSERT ON video_jobs, detection_events TO retail_worker;
GRANT UPDATE (status, attempts, lease_token, lease_until, finished_at, frames_processed,
    events_emitted, error_code, duration_ms) ON video_jobs TO retail_worker;
