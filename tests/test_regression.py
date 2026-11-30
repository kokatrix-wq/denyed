from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from config import Config
from hooks.global_input import GlobalInput, VoiceState


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'config.json'

    def test_legacy_config_keeps_explicit_device_and_custom_bindings(self):
        old = {'microphone': 'offline-usb', 'mode': 'ptm', 'ptt_key': 'mouse:x1',
               'overlay_y': -740, 'release_delay': 347, 'tone_volume': 0.73}
        self.path.write_text(json.dumps(old), encoding='utf-8')
        config = Config.load(self.path)
        for key, expected in old.items():
            self.assertEqual(getattr(config, key), expected)
        self.assertEqual(config.overlay_compact, Config().overlay_compact)
        self.assertEqual(config.tone_open, Config().tone_open)
        config.save(self.path)
        self.assertEqual(Config.load(self.path), config)

    def test_corrupt_config_has_byte_exact_backup(self):
        damaged = b'{"mode": "ptt",\xff'
        self.path.write_bytes(damaged)
        self.assertEqual(Config.load(self.path), Config())
        self.assertEqual(self.path.with_name('config.json.bak').read_bytes(), damaged)

    def test_numeric_bounds(self):
        for value, expected in [(-30, (0, .2, 0.)), (12345, (1000, 1., 1.))]:
            with self.subTest(value=value):
                self.path.write_text(json.dumps(dict.fromkeys(
                    ('release_delay', 'overlay_opacity', 'tone_volume'), value)))
                config = Config.load(self.path)
                self.assertEqual((config.release_delay, config.overlay_opacity, config.tone_volume), expected)

    def test_replace_failure_preserves_last_committed_bytes_and_cleans_temp(self):
        config = Config(mode='ptm')
        config.save(self.path)
        original = self.path.read_bytes()
        config.mode = 'open'
        with patch('os.replace', side_effect=PermissionError):
            with self.assertRaises(OSError):
                config.save(self.path)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])


class VoiceAndInputTests(unittest.TestCase):
    def test_forced_and_deafen_priority_in_each_mode(self):
        for mode in ('ptt', 'ptm', 'open'):
            with self.subTest(mode=mode):
                audio = Mock()
                voice = VoiceState(audio, Mock())
                voice.configure(mode, 0)
                voice.toggle('forced')
                voice.toggle('deafened')
                voice.press()
                voice.release()
                audio.set_state.assert_called_with(True, True)
                voice.toggle('deafened')
                audio.set_state.assert_called_with(True, False)
                voice.emergency()
                audio.set_state.assert_called_with(False, False)
                self.assertEqual(voice.mode, 'open')

    def test_active_label_is_reserved_for_ptt(self):
        for mode in ('ptt', 'ptm', 'open'):
            events = []
            voice = VoiceState(Mock(), lambda label, active: events.append(label))
            voice.configure(mode, 0)
            voice.press()
            voice.release()
            self.assertEqual('MICRO ACTIF' in events, mode == 'ptt')

    def test_mouse_buttons_and_escape_in_capture_mode(self):
        for key in ('key:a', 'mouse:x1', 'mouse:x2', 'key:esc'):
            with self.subTest(key=key):
                capture = Mock()
                actions = Mock()
                hooks = GlobalInput(actions)
                hooks.configure(Config())
                hooks.start_capture(capture)
                for ignored in ('mouse:left', 'mouse:right'):
                    hooks.event(ignored, True)
                    hooks.event(ignored, False)
                capture.assert_not_called()
                hooks.event(key, True)
                self.assertEqual(capture.call_count, 1)
                self.assertEqual(capture.call_args.args[0], None if key == 'key:esc' else key)


class PrivacyTests(unittest.TestCase):
    def test_js_categories_are_exact(self):
        from browser.discord_page import JS_DIAGNOSTICS
        self.assertEqual(set(JS_DIAGNOSTICS.values()), {
            'resize_observer', 'rive_view_model', 'render_window', 'password_login_promise'})

    def test_only_public_script_paths_survive(self):
        from browser.discord_page import diagnostic_source
        self.assertEqual(diagnostic_source('https://user:secret@discord.com/assets/chunk.mjs?secret#secret'),
                         'https://discord.com/assets/chunk.mjs')
        for url in ('https://discord.com/assets/private/secret.js',
                    'https://discord.com/assets/secret.js.map',
                    'https://cdn.discordapp.com.evil.test/assets/secret.js'):
            self.assertNotIn('secret', diagnostic_source(url))

    def test_report_never_echoes_untrusted_log_lines(self):
        from utils.diagnostics import diagnostic_report
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'app.log'
            path.write_text(
                '2026-11-25 13:15:30,000 INFO DENYED starting\n'
                '2026-11-25 13:15:30,100 WARNING JS category=resize_observer '
                'source=https://discord.com/assets/public.js?token=SECRET_TOKEN line=2\n'
                '2026-11-25 13:15:30,200 WARNING Cookie: SECRET_COOKIE\n'
                '2026-11-25 13:15:30,300 ERROR key:SECRET_KEY\n'
                'Traceback SECRET_TRACE\n', encoding='utf-8')
            report = diagnostic_report('ptt', {}, path)
        self.assertIn('Python', report)
        self.assertIn('PySide6', report)
        self.assertNotIn('SECRET', report)
        self.assertNotIn('?token=', report)


class GeometryAndSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_disconnected_monitor_returns_both_window_sizes_to_view(self):
        from PySide6.QtCore import QRect
        from ui.geometry import clamp_rect
        work_area = QRect(0, 30, 1366, 738)
        for frame in (QRect(-1800, 800, 230, 42), QRect(1450, 18, 1600, 1000)):
            self.assertTrue(work_area.contains(clamp_rect(frame, [work_area])))

    def test_visible_window_stays_on_negative_coordinate_monitor(self):
        from PySide6.QtCore import QRect
        from ui.geometry import clamp_rect
        frame = QRect(-1490, -30, 750, 500)
        screens = [QRect(0, 0, 1024, 768), QRect(-1600, -50, 1600, 900)]
        self.assertEqual(clamp_rect(frame, screens), frame)

    def test_conflict_feedback_and_relock_on_cancel(self):
        from PySide6.QtCore import Qt
        from ui.settings_dialog import SettingsDialog
        from ui.voice_overlay import VoiceOverlay
        config = Config()
        overlay = VoiceOverlay(config)
        hooks = Mock()
        dialog = SettingsDialog(config, hooks, Mock(), Mock(), overlay)
        try:
            dialog._captured('ptt_key', config.mute_key, 'F9')
            self.assertEqual(dialog.config.ptt_key, config.ptt_key)
            self.assertTrue(dialog.capture_hint.text().strip())
            dialog._unlock()
            self.assertTrue(overlay.unlocked)
            dialog.reject()
            self.assertFalse(overlay.unlocked)
            self.assertTrue(overlay.windowFlags() & Qt.WindowType.WindowTransparentForInput)
            hooks.cancel_capture.assert_called()
        finally:
            dialog.deleteLater()
            overlay.close()
            overlay.deleteLater()


class MemoryToneTests(unittest.TestCase):
    def test_configured_buffers_are_reused(self):
        from audio.tone_generator import TonePlayer
        tones = TonePlayer(autostart=False)
        self.addCleanup(tones.close)
        tones.configure(.41)
        first = tones.buffers.copy()
        tones.configure(.41)
        for active in (True, False):
            self.assertIs(tones.buffers[active], first[active])
        tones.configure(.61)
        self.assertNotEqual(tones.buffers[True], first[True])

    def test_flood_evicts_old_buffers_without_consumer(self):
        from audio.tone_generator import TonePlayer
        tones = TonePlayer(autostart=False)
        self.addCleanup(tones.close)
        for _ in range(1024):
            tones.play(False)
        for _ in range(4):
            tones.play(True)
        self.assertEqual(list(tones.queue), [tones.buffers[True]] * 4)

    def test_playback_thread_uses_synchronous_memory_flags(self):
        import threading
        import winsound
        from audio.tone_generator import TonePlayer
        played = threading.Event()
        calls = []

        def record(data, flags):
            calls.append((threading.current_thread(), data, flags))
            played.set()

        with patch.object(winsound, 'PlaySound', side_effect=record):
            tones = TonePlayer()
            try:
                tones.play(True)
                self.assertTrue(played.wait(timeout=2))
            finally:
                tones.close()
        thread, data, flags = calls[0]
        self.assertIs(thread, tones.thread)
        self.assertEqual(data, tones.buffers[True])
        self.assertTrue(flags & winsound.SND_MEMORY)
        self.assertFalse(flags & winsound.SND_ASYNC)


class FakeVolume:
    def __init__(self, muted=False):
        self.muted = muted
        self.writes = []

    def GetMute(self):
        return self.muted

    def SetMute(self, muted, context):
        self.writes.append(bool(muted))
        self.muted = bool(muted)


