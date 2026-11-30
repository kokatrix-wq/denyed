from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


from ui.geometry import clamp_window


class VoiceOverlay(QWidget):
    moved = Signal(int, int)

    def __init__(self, config):
        super().__init__()
        self.config = config
        self.state = 'PTT PRÊT'
        self.unlocked = False
        self.drag_offset = None
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.resize(215, 48)
        self.move(config.overlay_x, config.overlay_y)

    def set_unlocked(self, unlocked):
        self.unlocked = unlocked
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, not unlocked)
        self.refresh(self.state)

    def refresh(self, state):
        self.state = state
        self.setWindowOpacity(self.config.overlay_opacity)
        size = (154, 34) if self.config.overlay_compact else (215, 48)
        if (self.width(), self.height()) != size:
            self.resize(*size)
            clamp_window(self)
        visible = self.unlocked or self.config.enable_overlay and (not self.config.overlay_auto_hide or state in {'MICRO ACTIF', 'MUET', 'DEAFEN', 'ERREUR AUDIO'})
        if visible and not self.isVisible():
            clamp_window(self)
        self.setVisible(visible)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(30, 31, 34, 230))
        painter.setPen(QPen(QColor('#5865f2' if self.unlocked else '#42454a'), 2))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 12, 12)
        color = '#a970ff' if self.state == 'DEAFEN' else '#eba535' if self.state == 'ERREUR AUDIO' else '#ed4245' if self.state == 'MUET' else '#3ba55c' if self.state.startswith('MICRO') else '#949ba4'
        painter.setBrush(QColor(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(14, (self.height() - 12) // 2, 12, 12)
        painter.setPen(QColor('#ffffff'))
        painter.drawText(self.rect().adjusted(38, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter, 'Déplacez-moi' if self.unlocked else self.state)

    def mousePressEvent(self, event):
        if self.unlocked and event.button() == Qt.MouseButton.LeftButton:
            self.drag_offset = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self.unlocked and self.drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self.drag_offset)

    def mouseReleaseEvent(self, event):
        if self.drag_offset is not None:
            self.drag_offset = None
            clamp_window(self)
            self.moved.emit(self.x(), self.y())
