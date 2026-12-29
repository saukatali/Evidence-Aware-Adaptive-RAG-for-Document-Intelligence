#!/usr/bin/env bash
# ==============================================================================
# EvidenceAI PostgreSQL + pgvector Database Restore Script
# ==============================================================================
set -euo pipefail

if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <path_to_backup_file.dump>"
    exit 1
fi

BACKUP_FILE="$1"

if [ ! -f "${BACKUP_FILE}" ]; then
    echo "Error: Backup file '${BACKUP_FILE}' not found."
    exit 1
fi

DB_HOST="${PGHOST:-localhost}"
DB_PORT="${PGPORT:-5432}"
DB_USER="${PGUSER:-postgres}"
DB_NAME="${PGDATABASE:-evidenceai}"

echo "=========================================================="
echo "EvidenceAI PostgreSQL + pgvector Restore Procedure"
echo "=========================================================="
echo "Restoring from: ${BACKUP_FILE}"
echo "Target DB:      ${DB_NAME} on ${DB_HOST}:${DB_PORT}"

# pg_restore: --clean drops existing tables, --if-exists avoids errors if clean
pg_restore \
  -h "${DB_HOST}" \
  -p "${DB_PORT}" \
  -U "${DB_USER}" \
  -d "${DB_NAME}" \
  --clean \
  --if-exists \
  --no-owner \
  --no-privileges \
  "${BACKUP_FILE}"

echo "Database restoration completed successfully."

