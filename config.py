from __future__ import annotations

import json
import os
import shutil
import tempfile
import logging
import math
from dataclasses import asdict, dataclass, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
TRUSTED_HOSTS = {'discord.com', 'ptb.discord.com', 'canary.discord.com'}


@dataclass(slots=True)
class Config:
    microphone: str = 'default'
    mode: str = 'ptt'
    ptt_key: str = 'key:v'
    mute_key: str = 'key:f9'
    deafen_key: str = 'key:f10'
    release_delay: int = 200
    enable_tones: bool = True
    tone_volume: float = 0.25
    enable_overlay: bool = False
    overlay_opacity: float = 0.85
    overlay_auto_hide: bool = True
    overlay_compact: bool = False
    tone_open: bool = True
    tone_close: bool = True
    tone_mute: bool = False
    tone_deafen: bool = False
    tone_error: bool = False
    overlay_x: int = 40
    overlay_y: int = 40
    minimize_to_tray: bool = True
    show_status_bar: bool = True
    enable_notifications: bool = True
    hardware_acceleration: bool = True
    discord_host: str = 'discord.com'
    window_x: int = 100
    window_y: int = 100
    window_width: int = 1200
    window_height: int = 800
    maximized: bool = False

    def validate(self) -> None:
        defaults = Config()
        for field in fields(self):
            value, default = getattr(self, field.name), getattr(defaults, field.name)
            if type(value) is not type(default):
                if isinstance(default, float) and type(value) in (int, float):
                    # Clamp before conversion so arbitrarily large JSON integers fit.
                    setattr(self, field.name, float(max(0, min(1, value))) if type(value) is int else value)
                else:
                    setattr(self, field.name, default)
        if self.mode not in {'ptt', 'ptm', 'open'}:
            self.mode = 'ptt'
        if self.discord_host not in TRUSTED_HOSTS:
            self.discord_host = 'discord.com'
        self.release_delay = max(0, min(1000, self.release_delay))
        for name in ("tone_volume", "overlay_opacity"):
            if not math.isfinite(getattr(self, name)):
                setattr(self, name, getattr(defaults, name))
        for name in ("window_x", "window_y", "overlay_x", "overlay_y"):
            setattr(self, name, max(-100000, min(100000, getattr(self, name))))
        self.tone_volume = max(0.0, min(1.0, self.tone_volume))
        self.overlay_opacity = max(0.2, min(1.0, self.overlay_opacity))
        self.window_width = max(640, min(7680, self.window_width))
        self.window_height = max(480, min(4320, self.window_height))
        for name in ('ptt_key', 'mute_key', 'deafen_key'):
            value = getattr(self, name)
            if value and not value.startswith(('key:', 'mouse:')):
                setattr(self, name, '')

    @classmethod
    def load(cls, path: Path = DATA / 'config.json') -> Config:
        try:
            values = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(values, dict):
                raise ValueError("Expected object")
            names = {field.name for field in fields(cls)}
            config = cls(**{k: v for k, v in values.items() if k in names})
            config.validate()
            return config
        except ValueError:
            try:
                shutil.copyfile(path, path.with_suffix(path.suffix + ".bak"))
            except OSError:
                logging.warning("Configuration backup unavailable")
            return cls()
        except OSError:
            return cls()

    def save(self, path: Path = DATA / 'config.json') -> None:
        self.validate()
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
        try:
            with temporary.open('w', encoding='utf-8') as stream:
                json.dump(asdict(self), stream, indent=2, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
