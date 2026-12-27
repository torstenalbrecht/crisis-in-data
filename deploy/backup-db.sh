#!/usr/bin/env bash
# Daily DB backup with rotation. Started by a systemd timer (see README_STRATO.md).
#   BACKUP_DIR           target (default /data/sites/backups)
#   KEEP_DAYS            days to keep (default 14)
#   BACKUP_RSYNC_TARGET  optional, external target (e.g. backup@backup-host:/backups/crisisindata/) -- a backup on the same server is no backup
set -euo pipefail

APP_DIR="${APP_DIR:-/data/sites/crisisindata}"
BACKUP_DIR="${BACKUP_DIR:-$(dirname "${APP_DIR}")/backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"
DB_SERVICE="${DB_SERVICE:-db}"
FILE="${BACKUP_DIR}/cid-$(date +%Y%m%d-%H%M).dump"

mkdir -p "${BACKUP_DIR}"
cd "${APP_DIR}"
docker compose exec -T "${DB_SERVICE}" sh -c \
  "pg_dump -U \"${PG_USER:-\$POSTGRES_USER}\" -d \"${PG_DB:-\$POSTGRES_DB}\" -Fc" > "${FILE}.tmp"
[ -s "${FILE}.tmp" ] || { rm -f "${FILE}.tmp"; echo "Backup empty, aborted." >&2; exit 1; }
mv "${FILE}.tmp" "${FILE}"
chmod 600 "${FILE}"
find "${BACKUP_DIR}" -name 'cid-*.dump' -mtime "+${KEEP_DAYS}" -delete
echo "Backup: ${FILE} ($(du -h "${FILE}" | cut -f1))"

if [ -n "${BACKUP_RSYNC_TARGET:-}" ]; then
  rsync -a --partial "${FILE}" "${BACKUP_RSYNC_TARGET}"
  echo "Copied to ${BACKUP_RSYNC_TARGET}"
fi
