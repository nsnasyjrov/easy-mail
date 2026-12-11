param([switch]$SyntheticMode)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$repoRootSetting = $env:EASY_MAIL_REPO_ROOT
if ([string]::IsNullOrWhiteSpace($repoRootSetting)) {
    [Console]::Error.WriteLine('EASY_MAIL_REPO_ROOT is not configured for Easy Mail Outbound.')
    exit 1
}

$expandedRepoRoot = [Environment]::ExpandEnvironmentVariables($repoRootSetting)
if (-not (Test-Path -LiteralPath (Join-Path $expandedRepoRoot 'pyproject.toml') -PathType Leaf)) {
    [Console]::Error.WriteLine('The configured Easy Mail repository root was not found.')
    exit 1
}

$repoRoot = (Resolve-Path -LiteralPath $expandedRepoRoot).Path
$serverExe = Join-Path $repoRoot '.venv\Scripts\easy-mail.exe'

if (-not (Test-Path -LiteralPath $serverExe -PathType Leaf)) {
    [Console]::Error.WriteLine('Easy Mail virtual environment is missing. Run the project setup first.')
    exit 1
}

Set-Location -LiteralPath $repoRoot
$serverArgs = @('serve', '--transport', 'stdio')
if ($SyntheticMode) {
    $serverArgs += '--synthetic-mode'
}
& $serverExe @serverArgs
exit $LASTEXITCODE
