param([switch]$UpdateSnapshots, [switch]$Headed)
Push-Location (Join-Path $PSScriptRoot '../frontend')
try {
    $uiArguments = @('run', 'test:ui', '--')
    if ($UpdateSnapshots) { $uiArguments += '--update-snapshots' }
    if ($Headed) { $uiArguments += '--headed' }
    & npm.cmd @uiArguments
    $uiExitCode = $LASTEXITCODE
}
finally { Pop-Location }
exit $uiExitCode
