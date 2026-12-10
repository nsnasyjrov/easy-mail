$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$serverExe = Join-Path $repoRoot '.venv\Scripts\easy-mail.exe'

if (-not (Test-Path -LiteralPath $serverExe -PathType Leaf)) {
    [Console]::Error.WriteLine('Easy Mail virtual environment is missing. Run the project setup first.')
    exit 1
}

Set-Location -LiteralPath $repoRoot
& $serverExe serve --transport stdio
exit $LASTEXITCODE
