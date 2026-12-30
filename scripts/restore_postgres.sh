#!/bin/sh
set -eu

: "${PGDATABASE:?Set PGDATABASE}"
: "${PGUSER:?Set PGUSER}"
: "${BACKUP_FILE:?Set BACKUP_FILE}"
: "${CONFIRM_RESTORE:?Set CONFIRM_RESTORE=YES to overwrite the target database}"

if [ "$CONFIRM_RESTORE" != "YES" ]; then
  echo "Refusing to restore without CONFIRM_RESTORE=YES" >&2
  exit 2
fi
if [ ! -f "$BACKUP_FILE" ]; then
  echo "Backup file not found: $BACKUP_FILE" >&2
  exit 2
fi
if [ -f "$BACKUP_FILE.sha256" ]; then
  sha256sum --check "$BACKUP_FILE.sha256"
fi

pg_restore --clean --if-exists --no-owner --exit-on-error --single-transaction --dbname="$PGDATABASE" "$BACKUP_FILE"
printf 'Database restore completed from: %s\n' "$BACKUP_FILE"
