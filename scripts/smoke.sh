#!/usr/bin/env bash
set -euo pipefail

API_URL="${AIDLC_URL_API:?AIDLC_URL_API must be set}"
FRONTEND_URL="${AIDLC_URL_FRONTEND:?AIDLC_URL_FRONTEND must be set}"

echo "Checking API /health at ${API_URL}/health"
curl -fsS "${API_URL}/health" | grep '"status":"ok"' >/dev/null

echo "Checking API /ready at ${API_URL}/ready"
ready_payload="$(curl -fsS "${API_URL}/ready")"
printf '%s\n' "${ready_payload}" | grep '"status":"ready"' >/dev/null
printf '%s\n' "${ready_payload}" | grep '"postgres":"ok"' >/dev/null
printf '%s\n' "${ready_payload}" | grep '"redis":"ok"' >/dev/null
printf '%s\n' "${ready_payload}" | grep '"minio":"ok"' >/dev/null

echo "Checking API /system/status at ${API_URL}/system/status"
status_payload="$(curl -fsS "${API_URL}/system/status")"
printf '%s\n' "${status_payload}" | grep '"status":"ok"' >/dev/null
printf '%s\n' "${status_payload}" | grep '"alembic_revision":"0025_personalization_tables"' >/dev/null
printf '%s\n' "${status_payload}" | grep '"migration_current":true' >/dev/null

echo "Checking API /metrics, security headers, rate-limit headers, and correlation ID headers"
curl -fsS "${API_URL}/metrics" | grep 'http_requests_total' >/dev/null
health_headers="$(curl -fsS -D - -o /dev/null -H "X-Correlation-ID: smoke-corr-001" "${API_URL}/health")"
printf '%s\n' "${health_headers}" | grep -i 'X-Correlation-ID: smoke-corr-001' >/dev/null
printf '%s\n' "${health_headers}" | grep -i 'X-Content-Type-Options: nosniff' >/dev/null
printf '%s\n' "${health_headers}" | grep -i 'X-Frame-Options: DENY' >/dev/null
curl -fsS -D - -o /dev/null "${API_URL}/system/status" | grep -i 'X-RateLimit-Limit:' >/dev/null

echo "Checking protected identity endpoint rejects unauthenticated requests with structured error"
unauth_code="$(curl -sS -o /dev/null -w "%{http_code}" "${API_URL}/api/v1/identity/me")"
if [[ "${unauth_code}" != "401" ]]; then
  echo "Expected HTTP 401 for unauthenticated /api/v1/identity/me, got ${unauth_code}" >&2
  exit 1
fi

echo "Checking Frontend /api/health at ${FRONTEND_URL}/api/health"
curl -fsS "${FRONTEND_URL}/api/health" | grep '"status":"ok"' >/dev/null

echo "Checking Frontend /api/system-status at ${FRONTEND_URL}/api/system-status"
curl -fsS "${FRONTEND_URL}/api/system-status" | grep '"status":"ok"' >/dev/null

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

echo "Checking Overview Orchestration UI at ${FRONTEND_URL}/overview"
curl -fsS "${FRONTEND_URL}/overview" | grep "orchestration-panel" >/dev/null

echo "Checking Admin operations readiness UI at ${FRONTEND_URL}/admin"
curl -fsS "${FRONTEND_URL}/admin" | grep "operations-readiness-panel" >/dev/null

echo "Checking Integrations source registry UI at ${FRONTEND_URL}/integrations"
curl -fsS "${FRONTEND_URL}/integrations" | grep "source-registry-panel" >/dev/null

echo "Checking Discover events UI at ${FRONTEND_URL}/discover"
curl -fsS "${FRONTEND_URL}/discover" | grep "discovery-events-panel" >/dev/null

echo "Checking Research workspace UI at ${FRONTEND_URL}/research"
curl -fsS "${FRONTEND_URL}/research" | grep "research-workspace-panel" >/dev/null

echo "Checking Video Studio UI at ${FRONTEND_URL}/video-studio"
curl -fsS "${FRONTEND_URL}/video-studio" | grep "video-studio-panel" >/dev/null

echo "Checking Video Editing Studio UI at ${FRONTEND_URL}/video-studio/editor"
editor_status_code="$(curl -sS -o /dev/null -w "%{http_code}" "${FRONTEND_URL}/video-studio/editor")"
if [[ "${editor_status_code}" != "200" ]]; then
  echo "Expected HTTP 200 for /video-studio/editor, got ${editor_status_code}" >&2
  exit 1
