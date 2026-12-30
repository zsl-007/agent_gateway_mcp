#!/bin/sh
set -eu

: "${PGDATABASE:?Set PGDATABASE}"
: "${PGUSER:?Set PGUSER}"
: "${BACKUP_DIR:?Set BACKUP_DIR}"

mkdir -p "$BACKUP_DIR"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
file="$BACKUP_DIR/agent-gateway-$stamp.dump"

pg_dump --format=custom --no-owner --file="$file"
sha256sum "$file" > "$file.sha256"
printf 'Database backup created: %s\n' "$file"
