#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <backup-file.dump> [--verify-only]" >&2
  exit 1
fi

BACKUP_FILE="$1"
VERIFY_ONLY="${2:-}"

if [[ ! -f "${BACKUP_FILE}" ]]; then
  echo "Backup file not found: ${BACKUP_FILE}" >&2
  exit 1
fi

CHECKSUM_FILE="${BACKUP_FILE}.sha256"
if [[ -f "${CHECKSUM_FILE}" ]]; then
  echo "[restore] Verifying SHA-256 checksum"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c "${CHECKSUM_FILE}"
  else
    shasum -a 256 -c "${CHECKSUM_FILE}"
  fi
fi

if [[ "${VERIFY_ONLY}" == "--verify-only" ]]; then
  echo "[restore] Verifying archive table of contents"
  pg_restore --list "${BACKUP_FILE}" >/dev/null
  echo "[restore] Archive verification succeeded"
  exit 0
fi

DATABASE_URL="${DATABASE_URL:?DATABASE_URL must be set for restore}"
echo "[restore] Restoring ${BACKUP_FILE} into target database"
pg_restore \
  --dbname="${DATABASE_URL}" \
  --clean \
  --if-exists \
  --no-owner \
  --no-privileges \
  "${BACKUP_FILE}"

echo "[restore] Restore completed"
