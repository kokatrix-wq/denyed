from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from _ctypes import COMError
from pathlib import Path
from typing import Protocol

from audio.guardian import register, serve

POLL_INTERVAL = 0.5
AUDIO_ERRORS = (COMError, OSError, ValueError, RuntimeError, AttributeError)


class EndpointVolume(Protocol):
    def GetMute(self) -> int: ...
    def SetMute(self, muted: bool, context: None) -> None: ...


def endpoint(device_id: str) -> tuple[str, EndpointVolume]:
    from pycaw.pycaw import AudioUtilities
    enumerator = AudioUtilities.GetDeviceEnumerator()
    device = enumerator.GetDefaultAudioEndpoint(1, 1) if device_id == 'default' else enumerator.GetDevice(device_id)
    wrapped = AudioUtilities.CreateDevice(device)
    return wrapped.id, wrapped.EndpointVolume


def default_id():
    from pycaw.pycaw import AudioUtilities
    return AudioUtilities.GetDeviceEnumerator().GetDefaultAudioEndpoint(1, 1).GetId()


def run_guardian() -> int:
    if sys.stdin is None or sys.stdout is None:
        return 1
    import comtypes
    comtypes.CoInitialize()
    try:
        serve(sys.stdin, sys.stdout, endpoint)
    finally:
        comtypes.CoUninitialize()
    return 0


def sessions_on(device):
    import comtypes
    from pycaw.api.audiopolicy import IAudioSessionControl2, IAudioSessionManager2
    from pycaw.utils import AudioSession
    interface = device.Activate(IAudioSessionManager2._iid_, comtypes.CLSCTX_ALL, None)
    manager = interface.QueryInterface(IAudioSessionManager2)
    enumerator = manager.GetSessionEnumerator()
    for index in range(enumerator.GetCount()):
        yield AudioSession(enumerator.GetSession(index).QueryInterface(IAudioSessionControl2))


def active_outputs():
    from pycaw.pycaw import AudioUtilities
    collection = AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(0, 1)
    for index in range(collection.GetCount()):
        device = collection.Item(index)
        yield device.GetId(), sessions_on(device)


class GuardianFailure(RuntimeError):
    pass


