@echo off
setlocal
chcp 65001 >nul
title DENYED - Desinstallation

if not exist "%~dp0scripts\uninstall.ps1" (
    echo [ERREUR] Le fichier scripts\uninstall.ps1 est introuvable.
    echo.
    pause
    exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\uninstall.ps1"
set "UNINSTALL_EXIT=%ERRORLEVEL%"

echo.
pause
exit /b %UNINSTALL_EXIT%
