#!/bin/sh
set -eu

: "${STORAGE_PATH:?Set STORAGE_PATH}"
: "${STORAGE_BACKUP_FILE:?Set STORAGE_BACKUP_FILE}"
: "${CONFIRM_RESTORE:?Set CONFIRM_RESTORE=YES to overwrite storage}"

if [ "$CONFIRM_RESTORE" != "YES" ]; then
  echo "Refusing to restore without CONFIRM_RESTORE=YES" >&2
  exit 2
fi
if [ ! -f "$STORAGE_BACKUP_FILE" ]; then
  echo "Storage backup not found: $STORAGE_BACKUP_FILE" >&2
  exit 2
fi
if [ -f "$STORAGE_BACKUP_FILE.sha256" ]; then
  sha256sum --check "$STORAGE_BACKUP_FILE.sha256"
fi

if [ -d "$STORAGE_PATH" ] && [ -n "$(find "$STORAGE_PATH" -mindepth 1 -maxdepth 1 -print -quit)" ]; then
  echo "Storage restore requires an empty target directory: $STORAGE_PATH" >&2
  exit 2
fi
mkdir -p "$STORAGE_PATH"
tar -xzf "$STORAGE_BACKUP_FILE" -C "$STORAGE_PATH"
printf 'Storage restore completed from: %s\n' "$STORAGE_BACKUP_FILE"
