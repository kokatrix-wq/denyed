from __future__ import annotations

import logging
from dataclasses import fields

from PySide6.QtCore import QObject, Qt, Signal, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QMainWindow, QMenu, QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget

from audio.tone_generator import TonePlayer
from audio.wasapi_worker import WasapiWorker
from browser.discord_view import DiscordView
from hooks.global_input import GlobalInput, input_label
from voice_state import VoiceState
from ui.geometry import clamp_window
from ui.settings_dialog import SettingsDialog
from ui.voice_overlay import VoiceOverlay
from utils.icons import voice_icon


class Controller(QObject):
    voice_changed = Signal(str, bool, str, bool, bool)
    devices_changed = Signal(object)
    audio_error = Signal(str)
    audio_recovered = Signal()
    action = Signal(str)


class MainWindow(QMainWindow):
    def __init__(self, config):
        super().__init__()
        self.config = config
        self.quitting = self.stopped = False
        self.dialog = None
        self.last_active = None
        self.last_error = None
        self.icon_cache = {}
        self.audio_failed = True
        self.current_state = 'PTT PRÊT'
        self.current_policy = (config.mode, False, False)
        self.setWindowTitle('DENYED')
        self.setWindowIcon(voice_icon())
        self.resize(config.window_width, config.window_height)
        self.move(config.window_x, config.window_y)
        clamp_window(self)
        self.bridge = Controller(self)
        self.bridge.voice_changed.connect(self._voice, Qt.ConnectionType.QueuedConnection)
        self.bridge.devices_changed.connect(self._devices)
        self.bridge.audio_error.connect(self._audio_error)
        self.bridge.audio_recovered.connect(self._audio_recovered)
        self.bridge.action.connect(self._action)
        self.tones = TonePlayer(autostart=False)
        self.worker = WasapiWorker(self.bridge.devices_changed.emit, self.bridge.audio_error.emit, self.bridge.audio_recovered.emit, autostart=False)
        self.voice = VoiceState(self.worker, self._queue_voice)
        self.hooks = GlobalInput(self.bridge.action.emit)
        self.overlay = VoiceOverlay(config)
        self.overlay.moved.connect(self._overlay_moved)
        app = QApplication.instance()
        for screen in app.screens():
            self._watch_screen(screen)
        app.screenAdded.connect(self._watch_screen)
        app.screenRemoved.connect(self._queue_clamp)
        self.tray = QSystemTrayIcon(voice_icon(), self)
        self.tray.setToolTip('DENYED')
        self.tray.activated.connect(self._tray_activated)
        self._tray_menu()
        self.tray.show()
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.browser = DiscordView(config, self.notify, self)
        layout.addWidget(self.browser, 1)
        self.bar = QWidget()
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(10, 5, 10, 5)
        self.status = QLabel('Initialisation audio…')
        row.addWidget(self.status, 1)
        for name, callback in [('Paramètres', self.settings), ('Overlay', self.toggle_overlay), ('Deafen', lambda: self.voice.toggle('deafened')), ('Démuter (Secours)', self.emergency)]:
            button = QPushButton(name)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addWidget(self.bar)
        self.setCentralWidget(central)
        shortcut = QShortcut(QKeySequence('Ctrl+Shift+B'), self)
        shortcut.activated.connect(self.toggle_bar)
        self.apply_config()
        self.worker.start()
        self.tones.start()
        try:
            self.hooks.start()
        except Exception:
            logging.exception('Input hooks unavailable')
            self.emergency()
            self.notify('Hooks indisponibles', 'Le micro est passé en mode libre. Redémarrez DENYED.')
        if config.maximized:
            self.showMaximized()

    def _tray_menu(self):
        menu = QMenu(self)
        menu.addAction('Afficher / Masquer', lambda: self.hide() if self.isVisible() else self.show_window())
        modes = menu.addMenu('Mode vocal')
        self.mode_actions = {}
        for label, mode in [('Push-to-Talk', 'ptt'), ('Push-to-Mute', 'ptm'), ('Micro libre', 'open')]:
            action = modes.addAction(label, lambda checked=False, m=mode: self.set_mode(m))
            action.setCheckable(True)
            self.mode_actions[mode] = action
        self.mute_action = menu.addAction('Muet forcé', lambda: self.voice.toggle('forced'))
        self.deafen_action = menu.addAction('Deafen', lambda: self.voice.toggle('deafened'))
        self.mute_action.setCheckable(True)
        self.deafen_action.setCheckable(True)
        menu.addAction('Afficher / Masquer l’overlay', self.toggle_overlay)
        menu.addAction('Afficher / Masquer la barre d’état', self.toggle_bar)
        menu.addAction('Secours — Démuter et passer en mode libre', self.emergency)
        menu.addAction('Paramètres', self.settings)
        menu.addSeparator()
        menu.addAction('Quitter proprement', self.quit_cleanly)
        self.tray.setContextMenu(menu)

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def _watch_screen(self, screen):
        screen.availableGeometryChanged.connect(self._queue_clamp)
        screen.geometryChanged.connect(self._queue_clamp)
        self._queue_clamp()

    def _queue_clamp(self, *_):
        QTimer.singleShot(0, self._clamp_windows)

    def _clamp_windows(self):
        if not self.stopped:
            clamp_window(self)
            clamp_window(self.overlay)

    def showEvent(self, event):
        super().showEvent(event)
        self._queue_clamp()

    def show_window(self):
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def notify(self, title, message):
        if self.config.enable_notifications:
            self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 5000)

    def _action(self, action):
        if self.stopped:
            return
        if action in {'press', 'release'}:
            getattr(self.voice, action)()
        elif action in {'mute', 'deafen'}:
            self.voice.toggle('forced' if action == 'mute' else 'deafened')
        elif action == 'fatal':
            self.quit_cleanly()

    def _queue_voice(self, state, active):
        # VoiceState invokes this callback under its lock, including timer ticks.
        self.bridge.voice_changed.emit(state, active, self.voice.mode, self.voice.forced, self.voice.deafened)

    def _voice(self, state, active, mode=None, forced=None, deafened=None):
        if self.stopped:
            return
        previous_mode, was_forced, was_deafened = self.current_policy
        if mode is None:
            mode, forced, deafened = self.current_policy
        self.current_policy = mode, forced, deafened
        self.current_state = state
        for candidate, action in self.mode_actions.items():
            action.setChecked(candidate == mode)
        self.mute_action.setChecked(forced)
        self.deafen_action.setChecked(deafened)
        if self.audio_failed:
            return
        if self.last_active is not None and self.config.enable_tones:
            if deafened != was_deafened:
                enabled = self.config.tone_deafen
            elif forced != was_forced:
                enabled = self.config.tone_mute
            elif previous_mode == mode == 'ptt' and self.last_active != active:
                enabled = self.config.tone_open if active else self.config.tone_close
            else:
                enabled = False
            if enabled:
                self.tones.play(active)
        self.last_active = active
        self.status.setText(f'● {state}  ·  {mode.upper()}  ·  {input_label(self.config.ptt_key)}')
        if state not in self.icon_cache:
            self.icon_cache[state] = voice_icon(state)
        icon = self.icon_cache[state]
        self.tray.setIcon(icon)
        self.setWindowIcon(icon)
        self.tray.setToolTip(f'DENYED — {state}')
        self.overlay.refresh(state)

    def _audio_error(self, message):
        if self.stopped or message == self.last_error:
            return
        self.last_error = message
        if self.config.enable_tones and self.config.tone_error:
            self.tones.play(False)
        self.audio_failed = True
        self.status.setText('⚠ ' + message)
        self.status.setToolTip(message)
        self.tray.setIcon(voice_icon('ERREUR AUDIO'))
        self.tray.setToolTip('DENYED — ERREUR AUDIO')
        self.overlay.refresh('ERREUR AUDIO')

    def _audio_recovered(self):
        if self.audio_failed:
            self.audio_failed = False
            self.last_error = None
            self.status.setToolTip('')
            self._voice(self.current_state, self.current_state in {'MICRO ACTIF', 'MICRO LIBRE'})

    def _devices(self, devices):
        if self.dialog:
            self.dialog.set_devices(devices)

    def apply_config(self):
        self.hooks.configure(self.config)
        self.tones.configure(self.config.tone_volume)
        self.worker.select_device(self.config.microphone)
        self.voice.configure(self.config.mode, self.config.release_delay)
        self.bar.setVisible(self.config.show_status_bar)
        self._refresh_overlay()

    def _refresh_overlay(self):
        self.overlay.refresh('ERREUR AUDIO' if self.audio_failed else self.current_state)

    def set_mode(self, mode):
        self.config.mode = mode
        self.voice.configure(mode, self.config.release_delay)
        self.save_config()

    def emergency(self):
        self.config.mode = 'open'
        self.voice.emergency()
        self.save_config()

    def toggle_overlay(self):
        self.config.enable_overlay = not self.config.enable_overlay
        self._refresh_overlay()
        self.save_config()

    def toggle_bar(self):
        self.config.show_status_bar = not self.config.show_status_bar
        self.bar.setVisible(self.config.show_status_bar)
        self.save_config()

    def _overlay_moved(self, x, y):
        self.config.overlay_x, self.config.overlay_y = x, y
        self.save_config()

    def save_config(self):
        try:
            self.config.save()
        except OSError:
            logging.exception('Configuration could not be saved')
            self.notify('Configuration', 'Écriture impossible dans le dossier data.')

    def settings(self):
        if self.dialog:
            self.dialog.raise_()
            return
        self.dialog = SettingsDialog(self.config, self.hooks, self.worker, self.emergency, self.overlay, self)
        if self.dialog.exec() == QDialog.DialogCode.Accepted:
            for field in fields(self.config):
                if self.dialog.reset_requested or field.name not in {'overlay_x', 'overlay_y'}:
                    setattr(self.config, field.name, getattr(self.dialog.config, field.name))
            if self.dialog.reset_requested:
                self.showNormal()
                self.resize(self.config.window_width, self.config.window_height)
                self.move(self.config.window_x, self.config.window_y)
                self.overlay.move(self.config.overlay_x, self.config.overlay_y)
                self._clamp_windows()
            self.apply_config()
            self.save_config()
        self.dialog.deleteLater()
        self.dialog = None
        self._refresh_overlay()

    def _save_geometry(self):
        self.config.maximized = self.isMaximized()
        geometry = self.normalGeometry() if self.isMaximized() else self.geometry()
        self.config.window_x, self.config.window_y = geometry.x(), geometry.y()
        self.config.window_width, self.config.window_height = geometry.width(), geometry.height()
        self.save_config()

    def shutdown(self):
        if self.stopped:
            return
        self.stopped = True
        self.voice.close()
        self.hooks.stop()
        self.worker.shutdown_and_restore()
        self.tones.close()
        self.overlay.close()
        self.tray.hide()
        self.browser.shutdown()

    def quit_cleanly(self):
        self.quitting = True
        self.close()

    def closeEvent(self, event):
        self._save_geometry()
        if not self.quitting and self.config.minimize_to_tray and QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()
            event.ignore()
            return
        self.shutdown()
        event.accept()
        QApplication.quit()
