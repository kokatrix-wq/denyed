from __future__ import annotations

import threading
from typing import Callable

from voice_state import VoiceState  # Compatibility for existing callers.


def normalize_input(value, mouse: bool = False) -> str:
    if mouse:
        return 'mouse:' + str(getattr(value, 'name', value)).removeprefix('Button.')
    name = getattr(value, 'name', None)
    if name:
        return 'key:' + name
    vk = getattr(value, 'vk', None)
    if vk is not None and 65 <= vk <= 90:
        return 'key:' + chr(vk).lower()
    char = getattr(value, 'char', None)
    if char:
        return 'key:' + char.lower()
    if vk is not None:
        return f'key:vk_{vk}'
    return 'key:' + str(value).removeprefix('Key.').strip("'").lower()


def input_label(value: str) -> str:
    return value.replace('mouse:', 'Souris ').replace('key:', '').replace('_', ' ').upper() or 'Aucun'


class GlobalInput:
    def __init__(self, action: Callable):
        self.action = action
        self.lock = threading.RLock()
        self.pressed_inputs: set[str] = set()
        self.bindings = {}
        self.capture = None
        self.keyboard = self.mouse = None

    def configure(self, config):
        with self.lock:
            self.bindings = {v: k for k, v in [('ptt', config.ptt_key), ('mute', config.mute_key), ('deafen', config.deafen_key)] if v}
            self.pressed_inputs.clear()

    def start(self):
        from pynput import keyboard, mouse
        self.keyboard = keyboard.Listener(on_press=lambda k: self.event(normalize_input(k), True), on_release=lambda k: self.event(normalize_input(k), False), suppress=False)
        self.mouse = mouse.Listener(on_click=lambda x, y, b, p: self.event(normalize_input(b, True), p), suppress=False)
        self.keyboard.start()
        self.mouse.start()

    def start_capture(self, callback):
        with self.lock:
            self.action('release')
            self.capture = callback

    def cancel_capture(self):
        with self.lock:
            self.capture = None

    def event(self, key, pressed):
        with self.lock:
            if not pressed:
                self.pressed_inputs.discard(key)
                if not self.capture and self.bindings.get(key) == 'ptt':
                    self.action('release')
                return
            if key in self.pressed_inputs:
                return
            self.pressed_inputs.add(key)
            if self.capture:
                if key.startswith('mouse:') and key not in {'mouse:x1', 'mouse:x2'}:
                    return
                callback, self.capture = self.capture, None
                value = None if key == 'key:esc' else key
                callback(value, input_label(value or ''))
                return
            action = self.bindings.get(key)
            if action:
                self.action('press' if action == 'ptt' else action)

    def stop(self):
        self.cancel_capture()
        for listener in (self.keyboard, self.mouse):
            if listener:
                listener.stop()
                listener.join(timeout=1)
