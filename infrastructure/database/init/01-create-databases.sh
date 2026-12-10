#!/bin/sh
# Runs once, on first start of an empty Postgres volume (docker-entrypoint-initdb.d).
# Creates one database per owning service plus the read-only analytics role.
# Tables are created later by each service's migrations, running as the owning role.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
    -v business_pw="$BUSINESS_DB_PASSWORD" \
    -v ai_pw="$AI_DB_PASSWORD" \
    -v analytics_pw="$ANALYTICS_DB_PASSWORD" <<'SQL'
CREATE ROLE business_app LOGIN PASSWORD :'business_pw';
CREATE ROLE ai_app       LOGIN PASSWORD :'ai_pw';

-- Used only by the analytics query catalogue: read-only, short statements, views only
-- (SELECT is granted on the analytics schema by business-api migration 000002).
CREATE ROLE analytics_ro LOGIN PASSWORD :'analytics_pw';
ALTER ROLE analytics_ro SET default_transaction_read_only = on;
ALTER ROLE analytics_ro SET statement_timeout = '5s';

CREATE DATABASE fooddelivery OWNER business_app;
CREATE DATABASE aisupport    OWNER ai_app;

-- No cross-service access: each app role can connect only to its own database.
REVOKE ALL ON DATABASE fooddelivery FROM PUBLIC;
REVOKE ALL ON DATABASE aisupport    FROM PUBLIC;
GRANT CONNECT ON DATABASE fooddelivery TO analytics_ro;

-- pgvector must be created by a superuser.
\connect aisupport
CREATE EXTENSION IF NOT EXISTS vector;
SQL
