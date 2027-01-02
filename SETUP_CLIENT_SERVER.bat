<# :
@echo off
title BioTrack LAN — One-Click Client Server Installer (Run as Administrator)
color 0B
REM ============================================================================
REM BioTrack LAN — Single-File Windows Administrator Setup & Tuning Script
REM Right-click this file -> "Run as administrator"
REM ============================================================================
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo.
    echo [ERROR] Administrator privileges are required!
    echo Please RIGHT-CLICK "SETUP_CLIENT_SERVER.bat" and choose "Run as administrator".
    echo.
    pause
    exit /b 1
)

set "BIOTRACK_SCRIPT_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Expression ([System.IO.File]::ReadAllText('%~f0'))"
set EXIT_CODE=%ERRORLEVEL%
echo.
if %EXIT_CODE% neq 0 (
    echo [FAILED] Setup encountered an error (Exit Code: %EXIT_CODE%). Review the messages above.
) else (
    echo [SUCCESS] BioTrack LAN client server setup completed!
)
pause
exit /b %EXIT_CODE%
#>

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$LogPath = 'C:\BioTrack_Setup_Log.txt'
$DesktopLogPath = Join-Path $env:USERPROFILE 'Desktop\BioTrack_Setup_Log.txt'
try { Start-Transcript -Path $LogPath -Force | Out-Null } catch {}

$script:CurrentStage = 'Initialization'
$SourceRoot  = if ($env:BIOTRACK_SCRIPT_DIR) { $env:BIOTRACK_SCRIPT_DIR.TrimEnd('\') } else { (Get-Location).Path }
$XamppDir    = 'C:\xampp'
$InstallRoot = 'C:\xampp\htdocs\bio-attendance'
$RepoRoot    = $InstallRoot
$BackendDir  = Join-Path $InstallRoot 'backend'
$FrontendDir = Join-Path $InstallRoot 'frontend'
$HtdocsApp   = Join-Path $InstallRoot 'dist'
$BackupDir   = 'C:\BioTrackBackups'

function Write-Step($msg) {
    $script:CurrentStage = $msg
    Write-Host "`n======================================================================" -ForegroundColor Cyan
    Write-Host "  $msg" -ForegroundColor Cyan
    Write-Host "======================================================================" -ForegroundColor Cyan
}

function Write-Ok($msg)   { Write-Host "[OK]   $msg" -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "[WARN] $msg" -ForegroundColor Yellow }

function Test-InternetConnection {
    try {
        $req = [System.Net.WebRequest]::Create('https://www.msftconnecttest.com/connecttest.txt')
        $req.Timeout = 5000
        $resp = $req.GetResponse()
        $resp.Close()
        return $true
    } catch {
        return (Test-Connection -ComputerName 1.1.1.1 -Count 1 -Quiet -ErrorAction SilentlyContinue)
    }
}

function Ensure-InternetForDownload($reason) {
    while (-not (Test-InternetConnection)) {
        Write-Host ""
        Write-Host "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!" -ForegroundColor Yellow
        Write-Host "  INTERNET CONNECTION REQUIRED" -ForegroundColor Yellow
        Write-Host "  Reason: $reason" -ForegroundColor Yellow
        Write-Host "  Please connect this PC to the internet so required software/packages" -ForegroundColor Yellow
        Write-Host "  can be downloaded and configured automatically." -ForegroundColor Yellow
        Write-Host "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!" -ForegroundColor Yellow
        Read-Host "Connect to the internet, then press ENTER to retry"
    }
    Write-Ok "Internet connection verified."
}

function Refresh-SessionPath {
    $machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $userPath    = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path    = "$machinePath;$userPath;C:\xampp\mysql\bin;C:\xampp\apache\bin;C:\xampp\php"
}

function Install-WithWinget($wingetId, $friendlyName) {
    Ensure-InternetForDownload "Downloading and installing $friendlyName"
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "Installing $friendlyName via winget ($wingetId)..." -ForegroundColor White
        winget install --id $wingetId -e --silent --accept-package-agreements --accept-source-agreements
        Refresh-SessionPath
    } else {
        throw "winget is not available on this Windows PC. Please install $friendlyName manually and re-run this script."
    }
}

function Get-PrimaryLanIp {
    try {
        $ip = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.PrefixOrigin -ne 'WellKnown' } |
            Select-Object -First 1 -ExpandProperty IPAddress
        if ($ip) { return $ip }
    } catch {}
    return '127.0.0.1'
}

function New-RandomHexKey($bytesLen = 32) {
    $bytes = New-Object byte[] $bytesLen
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    return ([BitConverter]::ToString($bytes) -replace '-', '').ToLower()
}

function Backup-ConfigOnce($filePath) {
    if ((Test-Path $filePath) -and -not (Test-Path "$filePath.biotrack.bak")) {
        Copy-Item $filePath "$filePath.biotrack.bak" -Force
    }
}

function Set-IniKeyInSection($filePath, $sectionName, $key, $value) {
    $lines = [System.Collections.Generic.List[string]]::new([string[]](Get-Content $filePath))
    $inSection = $false
    $sectionIdx = -1
    $keyIdx = -1

    for ($i = 0; $i -lt $lines.Count; $i++) {
        $trimmed = $lines[$i].Trim()
        if ($trimmed -match '^\[(.+)\]$') {
            if ($inSection) { break }
            if ($Matches[1].Equals($sectionName, [System.StringComparison]::OrdinalIgnoreCase)) {
                $inSection = $true
                $sectionIdx = $i
            }
            continue
        }
        if ($inSection -and $trimmed -match "^[#;]?\s*$([regex]::Escape($key))\s*=") {
            $keyIdx = $i
            break
        }
    }

    if ($keyIdx -ge 0) {
        $lines[$keyIdx] = "$key = $value"
    } elseif ($sectionIdx -ge 0) {
        $lines.Insert($sectionIdx + 1, "$key = $value")
    } else {
        $lines.Add("")
        $lines.Add("[$sectionName]")
        $lines.Add("$key = $value")
    }
    Set-Content -Path $filePath -Value $lines -Encoding ASCII
}

