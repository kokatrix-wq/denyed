[CmdletBinding()]
param(
    [switch]$NonInteractive
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$ProjectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$VenvDir = Join-Path $ProjectRoot '.venv'
$DataDir = Join-Path $ProjectRoot 'data'

function Ask-YesNo([string]$Question, [bool]$DefaultYes = $false) {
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

Write-Host ''
Write-Host '================================================================' -ForegroundColor Cyan
Write-Host '  Desinstallation de DENYED' -ForegroundColor Cyan
Write-Host '================================================================' -ForegroundColor Cyan
Write-Host "Dossier : $ProjectRoot"
Write-Host ''
Write-Host 'Assurez-vous que DENYED est ferme ("Quitter proprement" dans l''icone du Tray)' -ForegroundColor Yellow
Write-Host 'avant de poursuivre la desinstallation.'
Write-Host ''

if (-not (Ask-YesNo -Question 'Supprimer les raccourcis DENYED et l''environnement Python local (.venv) ?' -DefaultYes $true)) {
    Write-Host 'Desinstallation annulee. Aucune modification n''a ete effectuee.'
    exit 0
}

# 1. Suppression des raccourcis Bureau et Menu Demarrer
$shortcuts = @()
$desktopDir = [Environment]::GetFolderPath('Desktop')
if (-not [string]::IsNullOrWhiteSpace($desktopDir)) {
    $shortcuts += (Join-Path $desktopDir 'DENYED.lnk')
}
if (-not [string]::IsNullOrWhiteSpace($env:APPDATA)) {
    $shortcuts += (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\DENYED.lnk')
}

foreach ($lnk in $shortcuts) {
    if (Test-Path -LiteralPath $lnk) {
        Remove-Item -LiteralPath $lnk -Force
        Write-Host "[OK] Raccourci supprime : $lnk" -ForegroundColor Green
    }
}

# 2. Suppression de .venv
if (Test-Path -LiteralPath $VenvDir) {
    Write-Host 'Suppression de l''environnement virtuel (.venv)...'
    try {
        Remove-Item -LiteralPath $VenvDir -Recurse -Force
        Write-Host '[OK] Dossier .venv supprime.' -ForegroundColor Green
    } catch {
        Write-Host '[ERREUR] Impossible de supprimer integralement .venv (processus encore actif ?).' -ForegroundColor Red
        Write-Host 'Quittez DENYED depuis la zone de notification (Tray -> Quitter proprement) puis relancez desinstaller.bat.' -ForegroundColor Yellow
        exit 1
    }
} else {
    Write-Host '[INFO] Aucun dossier .venv a supprimer.'
}

# 3. Protection explicite et stricte du dossier data/
if (Test-Path -LiteralPath $DataDir) {
    Write-Host ''
    Write-Host '----------------------------------------------------------------' -ForegroundColor Yellow
    Write-Host '  PROTECTION DES DONNEES PERSONNELLES (dossier data\)' -ForegroundColor Yellow
    Write-Host '----------------------------------------------------------------' -ForegroundColor Yellow
    Write-Host 'Le dossier "data\" est CONSERVE par defaut.'
    Write-Host 'Il contient :'
    Write-Host '  - vos reglages et raccourcis personnels (config.json) ;'
    Write-Host '  - votre profil web et votre session Discord locale (web_profile\) ;'
    Write-Host '  - les journaux applicatifs (app.log).'
    Write-Host ''

    if (-not $NonInteractive) {
        $confirmData = Read-Host 'Pour supprimer DEFINITIVEMENT "data\", tapez exactement SUPPRIMER (Entree = conserver data\)'
        if ($confirmData -ceq 'SUPPRIMER') {
            try {
                Remove-Item -LiteralPath $DataDir -Recurse -Force
                Write-Host '[OK] Dossier data\ supprime definitivement.' -ForegroundColor Green
            } catch {
                Write-Host '[ERREUR] Impossible de supprimer data\ (fichiers verrouilles par un processus).' -ForegroundColor Red
                exit 1
            }
        } else {
            Write-Host '[OK] Dossier data\ conserve intact.' -ForegroundColor Green
        }
    } else {
        Write-Host '[OK] Mode non interactif : dossier data\ conserve intact.' -ForegroundColor Green
    }
}

Write-Host ''
Write-Host '[OK] Desinstallation terminee. Vous pouvez supprimer le dossier du programme si vous ne souhaitez plus le conserver.' -ForegroundColor Green
exit 0
