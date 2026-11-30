"""Deterministic, zero-dependency release packager for DENYED."""
from __future__ import annotations

import hashlib
import re
import sys
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXED_ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)

APP_MODULES: tuple[str, ...] = (
    'main.py',
    'config.py',
    'voice_state.py',
    'audio/guardian.py',
    'audio/tone_generator.py',
    'audio/wasapi_worker.py',
    'browser/discord_page.py',
    'browser/discord_view.py',
    'hooks/global_input.py',
    'ui/geometry.py',
    'ui/main_window.py',
    'ui/screen_picker_dialog.py',
    'ui/settings_dialog.py',
    'ui/voice_overlay.py',
    'utils/diagnostics.py',
    'utils/icons.py',
    'utils/single_instance.py',
    'utils/win_privileges.py',
)

INSTALL_KIT_EXTRA: tuple[str, ...] = (
    'requirements.txt',
    'VERSION',
    'README.md',
    'LICENSE',
    'CHANGELOG.md',
    'installer.bat',
    'lancer_denyed.bat',
    'lancer_denyed_debug.bat',
    'desinstaller.bat',
    'scripts/install.ps1',
    'scripts/uninstall.ps1',
)

SOURCE_ONLY_EXTRA: tuple[str, ...] = (
    '.gitignore',
    '.gitattributes',
    'scripts/build_release.py',
)

CRITICAL_FILES: tuple[str, ...] = (
    'main.py',
    'requirements.txt',
    'VERSION',
    'README.md',
    'LICENSE',
    'CHANGELOG.md',
    'installer.bat',
    'lancer_denyed.bat',
    'lancer_denyed_debug.bat',
    'desinstaller.bat',
    'scripts/install.ps1',
    'scripts/uninstall.ps1',
)

FORBIDDEN_SEGMENTS = frozenset({
    'data',
    '.venv',
    'venv',
    'env',
    '__pycache__',
    'release',
    '.git',
    '.pytest_cache',
    '.mypy_cache',
    '.ruff_cache',
    '.vscode',
    '.idea',
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = (
    '.log',
    '.bak',
    '.pyc',
    '.pyo',
    '.pyd',
    '.tmp',
)

LOCAL_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r'[A-Za-z]:\\Users\\[^\s"\'`<>|]+', re.IGNORECASE),
    # Allow only the synthetic URL-redaction fixture in tests/test_core.py.
    re.compile(r'[A-Za-z]:/Users/(?!private/)[^\s"\'`<>|]+', re.IGNORECASE),
    re.compile(r'[A-Za-z]:[/\\]DENYED\b', re.IGNORECASE),
)

SEMVER_PATTERN = re.compile(r'^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$')


class ReleaseValidationError(RuntimeError):
    """Raised when a release archive violates privacy, structure, or integrity rules."""


def read_version(project_root: Path = PROJECT_ROOT) -> str:
    version_file = project_root / 'VERSION'
    if not version_file.is_file():
        raise ReleaseValidationError(f'Fichier VERSION introuvable : {version_file}')
    version = version_file.read_text(encoding='utf-8').strip()
    if not SEMVER_PATTERN.fullmatch(version):
        raise ReleaseValidationError(f'Version semantique invalide dans VERSION : {version!r}')
    return version


def is_forbidden_relative_path(rel_posix: str) -> str | None:
    normalized = rel_posix.replace('\\', '/').strip('/')
    lower = normalized.lower()
    parts = [part for part in lower.split('/') if part]
    for part in parts:
        if part in FORBIDDEN_SEGMENTS or part.startswith('_backups'):
            return f'segment interdit "{part}" dans "{rel_posix}"'
        if 'prompt_traycer' in part:
            return f'fichier de prompt interdit "{part}" dans "{rel_posix}"'
        if part in {'thumbs.db', '.ds_store'}:
            return f'fichier systeme interdit "{part}" dans "{rel_posix}"'
    for suffix in FORBIDDEN_SUFFIXES:
        if lower.endswith(suffix):
            return f'extension interdite "{suffix}" dans "{rel_posix}"'
    return None


def scan_text_for_leaks(rel_posix: str, raw_bytes: bytes) -> None:
    try:
        text = raw_bytes.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise ReleaseValidationError(
            f'Fichier non UTF-8 inattendu dans l\'archive ({rel_posix}) : {exc}'
        ) from exc

    for pattern in LOCAL_PATH_PATTERNS:
        match = pattern.search(text)
        if match:
            line_no = text[:match.start()].count('\n') + 1
            raise ReleaseValidationError(
                f'Chemin local personnel detecte dans {rel_posix}:{line_no} -> {match.group(0)!r}'
            )


