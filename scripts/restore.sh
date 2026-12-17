#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${1:?Usage: restore.sh <backup_dir>}"

if [ -f "${BACKUP_DIR}/TechInfoSpaceDB.dump" ] && command -v pg_restore >/dev/null 2>&1; then
  pg_restore -h "${POSTGRES_HOST:-localhost}" -p "${POSTGRES_PORT:-5432}" -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-TechInfoSpaceDB}" --clean --if-exists "${BACKUP_DIR}/TechInfoSpaceDB.dump"
fi

if [ -f "${BACKUP_DIR}/storage_markdown.tar.gz" ]; then
  tar -xzf "${BACKUP_DIR}/storage_markdown.tar.gz" -C .
fi

if [ -f "${BACKUP_DIR}/chromadb_data.tar.gz" ]; then
  tar -xzf "${BACKUP_DIR}/chromadb_data.tar.gz" -C .
fi

echo "Restore finished from ${BACKUP_DIR}"
