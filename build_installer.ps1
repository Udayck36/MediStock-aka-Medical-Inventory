<#
.SYNOPSIS
    Compile the MediStock Windows installer (installer_output\MediStock_Setup.exe) using Inno Setup.

.DESCRIPTION
    Auto-detects ISCC.exe (Inno Setup 7/6/5 via PATH, Registry, and standard folders),
    validates dist\MediStock_Portable\, verifies no secrets or databases leaked into
    the portable bundle, compiles installer\MediStock.iss, and outputs MediStock_Setup.exe
    to installer_output\. Never modifies or deletes user data.

.PARAMETER InnoSetupPath
    Optional explicit path to ISCC.exe or the Inno Setup installation directory.
#>

param(
    [string]$InnoSetupPath = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

Write-Host "=== MediStock Windows Installer Build ===" -ForegroundColor Cyan

function Find-Iscc {
    param([string]$Hint)

    if ($Hint) {
        $candidate = $Hint
        if (Test-Path $candidate -PathType Container) {
            $candidate = Join-Path $candidate "ISCC.exe"
        }
        if (Test-Path $candidate -PathType Leaf) {
            return (Resolve-Path $candidate).Path
        }
        throw "Provided -InnoSetupPath does not point to a valid ISCC.exe: $Hint"
    }

    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -and (Test-Path $cmd.Source)) {
        return $cmd.Source
    }

    $regRoots = @(
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup*",
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup*",
        "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup*"
    )
    foreach ($root in $regRoots) {
        $items = Get-ItemProperty $root -ErrorAction SilentlyContinue
        foreach ($item in $items) {
            if ($item.InstallLocation) {
                $cand = Join-Path $item.InstallLocation "ISCC.exe"
                if (Test-Path $cand -PathType Leaf) {
                    return (Resolve-Path $cand).Path
                }
            }
        }
    }

    $commonPaths = @(
        "$env:ProgramFiles\Inno Setup 7\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 5\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 5\ISCC.exe"
    )
    foreach ($cand in $commonPaths) {
        if ($cand -and (Test-Path $cand -PathType Leaf)) {
            return (Resolve-Path $cand).Path
        }
    }
    return $null
}

# 1. Locate Inno Setup compiler (ISCC.exe)
$IsccExe = Find-Iscc -Hint $InnoSetupPath
if (-not $IsccExe) {
    Write-Error "Inno Setup compiler (ISCC.exe) was not found. Pass -InnoSetupPath 'C:\Path\To\ISCC.exe' or install Inno Setup."
    exit 1
}
Write-Host "Found ISCC.exe: $IsccExe" -ForegroundColor Green

# 2. Verify Inno Setup script and icon
$IssPath = Join-Path $ProjectRoot "installer\MediStock.iss"
if (-not (Test-Path $IssPath -PathType Leaf)) {
    Write-Error "Inno Setup script not found: $IssPath"
    exit 1
}
$IconPath = Join-Path $ProjectRoot "assets\medistock.ico"
if (-not (Test-Path $IconPath -PathType Leaf)) {
    Write-Error "Application icon not found: $IconPath"
    exit 1
}

# 3. Verify portable build and required files
$PortableDir = Join-Path $ProjectRoot "dist\MediStock_Portable"
if (-not (Test-Path $PortableDir -PathType Container)) {
    Write-Error "Portable build folder not found: $PortableDir. Run build_portable.ps1 first."
    exit 1
}
if (-not (Test-Path (Join-Path $PortableDir "_internal") -PathType Container)) {
    Write-Error "Portable build '_internal' folder not found in: $PortableDir"
    exit 1
}

$RequiredFiles = @(
    "MediStock.exe",
    "README_PORTABLE.txt",
    "_internal\python315.dll",
    "_internal\python3.dll",
    "_internal\sqlite3.dll",
    "_internal\PyQt5\Qt5\plugins\platforms\qwindows.dll",
    "_internal\assets\medistock.ico",
    "_internal\assets\medistock_logo.png",
    "_internal\certifi\cacert.pem",
    "_internal\cv2\cv2.pyd",
    "_internal\zxingcpp\zxingcpp.pyd"
)
$Missing = @()
foreach ($rel in $RequiredFiles) {
    $full = Join-Path $PortableDir $rel
    if (-not (Test-Path $full -PathType Leaf)) {
        $Missing += $rel
    }
}
if ($Missing.Count -gt 0) {
    Write-Error ("Portable build is missing required files:`n" + ($Missing -join "`n"))
    exit 1
}

# 4. Security check: ensure NO secrets or dev databases exist in portable bundle
$Forbidden = Get-ChildItem -Path $PortableDir -Recurse -Force -File -ErrorAction SilentlyContinue | Where-Object {
    $_.Name -eq ".env" -or
    $_.Name -like ".env.*" -or
    $_.Name -like "*serviceAccount*" -or
    $_.Name -like "*service-account*" -or
    $_.Name -like "*client_secret*.json" -or
    $_.Extension -in @(".db", ".sqlite", ".sqlite3") -or
    $_.Name -eq "settings.json"
}
if ($Forbidden) {
    Write-Error ("SECURITY CHECK FAILED: Forbidden files found in portable bundle:`n" + (($Forbidden | ForEach-Object { $_.FullName }) -join "`n"))
    exit 1
}
Write-Host "Portable bundle validation & security check: PASSED" -ForegroundColor Green

# 5. Extract APP_VERSION from config\constants.py (fallback 1.0.0)
$AppVersion = "1.0.0"
$ConstantsPath = Join-Path $ProjectRoot "config\constants.py"
if (Test-Path $ConstantsPath -PathType Leaf) {
    $verMatch = Select-String -Path $ConstantsPath -Pattern '^\s*APP_VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
    if ($verMatch) {
        $AppVersion = $verMatch.Matches[0].Groups[1].Value
    }
}
Write-Host "Packaging MediStock v$AppVersion"

# 6. Ensure output directory exists and compile installer
$OutputDir = Join-Path $ProjectRoot "installer_output"
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

Write-Host "Compiling installer with Inno Setup..." -ForegroundColor Cyan
& $IsccExe "/DMyAppVersion=$AppVersion" $IssPath
if ($LASTEXITCODE -ne 0) {
    Write-Error "Inno Setup compilation failed with exit code $LASTEXITCODE."
    exit $LASTEXITCODE
}

$SetupExe = Join-Path $OutputDir "MediStock_Setup.exe"
if (-not (Test-Path $SetupExe -PathType Leaf)) {
    Write-Error "Expected installer output not found: $SetupExe"
    exit 1
}

$PortableBytes = (Get-ChildItem -Path $PortableDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
$PortableMB = [Math]::Round($PortableBytes / 1MB, 2)
$InstallerMB = [Math]::Round((Get-Item $SetupExe).Length / 1MB, 2)

Write-Host ""
Write-Host "INSTALLER BUILD SUCCEEDED!" -ForegroundColor Green
Write-Host "Installer     : $SetupExe"
Write-Host "Installer size: $InstallerMB MB"
Write-Host "Portable size : $PortableMB MB"
Write-Host "User data dir : %LOCALAPPDATA%\MediStock\ (preserved on upgrade & uninstall)"