fi
curl -fsS "${FRONTEND_URL}/video-studio/editor" | grep "editor-auth-required" >/dev/null

echo "Checking Integrations Social Accounts UI at ${FRONTEND_URL}/integrations"
curl -fsS "${FRONTEND_URL}/integrations" | grep "social-accounts-panel" >/dev/null

echo "Checking Calendar Publishing UI at ${FRONTEND_URL}/calendar"
calendar_html="$(curl -fsS "${FRONTEND_URL}/calendar")"
printf '%s\n' "${calendar_html}" | grep "publishing-panel" >/dev/null
printf '%s\n' "${calendar_html}" | grep "content-calendar-section" >/dev/null

echo "Checking Analytics UI at ${FRONTEND_URL}/analytics"
curl -fsS "${FRONTEND_URL}/analytics" | grep "analytics-dashboard" >/dev/null

echo "Checking Billing UI at ${FRONTEND_URL}/billing"
curl -fsS "${FRONTEND_URL}/billing" | grep "billing-panel" >/dev/null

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
  -d '{"bio":"Smoke test bio","timezone":"UTC"}' | grep 'Smoke test bio' >/dev/null

curl -fsS "${API_URL}/api/v1/identity/sessions" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"is_current":true' >/dev/null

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
  -d "{\"token\":\"${inv_token}\"}" | grep "${team_ws_id}" >/dev/null

curl -fsS "${API_URL}/api/v1/identity/workspaces/${team_ws_id}/members" \
  -H "Authorization: Bearer ${member_jwt}" | grep "${MEMBER_EMAIL}" >/dev/null

cross_ws_code="$(curl -sS -o /dev/null -w "%{http_code}" -H "Authorization: Bearer ${member_jwt}" "${API_URL}/api/v1/identity/workspaces/${owner_default_ws}/members")"
if [[ "${cross_ws_code}" != "403" ]]; then
  echo "Expected HTTP 403 for cross-workspace member access, got ${cross_ws_code}" >&2
  exit 1
fi

echo "Checking Subscription-aware access at ${API_URL}"
curl -fsS "${API_URL}/api/v1/identity/workspaces/${team_ws_id}/subscription" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"plan":"free"' >/dev/null

free_feature_code="$(curl -sS -o /dev/null -w "%{http_code}" -H "Authorization: Bearer ${owner_jwt}" "${API_URL}/api/v1/identity/workspaces/${team_ws_id}/features/video_studio")"
if [[ "${free_feature_code}" != "403" ]]; then
  echo "Expected HTTP 403 for video_studio on free plan, got ${free_feature_code}" >&2
  exit 1
fi

curl -fsS -X PATCH "${API_URL}/api/v1/identity/workspaces/${team_ws_id}/subscription" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "Content-Type: application/json" \
  -d '{"plan":"pro","status":"active"}' | grep '"plan":"pro"' >/dev/null

curl -fsS "${API_URL}/api/v1/identity/workspaces/${team_ws_id}/features/video_studio" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"allowed":true' >/dev/null

echo "Checking Source Registry & Ingestion end-to-end flow at ${API_URL}"
src_created="$(curl -fsS -X POST "${API_URL}/api/v1/sources" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"name":"Smoke RSS Source","connector_type":"rss","endpoint_url":"https://example.com/rss.xml","poll_schedule":"*/15 * * * *","poll_interval_seconds":900}')"
src_id="$(printf '%s' "${src_created}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"

curl -fsS "${API_URL}/api/v1/sources" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep "${src_id}" >/dev/null

curl -fsS -X PATCH "${API_URL}/api/v1/sources/${src_id}" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"poll_interval_seconds":600,"poll_schedule":"*/10 * * * *"}' | grep '"poll_interval_seconds":600' >/dev/null

smoke_rss='<rss version="2.0"><channel><title>Smoke Daily</title><item><title>AI Agents in 2026</title><link>https://example.com/articles/ai-agents/?utm_source=smoke#top</link><description>Autonomous workflows scale across teams.</description><pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>'
ingest_payload="$(python3 -c "import json, sys; print(json.dumps({'idempotency_key': 'smoke-win-1', 'raw_content': sys.argv[1]}))" "${smoke_rss}")"
curl -fsS -X POST "${API_URL}/api/v1/sources/${src_id}/ingest" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d "${ingest_payload}" | grep '"new_count":1' >/dev/null

