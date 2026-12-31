#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="${ROOT_DIR}/deploy/docker-compose.prod.yml"
BACKUP_DIR="${1:-${ROOT_DIR}/backups}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DATABASE_BACKUP="${BACKUP_DIR}/mworigin-${TIMESTAMP}.dump"
MEDIA_BACKUP="${BACKUP_DIR}/mworigin-media-${TIMESTAMP}.tar.gz"

mkdir -p "${BACKUP_DIR}"

docker compose -f "${COMPOSE_FILE}" exec -T db \
  pg_dump -Fc -Z9 -U "${POSTGRES_USER:-minuteway}" -d "${POSTGRES_DB:-minuteway}" \
  > "${DATABASE_BACKUP}"

tar -C "${ROOT_DIR}" -czf "${MEDIA_BACKUP}" data/uploads

printf '%s\n%s\n' "${DATABASE_BACKUP}" "${MEDIA_BACKUP}"
