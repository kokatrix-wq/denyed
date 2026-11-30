from __future__ import annotations

import math
import platform
import re
from pathlib import Path

import PySide6

# Only the built-in category is exported. The source, line and any arbitrary
# text elsewhere in a record have no role in a user-shareable diagnostic.
_CATEGORY = re.compile(
    rb'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} (INFO|WARNING|ERROR) JS category='
    rb'(resize_observer|rive_view_model|render_window|password_login_promise|'
    rb'unclassified_message_not_recorded) source=\S.{0,255} line=\d{1,10}$'
)


def diagnostic_report(mode: str, metrics: dict, log_path: Path) -> str:
    def number(key: str) -> float:
        value = metrics.get(key)
        return value if type(value) in (int, float) and 0 <= value <= 1e12 and math.isfinite(value) else 0

    guardian = metrics.get('guardian')
    error = metrics.get('last_error')
    lines = [
        'DENYED — Diagnostic',
        f'Python {platform.python_version()} · PySide6 {PySide6.__version__} · {platform.system()} {platform.release()}',
        f"Mode vocal : {mode if mode in ('ptt', 'ptm', 'open') else 'inconnu'}",
        f"Gardien : {guardian if guardian in ('starting', 'ready', 'failed', 'stopped') else 'inconnu'}",
        f"Erreur audio : {error if error in ('none', 'microphone', 'guardian', 'sessions', 'enumeration') else 'inconnue'}",
        f"Reconnexions micro : {int(number('reconnects'))}",
        f"Latence moyenne / maximale : {number('latency_mean_ms'):.2f} / {number('latency_max_ms'):.2f} ms",
        'Journal récent (catégories uniquement)',
    ]
    records = []
    try:
        with Path(log_path).open('rb') as stream:
            stream.seek(0, 2)
            start = max(0, stream.tell() - 32768)
            stream.seek(start)
            if start:
                stream.readline(32768)
            for raw in stream.read(32768).splitlines():
                match = _CATEGORY.fullmatch(raw)
                if match:
                    records.append(' '.join(part.decode('ascii') for part in match.groups()))
    except OSError:
        pass
    return '\n'.join(lines + (records[-12:] or ['Aucun diagnostic classé disponible.']))
