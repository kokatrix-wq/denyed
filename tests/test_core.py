from __future__ import annotations

import io
import json
import queue
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import Config
from audio.tone_generator import generate_tone
from hooks.global_input import GlobalInput, VoiceState, normalize_input


class ManualTimer:
    timers = []

    def __init__(self, delay, callback):
        self.delay, self.callback = delay, callback
        self.cancelled = False
        self.timers.append(self)

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True


class ConfigTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.json'
            config = Config(microphone='USB é', mode='ptm', release_delay=350)
            config.save(path)
            self.assertEqual(Config.load(path), config)
            self.assertFalse(path.with_suffix('.tmp').exists())

    def test_invalid_and_unknown_values(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.json'
            path.write_text(json.dumps({'release_delay': 10000, 'mode': 'invalid', 'discord_host': 'evil.example', 'tone_volume': 'bad', 'minimize_to_tray': 'false', 'unknown': 1}))
            config = Config.load(path)
            self.assertEqual(config.release_delay, 1000)
            self.assertEqual(config.mode, 'ptt')
            self.assertEqual(config.discord_host, 'discord.com')
            self.assertEqual(config.tone_volume, 0.25)
            self.assertIs(config.minimize_to_tray, True)
            path.write_text('{broken')
            self.assertEqual(Config.load(path), Config())


class InputTests(unittest.TestCase):
    def test_normalization(self):
        for value, expected in [(SimpleNamespace(char='V', vk=86), 'key:v'), (SimpleNamespace(char='\x16', vk=86), 'key:v'), (SimpleNamespace(name='ctrl_r'), 'key:ctrl_r'), (SimpleNamespace(name='alt_gr'), 'key:alt_gr'), (SimpleNamespace(name='f13'), 'key:f13')]:
            self.assertEqual(normalize_input(value), expected)
        self.assertEqual(normalize_input(SimpleNamespace(name='x1'), True), 'mouse:x1')

    def test_repeat_capture_and_release(self):
        events = []
        hooks = GlobalInput(events.append)
        hooks.configure(Config())
        hooks.event('key:v', True)
        hooks.event('key:v', True)
        hooks.event('key:v', False)
        self.assertEqual(events, ['press', 'release'])
        captured = []
        hooks.start_capture(lambda value, label: captured.append(value))
        hooks.event('mouse:left', True)
        self.assertEqual(captured, [])
        hooks.event('mouse:x2', True)
        self.assertEqual(captured, ['mouse:x2'])
        hooks.start_capture(lambda value, label: captured.append(value))
        hooks.event('key:esc', True)
        self.assertIsNone(captured[-1])


class ToneTests(unittest.TestCase):
    def test_pcm_envelope_and_duration(self):
        for active in (False, True):
            with wave.open(io.BytesIO(generate_tone(active, 0.4)), 'rb') as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 44100))
                self.assertEqual(wav.getnframes(), 1984)
                values = struct.unpack('<' + 'h' * wav.getnframes(), wav.readframes(wav.getnframes()))
                self.assertEqual((values[0], values[-1]), (0, 0))
                self.assertLessEqual(max(abs(v) for v in values), round(32767 * 0.4))
        self.assertNotEqual(generate_tone(True), generate_tone(False))

    def test_zero_volume(self):
        with wave.open(io.BytesIO(generate_tone(True, 0)), 'rb') as wav:
            self.assertEqual(set(wav.readframes(wav.getnframes())), {0})


