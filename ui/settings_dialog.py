from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSlider, QTabWidget, QVBoxLayout, QWidget

from config import Config, DATA, TRUSTED_HOSTS
from utils.diagnostics import diagnostic_report
from hooks.global_input import input_label
from utils.win_privileges import system_info


class SettingsDialog(QDialog):
    captured = Signal(str, object, str)

    def __init__(self, config, hooks, worker, emergency, overlay, parent=None):
        super().__init__(parent)
        self.original, self.config = config, replace(config)
        self.hooks, self.worker, self.overlay = hooks, worker, overlay
        self.finished_capture = False
        self.controls = {}
        self.capture_buttons = {}
        self.setWindowTitle('DENYED — Paramètres')
        self.resize(660, 610)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        vocal, shortcuts, tones, interface, advanced = (self._tab(name) for name in
            ('Audio & Micro', 'Raccourcis', 'Bips & Retours', 'Overlay', 'Application & Diagnostic'))
        self.devices = QComboBox()
        self.devices.addItem('Périphérique par défaut Windows', 'default')
        if config.microphone != 'default':
            self.devices.addItem(config.microphone, config.microphone)
            self.devices.setCurrentIndex(1)
        refresh = QPushButton('Actualiser')
        refresh.clicked.connect(worker.enumerate_devices)
        device_row = QHBoxLayout()
        device_row.addWidget(self.devices, 1)
        device_row.addWidget(refresh)
        vocal.addRow('Microphone WASAPI', device_row)
        self.mode = QComboBox()
        for label, value in [('Push-to-Talk', 'ptt'), ('Push-to-Mute', 'ptm'), ('Micro libre', 'open')]:
            self.mode.addItem(label, value)
        self.mode.setCurrentIndex(self.mode.findData(config.mode))
        vocal.addRow('Mode vocal', self.mode)
        for name, label in [('ptt_key', 'PTT / PTM'), ('mute_key', 'Muet forcé'), ('deafen_key', 'Deafen')]:
            row = QHBoxLayout()
            button = QPushButton(input_label(getattr(config, name)))
            button.clicked.connect(lambda checked=False, n=name: self.capture(n))
            clear = QPushButton('Effacer')
            clear.clicked.connect(lambda checked=False, n=name: self._captured(n, '', 'Aucun'))
            row.addWidget(button, 1)
            row.addWidget(clear)
            shortcuts.addRow(label, row)
            self.capture_buttons[name] = button
        self.capture_hint = QLabel('Une touche ou un bouton latéral X1/X2. Échap annule la capture.')
        self.capture_hint.setWordWrap(True)
        shortcuts.addRow(self.capture_hint)
        self._slider(vocal, 'Délai de relâchement (ms)', 'release_delay', 0, 1000, 1)
        self._check(tones, 'Activer les bips', 'enable_tones')
        self._slider(tones, 'Volume (%)', 'tone_volume', 0, 100, 100)
        for name, label in [('tone_open', 'Ouverture PTT'), ('tone_close', 'Fermeture PTT'),
                            ('tone_mute', 'Muet forcé'), ('tone_deafen', 'Deafen'),
                            ('tone_error', 'Alerte audio')]:
            self._check(tones, label, name)
        test = QPushButton('Tester le bip')
        test.clicked.connect(self._preview_tone)
        tones.addRow(test)
        rescue = QPushButton('Réinitialiser / Démuter le micro')
        def rescue_micro():
            emergency()
            self.mode.setCurrentIndex(self.mode.findData('open'))
        rescue.clicked.connect(rescue_micro)
        vocal.addRow(rescue)
        note = QLabel('Le mute matériel affecte toutes les applications utilisant ce micro.\nLes états indiquent l’ouverture du micro, pas une détection de parole.')
        note.setWordWrap(True)
        vocal.addRow(note)
        self._check(interface, 'Activer l’overlay', 'enable_overlay')
        self._slider(interface, 'Opacité (%)', 'overlay_opacity', 20, 100, 100)
        self._check(interface, 'Masquer l’overlay au repos', 'overlay_auto_hide')
        self._check(interface, 'Taille compacte', 'overlay_compact')
        unlock = QPushButton('Déverrouiller / verrouiller la position')
        unlock.clicked.connect(self._unlock)
        interface.addRow(unlock)
        for title, key in [('Réduire dans le Tray à la fermeture', 'minimize_to_tray'), ('Afficher la barre d’état', 'show_status_bar'), ('Notifications Windows', 'enable_notifications')]:
            self._check(advanced, title, key)
        self._check(advanced, 'Accélération GPU (redémarrage requis)', 'hardware_acceleration')
        self.host = QComboBox()
        self.host.addItems(sorted(TRUSTED_HOSTS))
        self.host.setCurrentText(config.discord_host)
        advanced.addRow('Discord (redémarrage requis)', self.host)
        info = QLabel(system_info())
        info.setWordWrap(True)
        advanced.addRow(info)
        folder = QPushButton('Ouvrir data / journaux')
        folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(DATA))))
        advanced.addRow(folder)
        copy = QPushButton('Copier le rapport de diagnostic assaini')
        copy.clicked.connect(self._copy_report)
        advanced.addRow(copy)
        self.report_status = QLabel()
        advanced.addRow(self.report_status)
        reset = QPushButton('Restaurer les paramètres par défaut')
        reset.clicked.connect(self._reset)
        advanced.addRow(reset)
        self.reset_requested = False
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.captured.connect(self._captured)
        worker.enumerate_devices()

    def _copy_report(self):
        report = diagnostic_report(self.original.mode, self.worker.metrics(), DATA / 'app.log')
        QApplication.clipboard().setText(report)
        self.report_status.setText('Rapport copié dans le presse-papiers.')

    def _preview_tone(self):
        slider, scale = self.controls['tone_volume']
        self.parent().tones.preview(True, slider.value() / scale)

    def _reset(self):
        answer = QMessageBox.question(
            self, 'Restaurer les paramètres',
            'Rétablir les réglages par défaut ? Cliquez ensuite sur Enregistrer pour les appliquer.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.reset_requested = True
        self.hooks.cancel_capture()
        self.overlay.set_unlocked(False)
        self.config = Config()
        self.devices.setCurrentIndex(self.devices.findData(self.config.microphone))
        self.mode.setCurrentIndex(self.mode.findData(self.config.mode))
        self.host.setCurrentText(self.config.discord_host)
        for name, (control, scale) in self.controls.items():
            value = getattr(self.config, name)
            if isinstance(control, QCheckBox):
                control.setChecked(value)
            else:
                control.setValue(round(value * scale))
        for name, button in self.capture_buttons.items():
            button.setText(input_label(getattr(self.config, name)))
        self.capture_hint.setText('Raccourcis par défaut rétablis.')

    def _tab(self, name):
        widget = QWidget()
        form = QFormLayout(widget)
        form.setVerticalSpacing(15)
        self.tabs.addTab(widget, name)
        return form

    def _check(self, form, label, name):
        control = QCheckBox(label)
        control.setChecked(getattr(self.config, name))
        self.controls[name] = (control, 1)
        form.addRow(control)

    def _slider(self, form, label, name, low, high, scale):
        row = QHBoxLayout()
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(low, high)
        slider.setValue(round(getattr(self.config, name) * scale))
        value = QLabel(str(slider.value()))
        slider.valueChanged.connect(lambda v: value.setText(str(v)))
        row.addWidget(slider)
        row.addWidget(value)
        form.addRow(label, row)
        self.controls[name] = (slider, scale)

    def capture(self, name):
        for key, button in self.capture_buttons.items():
            button.setText(input_label(getattr(self.config, key)))
        self.capture_buttons[name].setText('Appuyez… (Échap pour annuler)')
        self.hooks.start_capture(lambda value, label: self.captured.emit(name, value, label))

    def _captured(self, name, value, label):
        if self.finished_capture:
            return
        if value and any(getattr(self.config, key) == value for key in self.capture_buttons if key != name):
            self.capture_hint.setText('Conflit : ce raccourci est déjà attribué. Choisissez-en un autre.')
            self.capture_buttons[name].setText(input_label(getattr(self.config, name)))
            return
        self.capture_hint.setText('Capture annulée.' if value is None else 'Raccourci mis à jour.')
        if value is None:
            self.capture_buttons[name].setText(input_label(getattr(self.config, name)))
            return
        setattr(self.config, name, value)
        self.capture_buttons[name].setText(label)

    def set_devices(self, devices):
        selected = self.devices.currentData()
        self.devices.clear()
        for device_id, label in devices:
            self.devices.addItem(label, device_id)
        if self.devices.findData(selected) < 0:
            self.devices.addItem('Indisponible : ' + selected, selected)
        self.devices.setCurrentIndex(self.devices.findData(selected))

    def _unlock(self):
        self.controls['enable_overlay'][0].setChecked(True)
        self.overlay.set_unlocked(not self.overlay.unlocked)

    def accept(self):
        self.config.microphone = self.devices.currentData()
        self.config.mode = self.mode.currentData()
        self.config.discord_host = self.host.currentText()
        for name, (control, scale) in self.controls.items():
            value = control.isChecked() if isinstance(control, QCheckBox) else control.value() if scale == 1 else control.value() / scale
            setattr(self.config, name, value)
        keys = [getattr(self.config, key) for key in self.capture_buttons if getattr(self.config, key)]
        if len(keys) != len(set(keys)):
            QMessageBox.warning(self, 'Raccourcis', 'Choisissez des raccourcis distincts.')
            return
        self.config.validate()
        super().accept()

    def done(self, result):
        self.finished_capture = True
        self.hooks.cancel_capture()
        self.overlay.set_unlocked(False)
        super().done(result)
