<#
.SYNOPSIS
    Build the standalone Windows portable distribution of MediStock.

.DESCRIPTION
    Checks Python and required packages, builds dist\MediStock_Portable\ using
    MediStock.spec, copies README_PORTABLE.txt, and verifies that no secret files
    (.env, databases, private keys) were bundled into the output folder.
    Does not modify source code or existing user databases.
#>

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

Write-Host "=== MediStock Portable Build ===" -ForegroundColor Cyan

# 1. Verify Python interpreter
$PythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCmd) {
    Write-Error "Python was not found on PATH. Install Python 3.15.3 (or your project Python) first."
    exit 1
}
$PyVer = & python --version 2>&1
Write-Host "Using interpreter: $PyVer ($($PythonCmd.Source))"

# 2. Verify required build & runtime dependencies
$RequiredModules = @(
    "PyInstaller",
    "PyQt5",
    "numpy",
    "reportlab",
    "PIL",
    "requests",
    "google_auth_oauthlib",
    "dotenv",
    "resend",
    "cv2",
    "zxingcpp",
    "certifi"
)
$Missing = @()
foreach ($Mod in $RequiredModules) {
    & python -c "import $Mod" 2>$null
    if ($LASTEXITCODE -ne 0) {
        $Missing += $Mod
    }
}
if ($Missing.Count -gt 0) {
    Write-Error ("Missing Python modules required for the build: " + ($Missing -join ", "))
    Write-Host "Install missing dependencies and re-run build_portable.ps1." -ForegroundColor Yellow
    exit 1
}
Write-Host "All required dependencies verified." -ForegroundColor Green

# 3. Verify icon & spec file exist
if (-not (Test-Path "MediStock.spec")) {
    Write-Error "MediStock.spec not found in $ProjectRoot"
    exit 1
}
if (-not (Test-Path "assets\medistock.ico")) {
    Write-Host "Generating assets\medistock.ico from assets\medistock_logo.png..."
    & python -c "from pathlib import Path; from PIL import Image; Image.open('assets/medistock_logo.png').convert('RGBA').save('assets/medistock.ico', format='ICO', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Failed to generate assets\medistock.ico"
        exit 1
    }
}

# 4. Run PyInstaller (--noconfirm cleans only build/ and dist/MediStock_Portable/)
Write-Host "Running PyInstaller..." -ForegroundColor Cyan
& python -m PyInstaller --noconfirm --clean MediStock.spec
if ($LASTEXITCODE -ne 0) {
    Write-Error "PyInstaller build failed with exit code $LASTEXITCODE."
    exit $LASTEXITCODE
}

$OutputDir = Join-Path $ProjectRoot "dist\MediStock_Portable"
$ExePath = Join-Path $OutputDir "MediStock.exe"
if (-not (Test-Path $ExePath)) {
    Write-Error "Expected executable not found at $ExePath"
    exit 1
}

# 5. Copy README_PORTABLE.txt
if (Test-Path "README_PORTABLE.txt") {
    Copy-Item "README_PORTABLE.txt" (Join-Path $OutputDir "README_PORTABLE.txt") -Force
}

# 6. Security verification: ensure NO secrets or dev databases leaked into the bundle
$Forbidden = Get-ChildItem -Path $OutputDir -Recurse -Force -ErrorAction SilentlyContinue | Where-Object {
    $_.Name -eq ".env" -or
    $_.Name -like "*serviceAccount*" -or
    $_.Name -like "*service-account*" -or
    $_.Name -like "*client_secret*.json" -or
    $_.Name -eq "guest.db" -or
    $_.Name -eq "account.db" -or
    $_.Name -eq "account_registry.db" -or
    $_.Name -eq "medistock.db" -or
    $_.Name -eq "settings.json"
}
if ($Forbidden) {
    Write-Error ("SECURITY CHECK FAILED: Forbidden files found in portable bundle:`n" + (($Forbidden | ForEach-Object { $_.FullName }) -join "`n"))
    exit 1
}

# 7. Report summary
$SizeBytes = (Get-ChildItem -Path $OutputDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
$SizeMB = [Math]::Round($SizeBytes / 1MB, 2)
Write-Host ""
Write-Host "BUILD SUCCEEDED!" -ForegroundColor Green
Write-Host "Output folder : $OutputDir"
Write-Host "Executable    : $ExePath"
Write-Host "Total size    : $SizeMB MB"
Write-Host "Security check: PASSED (no .env, databases, or private keys bundled)"
