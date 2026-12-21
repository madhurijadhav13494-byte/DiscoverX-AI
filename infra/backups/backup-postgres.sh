#!/usr/bin/env bash
set -euo pipefail

DATABASE_URL="${DATABASE_URL:?DATABASE_URL must be set}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/discoverx/postgres}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_FILE="${BACKUP_DIR}/discoverx_${TIMESTAMP}.dump"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"

mkdir -p "${BACKUP_DIR}"

echo "[backup] Starting PostgreSQL backup to ${BACKUP_FILE}"
pg_dump \
  --dbname="${DATABASE_URL}" \
  --format=custom \
  --compress=9 \
  --no-owner \
  --no-privileges \
  --file="${BACKUP_FILE}"

if command -v sha256sum >/dev/null 2>&1; then
  sha256sum "${BACKUP_FILE}" > "${CHECKSUM_FILE}"
else
  shasum -a 256 "${BACKUP_FILE}" > "${CHECKSUM_FILE}"
fi

if [[ -n "${BACKUP_S3_BUCKET:-}" ]]; then
  S3_TARGET="s3://${BACKUP_S3_BUCKET}/postgres/$(basename "${BACKUP_FILE}")"
  echo "[backup] Uploading backup and checksum to ${S3_TARGET}"
  aws s3 cp "${BACKUP_FILE}" "${S3_TARGET}"
  aws s3 cp "${CHECKSUM_FILE}" "${S3_TARGET}.sha256"
fi

echo "[backup] Completed: ${BACKUP_FILE}"
