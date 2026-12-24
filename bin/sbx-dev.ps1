# Native Windows entry point. No Git Bash/MSYS argument conversion.
#requires -Version 7.3
$PSNativeCommandArgumentPassing = 'Standard'
$python = Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1
& $python.Source -X utf8 (Join-Path $PSScriptRoot 'sbx-launch.py') @args
exit $LASTEXITCODE