class WasapiWorker:
    def __init__(self, devices, error, recovered=lambda: None, autostart=True):
        self.devices_callback, self.error_callback = devices, error
        self.recovered_callback = recovered
        self.requested_device = self.selected = 'default'
        self.commands = queue.Queue()
        self.lock = threading.Lock()
        self.pending = None
        self.stopping = threading.Event()
        self.disconnected = threading.Event()
        self.acknowledgements = queue.Queue()
        self.saved, self.initial_readings, self.session_initial = {}, {}, {}
        self.guardian = self.volume = self.resolved = self.process = None
        self.muted, self.deafened = True, False
        self.micro_failed = False
        self._stats = dict(guardian='starting', reconnects=0, last_error='none',
                           latency_mean_ms=0.0, latency_max_ms=0.0)
        self.output_keys = {}
        self.sessions_failed = False
        self.restore_attempts = 0
        self.samples = 0
        self.problem = None
        self.thread = threading.Thread(target=self._run, name='DENYED WASAPI')
        if autostart:
            self.start()

    def start(self):
        self.thread.start()

    def metrics(self):
        with self.lock:
            return self._stats.copy()

    def set_state(self, muted, deafened):
        with self.lock:
            if self.stopping.is_set():
                return
            if self.pending is None:
                self.commands.put_nowait(('state', None))
            self.pending = muted, deafened, self.requested_device, time.perf_counter()

    def _take_state(self):
        with self.lock:
            target, self.pending = self.pending, None
            return target

    def select_device(self, device_id):
        with self.lock:
            self.requested_device = device_id

    def enumerate_devices(self):
        self.commands.put_nowait(('enumerate', None))

    def _enumerate(self):
        from pycaw.pycaw import AudioUtilities
        devices = [('default', 'Périphérique par défaut Windows')]
        collection = AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(1, 1)
        for i in range(collection.GetCount()):
            device = AudioUtilities.CreateDevice(collection.Item(i))
            devices.append((device.id, device.FriendlyName or device.id))
        self.devices_callback(devices)

    def _check_guardian(self):
        if self.disconnected.is_set() or self.guardian.poll() is not None:
            raise GuardianFailure('Gardien déconnecté')

    def _register(self, device_id, volume):
        if device_id in self.saved:
            return
        if device_id not in self.initial_readings:
            self.initial_readings[device_id] = bool(volume.GetMute())
        initial = self.initial_readings[device_id]
        try:
            register(device_id, initial, self.guardian.stdin, self.acknowledgements)
        except (RuntimeError, OSError, ValueError, AttributeError) as exc:
            raise GuardianFailure('Acquittement impossible') from exc
        self.saved[device_id] = initial

    def _read_acknowledgements(self):
        try:
            for line in self.guardian.stdout:
                self.acknowledgements.put_nowait(line.strip())
        except (OSError, ValueError):
            pass
        finally:
            self.disconnected.set()
            self.acknowledgements.put_nowait('EOF')
            self.commands.put_nowait(('disconnect', None))

    def _restore_previous(self):
        if self.resolved in self.saved:
            self._check_guardian()
            try:
                endpoint(self.resolved)[1].SetMute(self.saved[self.resolved], None)
            except AUDIO_ERRORS:
                logging.warning('Previous microphone unavailable for restoration')
        self.resolved = self.volume = None

    def _microphone(self, poll):
        self._check_guardian()
        if poll and self.selected == 'default' and self.volume is not None:
            if default_id() != self.resolved:
                self._restore_previous()
        if self.volume is None:
            resolved, volume = endpoint(self.selected)
            if self.resolved and self.resolved != resolved:
                self._restore_previous()
            self._register(resolved, volume)
            self.resolved, self.volume = resolved, volume
        self._check_guardian()
        self.volume.SetMute(self.muted or self.deafened, None)
        if self.micro_failed:
            with self.lock:
                self._stats['reconnects'] += 1
            self.micro_failed = False

    def _apply_sessions(self, sessions, pids, deafened, seen=None):
        complete = True
        for session in sessions:
            try:
                key = session.InstanceIdentifier
                if seen is not None:
                    seen.add(key)
                if deafened:
                    if session.ProcessId not in pids:
                        continue
                    control = session.SimpleAudioVolume
                    muted = bool(control.GetMute())
                    self.session_initial.setdefault(key, muted)
                    if not muted:
                        control.SetMute(True, None)
                elif key in self.session_initial:
                    session.SimpleAudioVolume.SetMute(self.session_initial[key], None)
                    del self.session_initial[key]
            except AUDIO_ERRORS:
                complete = False
                logging.debug('Client audio session unavailable')
        return complete

    def _sessions(self, deafened):
        import psutil
        if self.process is None:
            self.process = psutil.Process(os.getpid())
        pids = {self.process.pid}
        if deafened:
            pids.update(p.pid for p in self.process.children(recursive=True))
        complete = True
        for output, sessions in active_outputs():
            previous = self.output_keys.get(output, set())
            seen = set()
            try:
                scanned = self._apply_sessions(sessions, pids, deafened, seen)
            except AUDIO_ERRORS:
                scanned = False
            if scanned:
                for key in previous - seen:
                    self.session_initial.pop(key, None)
            else:
                seen.update(previous)
                complete = False
            tracked = seen.intersection(self.session_initial)
            if tracked:
                self.output_keys[output] = tracked
            else:
                self.output_keys.pop(output, None)
        if not complete or (not deafened and self.session_initial):
            raise RuntimeError('Session audio indisponible')

    def _error(self, category):
        with self.lock:
            self._stats['last_error'] = category
        if self.problem != category:
            self.problem = category
            logging.warning('Audio operation failed: %s', category)
            self.error_callback('Gardien arrêté : contrôle suspendu.' if category == 'guardian'
                                else 'Audio indisponible. Vérifiez le périphérique.')

    def _loop(self):
        initialized = False
        deadline = time.monotonic() + POLL_INTERVAL
        while not self.stopping.is_set():
            try:
                command, _ = self.commands.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty:
                command = 'poll'
            if self.stopping.is_set():
                return
            self._check_guardian()
            poll = time.monotonic() >= deadline or command == 'poll'
            if poll:
                deadline = time.monotonic() + POLL_INTERVAL
            if command == 'enumerate':
                try:
                    self._enumerate()
                except AUDIO_ERRORS:
                    self._error('enumeration')
                if not poll:
                    continue
            previous_deafen = self.deafened
            started = None
            if command == 'state':
                self.muted, self.deafened, selected, started = self._take_state()
                if selected != self.selected:
                    self._restore_previous()
                    self.selected = selected
                initialized = True
            if not initialized:
                continue
            ok = True
            try:
                self._microphone(poll)
            except GuardianFailure:
                raise
            except AUDIO_ERRORS:
                self.volume = None
                self.micro_failed = True
                self._error('microphone')
                ok = False
            else:
                if started is not None:
                    latency = (time.perf_counter() - started) * 1000
                    with self.lock:
                        self.samples += 1
                        self._stats['latency_mean_ms'] += (latency - self._stats['latency_mean_ms']) / self.samples
                        self._stats['latency_max_ms'] = max(latency, self._stats['latency_max_ms'])
            if previous_deafen and not self.deafened:
                self.restore_attempts = 3
            retry_restore = not self.deafened and self.restore_attempts > 0 and poll
            if previous_deafen != self.deafened or (self.deafened and poll) or retry_restore:
                if not self.deafened:
                    self.restore_attempts -= 1
                try:
                    self._sessions(self.deafened)
                except AUDIO_ERRORS:
                    self.sessions_failed = True
                    if ok:
                        self._error('sessions')
                else:
                    self.sessions_failed = False
                    self.restore_attempts = 0
            if ok and not self.sessions_failed and self.problem != 'ready':
                self.problem = 'ready'
                self.recovered_callback()

    def _run(self):
        import comtypes
        comtypes.CoInitialize()
        reader = None
        try:
            script = Path(__file__).resolve().parents[1] / 'main.py'
            self.guardian = subprocess.Popen(
                [sys.executable, str(script), '--audio-guardian'], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                creationflags=subprocess.CREATE_NO_WINDOW, close_fds=True)
            reader = threading.Thread(target=self._read_acknowledgements, daemon=True,
                                      name='DENYED guardian ACK')
            reader.start()
            with self.lock:
                self._stats['guardian'] = 'ready'
            self._loop()
        except (GuardianFailure, OSError):
            with self.lock:
                self._stats['guardian'] = 'failed'
            self._error('guardian')
        finally:
            self.stopping.set()
            if self.guardian:
                try:
                    self.guardian.stdin.close()
                except OSError:
                    pass
            if self.session_initial:
                try:
                    self._sessions(False)
                except AUDIO_ERRORS:
                    logging.warning('Session restoration unavailable')
            self.volume = None
            if self.guardian:
                try:
                    self.guardian.wait(timeout=4)
                    if reader:
                        reader.join(timeout=0.5)
                    self.guardian.stdout.close()
                except subprocess.TimeoutExpired:
                    logging.warning('Guardian continues restoration independently')
            with self.lock:
                if self._stats['guardian'] != 'failed':
                    self._stats['guardian'] = 'stopped'
            comtypes.CoUninitialize()

    def shutdown_and_restore(self):
        self.stopping.set()
        self.commands.put_nowait(('stop', None))
        if self.thread.ident is not None and threading.current_thread() is not self.thread:
            self.thread.join(timeout=7)
        if self.thread.is_alive():
            logging.error('Audio worker did not terminate within deadline')
