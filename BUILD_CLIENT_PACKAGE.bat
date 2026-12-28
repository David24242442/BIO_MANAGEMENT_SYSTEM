<# :
@echo off
title BioTrack LAN — Developer Client Release Packager
color 0B
REM ============================================================================
REM Run this on YOUR Developer PC to generate a locked, compiled-only ZIP
REM for a client company (minified Vue 3 dist + compiled Python .pyc bytecode).
REM Automatically detects & installs Python 3.12 / Node.js LTS if missing!
REM ============================================================================
set "BIOTRACK_SCRIPT_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Expression ([System.IO.File]::ReadAllText('%~f0'))"
set EXIT_CODE=%ERRORLEVEL%
echo.
if %EXIT_CODE% neq 0 (
    echo [ERROR] Release packaging failed. See error details above.
)
pause
exit /b %EXIT_CODE%
#>

$ErrorActionPreference = 'Stop'
$RepoRoot = if ($env:BIOTRACK_SCRIPT_DIR) { $env:BIOTRACK_SCRIPT_DIR.TrimEnd('\') } else { (Get-Location).Path }

function Refresh-SessionPath {
    $machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $userPath    = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path    = "$machinePath;$userPath"
}

function Find-RealPython {
    Refresh-SessionPath
    # 1. Check PATH entries excluding fake WindowsApps Microsoft Store stub
    $candidates = @()
    foreach ($cmd in (Get-Command python, python3 -All -ErrorAction SilentlyContinue)) {
        if ($cmd.Source -and ($cmd.Source -notlike '*\Microsoft\WindowsApps\*')) {
            $candidates += $cmd.Source
        }
    }
    # 2. Check standard Windows Python 3.11-3.13 installation folders
    $searchRoots = @(
        "$env:LOCALAPPDATA\Programs\Python",
        'C:\Program Files\Python312',
        'C:\Program Files\Python313',
        'C:\Program Files\Python311',
        'C:\Python312',
        'C:\Python311'
    )
    foreach ($root in $searchRoots) {
        if (Test-Path $root) {
            if (Test-Path (Join-Path $root 'python.exe')) {
                $candidates += (Join-Path $root 'python.exe')
            } else {
                Get-ChildItem -Path $root -Directory -Filter 'Python3*' -ErrorAction SilentlyContinue |
                    Sort-Object Name -Descending | ForEach-Object {
                        $exe = Join-Path $_.FullName 'python.exe'
                        if (Test-Path $exe) { $candidates += $exe }
                    }
            }
        }
    }
    foreach ($exe in ($candidates | Select-Object -Unique)) {
        try {
            $out = & $exe -c "import sys; print(sys.version_info[0])" 2>$null
            if ($LASTEXITCODE -eq 0 -and $out -eq '3') { return $exe }
        } catch {}
    }
    return $null
}

function Ensure-Internet($reason) {
    while (-not (Test-Connection -ComputerName 1.1.1.1 -Count 1 -Quiet -ErrorAction SilentlyContinue)) {
        Write-Host "`n[INTERNET REQUIRED] $reason" -ForegroundColor Yellow
        Read-Host "Please connect to the internet and press ENTER to retry"
    }
}

$ClientSlug = Read-Host "Enter Client Slug (e.g. tv-station)"
if ([string]::IsNullOrWhiteSpace($ClientSlug)) { $ClientSlug = "standard-client" }

$PythonExe = Find-RealPython
if (-not $PythonExe) {
    Write-Host "[WARN] Real Python 3.12 not found (ignoring Windows Store alias)." -ForegroundColor Yellow
    Ensure-Internet "Downloading and installing Python 3.12"
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements
        $PythonExe = Find-RealPython
    }
    if (-not $PythonExe) {
        throw "Could not auto-install Python 3.12. Please install Python 3.12 from https://www.python.org/downloads/ (check 'Add python.exe to PATH') and re-run."
    }
}
Write-Host "[OK]   Using Python: $PythonExe" -ForegroundColor Green

Refresh-SessionPath
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Host "[WARN] Node.js / npm not found." -ForegroundColor Yellow
    Ensure-Internet "Downloading and installing Node.js LTS"
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id OpenJS.NodeJS.LTS -e --silent --accept-package-agreements --accept-source-agreements
        Refresh-SessionPath
    }
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        throw "Could not auto-install Node.js LTS. Please install Node.js LTS from https://nodejs.org/ and re-run."
    }
}
Write-Host "[OK]   Using Node.js: $(node -v)" -ForegroundColor Green

$packScript = Join-Path $RepoRoot 'scripts\build_client_release.py'
& $PythonExe $packScript --client $ClientSlug
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$cleanSlug = $ClientSlug.Trim().ToLower() -replace ' ', '-'
Write-Host ""
Write-Host "[OK] Copy these TWO files to the client PC (e.g., via USB stick):" -ForegroundColor Green
Write-Host "     1. releases\$cleanSlug-release.zip" -ForegroundColor Cyan
Write-Host "     2. SETUP_CLIENT_SERVER.bat" -ForegroundColor Cyan
Write-Host "     Then right-click SETUP_CLIENT_SERVER.bat -> Run as administrator." -ForegroundColor White