try {
# ==============================================================================
# 1. INTERACTIVE CLIENT CONFIGURATION PROMPTS
# ==============================================================================
Write-Step "1/9  Client & Network Configuration"
Write-Host "Press ENTER on any question to accept the recommended default in [brackets]." -ForegroundColor Gray

Write-Host "`n1) Company / Client Name (shown in the app title & SSL certificate):" -ForegroundColor White
$ClientName = Read-Host "   Enter Company Name [BioTrack Client Office]"
if ([string]::IsNullOrWhiteSpace($ClientName)) { $ClientName = "BioTrack Client Office" }

Write-Host "`n2) Web Portal Ports (use numbers from 1000 to 65535; HTTP and HTTPS must be DIFFERENT):" -ForegroundColor White
$HttpPort = Read-Host "   Standard HTTP Port (also used by ZKTeco terminals) [1080]"
if ([string]::IsNullOrWhiteSpace($HttpPort)) { $HttpPort = "1080" }
if ([int]$HttpPort -lt 1000 -or [int]$HttpPort -gt 65535) { throw "HTTP Port must be between 1000 and 65535." }

$defaultHttps = if ($HttpPort -eq '10443') { '10444' } else { '10443' }
$HttpsPort = Read-Host "   Secure HTTPS Port (encrypted browser access, must differ from $HttpPort) [$defaultHttps]"
if ([string]::IsNullOrWhiteSpace($HttpsPort)) { $HttpsPort = $defaultHttps }
if ([int]$HttpsPort -lt 1000 -or [int]$HttpsPort -gt 65535) { throw "HTTPS Port must be between 1000 and 65535." }
if ($HttpsPort -eq $HttpPort) {
    $HttpsPort = [string]([int]$HttpPort + 443)
    if ([int]$HttpsPort -gt 65535) { $HttpsPort = [string]([int]$HttpPort + 1) }
    Write-Warn "HTTPS port cannot be the same as HTTP port ($HttpPort). Automatically assigned HTTPS port: $HttpsPort."
}

Write-Host "`n3) Database Name (created automatically inside XAMPP MariaDB/MySQL):" -ForegroundColor White
$DbName = Read-Host "   Enter Database Name [bio_attendance]"
if ([string]::IsNullOrWhiteSpace($DbName)) { $DbName = "bio_attendance" }

Write-Host "`n4) Office Timezone (used for shift schedules & ZKTeco clock sync):" -ForegroundColor White
$TimeZone = Read-Host "   Enter Timezone [Africa/Accra]"
if ([string]::IsNullOrWhiteSpace($TimeZone)) { $TimeZone = "Africa/Accra" }

Write-Host "`n5) Choose Which Hard Drive to Store the App & XAMPP VirtualHost Files:" -ForegroundColor White
$fixedDrives = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | Sort-Object DeviceID)
if ($fixedDrives.Count -eq 0) {
    $selectedDrive = 'C:'
} else {
    for ($i = 0; $i -lt $fixedDrives.Count; $i++) {
        $drv = $fixedDrives[$i]
        $freeGB = [math]::Round($drv.FreeSpace / 1GB, 1)
        $label = if ([string]::IsNullOrWhiteSpace($drv.VolumeName)) { 'Local Disk' } else { $drv.VolumeName }
        Write-Host ("   [{0}] {1}\   ({2} - {3} GB free)" -f ($i + 1), $drv.DeviceID, $label, $freeGB) -ForegroundColor Cyan
    }
    $driveChoice = Read-Host "   Select Drive Number (1-$($fixedDrives.Count)) or Drive Letter [1]"
    $selectedDrive = $fixedDrives[0].DeviceID
    if (-not [string]::IsNullOrWhiteSpace($driveChoice)) {
        $cleanChoice = $driveChoice.Trim().TrimEnd('\').TrimEnd(':').ToUpper()
        if ($cleanChoice -match '^\d+$') {
            $idx = [int]$cleanChoice - 1
            if ($idx -ge 0 -and $idx -lt $fixedDrives.Count) {
                $selectedDrive = $fixedDrives[$idx].DeviceID
            } else {
                Write-Warn "Invalid drive number '$cleanChoice' — defaulting to $selectedDrive"
            }
        } else {
            $matchedDrv = $fixedDrives | Where-Object { $_.DeviceID -eq "${cleanChoice}:" } | Select-Object -First 1
            if ($matchedDrv) {
                $selectedDrive = $matchedDrv.DeviceID
            } else {
                Write-Warn "Drive '$driveChoice' not found — defaulting to $selectedDrive"
            }
        }
    }
}

$InstallRoot = "${selectedDrive}\xampp\htdocs\bio-attendance"
$RepoRoot    = $InstallRoot
$BackendDir  = Join-Path $InstallRoot 'backend'
$FrontendDir = Join-Path $InstallRoot 'frontend'
$HtdocsApp   = Join-Path $InstallRoot 'dist'
$BackupDir   = "${selectedDrive}\BioTrackBackups"

$LanIp = Get-PrimaryLanIp
Write-Host ""
Write-Ok "Client Name      : $ClientName"
Write-Ok "Selected Drive   : $selectedDrive\"
Write-Ok "App & VHost Root : $InstallRoot  (Apache httpd serves $HtdocsApp)"
Write-Ok "Nightly Backups  : $BackupDir"
Write-Ok "LAN Network      : http://${LanIp}:${HttpPort}  |  https://${LanIp}:${HttpsPort}"
Write-Ok "Database Name    : $DbName"

# ==============================================================================
# 2. DETECT & INSTALL MISSING PREREQUISITES (XAMPP, PYTHON, NODE, NSSM)
# ==============================================================================
Write-Step "2/9  Checking Required Applications (XAMPP, Python, Node.js, NSSM)"
Refresh-SessionPath

if (-not (Test-Path "$XamppDir\apache\bin\httpd.exe") -or -not (Test-Path "$XamppDir\mysql\bin\mysqld.exe")) {
    Write-Warn "XAMPP not found at $XamppDir."
    Install-WithWinget 'ApacheFriends.Xampp.8.2' 'XAMPP (Apache + MariaDB/MySQL)'
    if (-not (Test-Path "$XamppDir\apache\bin\httpd.exe")) {
        throw "XAMPP installation did not create $XamppDir\apache\bin\httpd.exe. Please verify install path."
    }
}
Write-Ok "XAMPP found at $XamppDir."

# Always stage / auto-unzip the project into C:\xampp\htdocs\bio-attendance
if (-not (Test-Path $InstallRoot)) {
    New-Item -ItemType Directory -Path $InstallRoot -Force | Out-Null
}

$releaseZip = Get-ChildItem -Path $SourceRoot -Filter '*-release.zip' -File -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $releaseZip -and (Test-Path (Join-Path $SourceRoot 'releases'))) {
    $releaseZip = Get-ChildItem -Path (Join-Path $SourceRoot 'releases') -Filter '*-release.zip' -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
}
if (-not $releaseZip) {
    $releaseZip = Get-ChildItem -Path $SourceRoot -Filter '*.zip' -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
}

