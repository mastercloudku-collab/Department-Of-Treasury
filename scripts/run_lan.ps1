param([ValidateRange(1, 65535)][int]$Port = 5000)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Python proyek belum tersedia. Pasang dependensi sesuai README.md terlebih dahulu.'
}
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $Port sudah dipakai. Hentikan server sebelumnya atau gunakan -Port dengan nomor lain."
}
Set-Location -LiteralPath $projectRoot
$env:HOST = '0.0.0.0'
$env:PORT = [string]$Port
$env:BUKU_ENV = 'local'
$env:BUKU_PROXY_HOPS = '0'
$env:BUKU_USE_WAITRESS = '1'
Write-Host "Aplikasi komputer: http://127.0.0.1:$Port"
Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } | ForEach-Object {
    foreach ($address in $_.IPv4Address.IPAddress) {
        Write-Host "Aplikasi HP (Wi-Fi yang sama): http://${address}:$Port"
    }
}
Write-Host 'Biarkan terminal dan komputer ini tetap menyala. Tekan Ctrl+C untuk berhenti.'
& $pythonPath app.py
exit $LASTEXITCODE
