param(
    [string]$SettingsPath = (Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'EasyMail\outbound-tunnel.json'),
    [switch]$NoPrompt
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$gateway = Join-Path $repoRoot '.venv\Scripts\easy-mail.exe'
$log = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'EasyMail\logs\outbound-tunnel.log'
$mutex = $null
$owned = $false
$exitCode = 1

function Wait-ForEasyMailWindow {
    if (-not [Console]::IsInputRedirected) {
        [void](Read-Host 'Press Enter to close')
    }
}

try {
    if (-not (Test-Path -LiteralPath $gateway -PathType Leaf)) {
        throw 'The Easy Mail virtual environment is missing.'
    }
    $settings = Get-Content -LiteralPath $SettingsPath -Raw | ConvertFrom-Json
    $client = (Resolve-Path -LiteralPath $settings.client).Path
    $profile = (Resolve-Path -LiteralPath $settings.profile).Path
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($profile.ToLowerInvariant())
        $name = ([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace('-', '').Substring(0, 16).ToLowerInvariant()
    } finally { $sha.Dispose() }
    $mutex = [System.Threading.Mutex]::new($false, "Local\EasyMailOutboundTunnel-$name")
    try { $owned = $mutex.WaitOne(0) }
    catch [System.Threading.AbandonedMutexException] { $owned = $true }
    if (-not $owned) {
        Write-Output 'Easy Mail Outbound tunnel is already running.'
        $exitCode = 0
    } else {
        $processes = @(Get-CimInstance Win32_Process)
        $existingTunnel = @($processes | Where-Object {
            $_.ExecutablePath -and $_.ExecutablePath.Equals($client, [StringComparison]::OrdinalIgnoreCase) -and
            $_.CommandLine -and (
                $_.CommandLine.IndexOf($profile, [StringComparison]::OrdinalIgnoreCase) -ge 0 -or
                $_.CommandLine -match '(?i)--profile(?:=|\s+)["'']?easy-mail-outbound\b'
            )
        })
        if ($existingTunnel.Count -gt 0) {
            Write-Output 'Easy Mail Outbound tunnel is already running.'
            $exitCode = 0
        } else {
            $existingGateway = @($processes | Where-Object {
                $_.Name -in @('easy-mail.exe', 'python.exe', 'pythonw.exe') -and
                $_.CommandLine -and $_.CommandLine -notmatch '(?i)--synthetic-mode' -and
                $_.CommandLine -match '(?i)(?:easy-mail\.exe["'']?\s+serve|easy_mail\.cli\s+serve)'
            })
            if ($existingGateway.Count -gt 0) {
                throw 'Another live Easy Mail gateway owns the local outbox. Close its owning client before starting the tunnel.'
            }
            $launchArgs = @('tunnel', 'run', '--client', $client, '--profile', $profile,
                '--working-directory', $repoRoot, '--log', $log)
            if ($NoPrompt) { $launchArgs += '--no-prompt' }
            & $gateway @launchArgs
            $exitCode = $LASTEXITCODE
        }
    }
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    $exitCode = 1
} finally {
    if ($owned -and $null -ne $mutex) { $mutex.ReleaseMutex() }
    if ($null -ne $mutex) { $mutex.Dispose() }
}
if ($exitCode -ne 0) { Wait-ForEasyMailWindow }
exit $exitCode