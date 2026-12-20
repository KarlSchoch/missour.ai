param()

$previousLiveTests = $env:RUN_YOUTUBE_LIVE_TESTS
$frontendExitCode = 1
$backendExitCode = 1
try {
    Push-Location (Join-Path $PSScriptRoot '../frontend')
    try {
        & npm.cmd test
        $frontendExitCode = $LASTEXITCODE
    }
    finally {
        Pop-Location
    }

    Push-Location (Join-Path $PSScriptRoot '../missourai_django')
    try {
        $env:RUN_YOUTUBE_LIVE_TESTS = '1'
        & poetry run python manage.py test --verbosity 2
        $backendExitCode = $LASTEXITCODE
    }
    finally {
        Pop-Location
    }
}
finally {
    $env:RUN_YOUTUBE_LIVE_TESTS = $previousLiveTests
}

Write-Host "Frontend exit code: $frontendExitCode; backend (including live tests) exit code: $backendExitCode"
if ($frontendExitCode -ne 0 -or $backendExitCode -ne 0) {
    exit 1
}
exit 0
