\set ON_ERROR_STOP on
\getenv app_password TIGER_CLOUD_APP_DB_PASSWORD
\getenv backup_password TIGER_CLOUD_BACKUP_DB_PASSWORD
\if :{?app_password}
\else
\echo 'TIGER_CLOUD_APP_DB_PASSWORD must be set in the environment'
\quit 3
\endif
\if :{?backup_password}
\else
\echo 'TIGER_CLOUD_BACKUP_DB_PASSWORD must be set in the environment'
\quit 3
\endif

-- Run this once as a database administrator after applying Alembic migrations.
-- The API role is deliberately not an owner, superuser, or BYPASSRLS role.
SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tiger_cloud_owner') AS owner_missing \gset
\if :owner_missing
CREATE ROLE tiger_cloud_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
\endif

SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tiger_cloud_app') AS app_missing \gset
\if :app_missing
CREATE ROLE tiger_cloud_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
\endif
ALTER ROLE tiger_cloud_app PASSWORD :'app_password';

SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tiger_cloud_backup') AS backup_missing \gset
\if :backup_missing
CREATE ROLE tiger_cloud_backup LOGIN NOSUPERUSER CREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;
\endif
ALTER ROLE tiger_cloud_backup PASSWORD :'backup_password';

SELECT current_database() AS db_name \gset
GRANT CONNECT ON DATABASE :"db_name" TO tiger_cloud_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO tiger_cloud_owner;
GRANT USAGE ON SCHEMA public TO tiger_cloud_app;
GRANT USAGE ON SCHEMA public TO tiger_cloud_backup;

ALTER TABLE cloud_services OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_deployments OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_audit_events OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_users OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_workspaces OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_tasks OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_task_events OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_checkpoints OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_approvals OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_models OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_model_hosts OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_model_reservations OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_storage_usage OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_deployment_jobs OWNER TO tiger_cloud_owner;
ALTER TABLE cloud_deployment_attestations OWNER TO tiger_cloud_owner;
ALTER FUNCTION tiger_cloud_reject_audit_mutation() OWNER TO tiger_cloud_owner;
ALTER FUNCTION tiger_cloud_reject_append_only_mutation() OWNER TO tiger_cloud_owner;

REVOKE ALL ON TABLE cloud_services, cloud_deployments, cloud_audit_events, cloud_users, cloud_workspaces, cloud_tasks, cloud_task_events, cloud_checkpoints, cloud_approvals, cloud_models, cloud_model_hosts, cloud_model_reservations, cloud_storage_usage, cloud_deployment_jobs, cloud_deployment_attestations FROM PUBLIC;
GRANT SELECT, INSERT ON TABLE cloud_services TO tiger_cloud_app;
GRANT SELECT, INSERT, UPDATE ON TABLE cloud_deployments TO tiger_cloud_app;
GRANT SELECT, INSERT ON TABLE cloud_audit_events TO tiger_cloud_app;
GRANT SELECT, INSERT, UPDATE ON TABLE cloud_users TO tiger_cloud_app;
GRANT SELECT, INSERT ON TABLE cloud_workspaces TO tiger_cloud_app;
GRANT SELECT, INSERT, UPDATE ON TABLE cloud_tasks TO tiger_cloud_app;
GRANT SELECT, INSERT ON TABLE cloud_task_events, cloud_checkpoints TO tiger_cloud_app;
GRANT SELECT, INSERT, UPDATE ON TABLE cloud_approvals, cloud_models, cloud_model_hosts, cloud_model_reservations TO tiger_cloud_app;
GRANT SELECT, INSERT, UPDATE ON TABLE cloud_storage_usage TO tiger_cloud_app;
GRANT SELECT, INSERT, UPDATE ON TABLE cloud_deployment_jobs TO tiger_cloud_app;
GRANT SELECT, INSERT ON TABLE cloud_deployment_attestations TO tiger_cloud_app;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO tiger_cloud_backup;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO tiger_cloud_backup;
-- Future objects created by the application owner remain readable by the backup role.
ALTER DEFAULT PRIVILEGES FOR ROLE tiger_cloud_owner IN SCHEMA public
    GRANT SELECT ON TABLES TO tiger_cloud_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE tiger_cloud_owner IN SCHEMA public
    GRANT SELECT ON SEQUENCES TO tiger_cloud_backup;
