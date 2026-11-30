from __future__ import annotations

import ctypes
import platform


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def system_info() -> str:
    status = 'Administrateur' if is_admin() else 'Utilisateur standard'
    return f'{platform.system()} {platform.release()} · Python {platform.python_version()} · {status}\nLes hooks peuvent être bloqués par UIPI dans un jeu élevé, ou par son anti-triche. Privilégiez un jeu sans élévation. Aucun hook ne garantit le fonctionnement dans tous les jeux.'