dup_run_code="$(curl -sS -o /dev/null -w "%{http_code}" -X POST "${API_URL}/api/v1/sources/${src_id}/ingest" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d "${ingest_payload}")"
if [[ "${dup_run_code}" != "409" ]]; then
  echo "Expected HTTP 409 for duplicate idempotency_key, got ${dup_run_code}" >&2
  exit 1
fi

curl -fsS "${API_URL}/api/v1/sources/articles?source_id=${src_id}" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep 'https://example.com/articles/ai-agents' >/dev/null

curl -fsS "${API_URL}/api/v1/sources/events" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep 'AI Agents in 2026' >/dev/null

echo "Checking Discovery Feed, Scoring, and Detail endpoints at ${API_URL}"
disc_feed="$(curl -fsS "${API_URL}/api/v1/discoveries?limit=5" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}")"
printf '%s\n' "${disc_feed}" | grep 'AI Agents in 2026' >/dev/null
printf '%s\n' "${disc_feed}" | grep '"importance_score":' >/dev/null
disc_id="$(printf '%s' "${disc_feed}" | python3 -c "import sys, json; print(json.load(sys.stdin)['items'][0]['id'])")"

curl -fsS "${API_URL}/api/v1/discoveries/trending" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep "${disc_id}" >/dev/null

curl -fsS "${API_URL}/api/v1/discoveries/important" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep "${disc_id}" >/dev/null

disc_detail="$(curl -fsS "${API_URL}/api/v1/discoveries/${disc_id}" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}")"
printf '%s\n' "${disc_detail}" | grep '"event_history":' >/dev/null
printf '%s\n' "${disc_detail}" | grep '"related_announcements":' >/dev/null

curl -fsS "${API_URL}/api/v1/discoveries/${disc_id}/sources" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"source_url":' >/dev/null

curl -fsS "${API_URL}/api/v1/discoveries/${disc_id}/related" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '^\[' >/dev/null

echo "Checking Discovery Search, Suggestions, Save/Dismiss, and Recommendations at ${API_URL}"
curl -fsS "${API_URL}/api/v1/search/suggestions?q=Agent" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"suggestions":' >/dev/null

curl -fsS "${API_URL}/api/v1/search?q=Agent" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep "${disc_id}" >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/discoveries/${disc_id}/save" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"interaction_type":"saved"' >/dev/null

curl -fsS "${API_URL}/api/v1/discoveries/recommended" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep "${disc_id}" >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/discoveries/${disc_id}/dismiss" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"interaction_type":"dismissed"' >/dev/null

echo "Checking AI Research with Verification end-to-end flow at ${API_URL}"
research_job="$(curl -fsS -X POST "${API_URL}/api/v1/research" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d "{\"discovery_event_id\":\"${disc_id}\"}")"
research_job_id="$(printf '%s' "${research_job}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"

research_status="queued"
for _ in $(seq 1 30); do
  status_payload="$(curl -fsS "${API_URL}/api/v1/research/${research_job_id}/status" \
    -H "Authorization: Bearer ${owner_jwt}" \
    -H "X-Workspace-ID: ${team_ws_id}")"
  research_status="$(printf '%s' "${status_payload}" | python3 -c "import sys, json; print(json.load(sys.stdin)['status'])")"
  if [[ "${research_status}" == "completed" ]]; then
    break
  fi
  if [[ "${research_status}" == "failed" ]]; then
    echo "Research job ${research_job_id} failed: ${status_payload}" >&2
    exit 1
  fi
  sleep 1
done

if [[ "${research_status}" != "completed" ]]; then
  echo "Research job ${research_job_id} did not complete in time (status=${research_status})" >&2
  exit 1
fi

research_report="$(curl -fsS "${API_URL}/api/v1/research/${research_job_id}/report" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}")"
printf '%s\n' "${research_report}" | grep '"what_happened":' >/dev/null
printf '%s\n' "${research_report}" | grep '"claims":' >/dev/null
printf '%s\n' "${research_report}" | grep '"unverified_claims":' >/dev/null
printf '%s\n' "${research_report}" | grep '"sources":' >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/research/${research_job_id}/follow-up" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"focus_prompt":"Verify developer adoption signals"}' | grep "\"parent_job_id\":\"${research_job_id}\"" >/dev/null