class VoiceTests(unittest.TestCase):
    def setUp(self):
        ManualTimer.timers.clear()
        self.worker, self.changed = Mock(), Mock()
        self.voice = VoiceState(self.worker, self.changed, ManualTimer)
        self.voice.configure('ptt', 200)

    def test_release_delay_repress_and_stale_timer(self):
        self.worker.set_state.assert_called_with(True, False)
        self.voice.press()
        self.worker.set_state.assert_called_with(False, False)
        self.voice.release()
        timer = ManualTimer.timers[-1]
        self.assertEqual(timer.delay, 0.2)
        self.worker.set_state.assert_called_with(False, False)
        self.voice.press()
        self.assertTrue(timer.cancelled)
        timer.callback()
        self.worker.set_state.assert_called_with(False, False)
        self.voice.release()
        ManualTimer.timers[-1].callback()
        self.worker.set_state.assert_called_with(True, False)

    def test_zero_delay(self):
        self.voice.configure('ptt', 0)
        self.voice.press()
        self.voice.release()
        self.worker.set_state.assert_called_with(True, False)
        self.assertEqual(ManualTimer.timers, [])

    def test_priority_deafen_and_forced_mute(self):
        self.voice.press()
        self.voice.toggle('forced')
        self.worker.set_state.assert_called_with(True, False)
        self.voice.toggle('deafened')
        self.worker.set_state.assert_called_with(True, True)
        self.voice.toggle('deafened')
        self.worker.set_state.assert_called_with(True, False)
        self.voice.toggle('forced')
        self.worker.set_state.assert_called_with(False, False)

    def test_modes_emergency_shutdown(self):
        self.voice.configure('ptm', 200)
        self.worker.set_state.assert_called_with(False, False)
        self.voice.press()
        self.worker.set_state.assert_called_with(True, False)
        self.voice.release()
        self.worker.set_state.assert_called_with(False, False)
        self.voice.configure('open', 200)
        self.voice.press()
        self.worker.set_state.assert_called_with(False, False)
        self.voice.toggle('deafened')
        self.voice.emergency()
        self.worker.set_state.assert_called_with(False, False)
        self.voice.configure('ptt', 200)
        self.voice.press()
        self.voice.release()
        timer = ManualTimer.timers[-1]
        self.voice.close()
        self.worker.reset_mock()
        timer.callback()
        self.voice.press()
        self.worker.set_state.assert_not_called()


class DiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_native_widget_fonts_use_positive_points(self):
        from main import configure_ui
        from PySide6.QtWidgets import QLabel, QPushButton, QComboBox, QMenu
        configure_ui(self.app)
        self.assertGreater(self.app.font().pointSize(), 0)
        for widget_type in (QLabel, QPushButton, QComboBox, QMenu):
            widget = widget_type()
            widget.ensurePolished()
            self.assertGreater(widget.font().pointSize(), 0, widget_type.__name__)
            widget.deleteLater()

    def test_source_redacts_private_url_components(self):
        from browser.discord_page import diagnostic_source
        self.assertEqual(diagnostic_source('https://user:password@discord.com/assets/public123.js?token=secret#private'),
                         'https://discord.com/assets/public123.js')
        self.assertEqual(diagnostic_source('https://discord.com/channels/123/456?code=secret'),
                         'https://discord.com/[chemin masque]')
        for source in ('file:///C:/Users/private/script.js', 'data:text/javascript,secret',
                       'https://secret.example/private.js', 'https://discord.com.evil.test/assets/public.js'):
            self.assertEqual(diagnostic_source(source), '[source non publique ou externe]')

    def test_diagnostics_preserve_console_and_do_not_log_arbitrary_content(self):
        import shiboken6
        from browser.discord_page import DiscordPage, JS_DIAGNOSTICS
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
        profile = QWebEngineProfile()
        page = DiscordPage(profile)
        level = QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel
        source = 'https://discord.com/assets/public.js?token=private-value'
        try:
            with patch.object(QWebEnginePage, 'javaScriptConsoleMessage') as original:
                for message, category in JS_DIAGNOSTICS.items():
                    with self.assertLogs('denyed.javascript', level='INFO') as logged:
                        page.javaScriptConsoleMessage(level, message, 42, source)
                    self.assertIn('category=' + category, logged.output[0])
                    self.assertIn('source=https://discord.com/assets/public.js line=42', logged.output[0])
                    self.assertNotIn('private-value', logged.output[0])
                    original.assert_called_with(level, message, 42, source)
                message = 'Unknown failure: private message and credential'
                with self.assertLogs('denyed.javascript', level='INFO') as logged:
                    page.javaScriptConsoleMessage(level, message, 7, source)
                self.assertIn('unclassified_message_not_recorded', logged.output[0])
                self.assertNotIn('private message', logged.output[0])
                original.assert_called_with(level, message, 7, source)
                with self.assertNoLogs('denyed.javascript'):
                    page.javaScriptConsoleMessage(QWebEnginePage.JavaScriptConsoleMessageLevel.InfoMessageLevel,
                                                  'Unrelated informational message', 1, source)
                self.assertEqual(original.call_count, len(JS_DIAGNOSTICS) + 2)
        finally:
            shiboken6.delete(page)
            shiboken6.delete(profile)


