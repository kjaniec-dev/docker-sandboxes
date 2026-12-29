#requires -Version 7.3
& (Join-Path $PSScriptRoot 'sbx-dev.ps1') opencode @args
exit $LASTEXITCODE
