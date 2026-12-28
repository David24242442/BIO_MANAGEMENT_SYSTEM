@echo off
title BioTrack LAN — Developer Client Release Packager
REM ============================================================================
REM Run this on YOUR Developer PC to generate a locked, compiled-only ZIP
REM for a client company (minified Vue 3 dist + compiled Python .pyc bytecode).
REM Clients NEVER receive your source code!
REM ============================================================================

set /p CLIENT_SLUG=Enter Client Slug (e.g. acme-ghana): 
if "%CLIENT_SLUG%"=="" set CLIENT_SLUG=standard-client

python "%~dp0scripts\build_client_release.py" --client "%CLIENT_SLUG%"
echo.
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Release packaging failed. Ensure Python 3.12+ and Node.js 20+ are installed on this developer PC.
) else (
    echo [OK] Copy releases\%CLIENT_SLUG%-release.zip to the client PC, unzip it,
    echo      and right-click SETUP_CLIENT_SERVER.bat -^> Run as administrator.
)
pause
