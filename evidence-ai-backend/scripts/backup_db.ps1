<#
.SYNOPSIS
    Automated PostgreSQL database backup script for EvidenceAI (PowerShell).
.DESCRIPTION
    Creates a timestamped, compressed database backup including the pgvector extension,
    schema, and all document embedding vectors.
.PARAMETER OutputDir
    Directory where backup files are saved. Defaults to ./backups.
#>
param(
    [string]$OutputDir = "./backups"
)

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$BackupFile = Join-Path -Path $OutputDir -ChildPath "evidenceai_backup_$Timestamp.dump"

if (!(Test-Path -Path $OutputDir)) {
    New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
}

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "EvidenceAI PostgreSQL + pgvector Automated Backup" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "Backup target: $BackupFile" -ForegroundColor Yellow

# Use pg_dump in custom format (-Fc) which preserves schemas, blob/vector types, and allows selective restore
$env:PGPASSWORD = if ($env:PGPASSWORD) { $env:PGPASSWORD } else { "admin" }
$DB_USER = if ($env:PGUSER) { $env:PGUSER } else { "postgres" }
$DB_HOST = if ($env:PGHOST) { $env:PGHOST } else { "localhost" }
$DB_PORT = if ($env:PGPORT) { $env:PGPORT } else { "5432" }
$DB_NAME = if ($env:PGDATABASE) { $env:PGDATABASE } else { "evidenceai" }

Write-Host "Dumping database '$DB_NAME' from ${DB_HOST}:${DB_PORT} as user '$DB_USER'..." -ForegroundColor Cyan

pg_dump -h $DB_HOST -p $DB_PORT -U $DB_USER -d $DB_NAME -Fc -f $BackupFile

if ($LASTEXITCODE -eq 0) {
    $size = (Get-Item $BackupFile).Length / 1MB
    Write-Host "Backup completed successfully!" -ForegroundColor Green
    Write-Host "Size: $([math]::Round($size, 2)) MB" -ForegroundColor Green
    Write-Host "File: $BackupFile" -ForegroundColor Green
} else {
    Write-Host "Backup failed with exit code $LASTEXITCODE." -ForegroundColor Red
    exit 1
}

