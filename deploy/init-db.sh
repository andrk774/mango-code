#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  --set=gitea_password="$GITEA_DB_PASSWORD" --set=mango_password="$MANGO_DB_PASSWORD" <<'SQL'
CREATE ROLE gitea LOGIN PASSWORD :'gitea_password';
CREATE ROLE mango LOGIN PASSWORD :'mango_password';
CREATE DATABASE gitea OWNER gitea;
CREATE DATABASE mango OWNER mango;
REVOKE CONNECT ON DATABASE gitea FROM PUBLIC;
REVOKE CONNECT ON DATABASE mango FROM PUBLIC;
GRANT CONNECT ON DATABASE gitea TO gitea;
GRANT CONNECT ON DATABASE mango TO mango;
SQL
