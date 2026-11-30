from __future__ import annotations

import threading
from typing import Callable, Protocol


class AudioTarget(Protocol):
    def set_state(self, muted: bool, deafened: bool) -> None: ...


class VoiceState:
    """Thread-safe voice policy; timer generations reject stale callbacks."""
    def __init__(self, worker: AudioTarget, changed: Callable, timer_factory=threading.Timer):
        self.worker, self.changed, self.timer_factory = worker, changed, timer_factory
        self.lock = threading.RLock()
        self.mode, self.delay = 'ptt', 200
        self.held = self.forced = self.deafened = self.tail = self.closed = False
        self.timer = None
        self.generation = 0

    def _cancel(self):
        self.generation += 1
        if self.timer:
            self.timer.cancel()
            self.timer = None

    def configure(self, mode: str, delay: int):
        with self.lock:
            self._cancel()
            self.mode, self.delay = mode, delay
            self.held = self.tail = False
            self._apply()

    def press(self):
        with self.lock:
            if self.closed:
                return
            self._cancel()
            self.held, self.tail = True, False
            self._apply()

    def release(self):
        with self.lock:
            if self.closed or not self.held:
                return
            self.held = False
            self._cancel()
            if self.mode == 'ptt' and self.delay and not (self.forced or self.deafened):
                self.tail = True
                generation = self.generation
                self.timer = self.timer_factory(self.delay / 1000, lambda: self._expire(generation))
                self.timer.daemon = True
                self.timer.start()
            else:
                self.tail = False
            self._apply()

    def _expire(self, generation):
        with self.lock:
            if self.closed or generation != self.generation:
                return
            self.tail, self.timer = False, None
            self._apply()

    def toggle(self, kind):
        with self.lock:
            if self.closed:
                return
            setattr(self, kind, not getattr(self, kind))
            self._cancel()
            self.tail = False
            self._apply()

    def emergency(self):
        with self.lock:
            self._cancel()
            self.mode = 'open'
            self.held = self.tail = self.forced = self.deafened = False
            self._apply()

    def _apply(self):
        if self.closed:
            return
        muted = self.forced or self.deafened or (self.mode == 'ptt' and not (self.held or self.tail)) or (self.mode == 'ptm' and self.held)
        state = 'DEAFEN' if self.deafened else 'MUET' if self.forced or (self.mode == 'ptm' and self.held) else 'PTT PRÊT' if muted else 'MICRO LIBRE' if self.mode != 'ptt' else 'MICRO ACTIF'
        self.worker.set_state(bool(muted), self.deafened)
        self.changed(state, not muted)

    def close(self):
        with self.lock:
            self.closed = True
            self._cancel()