def collect_install_kit_files(project_root: Path) -> list[str]:
    entries = list(APP_MODULES) + list(INSTALL_KIT_EXTRA)
    return sorted(dict.fromkeys(entries))


def collect_source_complete_files(project_root: Path) -> list[str]:
    entries = list(APP_MODULES) + list(INSTALL_KIT_EXTRA) + list(SOURCE_ONLY_EXTRA)
    tests_dir = project_root / 'tests'
    if not tests_dir.is_dir():
        raise ReleaseValidationError(f'Dossier tests/ introuvable : {tests_dir}')
    test_files = sorted(
        p.relative_to(project_root).as_posix()
        for p in tests_dir.glob('test_*.py')
        if p.is_file()
    )
    if not test_files:
        raise ReleaseValidationError('Aucun fichier tests/test_*.py trouve pour l\'archive source.')
    entries.extend(test_files)
    return sorted(dict.fromkeys(entries))


def _normalize_packaged_bytes(rel_posix: str, data: bytes) -> bytes:
    if rel_posix.lower().endswith(('.bat', '.cmd', '.ps1')):
        # Normalize Windows scripts to CRLF without introducing a BOM on .bat/.cmd.
        text = data.decode('utf-8')
        if rel_posix.lower().endswith(('.bat', '.cmd')):
            text = text.lstrip('\ufeff')
        text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\n', '\r\n')
        return text.encode('utf-8')
    return data


