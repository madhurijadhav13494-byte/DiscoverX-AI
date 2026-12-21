#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/var/backups/discoverx/postgres}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"

if [[ ! -d "${BACKUP_DIR}" ]]; then
  echo "[prune] Backup directory ${BACKUP_DIR} does not exist; nothing to prune."
  exit 0
fi

if ! [[ "${RETENTION_DAYS}" =~ ^[0-9]+$ ]] || [[ "${RETENTION_DAYS}" -lt 1 ]]; then
  echo "[prune] BACKUP_RETENTION_DAYS must be a positive integer, got '${RETENTION_DAYS}'" >&2
  exit 1
fi

echo "[prune] Pruning backups older than ${RETENTION_DAYS} days in ${BACKUP_DIR}"

deleted_count=0
while IFS= read -r -d '' file; do
  rm -f "${file}" "${file}.sha256"
  deleted_count=$((deleted_count + 1))
done < <(find "${BACKUP_DIR}" -maxdepth 1 -type f -name 'discoverx_*.dump' -mtime "+${RETENTION_DAYS}" -print0)

echo "[prune] Removed ${deleted_count} expired backup(s)"
