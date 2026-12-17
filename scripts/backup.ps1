param(
    [string]$BackupRoot = ".\backups",
    [string]$PgHost = "localhost",
    [int]$PgPort = 5432,
    [string]$PgUser = "postgres",
    [string]$PgDb = "TechInfoSpaceDB"
)

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$Dest = Join-Path $BackupRoot $Timestamp
New-Item -ItemType Directory -Force -Path $Dest | Out-Null

Write-Host "Backing up TechInfoSpace to $Dest ..."

if (Get-Command pg_dump -ErrorAction SilentlyContinue) {
    pg_dump -h $PgHost -p $PgPort -U $PgUser -F c -f (Join-Path $Dest "TechInfoSpaceDB.dump") $PgDb
} else {
    Write-Warning "pg_dump not found on PATH; skipping database dump (install PostgreSQL client tools or run pg_dump from Postgres container)."
}

if (Test-Path ".\storage") {
    Compress-Archive -Path ".\storage\*" -DestinationPath (Join-Path $Dest "storage_markdown.zip") -Force
}

if (Test-Path ".\infrastructure\chromadb\data") {
    Compress-Archive -Path ".\infrastructure\chromadb\data\*" -DestinationPath (Join-Path $Dest "chromadb_data.zip") -Force
}

Write-Host "Backup completed: $Dest"