def build_zip_archive(
    project_root: Path,
    zip_path: Path,
    root_folder: str,
    rel_files: list[str],
    extra_required: tuple[str, ...] = (),
) -> Path:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(zip_path, mode='w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for rel_posix in sorted(rel_files):
                reason = is_forbidden_relative_path(rel_posix)
                if reason is not None:
                    raise ReleaseValidationError(f'Refus d\'empaquetage ({reason})')
                src = project_root / Path(rel_posix)
                if not src.is_file():
                    raise ReleaseValidationError(f'Fichier requis manquant sur le disque : {rel_posix}')
                payload = _normalize_packaged_bytes(rel_posix, src.read_bytes())
                info = zipfile.ZipInfo(filename=f'{root_folder}/{rel_posix}', date_time=FIXED_ZIP_TIMESTAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 0
                info.external_attr = 0o644 << 16
                zf.writestr(info, payload)

        validate_zip_archive(zip_path, root_folder, extra_required=extra_required)
    except Exception:
        zip_path.unlink(missing_ok=True)
        raise
    return zip_path


def validate_zip_archive(
    zip_path: Path,
    expected_root: str,
    extra_required: tuple[str, ...] = (),
) -> None:
    if not zip_path.is_file():
        raise ReleaseValidationError(f'Archive introuvable : {zip_path}')

    with zipfile.ZipFile(zip_path, mode='r') as zf:
        corrupted = zf.testzip()
        if corrupted is not None:
            raise ReleaseValidationError(f'Entree ZIP corrompue detectee : {corrupted}')

        names = zf.namelist()
        if not names:
            raise ReleaseValidationError(f'Archive ZIP vide : {zip_path.name}')

        prefix = f'{expected_root}/'
        rel_members: set[str] = set()
        for member in names:
            if not member.startswith(prefix) or member == prefix:
                raise ReleaseValidationError(
                    f'Entree hors dossier racine attendu ({prefix}) : {member}'
                )
            rel_posix = member[len(prefix):]
            reason = is_forbidden_relative_path(rel_posix)
            if reason is not None:
                raise ReleaseValidationError(f'Violation anti-fuite dans {zip_path.name} : {reason}')
            payload = zf.read(member)
            scan_text_for_leaks(rel_posix, payload)
            rel_members.add(rel_posix)

        for required in CRITICAL_FILES + extra_required:
            if required not in rel_members:
                raise ReleaseValidationError(
                    f'Fichier critique manquant dans {zip_path.name} : {required}'
                )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def render_release_notes(
    version: str,
    install_zip_name: str,
    install_sha256: str,
    source_zip_name: str,
    source_sha256: str,
) -> str:
    return f"""# DENYED v{version}

Client desktop Windows léger en **Python 3.11+ / PySide6 / QtWebEngine** encapsulant **Discord Web** avec contrôle vocal matériel WASAPI (**Push-to-Talk**, **Push-to-Mute**, **Micro libre**), raccourcis globaux hors focus, **Deafen** ciblé des sessions du client, sous-processus **gardien audio** indépendant, bips WAV PCM en mémoire, icône Tray et overlay transparent aux clics.

> *Logiciel tiers indépendant, non affilié à Discord Inc. Zéro injection JS/CSS, zéro lecture de token, zéro API privée.*

---

## Prérequis

- **Windows 10 ou Windows 11 (64 bits)**
- **Python 3.11+ (64 bits)** — installable en une commande PowerShell si absent :
  ```powershell
  winget install Python.Python.3.13
  ```
  ou depuis [python.org/downloads/windows](https://www.python.org/downloads/windows/) (*Windows installer 64-bit*, en cochant *Add python.exe to PATH*).

---

## Installation rapide en 3 étapes (Utilisateurs)

1. Téléchargez **`{install_zip_name}`** ci-dessous et extrayez-le dans un dossier utilisateur accessible en écriture (par ex. `Documents\\DENYED` ou `%LOCALAPPDATA%\\DENYED` — **évitez `C:\\Program Files`**).
2. Double-cliquez sur **`installer.bat`** (crée `.venv`, installe les dépendances figées, vérifie `PySide6` et propose les raccourcis Bureau / Menu Démarrer).
3. Lancez **`lancer_denyed.bat`** (ou le raccourci **DENYED**) pour démarrer sans fenêtre console noire.

*(Pour mettre à jour une installation existante, conservez simplement votre dossier local `data\\` à côté de `main.py` — ne partagez jamais `data\\` car il contient votre session Discord.)*

---

## Quelle archive `.zip` choisir ?

| Archive | Public visé | Contenu |
| :--- | :--- | :--- |
| **`{install_zip_name}`** | **Utilisateurs (Recommandé)** | Dossier `DENYED-v{version}/` contenant l'application complète, les lanceurs `.bat`, les scripts PowerShell d'installation/désinstallation et la documentation. |
| **`{source_zip_name}`** | **Développeurs / Audit** | Dossier `DENYED-v{version}-source/` contenant l'intégralité du kit utilisateur **plus** la suite de tests hors-ligne (`tests/`), le script de packaging (`scripts/build_release.py`), `.gitignore` et `.gitattributes`. |

---

## Empreintes SHA-256 (`SHA256SUMS.txt`)

```text
{install_sha256}  {install_zip_name}
{source_sha256}  {source_zip_name}
```

Vérification dans PowerShell :

```powershell
Get-FileHash .\\{install_zip_name} -Algorithm SHA256
```
"""


def build_release(
    project_root: Path = PROJECT_ROOT,
    output_dir: Path | None = None,
) -> dict[str, Path]:
    project_root = project_root.resolve()
    target_dir = (output_dir or (project_root / 'release')).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    version = read_version(project_root)

    install_root = f'DENYED-v{version}'
    install_zip = target_dir / f'DENYED-v{version}-windows-install-kit.zip'
    install_files = collect_install_kit_files(project_root)
    build_zip_archive(project_root, install_zip, install_root, install_files)

    source_root = f'DENYED-v{version}-source'
    source_zip = target_dir / f'DENYED-v{version}-source-complete.zip'
    source_files = collect_source_complete_files(project_root)
    build_zip_archive(
        project_root,
        source_zip,
        source_root,
        source_files,
        extra_required=('.gitignore', '.gitattributes', 'scripts/build_release.py', 'tests/test_core.py'),
    )

    install_hash = sha256_file(install_zip)
    source_hash = sha256_file(source_zip)

    checksums_path = target_dir / 'SHA256SUMS.txt'
    checksums_content = (
        f'{install_hash}  {install_zip.name}\n'
        f'{source_hash}  {source_zip.name}\n'
    )
    checksums_path.write_text(checksums_content, encoding='utf-8', newline='\n')

    notes_path = target_dir / 'RELEASE_NOTES.md'
    notes_content = render_release_notes(
        version=version,
        install_zip_name=install_zip.name,
        install_sha256=install_hash,
        source_zip_name=source_zip.name,
        source_sha256=source_hash,
    )
    notes_path.write_text(notes_content, encoding='utf-8', newline='\n')

    return {
        'install_zip': install_zip,
        'source_zip': source_zip,
        'checksums': checksums_path,
        'release_notes': notes_path,
    }


def main() -> int:
    artifacts = build_release()
    for label, path in artifacts.items():
        print(f'{label}: {path} ({path.stat().st_size} octets)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
