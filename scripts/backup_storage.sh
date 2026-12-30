#!/bin/sh
set -eu

: "${STORAGE_PATH:?Set STORAGE_PATH}"
: "${BACKUP_DIR:?Set BACKUP_DIR}"

if [ ! -d "$STORAGE_PATH" ]; then
  echo "Storage directory not found: $STORAGE_PATH" >&2
  exit 2
fi
mkdir -p "$BACKUP_DIR"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
file="$BACKUP_DIR/agent-gateway-storage-$stamp.tar.gz"
tar -czf "$file" -C "$STORAGE_PATH" .
sha256sum "$file" > "$file.sha256"
printf 'Storage backup created: %s\n' "$file"