class AudioResilienceTests(unittest.TestCase):
    def setUp(self):
        from audio.wasapi_worker import WasapiWorker
        self.worker = WasapiWorker(Mock(), Mock(), Mock(), autostart=False)

    def test_congested_commands_apply_only_latest_target(self):
        import queue
        worker = self.worker
        worker.select_device('chosen-usb')
        for _ in range(256):
            worker.set_state(False, False)
            worker.set_state(True, False)
        worker.set_state(False, False)
        self.assertEqual(worker.commands.get_nowait(), ('state', None))
        self.assertEqual(worker._take_state()[:3], (False, False, 'chosen-usb'))
        with self.assertRaises(queue.Empty):
            worker.commands.get_nowait()
        worker.set_state(True, True)
        self.assertEqual(worker.commands.get_nowait(), ('state', None))
        self.assertEqual(worker._take_state()[:3], (True, True, 'chosen-usb'))

    def test_new_descendant_session_and_exact_deafen_restore(self):
        from types import SimpleNamespace

        def session(pid, key, muted):
            return SimpleNamespace(ProcessId=pid, InstanceIdentifier=key,
                                   SimpleAudioVolume=FakeVolume(muted))

        parent = session(11, 'parent', False)
        child = session(12, 'child', True)
        unrelated = session(13, 'external-player', False)
        new_session = session(12, 'child-2', False)
        current = [parent, child, unrelated]
        pids = {11, 12}
        self.worker._apply_sessions(current, pids, True)
        self.assertTrue(parent.SimpleAudioVolume.muted)
        self.assertTrue(child.SimpleAudioVolume.muted)
        self.assertEqual(unrelated.SimpleAudioVolume.writes, [])
        current.append(new_session)
        self.worker._apply_sessions(current, pids, True)
        self.assertTrue(new_session.SimpleAudioVolume.muted)
        self.worker._apply_sessions(current, pids, False)
        self.assertFalse(parent.SimpleAudioVolume.muted)
        self.assertTrue(child.SimpleAudioVolume.muted)
        self.assertFalse(new_session.SimpleAudioVolume.muted)
        self.assertEqual(unrelated.SimpleAudioVolume.writes, [])

    def test_guardian_tries_unavailable_device_three_times(self):
        from audio.guardian import serve
        volume = FakeVolume(True)
        resolver = Mock(side_effect=[OSError(), OSError(), OSError(), ('working', volume)])
        records = io.StringIO('{"id":"missing","mute":true}\n{"id":"working","mute":false}\n')
        replies = io.StringIO()
        with patch('audio.guardian.time.sleep'):
            serve(records, replies, resolver)
        self.assertEqual(resolver.call_args_list, [call('missing')] * 3 + [call('working')])
        self.assertEqual(volume.writes, [False])
        self.assertEqual([json.loads(line)['id'] for line in replies.getvalue().splitlines()],
                         ['missing', 'working'])

    def test_missing_explicit_micro_retries_until_write_succeeds(self):
        import queue
        from audio import wasapi_worker as wasapi
        worker = self.worker
        worker.guardian = Mock()
        worker.guardian.poll.return_value = None
        worker.select_device('absent-usb')
        worker.set_state(True, False)
        worker.acknowledgements.put('{"id":"absent-usb"}')
        events = []
        bad_volume = Mock()
        bad_volume.GetMute.return_value = False
        bad_volume.SetMute.side_effect = OSError()
        recovered = FakeVolume(False)
        resolver = Mock(side_effect=[OSError(), ('absent-usb', bad_volume), ('absent-usb', recovered)])

        def on_recovery():
            self.assertEqual(recovered.writes, [True])
            events.append('recovered')
            worker.stopping.set()

        worker.error_callback = lambda _: events.append('error')
        worker.recovered_callback = on_recovery
        reads = [('state', None), queue.Empty(), queue.Empty()]
        with patch.object(worker.commands, 'get', side_effect=reads), \
                patch.object(wasapi, 'endpoint', resolver), \
                patch.object(wasapi, 'default_id', side_effect=AssertionError('default substituted')), \
                patch.object(worker, '_sessions') as scans:
            worker._loop()
        self.assertEqual(events, ['error', 'recovered'])
        self.assertEqual(resolver.call_args_list, [call('absent-usb')] * 3)
        self.assertEqual(worker.metrics()['reconnects'], 1)
        scans.assert_not_called()

    def test_ack_and_live_channel_required_for_each_microphone(self):
        from audio import wasapi_worker as wasapi
        worker = self.worker
        worker.guardian = Mock()
        worker.guardian.poll.return_value = None
        volume = FakeVolume(False)
        worker.selected = 'usb'

        def acknowledge(timeout):
            self.assertEqual(volume.writes, [])
            record = json.loads(worker.guardian.stdin.write.call_args.args[0])
            self.assertEqual(record, {'id': 'usb', 'mute': False})
            worker.guardian.stdin.flush.assert_called_once()
            return '{"id":"usb"}'

        with patch.object(worker.acknowledgements, 'get', side_effect=acknowledge), \
                patch.object(wasapi, 'endpoint', return_value=('usb', volume)) as resolve:
            worker._microphone(False)
            worker.muted = False
            worker._microphone(False)
            self.assertEqual(volume.writes, [True, False])
            resolve.assert_called_once_with('usb')
            worker.disconnected.set()
            with self.assertRaises(wasapi.GuardianFailure):
                worker._microphone(False)
            self.assertEqual(volume.writes, [True, False])

    def test_dead_guardian_reports_error_and_suspends_new_commands(self):
        from audio import wasapi_worker as wasapi
        worker = self.worker
        guardian = Mock()
        guardian.poll.return_value = 1
        guardian.stdout = io.StringIO('')
        guardian.stdin = io.StringIO()
        worker.set_state(False, False)
        with patch.object(wasapi.subprocess, 'Popen', return_value=guardian), \
                patch.object(wasapi, 'endpoint', side_effect=AssertionError('unsafe microphone lookup')):
            worker._run()
        self.assertEqual(worker.metrics()['guardian'], 'failed')
        worker.error_callback.assert_called_once()
        worker.recovered_callback.assert_not_called()
        self.assertTrue(worker.stopping.is_set())

    def test_change_of_default_restores_previous_and_registers_new(self):
        from audio import wasapi_worker as wasapi
        worker = self.worker
        worker.guardian = Mock()
        worker.guardian.poll.return_value = None
        old, new = FakeVolume(False), FakeVolume(True)
        worker.acknowledgements.put('{"id":"first"}')
        worker.acknowledgements.put('{"id":"second"}')
        with patch.object(wasapi, 'endpoint', side_effect=[
            ('first', old), ('first', old), ('second', new)]) as resolve, \
                patch.object(wasapi, 'default_id', return_value='second') as current:
            worker._microphone(False)
            worker._microphone(False)
            current.assert_not_called()
            worker.muted = False
            worker._microphone(True)
        self.assertEqual(resolve.call_args_list, [call('default'), call('first'), call('default')])
        self.assertEqual(old.writes[-1], False)
        self.assertEqual(new.writes, [False])
        self.assertEqual(worker.saved, {'first': False, 'second': True})


class WindowFeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PySide6.QtWidgets import QWidget
        from ui import main_window

        class OfflineBrowser(QWidget):
            def __init__(self, config, notify, parent):
                super().__init__(parent)

            def shutdown(self):
                pass

        for name in ('TonePlayer', 'WasapiWorker', 'GlobalInput'):
            self.enterContext(patch.object(main_window, name))
        self.enterContext(patch.object(main_window, 'DiscordView', OfflineBrowser))
        self.enterContext(patch.object(main_window.QSystemTrayIcon, 'show'))
        self.enterContext(patch.object(Config, 'save'))
        self.window = main_window.MainWindow(Config())
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.shutdown)
        self.app.processEvents()
        self.window._audio_recovered()

    def test_repress_during_tail_neither_closes_microphone_nor_replays_tone(self):
        window = self.window
        callbacks = []

        def manual_timer(delay, callback):
            callbacks.append(callback)
            return Mock()

        window.voice.timer_factory = manual_timer
        window.voice.press()
        window.voice.release()
        window.voice.press()
        callbacks[0]()
        self.app.processEvents()
        window.tones.play.assert_called_once_with(True)
        self.assertEqual(window.overlay.state, 'MICRO ACTIF')
        self.assertNotIn(call(True, False), window.worker.set_state.call_args_list[1:])
        window.voice.release()
        callbacks[1]()
        self.app.processEvents()
        self.assertEqual(window.tones.play.call_args_list, [call(True), call(False)])
        self.assertEqual(window.overlay.state, 'PTT PRÊT')
        window.worker.set_state.assert_called_with(True, False)

    def test_tray_actions_update_policy_status_and_overlay(self):
        window = self.window
        window.mode_actions['ptm'].trigger()
        window.mute_action.trigger()
        window.deafen_action.trigger()
        self.app.processEvents()
        self.assertTrue(window.mode_actions['ptm'].isChecked())
        self.assertTrue(window.mute_action.isChecked())
        self.assertTrue(window.deafen_action.isChecked())
        self.assertIn('DEAFEN', window.status.text())
        self.assertEqual(window.overlay.state, 'DEAFEN')
        window.emergency()
        self.app.processEvents()
        self.assertTrue(window.mode_actions['open'].isChecked())
        self.assertFalse(window.mute_action.isChecked())
        self.assertFalse(window.deafen_action.isChecked())
        self.assertEqual(window.overlay.state, 'MICRO LIBRE')
