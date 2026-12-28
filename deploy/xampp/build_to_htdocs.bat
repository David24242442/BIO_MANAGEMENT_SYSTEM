@echo off
REM ============================================================================
REM Builds the Vue 3 LAN Web Portal and deploys static assets + .htaccess into
REM C:\xampp\htdocs\bio-attendance\dist for XAMPP Apache httpd VirtualHost.
REM ============================================================================

SET ROOT_DIR=%~dp0..\..
SET FRONTEND_DIR=%ROOT_DIR%\frontend
SET TARGET_HTDOCS=C:\xampp\htdocs\bio-attendance\dist

pushd "%FRONTEND_DIR%"
echo [1/3] Installing Vue 3 / Vite dependencies...
call npm install
IF %ERRORLEVEL% NEQ 0 (
    echo [ERROR] npm install failed. Ensure Node.js 20+ is installed.
    popd
    exit /b 1
)

echo [2/3] Building offline-bundled production SPA...
call npm run build
IF %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Vue 3 build failed.
    popd
    exit /b 1
)
popd

echo [3/3] Deploying bundle to %TARGET_HTDOCS% ...
if not exist "%TARGET_HTDOCS%" mkdir "%TARGET_HTDOCS%"
xcopy /E /Y /I "%FRONTEND_DIR%\dist\*" "%TARGET_HTDOCS%\" >nul
copy /Y "%~dp0.htaccess" "%TARGET_HTDOCS%\.htaccess" >nul

echo [OK] Deployed Vue 3 SPA to %TARGET_HTDOCS%. Restart Apache in XAMPP Control Panel if vhost was just added.
