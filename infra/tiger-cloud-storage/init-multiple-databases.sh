#!/bin/sh
set -eu

# Create the second application database once, alongside POSTGRES_DB.
# The primary POSTGRES_USER owns both databases and is the database superuser
# created by the official PostgreSQL container entrypoint.
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --set=ON_ERROR_STOP=1 --set=app_user="$POSTGRES_USER" <<'SQL'
SELECT format('CREATE DATABASE tiger_ai OWNER %I', :'app_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'tiger_ai')
\gexec
SQL