class SafetyTests(unittest.TestCase):
    def test_guardian_ack_is_bound_to_device(self):
        from audio.wasapi_worker import WasapiWorker
        worker = WasapiWorker.__new__(WasapiWorker)
        worker.saved, worker.initial_readings = {}, {}
        worker.guardian = Mock()
        worker.acknowledgements = queue.Queue()
        worker.acknowledgements.put(json.dumps({'id': 'old-device'}))
        worker.acknowledgements.put(json.dumps({'id': 'new-device'}))
        volume = Mock()
        volume.GetMute.return_value = False
        worker._register('new-device', volume)
        self.assertEqual(worker.saved, {'new-device': False})
        volume.SetMute.assert_not_called()

    def test_unrelated_ack_cannot_cover_new_device(self):
        from audio.wasapi_worker import WasapiWorker
        worker = WasapiWorker.__new__(WasapiWorker)
        worker.saved, worker.initial_readings = {}, {}
        worker.guardian = Mock()
        worker.acknowledgements = queue.Queue()
        worker.acknowledgements.put(json.dumps({'id': 'old-device'}))
        worker.acknowledgements.put('EOF')
        with self.assertRaises(RuntimeError):
            worker._register('new-device', Mock())
        self.assertEqual(worker.saved, {})

    @unittest.skipUnless(sys.platform == 'win32', 'Windows guardian integration')
    def test_guardian_restores_after_parent_process_death(self):
        # Real pipe/process lifetime, fake endpoint: never touches actual hardware.
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'restored.txt'
            project = str(Path(__file__).resolve().parents[1])
            guardian_code = (
                'import sys\n'
                f'sys.path.insert(0, {project!r})\n'
                'from audio import wasapi_worker as w\n'
                f'target = {str(target)!r}\n'
                'class Volume:\n'
                ' def SetMute(self, value, context):\n'
                '  with open(target, "w") as stream: stream.write(str(value))\n'
                'w.endpoint = lambda key: (key, Volume())\n'
                'w.run_guardian()\n'
            )
            parent_code = (
                'import subprocess, sys, os\n'
                f'child = subprocess.Popen([sys.executable, "-c", {guardian_code!r}], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, close_fds=True, creationflags=subprocess.CREATE_NO_WINDOW)\n'
                'child.stdin.write(\'{"id":"fake","mute":false}\\n\')\n'
                'child.stdin.flush()\n'
                'assert "fake" in child.stdout.readline()\n'
                'os._exit(0)\n'
            )
            process = subprocess.run([sys.executable, '-c', parent_code], timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(process.returncode, 0)
            deadline = time.monotonic() + 5
            while not target.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(target.exists(), 'Guardian did not detect parent death')
            self.assertEqual(target.read_text(), 'False')

    def test_guardian_restores_on_eof(self):
        from audio.wasapi_worker import run_guardian
        volume = Mock()
        records = '\n'.join(json.dumps({'id': key, 'mute': state}) for key, state in [('one', False), ('two', True), ('one', True)]) + '\n'
        with patch('sys.stdin', io.StringIO(records)), patch('sys.stdout', io.StringIO()), patch('audio.wasapi_worker.endpoint', return_value=('id', volume)):
            self.assertEqual(run_guardian(), 0)
        self.assertEqual([call.args for call in volume.SetMute.call_args_list], [(False, None), (True, None)])

    def test_permissions_exact_origin(self):
        from PySide6.QtCore import QUrl
        from browser.discord_page import trusted_origin, embedded_destination
        for url in ['https://discord.com/app', 'https://ptb.discord.com/app', 'https://canary.discord.com']:
            self.assertTrue(trusted_origin(QUrl(url)))
        for url in ['http://discord.com', 'https://discord.com.evil.test', 'https://discord.com:444', 'https://evil.test']:
            self.assertFalse(trusted_origin(QUrl(url)))
        self.assertFalse(embedded_destination(QUrl('https://hcaptcha.com.evil.test')))


if __name__ == '__main__':
    unittest.main()
