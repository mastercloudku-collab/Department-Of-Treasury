param(
    [string]$ToolsDirectory = (Join-Path $env:LOCALAPPDATA 'SIG-Installer-Build'),
    [string]$SigningDirectory = (Join-Path $env:LOCALAPPDATA 'SIG-Android-Signing'),
    [string]$JdkHome
)

$ErrorActionPreference = 'Stop'
$repository = Split-Path $PSScriptRoot
$python = Join-Path $repository '.venv\Scripts\python.exe'
if (-not $JdkHome) {
    $JdkHome = (Get-ChildItem -LiteralPath $ToolsDirectory -Directory -Filter 'jdk-21*' |
        Sort-Object Name -Descending | Select-Object -First 1).FullName
}
$java = Join-Path $JdkHome 'bin\java.exe'
$javac = Join-Path $JdkHome 'bin\javac.exe'
$keytool = Join-Path $JdkHome 'bin\keytool.exe'
$androidTools = Join-Path $ToolsDirectory 'android-16'
$androidJar = Join-Path $ToolsDirectory 'android-36\android.jar'
$aapt2 = Join-Path $androidTools 'aapt2.exe'
$zipalign = Join-Path $androidTools 'zipalign.exe'
$d8Jar = Join-Path $androidTools 'lib\d8.jar'
$signer = Join-Path $androidTools 'lib\apksigner.jar'
$makensis = Join-Path $ToolsDirectory 'nsis-3.11\makensis.exe'
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
foreach ($tool in @($python, $java, $javac, $keytool, $androidJar, $aapt2, $zipalign, $d8Jar, $signer, $makensis, $csc)) {
    if (-not (Test-Path -LiteralPath $tool -PathType Leaf)) { throw "Missing build dependency: $tool" }
}

function Invoke-BuildTool([string]$Executable) {
    & $Executable @args
    if ($LASTEXITCODE -ne 0) { throw "Build tool failed: $Executable ($LASTEXITCODE)" }
}

$ToolsDirectory = (Resolve-Path -LiteralPath $ToolsDirectory).Path
$staging = Join-Path $ToolsDirectory ('stage-' + [guid]::NewGuid().ToString('N'))
$resources = Join-Path $staging 'res'
$drawable = Join-Path $resources 'drawable-nodpi'
$classes = Join-Path $staging 'classes'
$rawApk = Join-Path $staging 'unsigned.apk'
$alignedApk = Join-Path $staging 'aligned.apk'
$apk = Join-Path $staging 'SIG-Android.apk'
$exe = Join-Path $staging 'SIG-Windows-Setup.exe'
$keystore = Join-Path $SigningDirectory 'sig-android.p12'
$passwordFile = Join-Path $SigningDirectory 'sig-android.dpapi'
$signingVariable = 'SIG_INSTALLER_SIGNING_PASSWORD'