echo "Checking Script Generation, Editing, Regeneration, Versions, and Translation at ${API_URL}"
research_report_id="$(printf '%s' "${research_report}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"
content_proj="$(curl -fsS -X POST "${API_URL}/api/v1/content/projects" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d "{\"title\":\"Agentic Smoke Script\",\"topic\":\"Agentic Runtime\",\"research_report_id\":\"${research_report_id}\",\"audience\":\"developers\",\"language\":\"en\",\"tone\":\"technical\",\"video_format\":\"explainer\",\"duration_seconds\":180,\"platform\":\"youtube\",\"content_category\":\"tech_review\"}")"
content_proj_id="$(printf '%s' "${content_proj}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"

gen_script="$(curl -fsS -X POST "${API_URL}/api/v1/content/projects/${content_proj_id}/scripts" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{}')"
script_id="$(printf '%s' "${gen_script}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"
printf '%s\n' "${gen_script}" | grep '"scenes":' >/dev/null
printf '%s\n' "${gen_script}" | grep '"call_to_action":' >/dev/null

curl -fsS -X PATCH "${API_URL}/api/v1/content/scripts/${script_id}" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"hook":"Smoke-edited hook"}' | grep '"current_version_number":2' >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/content/scripts/${script_id}/regenerate" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"section":"conclusion","instructions":"Keep concise"}' | grep '"current_version_number":3' >/dev/null

curl -fsS "${API_URL}/api/v1/content/scripts/${script_id}/versions" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"version_number":3' >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/content/scripts/${script_id}/translate" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"target_language":"es"}' | grep "\"parent_script_id\":\"${script_id}\"" >/dev/null

echo "Checking Video Generation, Validation, Preview, MP4 Export, and History at ${API_URL}"
video_job="$(curl -fsS -X POST "${API_URL}/api/v1/videos/generate" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d "{\"script_id\":\"${script_id}\",\"aspect_ratios\":[\"16:9\",\"9:16\",\"1:1\"]}")"
video_job_id="$(printf '%s' "${video_job}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"
printf '%s\n' "${video_job}" | grep '"render_provider":"template"' >/dev/null

video_status=""
for _ in $(seq 1 20); do
  v_status_payload="$(curl -fsS "${API_URL}/api/v1/videos/${video_job_id}/status" \
    -H "Authorization: Bearer ${owner_jwt}" \
    -H "X-Workspace-ID: ${team_ws_id}")"
  video_status="$(printf '%s' "${v_status_payload}" | python3 -c "import sys, json; print(json.load(sys.stdin)['status'])")"
  if [[ "${video_status}" == "completed" ]]; then
    printf '%s\n' "${v_status_payload}" | grep '"validation_status":"passed"' >/dev/null
    break
  fi
  if [[ "${video_status}" == "failed" ]]; then
    echo "Video job ${video_job_id} failed: ${v_status_payload}" >&2
    exit 1
  fi
  sleep 1
done

if [[ "${video_status}" != "completed" ]]; then
  echo "Video job ${video_job_id} did not complete in time (status=${video_status})" >&2
  exit 1
fi

curl -fsS "${API_URL}/api/v1/videos/catalog" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"unsplash-arch-002"' >/dev/null

studio_patch="$(curl -fsS -X PATCH "${API_URL}/api/v1/videos/${video_job_id}" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"title":"Smoke Edited Video","aspect_ratios":["9:16"],"branding":{"brand_name":"SmokeBrand","primary_color":"#0EA5E9","watermark_text":"SmokeWM","voice_profile":"neural-en-warm","voiceover_volume":90,"include_subtitles":true,"include_background_audio":true,"background_audio_track":"uplifting-corporate-cc0","background_audio_volume":40},"scenes":[{"scene_number":1,"title":"Smoke Edited Scene","narration":"Smoke edited narration"}],"subtitles_vtt":"WEBVTT\n\n00:00:00.000 --> 00:00:15.000\nSmoke edited subtitle"}')"
printf '%s\n' "${studio_patch}" | grep '"Smoke Edited Video"' >/dev/null
printf '%s\n' "${studio_patch}" | grep '"Smoke Edited Scene"' >/dev/null

