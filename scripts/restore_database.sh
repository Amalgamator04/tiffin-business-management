#!/usr/bin/env sh
set -eu
: "${DATABASE_URL:?Set DATABASE_URL}"
FILE="${1:?Usage: restore_database.sh backup.dump}"
test -s "$FILE"
pg_restore --clean --if-exists --no-owner --dbname="$DATABASE_URL" "$FILE"
echo "Restore command completed. Verify application data before use."
