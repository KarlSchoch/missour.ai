param()

$previousLiveTests = $env:RUN_YOUTUBE_LIVE_TESTS
Push-Location (Join-Path $PSScriptRoot '../missourai_django')
try {
    $env:RUN_YOUTUBE_LIVE_TESTS = '1'
    & poetry run python manage.py test transcription.tests.test_youtube_live transcription.tests.test_youtube_live_delivery --verbosity 2
    $testExitCode = $LASTEXITCODE
}
finally {
    $env:RUN_YOUTUBE_LIVE_TESTS = $previousLiveTests
    Pop-Location
}
exit $testExitCode