curl -fsS "${API_URL}/api/v1/videos/${video_job_id}/preview" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"stream_urls":' >/dev/null

export_payload="$(curl -fsS -X POST "${API_URL}/api/v1/videos/${video_job_id}/export" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"aspect_ratio":"9:16"}')"
printf '%s\n' "${export_payload}" | grep '"content_type":"video/mp4"' >/dev/null

curl -fsS "${API_URL}/api/v1/videos/${video_job_id}/download?aspect_ratio=9:16" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep 'ftyp' >/dev/null

curl -fsS "${API_URL}/api/v1/videos" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep "${video_job_id}" >/dev/null

curl -fsS "${API_URL}/api/v1/videos/${video_job_id}/project" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep "\"job_id\":\"${video_job_id}\"" >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/videos/${video_job_id}/project/scenes/1/image" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"external_asset_id":"unsplash-arch-002"}' | grep '"Cloud architecture diagram and server rack"' >/dev/null

curl -fsS -X PATCH "${API_URL}/api/v1/videos/${video_job_id}/project" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"title":"Smoke Editing Studio Project","aspect_ratios":["16:9","9:16"],"branding":{"brand_name":"SmokeBrand","primary_color":"#0EA5E9","watermark_text":"SmokeWM"}}' | grep '"estimated_credits":' >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/videos/${video_job_id}/project/render" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"aspect_ratios":["16:9","9:16"]}' | grep '"validation_status":"passed"' >/dev/null

echo "Checking Publishing OAuth Connect/Refresh/Disconnect at ${API_URL}"
curl -fsS "${API_URL}/api/v1/publishing/oauth/providers" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"linkedin"' >/dev/null

oauth_connect="$(curl -fsS -X POST "${API_URL}/api/v1/publishing/oauth/connect" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"platform":"instagram","account_handle":"@smoke_ig","display_name":"Smoke Instagram","access_token":"smoke-ig-secret-access","refresh_token":"smoke-ig-secret-refresh"}')"
if printf '%s' "${oauth_connect}" | grep -q "smoke-ig-secret-access"; then
  echo "Publishing OAuth access token leaked in API response" >&2
  exit 1
fi
oauth_ig_id="$(printf '%s' "${oauth_connect}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"
curl -fsS -X POST "${API_URL}/api/v1/publishing/oauth/accounts/${oauth_ig_id}/refresh" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"has_access_token":true' >/dev/null
curl -fsS -X DELETE "${API_URL}/api/v1/publishing/oauth/accounts/${oauth_ig_id}" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"tokens_removed":true' >/dev/null

echo "Checking Social Account Connection, Publishing Agent Approval Gate, History & Retry at ${API_URL}"
social_connect="$(curl -fsS -X POST "${API_URL}/api/v1/social/accounts/connect" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"platform":"youtube","account_handle":"@smoke_yt","display_name":"Smoke YouTube","access_token":"smoke-secret-access-token-123","refresh_token":"smoke-secret-refresh-token-123"}')"
if printf '%s' "${social_connect}" | grep -q "smoke-secret-access-token-123"; then
  echo "OAuth access token leaked in API response" >&2
  exit 1
fi
social_account_id="$(printf '%s' "${social_connect}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"

failed_sched="$(curl -fsS -X POST "${API_URL}/api/v1/posts/schedule" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d "{\"video_job_id\":\"${video_job_id}\",\"social_account_id\":\"${social_account_id}\",\"simulate_publish_failure\":true}")"
printf '%s\n' "${failed_sched}" | grep '"status":"pending_approval"' >/dev/null
post_id="$(printf '%s' "${failed_sched}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"

curl -fsS -X POST "${API_URL}/api/v1/posts/${post_id}/publish" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"approved":true}' | grep '"status":"failed"' >/dev/null

curl -fsS "${API_URL}/api/v1/posts/history" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"retry_available":true' >/dev/null

curl -fsS "${API_URL}/api/v1/posts/${post_id}/status" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"http_status":503' >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/posts/${post_id}/retry" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"simulate_publish_failure":false}' | grep '"status":"published"' >/dev/null