try {
    New-Item -ItemType Directory -Path $drawable, $classes -Force | Out-Null
    Invoke-BuildTool $python (Join-Path $PSScriptRoot 'icons.py') (Join-Path $repository 'static\sig-logo-transparent.png') $staging $drawable

    Invoke-BuildTool $csc '/nologo' '/target:winexe' '/optimize+' '/reference:System.Windows.Forms.dll' "/win32icon:$staging\sig.ico" "/out:$staging\SIG.exe" (Join-Path $PSScriptRoot 'windows\Launcher.cs')
    Invoke-BuildTool $makensis '/V2' '/WX' "/DSTAGING=$staging" "/DOUTPUT=$exe" (Join-Path $PSScriptRoot 'windows\SIG.nsi')

    $manifest = Join-Path $PSScriptRoot 'android\AndroidManifest.xml'
    $compiledResources = Join-Path $staging 'resources.zip'
    $compiledClasses = Join-Path $staging 'classes.jar'
    Invoke-BuildTool $javac '--release' '8' '-Xlint:-options' '-classpath' $androidJar '-d' $classes (Join-Path $PSScriptRoot 'android\MainActivity.java')
    Invoke-BuildTool (Join-Path $JdkHome 'bin\jar.exe') 'cf' $compiledClasses '-C' $classes '.'
    Invoke-BuildTool $java '-cp' $d8Jar 'com.android.tools.r8.D8' '--min-api' '23' '--lib' $androidJar '--output' $staging $compiledClasses
    Invoke-BuildTool $aapt2 'compile' '--dir' $resources '-o' $compiledResources
    Invoke-BuildTool $aapt2 'link' '-I' $androidJar '--manifest' $manifest '-o' $rawApk $compiledResources
    Invoke-BuildTool $python (Join-Path $PSScriptRoot 'add_dex.py') $rawApk (Join-Path $staging 'classes.dex')
    Invoke-BuildTool $zipalign '-f' '-p' '4' $rawApk $alignedApk

    New-Item -ItemType Directory -Path $SigningDirectory -Force | Out-Null
    if ((Test-Path -LiteralPath $keystore) -ne (Test-Path -LiteralPath $passwordFile)) {
        throw 'The APK signing key and its password file must be restored together.'
    }
    if (-not (Test-Path -LiteralPath $keystore)) {
        $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try {
            $bytes = New-Object byte[] 32
            $random.GetBytes($bytes)
            $password = ConvertTo-SecureString ([Convert]::ToBase64String($bytes)) -AsPlainText -Force
        } finally { $random.Dispose() }
        [Environment]::SetEnvironmentVariable($signingVariable, ([pscredential]::new('sig', $password)).GetNetworkCredential().Password)
        Invoke-BuildTool $keytool '-genkeypair' '-keystore' $keystore '-storetype' 'PKCS12' '-alias' 'sig' '-keyalg' 'RSA' '-keysize' '3072' '-validity' '10000' '-dname' 'CN=SIG Android, O=SIG Department of Treasury' '-storepass:env' $signingVariable
        ConvertFrom-SecureString $password | Set-Content -LiteralPath $passwordFile -Encoding Ascii
    } else {
        $password = Get-Content -LiteralPath $passwordFile | ConvertTo-SecureString
        [Environment]::SetEnvironmentVariable($signingVariable, ([pscredential]::new('sig', $password)).GetNetworkCredential().Password)
    }
    Invoke-BuildTool $java '-jar' $signer 'sign' '--ks' $keystore '--ks-key-alias' 'sig' '--ks-pass' "env:$signingVariable" '--out' $apk $alignedApk
    Invoke-BuildTool $java '-jar' $signer 'verify' '--verbose' '--print-certs' $apk
    Invoke-BuildTool $zipalign '-c' '-p' '4' $apk

    $output = Join-Path $repository 'deploy-package\installers'
    New-Item -ItemType Directory -Path $output -Force | Out-Null
    Copy-Item -LiteralPath $apk, $exe -Destination $output -Force
    Get-FileHash -Algorithm SHA256 (Join-Path $output 'SIG-Android.apk'), (Join-Path $output 'SIG-Windows-Setup.exe') |
        ForEach-Object { "$($_.Hash.ToLowerInvariant())  $(Split-Path $_.Path -Leaf)" } |
        Set-Content -LiteralPath (Join-Path $output 'SHA256SUMS.txt') -Encoding Ascii
    Write-Output "Packages built in $output"
} finally {
    [Environment]::SetEnvironmentVariable($signingVariable, $null)
    if (Test-Path -LiteralPath $staging -PathType Container) {
        $resolvedStage = (Resolve-Path -LiteralPath $staging).Path
        if ((Split-Path $resolvedStage -Parent) -eq $ToolsDirectory -and
            (Split-Path $resolvedStage -Leaf) -match '^stage-[a-f0-9]{32}$') {
            Remove-Item -LiteralPath $resolvedStage -Recurse -Force
        }
    }
}
