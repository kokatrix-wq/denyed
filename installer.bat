@echo off
setlocal
chcp 65001 >nul
title DENYED - Installation

if not exist "%~dp0scripts\install.ps1" (
    echo [ERREUR] Le fichier scripts\install.ps1 est introuvable.
    echo Assurez-vous d'avoir extrait toute l'archive ZIP avant de lancer installer.bat.
    echo.
    pause
    exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1"
set "INSTALL_EXIT=%ERRORLEVEL%"

echo.
if "%INSTALL_EXIT%"=="0" (
    echo [OK] Assistant d'installation termine avec succes.
) else (
    echo [ATTENTION] L'installation s'est interrompue ^(code %INSTALL_EXIT%^).
)
echo.
pause
exit /b %INSTALL_EXIT%
