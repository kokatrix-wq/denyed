from __future__ import annotations

import atexit
import logging
from logging.handlers import RotatingFileHandler
import os
import signal
import sys
import threading


class ApplicationLogFormatter(logging.Formatter):
    """Store only known event labels. Third-party exceptions may contain input."""
    EVENTS = frozenset({
        'DENYED starting', 'DENYED stopped', 'Unhandled exception',
        'Unhandled background exception', 'Configuration backup unavailable',
        'Input hooks unavailable', 'Configuration could not be saved',
        'Sound playback unavailable', 'Guardian continues restoration independently',
        'Audio worker did not terminate within deadline',
    })

    def format(self, record):
        import copy
        event = copy.copy(record)
        event.exc_info = event.exc_text = event.stack_info = None
        if event.name == 'denyed.javascript' and event.msg == 'JS category=%s source=%s line=%d':
            # DiscordPage constructs all three arguments from its allowlists.
            return super().format(event)
        if not isinstance(event.msg, str) or event.msg not in self.EVENTS or event.args:
            event.msg = 'Application event'
        event.args = ()
        return super().format(event)


def build_log_handlers(log_path, stream=None) -> list[logging.Handler]:
    persistent_log = RotatingFileHandler(log_path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding='utf-8')
    persistent_log.setFormatter(ApplicationLogFormatter('%(asctime)s %(levelname)s %(message)s'))
    handlers: list[logging.Handler] = [persistent_log]
    if stream is not None:
        handlers.append(logging.StreamHandler(stream))
    return handlers


def configure_ui(app) -> None:
    # Use points for native widgets: a pixel-sized QFont reports pointSize() == -1.
    font = app.font()
    font.setPointSize(9)
    app.setFont(font)
    app.setStyleSheet('QWidget { background: #1e1f22; color: #f2f3f5; } QPushButton, QComboBox { background: #2b2d31; border: 1px solid #44464d; border-radius: 5px; padding: 6px; } QPushButton:hover { background: #5865f2; } QTabBar::tab { padding: 10px; } QTabBar::tab:selected { background: #5865f2; }')


def main() -> int:
    if '--audio-guardian' in sys.argv:
        from audio.wasapi_worker import run_guardian
        return run_guardian()
    if sys.platform != 'win32':
        if sys.stderr is not None:
            print('DENYED nécessite Windows 10/11.', file=sys.stderr)
        return 1
    from config import Config, DATA
    config = Config.load()
    flags = os.environ.get('QTWEBENGINE_CHROMIUM_FLAGS', '')
    flags += ' --autoplay-policy=no-user-gesture-required'
    if not config.hardware_acceleration:
        flags += ' --disable-gpu'
    os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = flags.strip()
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox
    from utils.single_instance import SingleInstance
    app = QApplication(sys.argv)
    app.setApplicationName('DENYED')
    app.setOrganizationName('DENYED')
    app.setQuitOnLastWindowClosed(False)
    instance = SingleInstance()
    try:
        if not instance.acquire():
            return 0
    except RuntimeError as exc:
        QMessageBox.information(None, 'DENYED', str(exc))
        return 1
    DATA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, handlers=build_log_handlers(DATA / 'app.log', sys.stderr))
    logging.info('DENYED starting')
    configure_ui(app)
    from ui.main_window import MainWindow
    window = MainWindow(config)
    instance.show_requested.connect(window.show_window)
    # Register restoration only: atexit can run after Qt objects are destroyed.
    atexit.register(window.worker.shutdown_and_restore)
    app.aboutToQuit.connect(window.shutdown)
    def crash_hook(exc_type, value, traceback):
        logging.critical('Unhandled exception')
        window.worker.shutdown_and_restore()
        window.quit_cleanly()
    sys.excepthook = crash_hook
    def thread_crash(args):
        logging.critical('Unhandled background exception')
        window.bridge.action.emit('fatal')
    threading.excepthook = thread_crash
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: window.quit_cleanly())
    heartbeat = QTimer()
    heartbeat.timeout.connect(lambda: None)
    heartbeat.start(200)
    window.show()
    result = app.exec()
    window.shutdown()
    logging.info('DENYED stopped')
    return result


if __name__ == '__main__':
    raise SystemExit(main())
