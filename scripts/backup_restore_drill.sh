#!/usr/bin/env bash
set -euo pipefail

: "${SOURCE_DATABASE_URL:?Set SOURCE_DATABASE_URL to the source PostgreSQL URL}"
: "${RESTORE_DATABASE_URL:?Set RESTORE_DATABASE_URL to a separate empty restore-test database URL}"
: "${BACKUP_PASSPHRASE:?Set BACKUP_PASSPHRASE from a secret manager}"

command -v pg_dump >/dev/null
command -v pg_restore >/dev/null
command -v psql >/dev/null
command -v gpg >/dev/null

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
workdir="$(mktemp -d)"
trap 'rm -rf "$workdir"' EXIT
dump="$workdir/mworigin-$stamp.dump"
encrypted="${BACKUP_OUTPUT:-./mworigin-$stamp.dump.gpg}"

pg_dump --format=custom --no-owner --no-acl --file "$dump" "$SOURCE_DATABASE_URL"
pg_restore --list "$dump" >/dev/null

gpg --batch --yes --pinentry-mode loopback --passphrase-fd 3 \
  --symmetric --cipher-algo AES256 --output "$encrypted" "$dump" 3<<<"$BACKUP_PASSPHRASE"
chmod 600 "$encrypted"

# Refuse to overwrite an existing restore target. Provision a fresh empty database first.
existing_tables="$(psql "$RESTORE_DATABASE_URL" -Atqc \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")"
if [[ "$existing_tables" != "0" ]]; then
  echo "Restore target is not empty; refusing to modify it." >&2
  exit 2
fi

gpg --batch --yes --pinentry-mode loopback --passphrase-fd 3 \
  --decrypt --output "$workdir/restore.dump" "$encrypted" 3<<<"$BACKUP_PASSPHRASE"
pg_restore --exit-on-error --no-owner --no-acl --dbname "$RESTORE_DATABASE_URL" "$workdir/restore.dump"
psql "$RESTORE_DATABASE_URL" -v ON_ERROR_STOP=1 -Atqc "SELECT 1" >/dev/null

echo "Backup created and restored successfully to the isolated empty target: $encrypted"
echo "Record the backup timestamp, checksum, restore duration, database version and operator in the drill log."
