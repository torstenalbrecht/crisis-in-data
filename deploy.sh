#!/usr/bin/env bash
# Deploy: git pull -> docker compose build -> restart -> migrate

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${SCRIPT_DIR}/deploy.env"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing: ${ENV_FILE}" >&2
  echo "Copy deploy.env.example to deploy.env and enter your server details." >&2
  exit 1
fi

source "$ENV_FILE"

: "${DEPLOY_HOST:?DEPLOY_HOST must be set in deploy.env}"
: "${DEPLOY_PATH:?DEPLOY_PATH must be set in deploy.env}"

REF="${1:-${DEPLOY_BRANCH:-main}}"
MIGRATE="${DEPLOY_MIGRATE:-true}"
SSH_OPTS="${DEPLOY_SSH_OPTS:-}"

log() { printf '[deploy] %s\n' "$*"; }
log "Target: ${DEPLOY_HOST}:${DEPLOY_PATH}  Ref: ${REF}"

ssh ${SSH_OPTS} "${DEPLOY_HOST}" bash -s <<REMOTE
set -euo pipefail
cd "${DEPLOY_PATH}"

echo "[remote] Before: \$(git rev-parse --short HEAD)"
git fetch origin --tags --prune
git checkout "${REF}"
git reset --hard "origin/${REF}" 2>/dev/null || true
echo "[remote] Now: \$(git rev-parse --short HEAD)"

docker compose build app assay
docker compose up -d --remove-orphans db app assay assay-gateway

if [[ "${MIGRATE}" == "true" ]]; then
  # Back up before migrations: some delete data (e.g. 0019). If the backup fails, nothing is migrated.
  if [[ -x deploy/backup-db.sh ]] && [[ "\$(docker compose run --rm -T app alembic current 2>/dev/null | tail -1)" != *"(head)"* ]]; then
    APP_DIR="${DEPLOY_PATH}" ./deploy/backup-db.sh
  fi
  docker compose run --rm app alembic upgrade head
fi

docker image prune -f
docker compose ps
REMOTE

log "Done."
