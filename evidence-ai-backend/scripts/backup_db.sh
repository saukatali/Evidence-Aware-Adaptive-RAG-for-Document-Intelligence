#!/usr/bin/env bash
# ==============================================================================
# EvidenceAI PostgreSQL + pgvector Automated Backup Script (Linux / macOS / Cloud)
# ==============================================================================
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE="${BACKUP_DIR}/evidenceai_backup_${TIMESTAMP}.dump"

mkdir -p "${BACKUP_DIR}"

DB_HOST="${PGHOST:-localhost}"
DB_PORT="${PGPORT:-5432}"
DB_USER="${PGUSER:-postgres}"
DB_NAME="${PGDATABASE:-evidenceai}"

echo "=========================================================="
echo "EvidenceAI PostgreSQL + pgvector Automated Backup"
echo "=========================================================="
echo "Target host: ${DB_HOST}:${DB_PORT}"
echo "Database:    ${DB_NAME}"
echo "Backup file: ${BACKUP_FILE}"

# pg_dump with custom archive format (-Fc)
# Preserves pgvector extension, vector column types, indices, and constraints
pg_dump \
  -h "${DB_HOST}" \
  -p "${DB_PORT}" \
  -U "${DB_USER}" \
  -d "${DB_NAME}" \
  -Fc \
  -f "${BACKUP_FILE}"

echo "Backup created successfully: ${BACKUP_FILE}"
ls -lh "${BACKUP_FILE}"

