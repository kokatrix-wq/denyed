from __future__ import annotations

import logging
import unittest
from unittest.mock import Mock, patch

from PySide6.QtWidgets import QApplication, QWidget

from config import Config
from main import ApplicationLogFormatter


class FileLogTests(unittest.TestCase):
    def test_arbitrary_message_and_traceback_stay_out_of_file(self):
        formatter = ApplicationLogFormatter('%(levelname)s %(message)s')
        try:
            raise ValueError('private exception value')
        except ValueError:
            import sys
            record = logging.LogRecord('pynput', logging.ERROR, '', 1,
                                       'key=%s', ('private key',), sys.exc_info())
        self.assertEqual(formatter.format(record), 'ERROR Application event')
        self.assertTrue(record.exc_info)
        self.assertEqual(record.args, ('private key',))


class WindowIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_window_voice_and_audio_error_without_profile_or_hardware(self):
        from ui import main_window

        class OfflineView(QWidget):
            def __init__(self, config, notify, parent):
                super().__init__(parent)

            def shutdown(self):
                pass

        worker = Mock()
        with (patch.object(main_window, 'DiscordView', OfflineView),
              patch.object(main_window, 'WasapiWorker', return_value=worker),
              patch.object(main_window, 'TonePlayer'),
              patch.object(main_window, 'GlobalInput'),
              patch.object(Config, 'save')):
            window = main_window.MainWindow(Config(enable_overlay=True, release_delay=0))
            try:
                window._audio_recovered()
                window.voice.press()
                self.app.processEvents()
                self.assertEqual(window.overlay.state, 'MICRO ACTIF')
                worker.set_state.assert_called_with(False, False)
                window.voice.release()
                self.app.processEvents()
                self.assertEqual(window.overlay.state, 'PTT PRÊT')
                window._audio_error('Audio indisponible')
                self.assertEqual(window.overlay.state, 'ERREUR AUDIO')
                self.assertIn('Audio indisponible', window.status.text())
            finally:
                window.quit_cleanly()
                window.deleteLater()
            worker.shutdown_and_restore.assert_called_once()
