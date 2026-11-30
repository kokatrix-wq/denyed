@echo off
setlocal
chcp 65001 >nul

if not exist "%~dp0.venv\Scripts\pythonw.exe" (
    title DENYED - Installation requise
    echo [ERREUR] L'environnement Python local ^(.venv^) est introuvable.
    echo.
    echo Veuillez d'abord double-cliquer sur "installer.bat" pour installer DENYED.
    echo.
    pause
    exit /b 1
)

if not exist "%~dp0main.py" (
    title DENYED - Fichier manquant
    echo [ERREUR] Le fichier main.py est introuvable a cote de ce lanceur.
    echo.
    pause
    exit /b 1
)

start "" /D "%~dp0" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0main.py"
exit /b 0
