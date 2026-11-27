# MedStock AI — Local MySQL Pilot Backup Script (Windows PowerShell)
# Usage: .\backend\scripts\backup_mysql.ps1 [-OutputDir "C:\medstock_backups"]

param(
    [string]$OutputDir = "$PSScriptRoot\..\backups"
)

$ErrorActionPreference = "Stop"
$EnvPath = Resolve-Path "$PSScriptRoot\..\.env" -ErrorAction SilentlyContinue
$Config = @{
    MYSQL_HOST = "127.0.0.1"
    MYSQL_PORT = "3306"
    MYSQL_USER = "root"
    MYSQL_PASSWORD = ""
    MYSQL_DATABASE = "medstock_ai"
}

if ($EnvPath) {
    Get-Content $EnvPath | ForEach-Object {
        if ($_ -match '^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$') {
            $k = $Matches[1]
            $v = $Matches[2].Trim('"').Trim("'")
            if ($Config.ContainsKey($k)) { $Config[$k] = $v }
        }
    }
}

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$BackupFile = Join-Path $OutputDir "$($Config['MYSQL_DATABASE'])_$Timestamp.sql"

$Args = @(
    "--host=$($Config['MYSQL_HOST'])",
    "--port=$($Config['MYSQL_PORT'])",
    "--user=$($Config['MYSQL_USER'])",
    "--single-transaction",
    "--routines",
    "--triggers",
    $Config['MYSQL_DATABASE']
)

if ($Config['MYSQL_PASSWORD']) {
    $env:MYSQL_PWD = $Config['MYSQL_PASSWORD']
}

try {
    & mysqldump @Args | Out-File -FilePath $BackupFile -Encoding utf8
    if ($LASTEXITCODE -ne 0) {
        throw "mysqldump exited with code $LASTEXITCODE"
    }
    $Hash = (Get-FileHash -Path $BackupFile -Algorithm SHA256).Hash
    "$Hash  $BackupFile" | Out-File -FilePath "$BackupFile.sha256" -Encoding utf8
    Write-Host "Backup created successfully: $BackupFile"
    Write-Host "SHA256: $Hash"
}
finally {
    Remove-Item Env:\MYSQL_PWD -ErrorAction SilentlyContinue
}
