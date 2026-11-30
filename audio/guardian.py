"""Line-oriented, one-request-at-a-time microphone recovery protocol."""
from __future__ import annotations

from _ctypes import COMError
import json
import queue
import time

ACK_TIMEOUT = 2.0


def register(device_id, initial, output, answers):
    # Only one small request may be outstanding. A timeout ends the channel.
    output.write(json.dumps({'id': device_id, 'mute': initial}) + '\n')
    output.flush()
    deadline = time.monotonic() + ACK_TIMEOUT
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            reply = answers.get(timeout=remaining)
        except queue.Empty:
            break
        if reply == 'EOF':
            raise RuntimeError('Gardien déconnecté')
        if json.loads(reply).get('id') == device_id:
            return
    raise RuntimeError('Acquittement du gardien expiré')


def serve(stream, output, resolve):
    saved = {}
    try:
        for line in stream:
            record = json.loads(line)
            device_id, initial = record['id'], record['mute']
            if not isinstance(device_id, str) or not device_id or type(initial) is not bool:
                raise ValueError('Enregistrement invalide')
            saved.setdefault(device_id, initial)
            print(json.dumps({'id': device_id}), file=output, flush=True)
    finally:
        for device_id, initial in saved.items():
            for attempt in range(3):
                try:
                    resolve(device_id)[1].SetMute(initial, None)
                    break
                except (COMError, OSError, ValueError, RuntimeError, AttributeError):
                    if attempt < 2:
                        time.sleep(0.2)