if ($releaseZip) {
    Write-Host "Detected release archive: $($releaseZip.FullName)" -ForegroundColor White
    Write-Host "Extracting automatically into $InstallRoot ..." -ForegroundColor White
    $tmpUnzip = Join-Path $env:TEMP ("biotrack_unzip_" + [guid]::NewGuid().ToString('N'))
    Expand-Archive -Path $releaseZip.FullName -DestinationPath $tmpUnzip -Force
    $innerEntries = Get-ChildItem -Path $tmpUnzip
    $unzipSource = if ($innerEntries.Count -eq 1 -and $innerEntries[0].PSIsContainer -and -not (Test-Path (Join-Path $tmpUnzip 'backend'))) {
        $innerEntries[0].FullName
    } else {
        $tmpUnzip
    }
    foreach ($item in Get-ChildItem -Path $unzipSource -Force) {
        if ($item.Name -eq '.env') { continue }
        $destPath = Join-Path $InstallRoot $item.Name
        if ($item.Name -eq 'backend' -and (Test-Path $destPath)) {
            Get-ChildItem -Path $item.FullName -Force | Where-Object { $_.Name -notin @('.venv', 'logs') } | ForEach-Object {
                Copy-Item -Path $_.FullName -Destination $destPath -Recurse -Force
            }
        } else {
            Copy-Item -Path $item.FullName -Destination $InstallRoot -Recurse -Force
        }
    }
    Remove-Item -Path $tmpUnzip -Recurse -Force -ErrorAction SilentlyContinue
    Write-Ok "Unzipped client package into $InstallRoot."
} elseif (-not ($SourceRoot.TrimEnd('\').Equals($InstallRoot.TrimEnd('\'), [System.StringComparison]::OrdinalIgnoreCase))) {
    Write-Host "Staging project files from $SourceRoot -> $InstallRoot ..." -ForegroundColor White
    $itemsToStage = @('backend', 'frontend-dist', 'deploy', 'scripts', '.env.example', 'SETUP_CLIENT_SERVER.bat')
    if (-not (Test-Path (Join-Path $SourceRoot 'frontend-dist'))) {
        $itemsToStage += 'frontend'
    }
    foreach ($name in $itemsToStage) {
        $srcItem = Join-Path $SourceRoot $name
        if (-not (Test-Path $srcItem)) { continue }
        $destItem = Join-Path $InstallRoot $name
        if ($name -eq 'backend' -and (Test-Path $destItem)) {
            Get-ChildItem -Path $srcItem -Force | Where-Object { $_.Name -notin @('.venv', 'logs', '__pycache__') } | ForEach-Object {
                Copy-Item -Path $_.FullName -Destination $destItem -Recurse -Force
            }
        } else {
            Copy-Item -Path $srcItem -Destination $InstallRoot -Recurse -Force
        }
    }
    Write-Ok "Staged project into permanent directory: $InstallRoot."
}

# Harden parent C:\xampp\htdocs\bio-attendance against accidental browsing on default XAMPP port 80
$parentHtaccess = @"
Options -Indexes
RedirectMatch 403 ^/bio-attendance/(backend|frontend|deploy|scripts|\.env|SETUP_CLIENT_SERVER\.bat)
"@
Set-Content -Path (Join-Path $InstallRoot '.htaccess') -Value $parentHtaccess -Encoding ASCII
Write-Ok "Secured $InstallRoot (backend, scripts, and .env blocked from direct web browsing)."

function Find-RealPython {
    Refresh-SessionPath
    $candidates = @()
    foreach ($cmd in (Get-Command python, python3 -All -ErrorAction SilentlyContinue)) {
        if ($cmd.Source -and ($cmd.Source -notlike '*\Microsoft\WindowsApps\*')) {
            $candidates += $cmd.Source
        }
    }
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

$PythonExe = Find-RealPython
if (-not $PythonExe) {
    Write-Warn "Real Python 3.12 not found (ignoring Windows Store alias)."
    Install-WithWinget 'Python.Python.3.12' 'Python 3.12'
    $PythonExe = Find-RealPython
    if (-not $PythonExe) {
        throw "Python 3.12 installation completed but python.exe was not detected. Please reopen this script as Administrator."
    }
}
Write-Ok "Python available: $((& $PythonExe --version) 2>&1) ($PythonExe)"

$PrebuiltFrontendDir = Join-Path $RepoRoot 'frontend-dist'
$IsCompiledRelease   = Test-Path (Join-Path $PrebuiltFrontendDir 'index.html')

if ($IsCompiledRelease) {
    Write-Ok "Compiled-only client release detected (frontend-dist/). Node.js is NOT required on this client PC."
} else {
    $nodeCmd = Get-Command node -ErrorAction SilentlyContinue
    if (-not $nodeCmd) {
        Write-Warn "Node.js LTS not found (required only when building from developer source)."
        Install-WithWinget 'OpenJS.NodeJS.LTS' 'Node.js LTS'
    }
    Write-Ok "Node.js available: $(node -v)"
}

$nssmCmd = Get-Command nssm -ErrorAction SilentlyContinue
if (-not $nssmCmd -and -not (Test-Path 'C:\Windows\System32\nssm.exe')) {
    Write-Warn "NSSM (Windows Service Manager) not found."
    try {
        Install-WithWinget 'NSSM.NSSM' 'NSSM Service Manager'
    } catch {}
    Refresh-SessionPath
    if (-not (Get-Command nssm -ErrorAction SilentlyContinue) -and -not (Test-Path 'C:\Windows\System32\nssm.exe')) {
        Ensure-InternetForDownload "Downloading NSSM directly to C:\Windows\System32\nssm.exe"
        $zipPath = "$env:TEMP\nssm.zip"
        $extractDir = "$env:TEMP\nssm_extract"
        if (Test-Path $extractDir) { Remove-Item $extractDir -Recurse -Force }
        Invoke-WebRequest -Uri 'https://nssm.cc/release/nssm-2.24.zip' -OutFile $zipPath -UseBasicParsing
        Expand-Archive -Path $zipPath -DestinationPath $extractDir -Force
        $exe = Get-ChildItem -Path $extractDir -Recurse -Filter 'nssm.exe' | Where-Object { $_.DirectoryName -like '*win64*' } | Select-Object -First 1
        if (-not $exe) { throw "Failed to locate win64 nssm.exe inside downloaded archive." }
        Copy-Item $exe.FullName 'C:\Windows\System32\nssm.exe' -Force
    }
}
Write-Ok "NSSM Windows Service Manager ready."

# ==============================================================================
# 3. HIGH-CAPACITY MYSQL / MARIADB & PHP TUNING (SCALED TO HOST RAM)
# ==============================================================================
Write-Step "3/9  Tuning XAMPP MariaDB/MySQL & PHP for Maximum Capacity & Zero Drops"

$totalRamGB = [math]::Floor((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
# Allocate ~40% of host RAM to InnoDB Buffer Pool (clamped safely 1G..8G so Windows never OOMs)
$innodbGB = [math]::Max(1, [math]::Min(8, [math]::Floor($totalRamGB * 0.4)))
Write-Host "Detected Host RAM: ${totalRamGB}GB -> Allocating ${innodbGB}G to MariaDB innodb_buffer_pool_size." -ForegroundColor White

# Gracefully stop any standalone XAMPP Control Panel mysqld.exe before editing my.ini / starting service
$standaloneMysql = Get-Process -Name 'mysqld' -ErrorAction SilentlyContinue
if ($standaloneMysql) {
    Write-Host "Stopping existing XAMPP mysqld process cleanly before applying tuning..." -ForegroundColor White
    try { & "$XamppDir\mysql\bin\mysqladmin.exe" -u root shutdown 2>$null } catch {}
    Start-Sleep -Seconds 2
    Get-Process -Name 'mysqld' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
}

$myIni = "$XamppDir\mysql\bin\my.ini"
if (Test-Path $myIni) {
    Backup-ConfigOnce $myIni
    if (Test-Path "$myIni.biotrack.bak") {
        Copy-Item "$myIni.biotrack.bak" $myIni -Force
    }
    Set-IniKeyInSection $myIni 'mysqld' 'innodb_buffer_pool_size'        "${innodbGB}G"
    Set-IniKeyInSection $myIni 'mysqld' 'innodb_flush_log_at_trx_commit' '2'
    Set-IniKeyInSection $myIni 'mysqld' 'max_connections'                '500'
    Set-IniKeyInSection $myIni 'mysqld' 'max_allowed_packet'             '256M'
    Set-IniKeyInSection $myIni 'mysqld' 'tmp_table_size'                 '256M'
    Set-IniKeyInSection $myIni 'mysqld' 'max_heap_table_size'            '256M'
    Set-IniKeyInSection $myIni 'mysqld' 'table_open_cache'               '2000'
    Set-IniKeyInSection $myIni 'mysqld' 'wait_timeout'                   '28800'
    Set-IniKeyInSection $myIni 'mysqld' 'interactive_timeout'            '28800'
    Set-IniKeyInSection $myIni 'mysqld' 'net_read_timeout'               '120'
    Set-IniKeyInSection $myIni 'mysqld' 'net_write_timeout'              '120'
    Set-IniKeyInSection $myIni 'mysqld' 'character-set-server'           'utf8mb4'
    Set-IniKeyInSection $myIni 'mysqld' 'collation-server'               'utf8mb4_unicode_ci'
    Write-Ok "Tuned $myIni (max_connections=500, buffer_pool=${innodbGB}G, max_allowed_packet=256M, timeout=28800s)."
}

$phpIni = "$XamppDir\php\php.ini"
if (Test-Path $phpIni) {
    Backup-ConfigOnce $phpIni
    Set-IniKeyInSection $phpIni 'PHP' 'memory_limit'        '1024M'
    Set-IniKeyInSection $phpIni 'PHP' 'max_execution_time'  '600'
    Set-IniKeyInSection $phpIni 'PHP' 'max_input_time'      '600'
    Set-IniKeyInSection $phpIni 'PHP' 'post_max_size'       '256M'
    Set-IniKeyInSection $phpIni 'PHP' 'upload_max_filesize' '256M'
    Write-Ok "Tuned $phpIni (1024M RAM, 600s timeouts, 256M upload limit for phpMyAdmin)."
}

# ==============================================================================
# 4. INSTALL / START MARIADB SERVICE & PROVISION DATABASE
# ==============================================================================
Write-Step "4/9  Starting MariaDB Service & Provisioning Database '$DbName'"

$mysqlSvc = Get-Service -Name 'mysql' -ErrorAction SilentlyContinue
if (-not $mysqlSvc) {
    & "$XamppDir\mysql\bin\mysqld.exe" --install mysql --defaults-file="$myIni" | Out-Null
    sc.exe config mysql start= auto | Out-Null
}
try {
    Restart-Service -Name 'mysql' -Force
} catch {
    $mysqlErrLog = "$XamppDir\mysql\data\mysql_error.log"
    if (Test-Path $mysqlErrLog) {
        Write-Host "`n--- Last 15 lines of $mysqlErrLog ---" -ForegroundColor Yellow
        Get-Content $mysqlErrLog -Tail 15 | ForEach-Object { Write-Host $_ -ForegroundColor Yellow }
    }
    throw "Failed to start XAMPP MariaDB ('mysql') Windows Service: $($_.Exception.Message)"
}
Start-Sleep -Seconds 3

$sqlCreate = "CREATE DATABASE IF NOT EXISTS ``$DbName`` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
& "$XamppDir\mysql\bin\mysql.exe" -u root -e $sqlCreate
if ($LASTEXITCODE -ne 0) {
    throw "mysql.exe failed to create database '$DbName' (exit code $LASTEXITCODE). If your XAMPP root user has a password, update DATABASE_URL in .env."
}
Write-Ok "Database '$DbName' ready in XAMPP MariaDB."

# ==============================================================================
# 5. CONFIGURE .ENV, PYTHON VENV & AUTO-START BACKEND WINDOWS SERVICE
# ==============================================================================
Write-Step "5/9  Configuring Backend (.env, Python Venv, NSSM Windows Service)"

$envFile = Join-Path $RepoRoot '.env'
if (-not (Test-Path $envFile)) {
    $jwtKey = New-RandomHexKey 32
    $bioKey = New-RandomHexKey 32
    $envContent = @"
APP_NAME="$ClientName - Biometric Attendance"
APP_ENV=production
APP_TIMEZONE=$TimeZone
DATABASE_URL="mysql+pymysql://root:@127.0.0.1:3306/${DbName}?charset=utf8mb4"
JWT_SECRET_KEY="$jwtKey"
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=480
BIOMETRIC_MASTER_KEY="$bioKey"
BOOTSTRAP_ADMIN_EMAIL="admin@attendance.local"
BOOTSTRAP_ADMIN_PASSWORD="ChangeMe@123!"
BOOTSTRAP_ADMIN_NAME="System Administrator"
ENABLE_BACKGROUND_SYNC=true
ZK_POLL_INTERVAL_SECONDS=300
ZK_DEBOUNCE_SECONDS=180
ZK_CONNECT_TIMEOUT_SECONDS=8
"@
    Set-Content -Path $envFile -Value $envContent -Encoding UTF8
    Write-Ok "Generated fresh $envFile with unique 256-bit JWT & Biometric Master Keys."
} else {
    Write-Ok "Existing .env detected (preserved existing encryption keys)."
}

$venvPython = Join-Path $BackendDir '.venv\Scripts\python.exe'
$venvPip    = Join-Path $BackendDir '.venv\Scripts\pip.exe'
$prevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
try {
    if (-not (Test-Path $venvPython)) {
        Push-Location $BackendDir
        & $PythonExe -m venv .venv
        $venvCode = $LASTEXITCODE
        Pop-Location
        if ($venvCode -ne 0 -or -not (Test-Path $venvPython)) {
            throw "Failed to create Python virtual environment at $BackendDir\.venv"
        }
    }

    & $venvPython -c "import fastapi, pymysql, zk, openpyxl, reportlab" 2>$null
    $hasFastApi = ($LASTEXITCODE -eq 0)
    if (-not $hasFastApi) {
        Ensure-InternetForDownload "Installing Python backend dependencies (FastAPI, PyMySQL, pyzk, openpyxl, ReportLab)"
        Push-Location $BackendDir
        & $venvPython -m pip install --upgrade pip
        & $venvPython -c "import subprocess, sys, tomllib; deps = tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']; subprocess.check_call([sys.executable, '-m', 'pip', 'install', *deps])"
        $pipCode = $LASTEXITCODE
        Pop-Location
        if ($pipCode -ne 0) {
            throw "pip failed to install backend dependencies (exit code $pipCode)."
        }
    }
} finally {
    $ErrorActionPreference = $prevEap
}
Write-Ok "Python virtual environment and ZKTeco/FastAPI dependencies ready."

$logsDir = Join-Path $BackendDir 'logs'
if (-not (Test-Path $logsDir)) { New-Item -ItemType Directory -Path $logsDir -Force | Out-Null }

$svcName = 'BioAttendanceBackend'
if (Get-Service -Name $svcName -ErrorAction SilentlyContinue) {
    nssm stop $svcName | Out-Null
    nssm remove $svcName confirm | Out-Null
}
nssm install $svcName $venvPython "-m uvicorn app.main:app --host 127.0.0.1 --port 8000 --timeout-keep-alive 120 --limit-concurrency 500 --backlog 2048"
nssm set $svcName AppDirectory $BackendDir
nssm set $svcName Description "$ClientName - BioTrack LAN API & ZKTeco Port 4370 Sync Daemon"
nssm set $svcName Start SERVICE_AUTO_START
nssm set $svcName AppRestartDelay 3000
nssm set $svcName AppStdout "$logsDir\service-out.log"
nssm set $svcName AppStderr "$logsDir\service-err.log"
nssm set $svcName AppRotateFiles 1
nssm set $svcName AppRotateBytes 10485760
nssm start $svcName
Write-Ok "Windows Service '$svcName' installed and running on 127.0.0.1:8000."

# ==============================================================================
# 6. DEPLOY COMPILED VUE 3 PRODUCTION BUNDLE TO XAMPP HTDOCS
# ==============================================================================
Write-Step "6/9  Deploying Compiled Vue 3 Production Bundle to $HtdocsApp"

if (-not (Test-Path $HtdocsApp)) { New-Item -ItemType Directory -Path $HtdocsApp -Force | Out-Null }
Get-ChildItem -Path $HtdocsApp -Force | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

if ($IsCompiledRelease) {
    Copy-Item -Path "$PrebuiltFrontendDir\*" -Destination $HtdocsApp -Recurse -Force
    Write-Ok "Deployed locked pre-compiled Vue 3 build (frontend-dist/) directly to $HtdocsApp."
} else {
    Push-Location $FrontendDir
    if (-not (Test-Path (Join-Path $FrontendDir 'node_modules'))) {
        Ensure-InternetForDownload "Installing Vue 3 / Vite frontend packages (npm install)"
        npm install
    }
    npm run build:fast
    Pop-Location
    Copy-Item -Path "$FrontendDir\dist\*" -Destination $HtdocsApp -Recurse -Force
    Write-Ok "Built Vue 3 production bundle and deployed minified dist/ to $HtdocsApp."
}
Copy-Item -Path (Join-Path $RepoRoot 'deploy\xampp\.htaccess') -Destination "$HtdocsApp\.htaccess" -Force
Write-Ok "Vue 3 production bundle deployed to $HtdocsApp."

# ==============================================================================
# 7. CONFIGURE APACHE HTTPD (MODULES, MPM, TIMEOUTS, SSL CERT, VHOSTS)
# ==============================================================================
Write-Step "7/9  Configuring XAMPP Apache httpd (HTTP :$HttpPort, HTTPS :$HttpsPort, Max Threads)"

$httpdConf = "$XamppDir\apache\conf\httpd.conf"
Backup-ConfigOnce $httpdConf
$httpdRaw = Get-Content $httpdConf -Raw

$modulesToEnable = @(
    'rewrite_module',
    'proxy_module',
    'proxy_http_module',
    'proxy_wstunnel_module',
    'ssl_module',
    'socache_shmcb_module',
    'headers_module',
    'deflate_module'
)
foreach ($mod in $modulesToEnable) {
    $httpdRaw = [regex]::Replace($httpdRaw, "(?m)^#\s*(LoadModule\s+$mod\s+.+)$", '$1')
}

# Ensure extra/httpd-vhosts.conf and extra/httpd-mpm.conf are included
$httpdRaw = [regex]::Replace($httpdRaw, '(?m)^#\s*(Include\s+conf/extra/httpd-vhosts\.conf)$', '$1')
$httpdRaw = [regex]::Replace($httpdRaw, '(?m)^#\s*(Include\s+conf/extra/httpd-mpm\.conf)$', '$1')

# Ensure custom ports Listen directives exist
$listenBlock = @"
# >>> BIOTRACK_LISTEN_BEGIN
Listen $HttpPort
Listen $HttpsPort
Timeout 600
KeepAlive On
MaxKeepAliveRequests 500
KeepAliveTimeout 15
# <<< BIOTRACK_LISTEN_END
"@
if ($httpdRaw -match '(?s)# >>> BIOTRACK_LISTEN_BEGIN.*?# <<< BIOTRACK_LISTEN_END') {
    $httpdRaw = [regex]::Replace($httpdRaw, '(?s)# >>> BIOTRACK_LISTEN_BEGIN.*?# <<< BIOTRACK_LISTEN_END', $listenBlock)
} else {
    $httpdRaw += "`r`n`r`n$listenBlock`r`n"
}
Set-Content -Path $httpdConf -Value $httpdRaw -Encoding ASCII

# Tune Apache WinNT MPM for high concurrency
$mpmConf = "$XamppDir\apache\conf\extra\httpd-mpm.conf"
if (Test-Path $mpmConf) {
    Backup-ConfigOnce $mpmConf
    $mpmRaw = Get-Content $mpmConf -Raw
    $mpmRaw = [regex]::Replace($mpmRaw, '(?m)^\s*ThreadsPerChild\s+\d+', '    ThreadsPerChild        250')
    $mpmRaw = [regex]::Replace($mpmRaw, '(?m)^\s*MaxConnectionsPerChild\s+\d+', '    MaxConnectionsPerChild   0')
    Set-Content -Path $mpmConf -Value $mpmRaw -Encoding ASCII
}

# Generate self-signed local LAN TLS certificate for HTTPS port
$sslCrtDir = "$XamppDir\apache\conf\ssl.crt"
$sslKeyDir = "$XamppDir\apache\conf\ssl.key"
if (-not (Test-Path $sslCrtDir)) { New-Item -ItemType Directory -Path $sslCrtDir -Force | Out-Null }
if (-not (Test-Path $sslKeyDir)) { New-Item -ItemType Directory -Path $sslKeyDir -Force | Out-Null }

$crtFile = "$sslCrtDir\biotrack.crt"
$keyFile = "$sslKeyDir\biotrack.key"
$opensslExe = "$XamppDir\apache\bin\openssl.exe"
$opensslCnf = "$XamppDir\apache\conf\openssl.cnf"

if (-not (Test-Path $crtFile) -or -not (Test-Path $keyFile)) {
    $sanCfg = "$env:TEMP\biotrack_san.cnf"
    @"
[req]
distinguished_name = req_distinguished_name
x509_extensions = v3_req
prompt = no
[req_distinguished_name]
CN = $LanIp
O = $ClientName
[v3_req]
subjectAltName = @alt_names
[alt_names]
IP.1 = $LanIp
IP.2 = 127.0.0.1
DNS.1 = attendance.local
DNS.2 = localhost
"@ | Set-Content -Path $sanCfg -Encoding ASCII

    if (Test-Path $opensslExe) {
        $prevEapSsl = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            & $opensslExe req -x509 -nodes -days 3650 -newkey rsa:2048 -keyout $keyFile -out $crtFile -config $sanCfg 2>$null
            $sslCode = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $prevEapSsl
        }
        if ($sslCode -ne 0 -or -not (Test-Path $crtFile)) {
            throw "OpenSSL failed to generate SSL certificate (exit code $sslCode)."
        }
        Write-Ok "Generated 10-year LAN SSL certificate ($crtFile) for IP $LanIp."
    }
}

# Write HTTP + HTTPS VirtualHosts
$vhostsConf = "$XamppDir\apache\conf\extra\httpd-vhosts.conf"
Backup-ConfigOnce $vhostsConf
$vhostsRaw = if (Test-Path $vhostsConf) { Get-Content $vhostsConf -Raw } else { "" }

$docRootApache = $HtdocsApp -replace '\\', '/'
$crtApache     = $crtFile -replace '\\', '/'
$keyApache     = $keyFile -replace '\\', '/'

$vhostBlock = @"
# >>> BIOTRACK_LAN_BEGIN
<VirtualHost *:$HttpPort>
    ServerName attendance.local
    ServerAlias localhost $LanIp
    DocumentRoot "$docRootApache"

    ProxyPreserveHost On
    ProxyRequests Off
    ProxyTimeout 600

    ProxyPass        "/ws/"     "ws://127.0.0.1:8000/ws/"
    ProxyPassReverse "/ws/"     "ws://127.0.0.1:8000/ws/"
    ProxyPass        "/api/"    "http://127.0.0.1:8000/api/"
    ProxyPassReverse "/api/"    "http://127.0.0.1:8000/api/"
    ProxyPass        "/iclock/" "http://127.0.0.1:8000/iclock/"
    ProxyPassReverse "/iclock/" "http://127.0.0.1:8000/iclock/"

    <Directory "$docRootApache">
        Options -Indexes +FollowSymLinks
        AllowOverride All
        Require all granted
        FallbackResource /index.html
    </Directory>

    ErrorLog "logs/biotrack-http-error.log"
    CustomLog "logs/biotrack-http-access.log" combined
</VirtualHost>

<VirtualHost *:$HttpsPort>
    ServerName attendance.local
    ServerAlias localhost $LanIp
    DocumentRoot "$docRootApache"

    SSLEngine on
    SSLCertificateFile "$crtApache"
    SSLCertificateKeyFile "$keyApache"

    ProxyPreserveHost On
    ProxyRequests Off
    ProxyTimeout 600

    ProxyPass        "/ws/"     "ws://127.0.0.1:8000/ws/"
    ProxyPassReverse "/ws/"     "ws://127.0.0.1:8000/ws/"
    ProxyPass        "/api/"    "http://127.0.0.1:8000/api/"
    ProxyPassReverse "/api/"    "http://127.0.0.1:8000/api/"
    ProxyPass        "/iclock/" "http://127.0.0.1:8000/iclock/"
    ProxyPassReverse "/iclock/" "http://127.0.0.1:8000/iclock/"

    <Directory "$docRootApache">
        Options -Indexes +FollowSymLinks
        AllowOverride All
        Require all granted
        FallbackResource /index.html
    </Directory>

    ErrorLog "logs/biotrack-https-error.log"
    CustomLog "logs/biotrack-https-access.log" combined
</VirtualHost>
# <<< BIOTRACK_LAN_END
"@

if ($vhostsRaw -match '(?s)# >>> BIOTRACK_LAN_BEGIN.*?# <<< BIOTRACK_LAN_END') {
    $vhostsRaw = [regex]::Replace($vhostsRaw, '(?s)# >>> BIOTRACK_LAN_BEGIN.*?# <<< BIOTRACK_LAN_END', $vhostBlock)
} else {
    $vhostsRaw += "`r`n`r`n$vhostBlock`r`n"
}
Set-Content -Path $vhostsConf -Value $vhostsRaw -Encoding ASCII

# Stop any standalone XAMPP Control Panel httpd.exe and verify Apache config syntax first
Get-Process -Name 'httpd' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
$prevEapHttpd = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
try {
    $syntaxCheck = & "$XamppDir\apache\bin\httpd.exe" -t 2>&1
    $syntaxCode = $LASTEXITCODE
    if ($syntaxCode -ne 0) {
        throw "Apache httpd.conf syntax check failed:`n$($syntaxCheck -join "`n")"
    }

    $apacheSvc = Get-Service -Name 'Apache2.4' -ErrorAction SilentlyContinue
    if (-not $apacheSvc) {
        & "$XamppDir\apache\bin\httpd.exe" -k install -n "Apache2.4" 2>&1 | Out-Null
        sc.exe config Apache2.4 start= auto 2>&1 | Out-Null
    }
} finally {
    $ErrorActionPreference = $prevEapHttpd
}
Restart-Service -Name 'Apache2.4' -Force
Write-Ok "Apache2.4 Windows Service configured and running on HTTP :$HttpPort and HTTPS :$HttpsPort."

# ==============================================================================
# 8. WINDOWS FIREWALL RULES & NIGHTLY AUTOMATED DATABASE BACKUP TASK
# ==============================================================================
Write-Step "8/9  Configuring Windows Firewall & Automated Nightly Backups"

$fwRules = @(
    @{ Name = "BioTrack LAN HTTP ($HttpPort)";    Port = $HttpPort;  Proto = 'TCP' },
    @{ Name = "BioTrack LAN HTTPS ($HttpsPort)";  Port = $HttpsPort; Proto = 'TCP' },
    @{ Name = "ZKTeco Biometric Terminal (4370)"; Port = 4370;       Proto = 'TCP' }
)
foreach ($r in $fwRules) {
    Remove-NetFirewallRule -DisplayName $r.Name -ErrorAction SilentlyContinue
    New-NetFirewallRule -DisplayName $r.Name -Direction Inbound -Action Allow -Protocol $r.Proto -LocalPort $r.Port | Out-Null
}
Write-Ok "Opened Windows Firewall for Ports $HttpPort (HTTP), $HttpsPort (HTTPS), and 4370 (ZKTeco)."

if (-not (Test-Path $BackupDir)) { New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null }
$backupScript = Join-Path $RepoRoot 'scripts\backup_db.py'
$action = New-ScheduledTaskAction -Execute $venvPython -Argument "`"$backupScript`" --out-dir `"$BackupDir`" --keep-days 30" -WorkingDirectory $RepoRoot
$trigger = New-ScheduledTaskTrigger -Daily -At 23:30
Register-ScheduledTask -TaskName 'BioTrackDailyBackup' -Action $action -Trigger $trigger -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
Write-Ok "Scheduled nightly MariaDB backup at 23:30 -> $BackupDir (30-day retention)."

# ==============================================================================
# 9. FINAL VERIFICATION SUMMARY
# ==============================================================================
Write-Step "9/9  Deployment Summary for $ClientName"
Write-Host ""
Write-Host "  Install Directory:       $InstallRoot" -ForegroundColor White
Write-Host "  LAN Web Portal (HTTPS):  https://${LanIp}:${HttpsPort}/" -ForegroundColor Green
Write-Host "  LAN Web Portal (HTTP):   http://${LanIp}:${HttpPort}/" -ForegroundColor Green
Write-Host "  ZKTeco ADMS Push URL:    http://${LanIp}:${HttpPort}/iclock/cdata" -ForegroundColor Cyan
Write-Host "  Default Admin Login:     admin@attendance.local / ChangeMe@123!" -ForegroundColor Yellow
Write-Host "  Nightly DB Backups:      $BackupDir (30-day rotation)" -ForegroundColor White
Write-Host "  Auto-Start Services:     Apache2.4, mysql, BioAttendanceBackend" -ForegroundColor White
Write-Host "  Full Setup Log Saved:    $LogPath" -ForegroundColor Gray
Write-Host ""
} catch {
    Write-Host ""
    Write-Host "======================================================================" -ForegroundColor Red
    Write-Host "  [SETUP ERROR] Failed during: $($script:CurrentStage)" -ForegroundColor Red
    Write-Host "======================================================================" -ForegroundColor Red
    Write-Host "  Message : $($_.Exception.Message)" -ForegroundColor Red
    if ($_.InvocationInfo -and $_.InvocationInfo.Line) {
        Write-Host "  Command : $($_.InvocationInfo.Line.Trim())" -ForegroundColor Yellow
    }
    Write-Host ""
    Write-Host "  Full log saved to: $LogPath" -ForegroundColor Cyan
    Write-Host "  Desktop copy     : $DesktopLogPath" -ForegroundColor Cyan
    Write-Host "  Paste the error above (or BioTrack_Setup_Log.txt) to troubleshoot." -ForegroundColor White
    Write-Host "======================================================================" -ForegroundColor Red
    $script:SetupFailed = $true
} finally {
    try { Stop-Transcript | Out-Null } catch {}
    try {
        if (Test-Path $LogPath) { Copy-Item -Path $LogPath -Destination $DesktopLogPath -Force -ErrorAction SilentlyContinue }
    } catch {}
    if ($script:SetupFailed) {
        Read-Host "Press ENTER to close this window"
        exit 1
    }
}
