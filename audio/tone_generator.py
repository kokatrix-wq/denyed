from __future__ import annotations

import io
import logging
from collections import deque
from functools import lru_cache
import math
import struct
import threading
import wave


@lru_cache(maxsize=12)
def generate_tone(active: bool, volume: float = 0.25) -> bytes:
    rate, duration = 44100, 0.045
    count = int(rate * duration)
    start, end = (660, 880) if active else (520, 390)
    pcm = bytearray()
    volume = max(0, min(1, volume))
    for i in range(count):
        t = i / rate
        envelope = min(1, i / 220, (count - 1 - i) / 220)
        phase = 2 * math.pi * (start * t + (end - start) * t * t / (2 * duration))
        pcm.extend(struct.pack('<h', round(32767 * volume * envelope * math.sin(phase))))
    output = io.BytesIO()
    with wave.open(output, 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm)
    return output.getvalue()



class TonePlayer:
    def __init__(self, autostart=True):
        self.queue = deque(maxlen=4)
        self.ready = threading.Condition()
        self.closed = False
        self.configure(0.25)
        self.thread = threading.Thread(target=self._run, name='DENYED tones')
        if autostart:
            self.start()

    def start(self):
        self.thread.start()

    def configure(self, volume):
        self.buffers = {active: generate_tone(active, volume) for active in (False, True)}

    def play(self, active):
        self._enqueue(self.buffers[active])

    def preview(self, active, volume):
        self._enqueue(generate_tone(active, volume))

    def _enqueue(self, data):
        with self.ready:
            if not self.closed:
                self.queue.append(data)
                self.ready.notify()

    def _run(self):
        import winsound
        while True:
            with self.ready:
                self.ready.wait_for(lambda: self.closed or self.queue)
                if self.closed:
                    return
                data = self.queue.popleft()
            try:
                winsound.PlaySound(data, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
            except RuntimeError:
                logging.warning('Sound playback unavailable')

    def close(self):
        with self.ready:
            self.closed = True
            self.queue.clear()
            self.ready.notify()
        if self.thread.ident is not None:
            self.thread.join(timeout=2)
