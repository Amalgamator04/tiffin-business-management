#!/usr/bin/env sh
set -eu
: "${DATABASE_URL:?Set DATABASE_URL}"
OUT="${1:-tiffin-$(date +%F-%H%M%S).dump}"
pg_dump --format=custom --no-owner --file="$OUT" "$DATABASE_URL"
test -s "$OUT"
echo "Backup created: $OUT"
