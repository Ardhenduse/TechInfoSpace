#!/usr/bin/env bash
set -euo pipefail

BACKUP_ROOT="${BACKUP_ROOT:-./backups}"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
DEST="${BACKUP_ROOT}/${TIMESTAMP}"
mkdir -p "${DEST}"

echo "Backing up TechInfoSpace to ${DEST} ..."
if command -v pg_dump >/dev/null 2>&1; then
  pg_dump -h "${POSTGRES_HOST:-localhost}" -p "${POSTGRES_PORT:-5432}" -U "${POSTGRES_USER:-postgres}" -F c -f "${DEST}/TechInfoSpaceDB.dump" "${POSTGRES_DB:-TechInfoSpaceDB}"
else
  echo "WARNING: pg_dump not found; skipping DB dump."
fi

if [ -d "./storage" ]; then
  tar -czf "${DEST}/storage_markdown.tar.gz" ./storage
fi

if [ -d "./infrastructure/chromadb/data" ]; then
  tar -czf "${DEST}/chromadb_data.tar.gz" ./infrastructure/chromadb/data
fi

echo "Backup completed: ${DEST}"
