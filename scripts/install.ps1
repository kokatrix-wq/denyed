[CmdletBinding()]
param(
    [switch]$NonInteractive
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$ProjectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$RequirementsFile = Join-Path $ProjectRoot 'requirements.txt'
$MainScript = Join-Path $ProjectRoot 'main.py'
$VenvDir = Join-Path $ProjectRoot '.venv'

function Write-Section([string]$Title) {
    Write-Host ''
    Write-Host ('=' * 64) -ForegroundColor Cyan
    Write-Host "  $Title" -ForegroundColor Cyan
    Write-Host ('=' * 64) -ForegroundColor Cyan
}

function Ask-YesNo([string]$Question, [bool]$DefaultYes = $true) {
    if ($NonInteractive) {
        return $DefaultYes
    }
    $hint = if ($DefaultYes) { '[O/n]' } else { '[o/N]' }
    while ($true) {
        $reply = Read-Host "$Question $hint"
        if ([string]::IsNullOrWhiteSpace($reply)) {
            return $DefaultYes
        }
        switch -Regex ($reply.Trim().ToLowerInvariant()) {
            '^(o|oui|y|yes)$' { return $true }
            '^(n|non|no)$'    { return $false }
            default { Write-Host 'Repondez par O (oui) ou N (non).' -ForegroundColor Yellow }
        }
    }
}

function Test-ProtectedPath([string]$TargetPath) {
    $normalized = $TargetPath.TrimEnd('\') + '\'
    $protectedRoots = @()
    foreach ($candidate in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:windir)) {
        if (-not [string]::IsNullOrWhiteSpace($candidate)) {
            $protectedRoots += ([System.IO.Path]::GetFullPath($candidate).TrimEnd('\') + '\')
        }
    }
    foreach ($root in $protectedRoots) {
        if ($normalized.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
    }
    return $false
}

function Test-DirectoryWritable([string]$TargetPath) {
    $probe = Join-Path $TargetPath ('.denyed_write_check_' + [Guid]::NewGuid().ToString('N') + '.tmp')
    try {
        [System.IO.File]::WriteAllText($probe, 'ok', [System.Text.Encoding]::ASCII)
        Remove-Item -LiteralPath $probe -Force -ErrorAction SilentlyContinue
        return $true
    } catch {
        Remove-Item -LiteralPath $probe -Force -ErrorAction SilentlyContinue
        return $false
    }
}

function Test-PythonCandidate([string]$Command, [string[]]$PrefixArgs) {
    $probeCode = 'import json, struct, sys, venv; print(json.dumps({"major": sys.version_info[0], "minor": sys.version_info[1], "version": sys.version.split()[0], "bits": struct.calcsize("P") * 8, "ok64": struct.calcsize("P") == 8, "exe": sys.executable}))'
    try {
        $allArgs = @()
        if ($PrefixArgs) {
            $allArgs += $PrefixArgs
        }
        $allArgs += @('-c', $probeCode)
        $output = & $Command @allArgs 2>$null
        if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace("$output")) {
            return $null
        }
        $line = ($output | Select-Object -Last 1).ToString().Trim()
        $info = $line | ConvertFrom-Json
        $versionOk = ($info.major -gt 3) -or ($info.major -eq 3 -and $info.minor -ge 11)
        if ($versionOk -and $info.ok64 -and $info.bits -eq 64) {
            return [PSCustomObject]@{
                Command    = $Command
                PrefixArgs = $PrefixArgs
                Version    = [string]$info.version
                Bits       = [int]$info.bits
                Executable = [string]$info.exe
            }
        }
    } catch {
        return $null
    }
    return $null
}

function Find-CompatiblePython {
    $candidates = @(
        @{ Cmd = 'py';     Args = @('-3.13') },
        @{ Cmd = 'py';     Args = @('-3.12') },
        @{ Cmd = 'py';     Args = @('-3.11') },
        @{ Cmd = 'py';     Args = @('-3')    },
        @{ Cmd = 'python'; Args = @()        }
    )

    foreach ($entry in $candidates) {
        $cmdObj = Get-Command $entry.Cmd -ErrorAction SilentlyContinue
        if ($null -ne $cmdObj) {
            $found = Test-PythonCandidate -Command $entry.Cmd -PrefixArgs $entry.Args
            if ($null -ne $found) {
                return $found
            }
        }
    }

    if (-not [string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
        foreach ($ver in @('Python313', 'Python312', 'Python311')) {
            $localPy = Join-Path $env:LOCALAPPDATA "Programs\Python\$ver\python.exe"
            if (Test-Path -LiteralPath $localPy) {
                $found = Test-PythonCandidate -Command $localPy -PrefixArgs @()
                if ($null -ne $found) {
                    return $found
                }
            }
        }
    }
    return $null
}

function New-DenyedShortcut([string]$ShortcutPath, [string]$PythonwPath, [string]$ScriptPath, [string]$WorkingDir) {
    $parentDir = Split-Path -Path $ShortcutPath -Parent
    if (-not (Test-Path -LiteralPath $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($ShortcutPath)
    $shortcut.TargetPath = $PythonwPath
    $shortcut.Arguments = '"' + $ScriptPath + '"'
    $shortcut.WorkingDirectory = $WorkingDir
    $shortcut.WindowStyle = 1
    $shortcut.Description = 'DENYED - Client desktop Discord Web avec PTT materiel'
    $shortcut.Save()
}

Write-Section 'Installation / Mise a jour de DENYED'
Write-Host "Dossier cible : $ProjectRoot"

# 1. Verification Windows 64 bits
if (-not [Environment]::Is64BitOperatingSystem) {
    Write-Host ''
    Write-Host '[ERREUR] DENYED requiert Windows 10 ou Windows 11 en 64 bits.' -ForegroundColor Red
    exit 1
}
Write-Host '[OK] Systeme Windows 64 bits detecte.' -ForegroundColor Green

# Verification des fichiers essentiels du kit
if (-not (Test-Path -LiteralPath $MainScript) -or -not (Test-Path -LiteralPath $RequirementsFile)) {
    Write-Host ''
    Write-Host '[ERREUR] Fichiers du projet incomplets (main.py ou requirements.txt manquant).' -ForegroundColor Red
    Write-Host 'Assurez-vous d''avoir extrait integralement l''archive ZIP dans un dossier.' -ForegroundColor Yellow
    exit 1
}

# 2. Verification des droits d'ecriture dans le dossier d'installation
if ((Test-ProtectedPath -TargetPath $ProjectRoot) -or -not (Test-DirectoryWritable -TargetPath $ProjectRoot)) {
    Write-Host ''
    Write-Host '[ERREUR] Ce dossier est protege ou inaccessible en ecriture sans droits administrateur :' -ForegroundColor Red
    Write-Host "  $ProjectRoot" -ForegroundColor Yellow
    Write-Host ''
    Write-Host 'DENYED enregistre son dossier local "data\" (configuration, session Discord, journaux)'
    Write-Host 'directement a cote de "main.py" et fonctionne sans elevation administrateur.'
    Write-Host ''
    Write-Host 'Solution recommandee :' -ForegroundColor Cyan
    Write-Host '  Deplacez le dossier DENYED vers un emplacement utilisateur tel que :'
    Write-Host '    - Documents\DENYED'
    Write-Host '    - %LOCALAPPDATA%\DENYED'
    Write-Host '  puis relancez installer.bat.'
    exit 1
}
Write-Host '[OK] Dossier d''installation accessible en ecriture.' -ForegroundColor Green

# 3. Detection de Python 3.11+ 64 bits
$pythonInfo = Find-CompatiblePython
if ($null -eq $pythonInfo) {
    Write-Host ''
    Write-Host '[ERREUR] Python 3.11+ (64 bits) est introuvable sur cet ordinateur.' -ForegroundColor Red
    Write-Host ''
    Write-Host 'Pour installer Python 3.13 (64 bits) :' -ForegroundColor Cyan
    Write-Host '  Option A (recommandee via Windows Package Manager) :'
    Write-Host '    Ouvrez PowerShell et executez :'
    Write-Host '    winget install Python.Python.3.13' -ForegroundColor White
    Write-Host ''
    Write-Host '  Option B (installateur officiel Windows 64-bit) :'
    Write-Host '    Telechargez "Windows installer (64-bit)" sur :'
    Write-Host '    https://www.python.org/downloads/windows/' -ForegroundColor White
    Write-Host '    (Cochez "Add python.exe to PATH" lors de l''installation.)'
    Write-Host ''
    Write-Host 'Une fois Python installe, relancez simplement installer.bat.'
    exit 1
}
Write-Host "[OK] Python $($pythonInfo.Version) ($($pythonInfo.Bits)-bit) detecte : $($pythonInfo.Executable)" -ForegroundColor Green

# 4. Creation ou reutilisation de .venv (sans jamais toucher a data/)
$venvPython = Join-Path $VenvDir 'Scripts\python.exe'
$venvPythonw = Join-Path $VenvDir 'Scripts\pythonw.exe'
$needCreateVenv = $true

if (Test-Path -LiteralPath $VenvDir) {
    $existingVenvInfo = if (Test-Path -LiteralPath $venvPython) {
        Test-PythonCandidate -Command $venvPython -PrefixArgs @()
    } else {
        $null
    }

    if ($null -ne $existingVenvInfo) {
        Write-Host ''
        Write-Host "Un environnement virtuel .venv valide (Python $($existingVenvInfo.Version)) existe deja." -ForegroundColor Cyan
        Write-Host 'Note : vos donnees locales dans "data\" ne seront jamais modifiees.'
        $rebuild = Ask-YesNo -Question 'Voulez-vous reconstruire .venv a neuf ? (Non = reutiliser et mettre a jour)' -DefaultYes $false
        if ($rebuild) {
            Write-Host 'Suppression de l''ancien dossier .venv...'
            try {
                Remove-Item -LiteralPath $VenvDir -Recurse -Force
            } catch {
                Write-Host '[ERREUR] Impossible de supprimer .venv. Fermez DENYED (Quitter proprement dans le Tray) puis reessayez.' -ForegroundColor Red
                exit 1
            }
        } else {
            $needCreateVenv = $false
            Write-Host '[OK] Reutilisation de l''environnement .venv existant.' -ForegroundColor Green
        }
    } else {
        Write-Host 'Environnement .venv existant incomplet ou obsolete : reconstruction propre...' -ForegroundColor Yellow
        try {
            Remove-Item -LiteralPath $VenvDir -Recurse -Force
        } catch {
            Write-Host '[ERREUR] Impossible de nettoyer .venv. Fermez DENYED puis relancez installer.bat.' -ForegroundColor Red
            exit 1
        }
    }
}

if ($needCreateVenv) {
    Write-Host ''
    Write-Host 'Creation de l''environnement virtuel local (.venv)...' -ForegroundColor Cyan
    $venvArgs = @()
    if ($pythonInfo.PrefixArgs) {
        $venvArgs += $pythonInfo.PrefixArgs
    }
    $venvArgs += @('-m', 'venv', $VenvDir)
    & $pythonInfo.Command @venvArgs
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $venvPython) -or -not (Test-Path -LiteralPath $venvPythonw)) {
        Write-Host '[ERREUR] La creation de .venv a echoue.' -ForegroundColor Red
        exit 1
    }
    Write-Host '[OK] Environnement .venv cree.' -ForegroundColor Green
}

# 5. Installation des dependances epinglees
Write-Host ''
Write-Host 'Installation des dependances depuis requirements.txt (cela peut prendre 1 a 2 minutes)...' -ForegroundColor Cyan
& $venvPython -m pip install --disable-pip-version-check -r $RequirementsFile
if ($LASTEXITCODE -ne 0) {
    Write-Host '[ERREUR] L''installation des dependances pip a echoue. Verifiez votre connexion Internet.' -ForegroundColor Red
    exit 1
}
Write-Host '[OK] Dependances installees avec succes.' -ForegroundColor Green

# 6. Controle de sante rapide (compileall + import PySide6)
Write-Host ''
Write-Host 'Controle de sante de l''installation...' -ForegroundColor Cyan
& $venvPython -m compileall -q -x '([\\/](\.venv|venv|env|data|release|\.git)[\\/])' $ProjectRoot
if ($LASTEXITCODE -ne 0) {
    Write-Host '[ERREUR] Echec de la verification syntaxique Python (compileall).' -ForegroundColor Red
    exit 1
}

& $venvPython -c "import PySide6, PySide6.QtWebEngineWidgets, pycaw, comtypes, psutil, pynput; print('[OK] PySide6 ' + PySide6.__version__ + ' + modules audio/hooks operationnels.')"
if ($LASTEXITCODE -ne 0) {
    Write-Host '[ERREUR] Echec du chargement de PySide6 ou d''une dependance requise.' -ForegroundColor Red
    exit 1
}

# 7. Raccourcis optionnels (Bureau et Menu Demarrer) sans fenetre console
Write-Host ''
if (-not $NonInteractive) {
    $desktopDir = [Environment]::GetFolderPath('Desktop')
    if (-not [string]::IsNullOrWhiteSpace($desktopDir)) {
        if (Ask-YesNo -Question 'Creer un raccourci DENYED sur le Bureau ?' -DefaultYes $true) {
            $desktopLnk = Join-Path $desktopDir 'DENYED.lnk'
            New-DenyedShortcut -ShortcutPath $desktopLnk -PythonwPath $venvPythonw -ScriptPath $MainScript -WorkingDir $ProjectRoot
            Write-Host "[OK] Raccourci Bureau cree : $desktopLnk" -ForegroundColor Green
        }
    }

    if (-not [string]::IsNullOrWhiteSpace($env:APPDATA)) {
        $startMenuLnk = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\DENYED.lnk'
        if (Ask-YesNo -Question 'Creer un raccourci DENYED dans le Menu Demarrer ?' -DefaultYes $true) {
            New-DenyedShortcut -ShortcutPath $startMenuLnk -PythonwPath $venvPythonw -ScriptPath $MainScript -WorkingDir $ProjectRoot
            Write-Host "[OK] Raccourci Menu Demarrer cree : $startMenuLnk" -ForegroundColor Green
        }
    }
}

Write-Section 'Installation de DENYED terminee !'
Write-Host 'Pour demarrer DENYED :' -ForegroundColor Green
Write-Host '  - Double-cliquez sur "lancer_denyed.bat" (ou sur le raccourci DENYED)'
Write-Host '  - En cas de diagnostic : utilisez "lancer_denyed_debug.bat"'
Write-Host '  - Vos donnees locales seront stockees dans "data\" a cote de main.py (ne jamais partager "data\").'
exit 0
