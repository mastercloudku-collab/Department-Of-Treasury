param(
    [ValidateRange(1, 65535)][int]$Port = 5000,
    [string]$InterfaceAlias = 'Wi-Fi'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$resultPath = Join-Path $projectRoot '.test-artifacts\lan-firewall-result.json'
try {
    $principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Buka PowerShell sebagai Administrator untuk mengatur Windows Firewall.'
    }
    $connection = Get-NetConnectionProfile -InterfaceAlias $InterfaceAlias
    $profile = switch ($connection.NetworkCategory.ToString()) {
        'DomainAuthenticated' { 'Domain' }
        'Private' { 'Private' }
        'Public' { 'Public' }
        default { throw 'Profil jaringan tidak ditemukan.' }
    }
    $listener = Get-NetTCPConnection -LocalPort $Port -State Listen | Select-Object -First 1
    $runtime = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($runtime.ParentProcessId)"
    $venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
    if (($runtime.ExecutablePath -ne $venvPython -and $parent.ExecutablePath -ne $venvPython) -or
        $runtime.CommandLine -notmatch 'app\.py') {
        throw 'Server pada port ini bukan server SIG dari folder proyek. Jalankan scripts\run_lan.ps1 terlebih dahulu.'
    }
    $ruleName = "SIG-Data-LAN-$Port"
    $existing = Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue
    if ($existing) {
        Set-NetFirewallRule -Name $ruleName -Enabled True -Direction Inbound -Action Allow `
            -Profile $profile -Program $runtime.ExecutablePath -InterfaceAlias $InterfaceAlias
        $existing | Get-NetFirewallAddressFilter | Set-NetFirewallAddressFilter -RemoteAddress LocalSubnet
        $existing | Get-NetFirewallPortFilter | Set-NetFirewallPortFilter -Protocol TCP -LocalPort $Port
    } else {
        New-NetFirewallRule -Name $ruleName -DisplayName "SIG - Wi-Fi LAN TCP $Port" `
            -Direction Inbound -Action Allow -Enabled True -Protocol TCP -LocalPort $Port `
            -Program $runtime.ExecutablePath -InterfaceAlias $InterfaceAlias -Profile $profile `
            -RemoteAddress LocalSubnet | Out-Null
    }
    $result = @{success = $true; rule = $ruleName; profile = $profile; port = $Port}
    Write-Host "Aturan firewall SIG untuk $InterfaceAlias port $Port telah aktif."
} catch {
    $result = @{success = $false; error = $_.Exception.Message}
    Write-Warning $_.Exception.Message
}
New-Item -ItemType Directory -Path (Split-Path -Parent $resultPath) -Force | Out-Null
$result | ConvertTo-Json | Set-Content -LiteralPath $resultPath -Encoding UTF8
if (-not $result.success) { exit 1 }
