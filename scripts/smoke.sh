#!/usr/bin/env bash
set -euo pipefail

API_URL="${AIDLC_URL_API:?AIDLC_URL_API must be set}"
FRONTEND_URL="${AIDLC_URL_FRONTEND:?AIDLC_URL_FRONTEND must be set}"

echo "Checking API /health at ${API_URL}/health"
curl -fsS "${API_URL}/health" | grep -q '"status":"ok"'

echo "Checking API /ready at ${API_URL}/ready"
ready_payload="$(curl -fsS "${API_URL}/ready")"
echo "${ready_payload}" | grep -q '"status":"ready"'
echo "${ready_payload}" | grep -q '"postgres":"ok"'
echo "${ready_payload}" | grep -q '"redis":"ok"'
echo "${ready_payload}" | grep -q '"minio":"ok"'

echo "Checking API /system/status at ${API_URL}/system/status"
curl -fsS "${API_URL}/system/status" | grep -q '"status":"ok"'
curl -fsS "${API_URL}/system/status" | grep -q '"alembic_revision":"0002_identity_tables"'
curl -fsS "${API_URL}/system/status" | grep -q '"migration_current":true'

echo "Checking API /metrics, security headers, rate-limit headers, and correlation ID headers"
curl -fsS "${API_URL}/metrics" | grep -q 'http_requests_total'
health_headers="$(curl -fsS -D - -o /dev/null -H "X-Correlation-ID: smoke-corr-001" "${API_URL}/health")"
echo "${health_headers}" | grep -qi 'X-Correlation-ID: smoke-corr-001'
echo "${health_headers}" | grep -qi 'X-Content-Type-Options: nosniff'
echo "${health_headers}" | grep -qi 'X-Frame-Options: DENY'
curl -fsS -D - -o /dev/null "${API_URL}/system/status" | grep -qi 'X-RateLimit-Limit:'

echo "Checking protected identity endpoint rejects unauthenticated requests with structured error"
unauth_code="$(curl -sS -o /dev/null -w "%{http_code}" "${API_URL}/api/v1/identity/me")"
if [[ "${unauth_code}" != "401" ]]; then
  echo "Expected HTTP 401 for unauthenticated /api/v1/identity/me, got ${unauth_code}" >&2
  exit 1
fi

echo "Checking Frontend /api/health at ${FRONTEND_URL}/api/health"
curl -fsS "${FRONTEND_URL}/api/health" | grep -q '"status":"ok"'

echo "Checking Frontend /api/system-status at ${FRONTEND_URL}/api/system-status"
curl -fsS "${FRONTEND_URL}/api/system-status" | grep -q '"status":"ok"'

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

echo "Checking Admin operations readiness UI at ${FRONTEND_URL}/admin"
curl -fsS "${FRONTEND_URL}/admin" | grep -q "operations-readiness-panel"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
PRE_COMMIT_CONFIG="${REPO_ROOT}/.pre-commit-config.yaml"

echo "Checking pre-commit configuration at ${PRE_COMMIT_CONFIG}"
if [[ ! -s "${PRE_COMMIT_CONFIG}" ]]; then
  echo "Missing or empty .pre-commit-config.yaml at ${PRE_COMMIT_CONFIG}" >&2
  exit 1
fi
grep -q "gitleaks" "${PRE_COMMIT_CONFIG}"
grep -q "ruff" "${PRE_COMMIT_CONFIG}"
grep -q "black" "${PRE_COMMIT_CONFIG}"

echo "Checking deployment pipeline and backup retention files"
test -s "${REPO_ROOT}/.github/workflows/deploy.yml"
test -x "${REPO_ROOT}/infra/backups/backup-postgres.sh"
test -x "${REPO_ROOT}/infra/backups/restore-postgres.sh"
test -x "${REPO_ROOT}/infra/backups/prune-backups.sh"
test -s "${REPO_ROOT}/infra/backups/retention-policy.json"

echo "All smoke checks passed."
