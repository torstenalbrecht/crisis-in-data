#!/usr/bin/env bash
# Deploy: git pull -> docker compose build -> restart -> migrate

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${SCRIPT_DIR}/deploy.env"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Fehlt: ${ENV_FILE}" >&2
  echo "Kopiere deploy.env.example nach deploy.env und trage deine Serverdaten ein." >&2
  exit 1
fi

source "$ENV_FILE"

: "${DEPLOY_HOST:?DEPLOY_HOST muss in deploy.env gesetzt sein}"
: "${DEPLOY_PATH:?DEPLOY_PATH muss in deploy.env gesetzt sein}"

REF="${1:-${DEPLOY_BRANCH:-main}}"
MIGRATE="${DEPLOY_MIGRATE:-true}"
SSH_OPTS="${DEPLOY_SSH_OPTS:-}"

log() { printf '[deploy] %s\n' "$*"; }
log "Ziel: ${DEPLOY_HOST}:${DEPLOY_PATH}  Ref: ${REF}"

ssh ${SSH_OPTS} "${DEPLOY_HOST}" bash -s <<REMOTE
set -euo pipefail
cd "${DEPLOY_PATH}"

echo "[remote] Vorher: \$(git rev-parse --short HEAD)"
git fetch origin --tags --prune
git checkout "${REF}"
git reset --hard "origin/${REF}" 2>/dev/null || true
echo "[remote] Jetzt: \$(git rev-parse --short HEAD)"

docker compose build app assay
docker compose up -d --remove-orphans db app assay assay-gateway

if [[ "${MIGRATE}" == "true" ]]; then
  # Vor Migrationen sichern: manche loeschen Daten (z. B. 0019). Scheitert das Backup, wird nicht migriert.
  if [[ -x deploy/backup-db.sh ]] && [[ "\$(docker compose run --rm -T app alembic current 2>/dev/null | tail -1)" != *"(head)"* ]]; then
    APP_DIR="${DEPLOY_PATH}" ./deploy/backup-db.sh
  fi
  docker compose run --rm app alembic upgrade head
fi

docker image prune -f
docker compose ps
REMOTE

log "Fertig."
