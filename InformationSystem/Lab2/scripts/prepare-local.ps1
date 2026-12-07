[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$Lab1Config,
    [string]$PgBin = 'C:\Program Files\PostgreSQL\17\bin'
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$properties = Get-Content -LiteralPath $Lab1Config -Raw | ConvertFrom-StringData
$role = $properties['spring.datasource.username']
$password = $properties['spring.datasource.password']
if ($role -notmatch '^[a-z_][a-z0-9_]*$' -or [string]::IsNullOrEmpty($password)) {
    throw 'Lab 1 local.properties must contain the local PostgreSQL role and password.'
}
if ($properties['spring.datasource.url'] -notmatch '^jdbc:postgresql://(?:localhost|127\.0\.0\.1):5432/city_lab1(?:\?.*)?$') {
    throw 'Lab 1 must use the local city_lab1 database on port 5432.'
}

$psql = Join-Path $PgBin 'psql.exe'
$connection = @('-X', '-w', '-h', '127.0.0.1', '-p', '5432', '-U', $role, '-v', 'ON_ERROR_STOP=1')
$previousPassword = $env:PGPASSWORD
try {
    $env:PGPASSWORD = $password
    $databases = & $psql @connection -d city_lab1 -qAt -c "select datname from pg_database where datname in ('city_lab2','city_lab2_test')"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot connect to city_lab1 with its existing local settings.' }
    foreach ($database in @('city_lab2', 'city_lab2_test')) {
        if ($database -notin $databases) {
            & (Join-Path $PgBin 'createdb.exe') -w -h 127.0.0.1 -p 5432 -U $role --maintenance-db=city_lab1 $database
            if ($LASTEXITCODE -ne 0) {
                throw "Cannot create $database. A local PostgreSQL administrator can create it with OWNER $role."
            }
        }
        & $psql @connection -d $database -qAt -c "select current_database(), current_user"
        if ($LASTEXITCODE -ne 0) { throw "Cannot connect to $database." }
    }
} finally {
    $env:PGPASSWORD = $previousPassword
}

$configDir = Join-Path $project 'config'
$configFile = Join-Path $configDir 'local.properties'
if (-not (Test-Path -LiteralPath $configFile)) {
    New-Item -ItemType Directory -Path $configDir -Force | Out-Null
    # Preserve the original Java properties escaping of the password.
    $passwordLine = Get-Content -LiteralPath $Lab1Config |
        Where-Object { $_ -match '^\s*spring\.datasource\.password\s*=' } |
        Select-Object -First 1
    if (-not $passwordLine) { throw 'Missing password property in the original Lab 1 file.' }
    $passwordLine = $passwordLine -replace '^\s*spring\.datasource\.password\s*=', 'lab2.local.db-password='
    [IO.File]::WriteAllLines($configFile, [string[]]@("lab2.local.db-user=$role", $passwordLine),
        [Text.UTF8Encoding]::new($false))
    Write-Output 'Created config/local.properties.'
} else {
    Write-Output 'config/local.properties already exists.'
}
Write-Output 'IDEA: run Lab 2 - Local (8080) or Lab 2 - JMeter (18092).'
