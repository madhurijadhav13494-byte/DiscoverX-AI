#!/usr/bin/env bash
set -euo pipefail

API_URL="${AIDLC_URL_API:?AIDLC_URL_API must be set}"
FRONTEND_URL="${AIDLC_URL_FRONTEND:?AIDLC_URL_FRONTEND must be set}"

echo "Checking API /health at ${API_URL}/health"
curl -fsS "${API_URL}/health" | grep -q '"status":"ok"'

echo "Checking API /ready at ${API_URL}/ready"
curl -fsS "${API_URL}/ready" | grep -q '"status":"ready"'

echo "Checking Frontend /api/health at ${FRONTEND_URL}/api/health"
curl -fsS "${FRONTEND_URL}/api/health" | grep -q '"status":"ok"'

MODULES=(
  "overview"
  "discover"
  "research"
  "scripts"
  "video-studio"
  "calendar"
  "library"
  "analytics"
  "integrations"
  "billing"
  "settings"
  "admin"
)

for mod in "${MODULES[@]}"; do
  echo "Checking Frontend route /${mod}"
  status_code="$(curl -sS -o /dev/null -w "%{http_code}" "${FRONTEND_URL}/${mod}")"
  if [[ "${status_code}" != "200" ]]; then
    echo "Expected HTTP 200 for /${mod}, got ${status_code}" >&2
    exit 1
  fi
done

echo "All smoke checks passed."
