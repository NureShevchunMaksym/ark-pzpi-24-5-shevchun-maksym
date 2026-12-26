<#
.SYNOPSIS
Розгортання системи моніторингу свіжості продуктів на Windows.

.EXAMPLE
.\system.ps1 install -AdminPassword <пароль>   встановити й наповнити базу
.\system.ps1 start                             запустити всі частини
.\system.ps1 status                            перевірити їхній стан
.\system.ps1 stop                              зупинити

Права адміністратора не потрібні. Програми, база, ключі та копії
зберігаються поза репозиторієм, у теці %LOCALAPPDATA%\FridgeSystem.
#>
param(
    [Parameter(Mandatory, Position = 0)]
    [ValidateSet("install", "start", "status", "stop")]
    [string]$Command,
    [string]$AdminEmail = "admin@example.com",
    [string]$AdminPassword
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$Project = Split-Path $PSScriptRoot
$Server = Join-Path $Project "server"
$Python = Join-Path $Server ".venv\Scripts\python.exe"
$Root = Join-Path $env:LOCALAPPDATA "FridgeSystem"
$PgBin = Join-Path $Root "postgresql\bin"
$PgData = Join-Path $Root "data"
$PgPort = 55432
$Caddy = Join-Path $Root "caddy-bin\caddy.exe"
$ConfigFile = Join-Path $Root "config.env"
$PidFile = Join-Path $Root "api.pid"
$Logs = Join-Path $Root "logs"
$CaRoot = Join-Path $Root "caddy\pki\authorities\local\root.crt"

$Components = @(
    @{
        Name = "PostgreSQL 17.12"
        Url = "https://get.enterprisedb.com/postgresql/postgresql-17.12-4-windows-x64-binaries.zip"
        Sha256 = "A8CC32B7B87F849FE02F53A07A08F5F3FEA1941BD607D347F1454E0502806A08"
        Folder = "postgresql"
        Check = "$PgBin\postgres.exe"
        Extract = @("--strip-components=1", "pgsql/bin", "pgsql/lib", "pgsql/share")
    },
    @{
        Name = "Caddy 2.11.9"
        Url = "https://github.com/caddyserver/caddy/releases/download/v2.11.9/caddy_2.11.9_windows_amd64.zip"
        Sha256 = "AD93112D335EE687100C4C9F11BCED16CA590377976B7FE7883882B9E797E472"
        Folder = "caddy-bin"
        Check = $Caddy
        Extract = @()
    }
)

function Invoke-Program([string]$Path, [string[]]$Arguments) {
    & $Path @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$(Split-Path $Path -Leaf): код помилки $LASTEXITCODE" }
}

function New-Secret {
    $bytes = New-Object byte[] 24
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($bytes)
    $random.Dispose()
    return [BitConverter]::ToString($bytes).Replace("-", "").ToLower()
}

# ---------------------------------------------------------------- встановлення

function Install-Component($Component) {
    if (Test-Path $Component.Check) { return }
    Write-Host "Завантаження: $($Component.Name)"
    $downloads = New-Item -ItemType Directory -Force (Join-Path $Root "downloads")
    $archive = Join-Path $downloads (Split-Path $Component.Url -Leaf)
    if (-not (Test-Path $archive)) {
        Invoke-Program "curl.exe" @("-sSfL", "-o", $archive, $Component.Url)
    }
    if ((Get-FileHash $archive -Algorithm SHA256).Hash -ne $Component.Sha256) {
        Remove-Item $archive
        throw "$($Component.Name): контрольна сума не збігається"
    }
    $folder = New-Item -ItemType Directory -Force (Join-Path $Root $Component.Folder)
    Invoke-Program "tar.exe" (@("-xf", $archive, "-C", "$folder") + $Component.Extract)
}

function Install-Python {
    Write-Host "Бібліотеки Python"
    if (-not (Test-Path $Python)) { Invoke-Program "py" @("-m", "venv", "$Server\.venv") }
    Invoke-Program $Python @("-m", "pip", "install", "-q", "--disable-pip-version-check",
        "-r", "$Server\requirements.txt")
}

# Сервер працює від імені fridge_app, який не має прав адміністратора СКБД.
function Install-Database {
    if (Test-Path $ConfigFile) { return }
    if (Test-Path $PgData) { throw "Тека $PgData існує без config.env. Перевірте її вручну" }
    Write-Host "База даних PostgreSQL"
    $superPassword = New-Secret
    $appPassword = New-Secret
    $passwordFile = Join-Path $Root "initdb.tmp"
    [IO.File]::WriteAllText($passwordFile, $superPassword)
    try {
        Invoke-Program "$PgBin\initdb.exe" @("-D", $PgData, "-U", "postgres",
            "--auth=scram-sha-256", "--pwfile=$passwordFile", "--encoding=UTF8",
            "--locale=C", "--locale-provider=icu", "--icu-locale=uk-UA") | Out-Null
    }
    finally { Remove-Item $passwordFile }
    Add-Content "$PgData\postgresql.conf" "`nlisten_addresses = 'localhost'`nport = $PgPort"
    Start-Database
    $env:PGPASSWORD = $superPassword
    try {
        $connection = @("-h", "localhost", "-p", "$PgPort", "-U", "postgres", "-q",
            "-v", "ON_ERROR_STOP=1")
        Invoke-Program "$PgBin\psql.exe" ($connection +
            @("-c", "CREATE ROLE fridge_app LOGIN PASSWORD '$appPassword'",
              "-c", "CREATE DATABASE fridge OWNER fridge_app"))
    }
    finally { Remove-Item Env:PGPASSWORD }
    [IO.File]::WriteAllLines($ConfigFile, @(
        "DATABASE_URL=postgresql+psycopg://fridge_app:$appPassword@localhost:$PgPort/fridge",
        "POSTGRES_SUPERUSER_PASSWORD=$superPassword",
        "PG_BIN=$PgBin",
        "BACKUP_DIR=$Root\backups",
        "DAILY_BACKUPS_KEPT=7",
        "API_PORT=8001",
        "HTTPS_PORT=8443",
        "BIND_ADDRESS=127.0.0.1 ::1"
    ))
}

# Пристрій довіряє лише цьому центру сертифікації.
function Export-Certificate {
    $folder = New-Item -ItemType Directory -Force "$Project\firmware\certs"
    Copy-Item $CaRoot "$folder\ca.pem"
    Write-Host "Сертифікат для пристрою: $folder\ca.pem"
}

function Install-System {
    if (-not $AdminPassword) { throw "Вкажіть -AdminPassword для адміністратора системи" }
    New-Item -ItemType Directory -Force $Root, $Logs | Out-Null
    $Components | ForEach-Object { Install-Component $_ }
    Install-Python
    Install-Database
    Import-Config
    Start-Database
    Push-Location $Server
    try {
        Invoke-Program $Python @("-m", "scripts.seed", "--email", $AdminEmail,
            "--password", $AdminPassword)
    }
    finally { Pop-Location }
    Start-System
    Export-Certificate
}

# ------------------------------------------------------------ запуск і зупинка

function Import-Config {
    if (-not (Test-Path $ConfigFile)) { throw "Спочатку виконайте: .\system.ps1 install" }
    foreach ($line in [IO.File]::ReadAllLines($ConfigFile)) {
        $name, $value = $line -split "=", 2
        # Пароль адміністратора СКБД серверу не передається.
        if ($name -ne "POSTGRES_SUPERUSER_PASSWORD") { Set-Item "Env:$name" $value }
    }
    $env:FRIDGE_HOME = $Root.Replace("\", "/")
    $env:PYTHONUTF8 = "1"
}

function Test-Database {
    & "$PgBin\pg_isready.exe" -q -h localhost -p $PgPort
    return $LASTEXITCODE -eq 0
}

function Get-ApiProcess {
    if (-not (Test-Path $PidFile)) { return }
    $id, $started = [IO.File]::ReadAllText($PidFile) -split ";"
    $process = Get-Process -Id $id -ErrorAction SilentlyContinue
    # Номер процесу могла отримати інша програма, тому порівнюється час запуску.
    if ($process -and "$($process.StartTime.Ticks)" -eq $started) { return $process }
}

function Test-Api {
    & curl.exe -s -o NUL --max-time 3 "http://127.0.0.1:$env:API_PORT/health"
    return $LASTEXITCODE -eq 0
}

function Test-Https {
    if (-not (Test-Path $CaRoot)) { return $false }
    & curl.exe -s -o NUL --max-time 5 --ssl-no-revoke --cacert $CaRoot `
        "https://localhost:$env:HTTPS_PORT/health"
    return $LASTEXITCODE -eq 0
}

function Wait-Until([string]$Name, [scriptblock]$Condition) {
    foreach ($attempt in 1..40) {
        if (& $Condition) {
            Write-Host "$Name - працює"
            return
        }
        Start-Sleep -Milliseconds 500
    }
    throw "$Name - не запускається. Перегляньте журнали: $Logs"
}

function Start-Hidden([string]$Path, [string]$Arguments, [string]$Log, [string]$Folder) {
    Start-Process $Path $Arguments -WorkingDirectory $Folder -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput "$Logs\$Log.out.log" -RedirectStandardError "$Logs\$Log.log"
}

function Start-Database {
    if (-not (Test-Database)) {
        $arguments = "start -D `"$PgData`" -l `"$Logs\postgresql.log`" -W"
        Start-Process "$PgBin\pg_ctl.exe" $arguments -WindowStyle Hidden
    }
    Wait-Until "База даних" { Test-Database }
}

function Start-System {
    Import-Config
    Start-Database
    if (-not (Get-ApiProcess)) {
        $arguments = "-m uvicorn app.main:app --host 127.0.0.1 --port $env:API_PORT"
        $process = Start-Hidden $Python $arguments "api" $Server
        [IO.File]::WriteAllText($PidFile, "$($process.Id);$($process.StartTime.Ticks)")
    }
    Wait-Until "Сервер" { Test-Api }
    if (-not (Test-Https)) {
        $arguments = "run --config `"$PSScriptRoot\Caddyfile`" --adapter caddyfile"
        Start-Hidden $Caddy $arguments "caddy" $Root | Out-Null
    }
    Wait-Until "HTTPS" { Test-Https }
    Write-Host "Адреса системи: https://localhost:$env:HTTPS_PORT/docs"
}

function Show-Status {
    Import-Config
    $parts = [ordered]@{
        "База даних" = Test-Database
        "Сервер" = Test-Api
        "HTTPS" = Test-Https
    }
    foreach ($part in $parts.GetEnumerator()) {
        Write-Host "$($part.Key) - $(if ($part.Value) { 'працює' } else { 'не працює' })"
    }
    $copies = @(Get-ChildItem $env:BACKUP_DIR -Filter "*.dump" -ErrorAction SilentlyContinue)
    Write-Host "Резервних копій: $($copies.Count)"
    $copies | Sort-Object LastWriteTime | Select-Object -Last 3 |
        ForEach-Object { Write-Host "  $($_.Name)" }
}

# Частини зупиняються у зворотному порядку, щоб не перервати запити до бази.
function Stop-System {
    Import-Config
    if (Test-Https) { Start-Process $Caddy "stop" -WindowStyle Hidden -Wait }
    $process = Get-ApiProcess
    if ($process) {
        # Процес .venv запускає основний процес Python як дочірній.
        & taskkill.exe /PID $process.Id /T /F | Out-Null
    }
    if (Test-Path $PidFile) { Remove-Item $PidFile }
    if (Test-Database) {
        Invoke-Program "$PgBin\pg_ctl.exe" @("stop", "-D", $PgData, "-m", "fast", "-s")
    }
    Write-Host "Систему зупинено"
}

switch ($Command) {
    "install" { Install-System }
    "start" { Start-System }
    "status" { Show-Status }
    "stop" { Stop-System }
}
