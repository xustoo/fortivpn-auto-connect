# =============================================================================
# FortiVPN-Setup.exe derlemesi
#   1) PyInstaller ile build\dist\FortiVPN\FortiVPN.exe (Python gerektirmez)
#   2) openconnect v9.21 installer'ini indirip SHA-256 ile dogrular
#   3) Inno Setup ile build\FortiVPN-Setup.exe
#
# Kullanim (proje kokunden):
#   powershell -ExecutionPolicy Bypass -File Windows\installer\build.ps1 -Version 1.0.0
# Gereken: Python 3.9+, Inno Setup 6 (https://jrsoftware.org/isdl.php)
# =============================================================================
param(
    [string]$Version = "0.0.0-dev",
    [string]$Python = "python",
    [string]$Iscc
)

$ErrorActionPreference = "Stop"

$Root     = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$BuildDir = Join-Path $Root "build"
New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe basarisiz oldu (cikis kodu $LASTEXITCODE)" }
}

# 1. Uygulama
Write-Host "--- PyInstaller ---" -ForegroundColor Cyan
Invoke-Checked $Python @("-m", "pip", "install", "--disable-pip-version-check", "-r", "$Root\requirements.txt", "pyinstaller")
Invoke-Checked $Python @(
    "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
    "--name", "FortiVPN",
    "--icon", "$Root\Windows\FortiVPN.ico",
    "--add-data", "$Root\ui;ui",
    "--distpath", "$BuildDir\dist",
    "--workpath", "$BuildDir\work",
    "--specpath", "$BuildDir",
    "$Root\main.py"
)

# 2. openconnect installer (kurulum paketine gomulur)
Write-Host "--- openconnect ---" -ForegroundColor Cyan
$OcUrl    = "https://gitlab.com/openconnect/openconnect/-/jobs/artifacts/v9.21/raw/openconnect-installer-MinGW64-GnuTLS.exe?job=MinGW64%2FGnuTLS"
$OcSha256 = "6ee9e8eb9bc59ef70bb0717df7f99703f8a2ccd11d8e45d58a61f9a2e6ef7d00"
$OcExe    = Join-Path $BuildDir "openconnect-installer.exe"
if (-not (Test-Path $OcExe) -or (Get-FileHash $OcExe -Algorithm SHA256).Hash -ne $OcSha256) {
    Invoke-WebRequest -UseBasicParsing -Uri $OcUrl -OutFile $OcExe
}
$hash = (Get-FileHash $OcExe -Algorithm SHA256).Hash
if ($hash -ne $OcSha256) {
    Remove-Item $OcExe -Force
    throw "openconnect installer SHA-256 uyusmuyor: $hash"
}

# 3. Kurulum sihirbazi
Write-Host "--- Inno Setup ---" -ForegroundColor Cyan
if (-not $Iscc) {
    $Iscc = @(
        (Get-Command iscc -ErrorAction SilentlyContinue).Source,
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    ) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
}
if (-not $Iscc) { throw "ISCC.exe bulunamadi. Inno Setup 6 kurun ya da -Iscc ile yolunu verin." }
Invoke-Checked $Iscc @("/Qp", "/DAppVersion=$Version", "$PSScriptRoot\FortiVPN.iss")

Write-Host "Hazir: $BuildDir\FortiVPN-Setup.exe" -ForegroundColor Green
