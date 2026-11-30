@echo off
setlocal
chcp 65001 >nul
title DENYED - Mode Diagnostic ^(Console^)

if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [ERREUR] L'environnement Python local ^(.venv^) est introuvable.
    echo.
    echo Veuillez d'abord double-cliquer sur "installer.bat" pour installer DENYED.
    echo.
    pause
    exit /b 1
)

if not exist "%~dp0main.py" (
    echo [ERREUR] Le fichier main.py est introuvable a cote de ce lanceur.
    echo.
    pause
    exit /b 1
)

echo ============================================================
echo   DENYED - Lancement en mode diagnostic ^(console visible^)
echo   Attention : la console Qt peut afficher des messages web
echo   non filtres. Verifiez son contenu avant toute capture.
echo ============================================================
echo.

pushd "%~dp0"
"%~dp0.venv\Scripts\python.exe" "%~dp0main.py"
set "DENYED_EXIT=%ERRORLEVEL%"
popd

echo.
echo DENYED s'est arrete avec le code de sortie %DENYED_EXIT%.
echo Journal applicatif assaini : "%~dp0data\app.log"
echo.
pause
exit /b %DENYED_EXIT%
