# Backup and restore

Backup: `pg_dump --format=custom --no-owner --file=tiffin-$(date +%F).dump "$DATABASE_URL"`. Restore into an empty database: `pg_restore --clean --if-exists --no-owner --dbname="$DATABASE_URL" tiffin.dump`. Back up generated PDFs/media separately. Store backups encrypted off-host and periodically perform a test restore. Do not consider a backup verified until the dump exists, has nonzero size and restore has been tested.
