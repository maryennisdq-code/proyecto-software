#!/bin/sh
set -e
psql -v ON_ERROR_STOP=1 -v pw="$ADMIN_PASSWORD" -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<'EOSQL'
INSERT INTO usuarios (username, password_hash, rol)
VALUES ('admin', crypt(:'pw', gen_salt('bf', 12)), 'ADMIN')
ON CONFLICT (username) DO NOTHING;
EOSQL
