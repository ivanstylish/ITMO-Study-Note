[CmdletBinding()]
param(
    [string]$Account = 's407959',
    [string]$Helios = 'helios.cs.ifmo.ru',
    [string]$IdentityFile,
    [ValidatePattern('^[a-z_][a-z0-9_]*$')]
    [string]$DbSchema,
    [string]$StatusFile,
    [ValidateRange(1, 65535)]
    [int]$ClientPortA = 8080,
    [ValidateRange(1, 65535)]
    [int]$ClientPortB = 8081,
    [switch]$StartOnly
)

$ErrorActionPreference = 'Stop'
if ($Account -notmatch '^[a-z_][a-z0-9_]*$' -or $Helios -notmatch '^[a-zA-Z0-9.-]+$') {
    throw 'Invalid SSH account or host.'
}
if ($ClientPortA -eq $ClientPortB) { throw 'Choose two different local ports.' }
$project = Split-Path -Parent $PSScriptRoot
$jar = Join-Path $project 'build\libs\city-lab2.jar'
if (-not $StartOnly -and -not (Test-Path -LiteralPath $jar)) {
    throw 'Run gradlew.bat bootJar before deployment.'
}
$remote = "$Account@$Helios"
$key = @()
if ($IdentityFile) { $key = @('-i', (Resolve-Path -LiteralPath $IdentityFile).Path) }
$name = "lab2-$([Guid]::NewGuid().ToString('N')).tar"
$archive = Join-Path ([IO.Path]::GetTempPath()) $name
$start = if ($DbSchema) { "env DB_SCHEMA=$DbSchema sh scripts/run-helios.sh" } else { 'sh scripts/run-helios.sh' }

function Set-Stage([string]$Message) {
    Write-Host $Message
    if ($StatusFile) { Add-Content -LiteralPath $StatusFile -Value $Message }
}

try {
    if ($StartOnly) {
        $launcher = [Convert]::ToBase64String([IO.File]::ReadAllBytes((Join-Path $project 'scripts\run-helios.sh')))
        $command = "cd ~/InformationSystem/Lab2 && test -r build/libs/city-lab2.jar && printf '%s' '$launcher' | base64 -d > scripts/run-helios.sh.new && mv scripts/run-helios.sh.new scripts/run-helios.sh && $start"
        Set-Stage "Starting the uploaded Lab 2 JAR. Authenticate to $remote when prompted."
    } else {
        & tar.exe -cf $archive -C $project 'build/libs/city-lab2.jar' 'scripts/run-helios.sh'
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the deployment bundle.' }
        Set-Stage "Uploading Lab 2. Authenticate to $remote when prompted."
        & scp.exe @key -P 2222 $archive ("${remote}:$name")
        if ($LASTEXITCODE -ne 0) { throw 'Helios upload failed.' }
        $command = "mkdir -p ~/InformationSystem/Lab2 && tar -xf ~/$name -C ~/InformationSystem/Lab2 && rm ~/$name && cd ~/InformationSystem/Lab2 && $start"
        Set-Stage 'Upload complete. Authenticate again to start Lab 2.'
    }
    Set-Stage "Both local ports $ClientPortA and $ClientPortB forward to the same Helios application on 18091."
    & ssh.exe @key -t -p 2222 -o ExitOnForwardFailure=yes `
        -L "127.0.0.1:${ClientPortA}:127.0.0.1:18091" `
        -L "127.0.0.1:${ClientPortB}:127.0.0.1:18091" $remote $command
    if ($LASTEXITCODE -ne 0) { throw 'The Helios startup session exited with an error.' }
    Set-Stage 'The Helios startup session ended.'
} catch {
    Set-Stage $_.Exception.Message
    throw
} finally {
    if (Test-Path -LiteralPath $archive) { Remove-Item -LiteralPath $archive }
}