echo "Checking Content Calendar filters and rescheduling at ${API_URL}"
cal_sched="$(curl -fsS -X POST "${API_URL}/api/v1/posts/schedule" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d "{\"video_job_id\":\"${video_job_id}\",\"social_account_id\":\"${social_account_id}\",\"scheduled_for\":\"2026-12-25T10:00:00Z\"}")"
cal_post_id="$(printf '%s' "${cal_sched}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"

curl -fsS "${API_URL}/api/v1/posts/calendar?status=draft&platform=youtube" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep "${cal_post_id}" >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/posts/${cal_post_id}/publish" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"approved":true,"publish_immediately":false}' | grep '"status":"scheduled"' >/dev/null

curl -fsS -X PATCH "${API_URL}/api/v1/posts/${cal_post_id}/reschedule" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"scheduled_for":"2026-12-28T15:00:00Z"}' | grep '2026-12-28T15:00:00' >/dev/null

curl -fsS "${API_URL}/api/v1/posts/calendar?status=scheduled&platform=youtube" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep "${cal_post_id}" >/dev/null

echo "Checking Analytics metrics collection and endpoints at ${API_URL}"
curl -fsS -X POST "${API_URL}/api/v1/analytics/collect" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d "{\"entries\":[{\"social_post_id\":\"${post_id}\",\"views\":250,\"likes\":25,\"comments\":5,\"shares\":0,\"watch_time_seconds\":null}]}" | grep '"collected_count":1' >/dev/null

curl -fsS "${API_URL}/api/v1/analytics/overview?time_range=30d" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"views":250' >/dev/null

curl -fsS "${API_URL}/api/v1/analytics/platforms?time_range=30d" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"watch_time_seconds":null' >/dev/null

curl -fsS "${API_URL}/api/v1/analytics/content?time_range=30d" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep "${post_id}" >/dev/null

curl -fsS "${API_URL}/api/v1/analytics/trends?time_range=30d" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"has_data":true' >/dev/null

curl -fsS -X DELETE "${API_URL}/api/v1/social/accounts/${social_account_id}" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"tokens_removed":true' >/dev/null

curl -fsS "${API_URL}/api/v1/sources/${src_id}/health" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"health_status":"healthy"' >/dev/null

curl -fsS "${API_URL}/api/v1/sources/${src_id}/history" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"outcome":"success"' >/dev/null

curl -fsS -X DELETE "${API_URL}/api/v1/sources/${src_id}" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" >/dev/null

echo "Checking Subscription & Billing end-to-end flow at ${API_URL}"
curl -fsS "${API_URL}/api/v1/billing/plans" | grep '"creator"' >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/billing/checkout" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"plan_id":"creator","billing_interval":"monthly"}' | grep '"plan_id":"creator"' >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/billing/upgrade" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Content-Type: application/json" \
  -d '{"plan_id":"pro","billing_interval":"annual"}' | grep '"plan_id":"pro"' >/dev/null

curl -fsS "${API_URL}/api/v1/billing/invoices" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"status":"paid"' >/dev/null

curl -fsS "${API_URL}/api/v1/billing/usage" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"monthly_credit_limit":5000' >/dev/null

echo "Checking Notification Events & Delivery at ${API_URL}"
curl -fsS "${API_URL}/api/v1/notifications/channels" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"subscription_changed"' >/dev/null

notif_list="$(curl -fsS "${API_URL}/api/v1/notifications" \
  -H "Authorization: Bearer ${owner_jwt}")"
printf '%s' "${notif_list}" | grep '"welcome"' >/dev/null
printf '%s' "${notif_list}" | grep '"subscription_changed"' >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/notifications/reminders/check" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"reminders_sent"' >/dev/null

curl -fsS -X POST "${API_URL}/api/v1/notifications/read-all" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"updated_count"' >/dev/null

curl -fsS "${API_URL}/api/v1/notifications?unread_only=true" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"unread_count":0' >/dev/null

echo "Checking Admin Dashboard UI & API at ${API_URL}"
curl -fsS "${FRONTEND_URL}/admin" | grep "admin-dashboard-panel" >/dev/null

admin_forbidden_code="$(curl -sS -o /dev/null -w "%{http_code}" -H "Authorization: Bearer ${member_jwt}" "${API_URL}/api/v1/admin/overview")"
if [[ "${admin_forbidden_code}" != "403" ]]; then
  echo "Expected HTTP 403 for non-admin /api/v1/admin/overview, got ${admin_forbidden_code}" >&2
  exit 1
