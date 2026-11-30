from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QListView, QTabWidget, QVBoxLayout


class ScreenPickerDialog(QDialog):
    def __init__(self, request, parent=None):
        super().__init__(parent)
        self.request = request
        self.chosen = False
        self.setWindowTitle('DENYED — Partager un écran ou une fenêtre')
        self.resize(560, 390)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Choisissez explicitement la source à partager.'))
        self.tabs = QTabWidget()
        self.screens, self.windows = QListView(), QListView()
        self.screens.setModel(request.screensModel())
        self.windows.setModel(request.windowsModel())
        self.tabs.addTab(self.screens, 'Écrans')
        self.tabs.addTab(self.windows, 'Fenêtres')
        layout.addWidget(self.tabs)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        view = self.screens if self.tabs.currentIndex() == 0 else self.windows
        index = view.currentIndex()
        if not index.isValid():
            return
        if view is self.screens:
            self.request.selectScreen(index)
        else:
            self.request.selectWindow(index)
        self.chosen = True
        super().accept()

    def reject(self):
        if not self.chosen:
            self.request.cancel()
        super().reject()
