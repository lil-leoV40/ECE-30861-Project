param(
    [string]$InputDirectory = 'D:/WatermarkMp3Test',
    [string]$Distribution = 'Ubuntu-24.04',
    [string]$Image = 'watermark-mp3-local',
    [int]$Port = 8001,
    [string]$Node = 'node',
    [string]$PlaywrightModule
)
$ErrorActionPreference = 'Stop'
if ($Image -notmatch '^[a-zA-Z0-9][a-zA-Z0-9_./:-]*$') { throw 'Invalid Docker image name' }
$runId = (Get-Date -Format 'yyyyMMdd-HHmmss-fff')
$container = "watermark-test-$runId"
$results = Join-Path $PSScriptRoot "results/$runId"
New-Item -ItemType Directory -Path $results | Out-Null
$env:AUDIO_TEST_DATA = (Resolve-Path -LiteralPath $InputDirectory).Path
$env:AUDIO_TEST_URL = "http://127.0.0.1:${Port}"
$env:AUDIO_TEST_RESULTS = $results
$env:AUDIO_TEST_PLAYWRIGHT = $PlaywrightModule
$python = Join-Path $PSScriptRoot '../../.venv/Scripts/python.exe'
$docker = Start-Process -FilePath wsl.exe -ArgumentList "-d $Distribution -u root -- bash -lc `"docker run --rm --name $container -p '127.0.0.1:${Port}:8000' $Image`"" -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $results 'server.log') -RedirectStandardError (Join-Path $results 'server-error.log')
try {
    $ready = $false
    for ($attempt = 0; $attempt -lt 40 -and !$docker.HasExited; $attempt++) {
        try {
            $ready = (Invoke-WebRequest "$env:AUDIO_TEST_URL/health" -TimeoutSec 2 -UseBasicParsing).StatusCode -eq 200
            if ($ready) { break }
        } catch {}
        Start-Sleep -Seconds 1
    }
    if (!$ready) { throw "Local test server did not start. See $results" }
    & $python (Join-Path $PSScriptRoot 'run-librispeech.py') | Tee-Object -FilePath (Join-Path $results 'librispeech.log')
    if ($LASTEXITCODE -ne 0) { throw 'LibriSpeech test execution failed' }
    & $Node (Join-Path $PSScriptRoot 'run-exact-100mb.cjs') | Tee-Object -FilePath (Join-Path $results 'exact-100mb.log')
    if ($LASTEXITCODE -ne 0) { throw '100 MB browser check failed' }
    Write-Output "Results: $results"
} finally {
    & wsl.exe -d $Distribution -u root -- docker stop $container | Out-Null
}