fi

curl -fsS -X POST "${API_URL}/api/v1/admin/bootstrap" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"is_superuser":true' >/dev/null

curl -fsS "${API_URL}/api/v1/admin/overview" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"users_count"' >/dev/null
curl -fsS "${API_URL}/api/v1/admin/users" \
  -H "Authorization: Bearer ${owner_jwt}" | grep "${OWNER_EMAIL}" >/dev/null
curl -fsS "${API_URL}/api/v1/admin/workspaces" \
  -H "Authorization: Bearer ${owner_jwt}" | grep "${team_ws_id}" >/dev/null
curl -fsS "${API_URL}/api/v1/admin/sources" \
  -H "Authorization: Bearer ${owner_jwt}" >/dev/null
curl -fsS "${API_URL}/api/v1/admin/ingestion-runs" \
  -H "Authorization: Bearer ${owner_jwt}" >/dev/null
curl -fsS "${API_URL}/api/v1/admin/jobs" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"research_jobs"' >/dev/null
curl -fsS "${API_URL}/api/v1/admin/costs" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"total_estimated_cost_usd"' >/dev/null
curl -fsS "${API_URL}/api/v1/admin/integrations" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"social_accounts"' >/dev/null
curl -fsS "${API_URL}/api/v1/admin/errors" \
  -H "Authorization: Bearer ${owner_jwt}" >/dev/null
curl -fsS "${API_URL}/api/v1/admin/audit-logs" \
  -H "Authorization: Bearer ${owner_jwt}" | grep '"admin.bootstrap"' >/dev/null

echo "Checking AI Providers, Orchestration & Background Jobs flow at ${API_URL}"
curl -fsS "${API_URL}/api/v1/ai-providers" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"deterministic"' >/dev/null

curl -fsS "${API_URL}/api/v1/orchestration/agents" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"publishing"' >/dev/null

wf_payload="$(curl -fsS -X POST "${API_URL}/api/v1/orchestration/workflows" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" \
  -H "Idempotency-Key: smoke-wf-${SMOKE_SUFFIX}" \
  -H "Content-Type: application/json" \
  -d '{"topic":"Smoke Orchestration Pipeline","target_platforms":["youtube"],"require_publish_approval":true}')"
wf_id="$(printf '%s' "${wf_payload}" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")"
wf_job_id="$(printf '%s' "${wf_payload}" | python3 -c "import sys, json; print(json.load(sys.stdin)['background_job_id'])")"

curl -fsS "${API_URL}/api/v1/orchestration/workflows/${wf_id}" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"content_pipeline"' >/dev/null

curl -fsS "${API_URL}/api/v1/jobs/${wf_job_id}" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "X-Workspace-ID: ${team_ws_id}" | grep '"langgraph_orchestrator"' >/dev/null

echo "Checking Data Export & Secure Account Deletion at ${API_URL}"
curl -fsS "${API_URL}/api/v1/identity/me/export" \
  -H "Authorization: Bearer ${owner_jwt}" | grep "${OWNER_EMAIL}" >/dev/null

del_req="$(curl -fsS -X POST "${API_URL}/api/v1/identity/me/delete-request" \
  -H "Authorization: Bearer ${owner_jwt}")"
del_token="$(printf '%s' "${del_req}" | python3 -c "import sys, json; print(json.load(sys.stdin)['confirmation_token'])")"

curl -fsS -X POST "${API_URL}/api/v1/identity/me/delete-confirm" \
  -H "Authorization: Bearer ${owner_jwt}" \
  -H "Content-Type: application/json" \
  -d "{\"confirmation_token\":\"${del_token}\",\"confirmation_phrase\":\"DELETE\"}" | grep '"deleted":true' >/dev/null

deleted_me_code="$(curl -sS -o /dev/null -w "%{http_code}" -H "Authorization: Bearer ${owner_jwt}" "${API_URL}/api/v1/identity/me")"
if [[ "${deleted_me_code}" != "401" ]]; then
  echo "Expected HTTP 401 after account deletion, got ${deleted_me_code}" >&2
  exit 1
fi

curl -fsS -X POST "${API_URL}/api/v1/auth/logout" \
  -H "Authorization: Bearer ${member_jwt}" | grep '"logged_out":true' >/dev/null

echo "All smoke checks passed."
