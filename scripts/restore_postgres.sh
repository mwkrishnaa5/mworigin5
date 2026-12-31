#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="${ROOT_DIR}/deploy/docker-compose.prod.yml"
DUMP_FILE="${1:?Usage: restore_postgres.sh /path/to/mworigin.dump}"

test -f "${DUMP_FILE}"

docker compose -f "${COMPOSE_FILE}" exec -T db \
  pg_restore --clean --if-exists --no-owner --no-acl \
  -U "${POSTGRES_USER:-minuteway}" -d "${POSTGRES_DB:-minuteway}" \
  < "${DUMP_FILE}"
