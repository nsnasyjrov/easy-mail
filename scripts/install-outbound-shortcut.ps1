param(
    [Parameter(Mandatory = $true)][string]$TunnelClientPath,
    [string]$ProfilePath = (Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'tunnel-client\easy-mail-outbound.yaml'),
    [string]$ShortcutPath = (Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) ('Easy Mail {0} MCP Tunnel.lnk' -f [char]0x2014)),
    [string]$SettingsPath = (Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'EasyMail\outbound-tunnel.json')
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$gateway = Join-Path $repoRoot '.venv\Scripts\easy-mail.exe'
$launcher = Join-Path $PSScriptRoot 'start-outbound-tunnel.ps1'
if (-not (Test-Path -LiteralPath $gateway -PathType Leaf)) {
    throw 'The Easy Mail virtual environment is missing. Install the project first.'
}
if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) {
    throw 'The Easy Mail tunnel launcher is missing.'
}
$client = (Resolve-Path -LiteralPath $TunnelClientPath).Path
$profile = (Resolve-Path -LiteralPath $ProfilePath).Path
if (-not (Test-Path -LiteralPath $client -PathType Leaf)) {
    throw 'The existing tunnel client was not found.'
}

& $gateway tunnel configure --profile $profile --gateway $gateway
if ($LASTEXITCODE -ne 0) { throw 'The existing tunnel profile could not be configured.' }

$settingsDirectory = Split-Path -Parent $SettingsPath
if (-not (Test-Path -LiteralPath $settingsDirectory)) {
    New-Item -ItemType Directory -Path $settingsDirectory -Force | Out-Null
}
$settings = @{ client = $client; profile = $profile } | ConvertTo-Json
[System.IO.File]::WriteAllText($SettingsPath, $settings, [System.Text.UTF8Encoding]::new($false))

$powerShell = (Get-Command powershell.exe -ErrorAction Stop).Source
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($ShortcutPath)
$shortcut.TargetPath = $powerShell
$shortcut.Arguments = '-NoLogo -NoProfile -ExecutionPolicy Bypass -File "{0}" -SettingsPath "{1}"' -f $launcher, $SettingsPath
$shortcut.WorkingDirectory = $repoRoot
$shortcut.Description = 'Start the existing Easy Mail Outbound MCP tunnel'
$shortcut.Save()
Write-Output "Shortcut created: $ShortcutPath"