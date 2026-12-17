param(
    [Parameter(Mandatory = $true)][string]$BackupDir,
    [string]$PgHost = "localhost",
    [int]$PgPort = 5432,
    [string]$PgUser = "postgres",
    [string]$PgDb = "TechInfoSpaceDB"
)

$DbDump = Join-Path $BackupDir "TechInfoSpaceDB.dump"
if ((Test-Path $DbDump) -and (Get-Command pg_restore -ErrorAction SilentlyContinue)) {
    Write-Host "Restoring TechInfoSpaceDB from $DbDump ..."
    pg_restore -h $PgHost -p $PgPort -U $PgUser -d $PgDb --clean --if-exists $DbDump
}

$StorageZip = Join-Path $BackupDir "storage_markdown.zip"
if (Test-Path $StorageZip) {
    Write-Host "Restoring canonical Markdown storage ..."
    Expand-Archive -Path $StorageZip -DestinationPath ".\storage" -Force
}

$ChromaZip = Join-Path $BackupDir "chromadb_data.zip"
if (Test-Path $ChromaZip) {
    Write-Host "Restoring ChromaDB data ..."
    Expand-Archive -Path $ChromaZip -DestinationPath ".\infrastructure\chromadb\data" -Force
}

Write-Host "Restore finished from $BackupDir"
