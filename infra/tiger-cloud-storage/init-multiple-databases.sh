#!/bin/sh
set -eu

# The official POSTGRES_USER remains the bootstrap administrator. Create a
# dedicated non-superuser application role and let it own both TIGER databases.
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --set=ON_ERROR_STOP=1 \
  --set=app_user="$TIGER_APP_DB_USER" \
  --set=app_password="$TIGER_APP_DB_PASSWORD" \
  --set=app_db="$POSTGRES_DB" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'app_user', :'app_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user')
\gexec

ALTER ROLE :"app_user" WITH LOGIN PASSWORD :'app_password';

SELECT format('CREATE DATABASE tiger_ai OWNER %I', :'app_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'tiger_ai')
\gexec

ALTER DATABASE tiger_ai OWNER TO :"app_user";
ALTER DATABASE :"app_db" OWNER TO :"app_user";
SQL
