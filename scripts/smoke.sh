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
curl -fsS "${API_URL}/system/status" | grep -q '"alembic_revision":"0004_subscriptions_deletion"'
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

echo "Checking Accounts, Workspaces & Members end-to-end flow at ${API_URL}"
SMOKE_SUFFIX="$(date +%s)-$$"
OWNER_EMAIL="smoke-owner-${SMOKE_SUFFIX}@discoverx.ai"
MEMBER_EMAIL="smoke-member-${SMOKE_SUFFIX}@discoverx.ai"
SMOKE_PASS="SmokePass123!"

owner_reg="$(curl -fsS -X POST "${API_URL}/api/v1/auth/register" \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"${OWNER_EMAIL}\",\"password\":\"${SMOKE_PASS}\",\"full_name\":\"Smoke Owner\"}")"
owner_verify_token="$(printf '%s' "${owner_reg}" | python3 -c "import sys, json; print(json.load(sys.stdin)['verification_token'])")"

owner_verify="$(curl -fsS -X POST "${API_URL}/api/v1/auth/verify-email" \
  -H "Content-Type: application/json" \
  -d "{\"token\":\"${owner_verify_token}\"}")"
owner_default_ws="$(printf '%s' "${owner_verify}" | python3 -c "import sys, json; print(json.load(sys.stdin)['default_workspace_id'])")"

owner_login="$(curl -fsS -X POST "${API_URL}/api/v1/auth/login" \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"${OWNER_EMAIL}\",\"password\":\"${SMOKE_PASS}\"}")"
owner_jwt="$(printf '%s' "${owner_login}" | python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])")"

curl -fsS -X PATCH "${API_URL}/api/v1/identity/me/profile" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "Content-Type: application/json" \
  -d '{"bio":"Smoke test bio","timezone":"UTC"}' | grep -q 'Smoke test bio'

curl -fsS "${API_URL}/api/v1/identity/sessions" \
  -H "Authorization: Bearer ${owner_jwt}" | grep -q '"is_current":true'

team_ws="$(curl -fsS -X POST "${API_URL}/api/v1/identity/workspaces" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "Content-Type: application/json" \
  -d "{\"name\":\"Smoke Team ${SMOKE_SUFFIX}\"}")"
team_ws_id="$(printf '%s' "${team_ws}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"

inv_res="$(curl -fsS -X POST "${API_URL}/api/v1/identity/workspaces/${team_ws_id}/invitations" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"${MEMBER_EMAIL}\",\"role\":\"member\"}")"
inv_token="$(printf '%s' "${inv_res}" | python3 -c "import sys, json; print(json.load(sys.stdin)['invitation_token'])")"

member_reg="$(curl -fsS -X POST "${API_URL}/api/v1/auth/register" \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"${MEMBER_EMAIL}\",\"password\":\"${SMOKE_PASS}\",\"full_name\":\"Smoke Member\"}")"
member_verify_token="$(printf '%s' "${member_reg}" | python3 -c "import sys, json; print(json.load(sys.stdin)['verification_token'])")"
curl -fsS -X POST "${API_URL}/api/v1/auth/verify-email" \
  -H "Content-Type: application/json" \
  -d "{\"token\":\"${member_verify_token}\"}" >/dev/null

member_login="$(curl -fsS -X POST "${API_URL}/api/v1/auth/login" \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"${MEMBER_EMAIL}\",\"password\":\"${SMOKE_PASS}\"}")"
member_jwt="$(printf '%s' "${member_login}" | python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])")"

curl -fsS -X POST "${API_URL}/api/v1/identity/invitations/accept" \
  -H "Authorization: Bearer ${member_jwt}" \
  -H "Content-Type: application/json" \
  -d "{\"token\":\"${inv_token}\"}" | grep -q "${team_ws_id}"

curl -fsS "${API_URL}/api/v1/identity/workspaces/${team_ws_id}/members" \
  -H "Authorization: Bearer ${member_jwt}" | grep -q "${MEMBER_EMAIL}"

cross_ws_code="$(curl -sS -o /dev/null -w "%{http_code}" -H "Authorization: Bearer ${member_jwt}" "${API_URL}/api/v1/identity/workspaces/${owner_default_ws}/members")"
if [[ "${cross_ws_code}" != "403" ]]; then
  echo "Expected HTTP 403 for cross-workspace member access, got ${cross_ws_code}" >&2
  exit 1
fi

echo "Checking Subscription-aware access at ${API_URL}"
curl -fsS "${API_URL}/api/v1/identity/workspaces/${team_ws_id}/subscription" \
  -H "Authorization: Bearer ${owner_jwt}" | grep -q '"plan":"free"'

free_feature_code="$(curl -sS -o /dev/null -w "%{http_code}" -H "Authorization: Bearer ${owner_jwt}" "${API_URL}/api/v1/identity/workspaces/${team_ws_id}/features/video_studio")"
if [[ "${free_feature_code}" != "403" ]]; then
  echo "Expected HTTP 403 for video_studio on free plan, got ${free_feature_code}" >&2
  exit 1
fi

curl -fsS -X PATCH "${API_URL}/api/v1/identity/workspaces/${team_ws_id}/subscription" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "Content-Type: application/json" \
  -d '{"plan":"pro","status":"active"}' | grep -q '"plan":"pro"'

curl -fsS "${API_URL}/api/v1/identity/workspaces/${team_ws_id}/features/video_studio" \
  -H "Authorization: Bearer ${owner_jwt}" | grep -q '"allowed":true'

echo "Checking Data Export & Secure Account Deletion at ${API_URL}"
curl -fsS "${API_URL}/api/v1/identity/me/export" \
  -H "Authorization: Bearer ${owner_jwt}" | grep -q "${OWNER_EMAIL}"

del_req="$(curl -fsS -X POST "${API_URL}/api/v1/identity/me/delete-request" \
  -H "Authorization: Bearer ${owner_jwt}")"
del_token="$(printf '%s' "${del_req}" | python3 -c "import sys, json; print(json.load(sys.stdin)['confirmation_token'])")"

curl -fsS -X POST "${API_URL}/api/v1/identity/me/delete-confirm" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "Content-Type: application/json" \
  -d "{\"confirmation_token\":\"${del_token}\",\"confirmation_phrase\":\"DELETE\"}" | grep -q '"deleted":true'

deleted_me_code="$(curl -sS -o /dev/null -w "%{http_code}" -H "Authorization: Bearer ${owner_jwt}" "${API_URL}/api/v1/identity/me")"
if [[ "${deleted_me_code}" != "401" ]]; then
  echo "Expected HTTP 401 after account deletion, got ${deleted_me_code}" >&2
  exit 1
fi

curl -fsS -X POST "${API_URL}/api/v1/auth/logout" \
  -H "Authorization: Bearer ${member_jwt}" | grep -q '"logged_out":true'

echo "All smoke checks passed."
