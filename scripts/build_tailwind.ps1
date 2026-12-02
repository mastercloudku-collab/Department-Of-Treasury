$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$cliPath = Join-Path $projectRoot '.tailwindcss.exe'
$inputPath = Join-Path $projectRoot 'static/tailwind.input.css'
$outputPath = Join-Path $projectRoot 'static/tailwind.css'
$configPath = Join-Path $projectRoot 'tailwind.config.cjs'
$cliUrl = 'https://github.com/tailwindlabs/tailwindcss/releases/download/v3.4.17/tailwindcss-windows-x64.exe'

if (-not (Test-Path -LiteralPath $cliPath)) {
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest -Uri $cliUrl -OutFile $cliPath
}

& $cliPath -i $inputPath -o $outputPath -c $configPath --minify
if ($LASTEXITCODE -ne 0) {
    throw "Tailwind build failed with exit code $LASTEXITCODE"
}
