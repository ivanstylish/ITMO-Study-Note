[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$JMeter,
    [ValidateRange(1, 10)]
    [int]$Repetitions = 3,
    [ValidateSet('all','01-crud','02-conflicts','03-uniqueness','04-import')]
    [string]$Scenario = 'all',
    [ValidateSet('127.0.0.1','localhost')]
    [string]$TargetHost = '127.0.0.1',
    [ValidateRange(1, 65535)]
    [int]$Port = 18092,
    [ValidatePattern('^lab1_info$|^lab2_[a-z0-9_]+$')]
    [string]$Schema = 'lab1_info',
    [switch]$PrepareOnly,
    [string]$PgBin = 'C:\Program Files\PostgreSQL\17\bin'
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath $JMeter -PathType Leaf)) { throw "JMeter executable not found: $JMeter" }
$properties = Get-Content -LiteralPath (Join-Path $project 'config\local.properties') -Raw | ConvertFrom-StringData
$role = $properties['lab2.local.db-user']
$password = $properties['lab2.local.db-password']
$application = $null
$previousPassword = $env:PGPASSWORD

function Test-JMeterApplication {
    $json = & curl.exe --noproxy $TargetHost --silent --fail --max-time 2 "http://${TargetHost}:$Port/auth/test-target"
    if ($LASTEXITCODE -ne 0) { return $false }
    try {
        $target = $json | ConvertFrom-Json
        return $target.database -eq 'city_lab2_test' -and $target.schema -eq $Schema -and $target.port -eq 5432
    } catch {
        return $false
    }
}

try {
    if (-not (Test-JMeterApplication)) {
        if ($PrepareOnly) { throw 'Start the Lab 2 - JMeter configuration before preparing GUI fixtures.' }
        if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
            throw "Port $port is occupied. Start the Lab 2 - JMeter configuration on that port or free it."
        }

        if (-not (Test-Path -LiteralPath (Join-Path $project 'build\libs\city-lab2.jar') -PathType Leaf)) {
            Push-Location -LiteralPath $project
            try {
                & .\gradlew.bat bootJar
                if ($LASTEXITCODE -ne 0) { throw 'Could not build the Lab 2 test application.' }
            } finally {
                Pop-Location
            }
        }

        $logs = Join-Path $project ('jmeter\runs\app-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $logs -Force | Out-Null
        $stdout = Join-Path $logs 'stdout.log'
        $stderr = Join-Path $logs 'stderr.log'
        $java = Get-Command java.exe -CommandType Application | Select-Object -First 1 -ExpandProperty Source
        Write-Host "Starting Lab 2 - JMeter on http://127.0.0.1:$port (database: city_lab2_test)"
        $application = Start-Process -FilePath $java -WorkingDirectory $project -WindowStyle Hidden -PassThru `
            -ArgumentList @('-jar', 'build/libs/city-lab2.jar', '--spring.profiles.active=jmeter', "--server.port=$Port",
                "--spring.datasource.hikari.schema=$Schema", "--spring.flyway.schemas=$Schema",
                "--spring.flyway.default-schema=$Schema") `
            -RedirectStandardOutput $stdout -RedirectStandardError $stderr

        $deadline = (Get-Date).AddSeconds(45)
        $ready = $false
        while (-not $application.HasExited -and (Get-Date) -lt $deadline) {
            if (Test-JMeterApplication) {
                $ready = $true
                break
            }
            Start-Sleep -Milliseconds 500
        }
        if (-not $ready) { throw "Lab 2 did not start on port $port. See $stdout and $stderr." }
    } else {
        Write-Host "Using the running Lab 2 test application on port $port."
    }

    $env:PGPASSWORD = $password
    $options = @('--jmeter', (Resolve-Path $JMeter).Path, '--host', $TargetHost, '--port', $Port,
        '--psql', (Join-Path $PgBin 'psql.exe'), '--db-user', $role, '--repetitions', $Repetitions,
        '--scenario', $Scenario, '--schema', $Schema)
    if ($PrepareOnly) { $options += '--prepare-only' }
    & python (Join-Path $project 'jmeter\run.py') @options
    exit $LASTEXITCODE
} finally {
    $env:PGPASSWORD = $previousPassword
    if ($null -ne $application -and -not $application.HasExited) {
        Stop-Process -InputObject $application
    }
}
