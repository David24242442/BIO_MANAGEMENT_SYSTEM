@echo off
REM ============================================================================
REM Installs the Biometric Attendance FastAPI + ZKTeco Sync Engine as an
REM auto-starting Windows Service using NSSM (Non-Sucking Service Manager).
REM Run as Administrator on the XAMPP Windows host PC.
REM ============================================================================

SET SERVICE_NAME=BioAttendanceBackend
SET APP_DIR=%~dp0..\..\backend
SET PYTHON_EXE=%APP_DIR%\.venv\Scripts\python.exe

IF NOT EXIST "%PYTHON_EXE%" (
    echo [ERROR] Virtual environment not found at %PYTHON_EXE%
    echo Run: cd backend ^&^& python -m venv .venv ^&^& .venv\Scripts\pip install -e .
    exit /b 1
)

where nssm >nul 2>nul
IF %ERRORLEVEL% NEQ 0 (
    echo [ERROR] nssm.exe not found on PATH. Download NSSM and place nssm.exe in C:\Windows\System32
    exit /b 1
)

echo Registering %SERVICE_NAME% Windows Service...
nssm install %SERVICE_NAME% "%PYTHON_EXE%" "-m uvicorn app.main:app --host 127.0.0.1 --port 8000"
nssm set %SERVICE_NAME% AppDirectory "%APP_DIR%"
nssm set %SERVICE_NAME% Description "Biometric Attendance API & ZKTeco Port 4370 Sync Daemon"
nssm set %SERVICE_NAME% Start SERVICE_AUTO_START
nssm set %SERVICE_NAME% AppStdout "%APP_DIR%\logs\service-out.log"
nssm set %SERVICE_NAME% AppStderr "%APP_DIR%\logs\service-err.log"
nssm set %SERVICE_NAME% AppRotateFiles 1
nssm set %SERVICE_NAME% AppRotateBytes 10485760

nssm start %SERVICE_NAME%
echo [OK] %SERVICE_NAME% installed and started on 127.0.0.1:8000 (proxied via XAMPP Apache httpd).
