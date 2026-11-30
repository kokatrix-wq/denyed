from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap


def voice_icon(state: str = 'PTT PRÊT') -> QIcon:
    color = '#a970ff' if state == 'DEAFEN' else '#eba535' if state == 'ERREUR AUDIO' else '#ed4245' if state == 'MUET' else '#3ba55c' if state in {'MICRO ACTIF', 'MICRO LIBRE'} else '#949ba4'
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor('#1e1f22'))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(1, 1, 62, 62, 16, 16)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(25, 10, 14, 29, 7, 7)
    painter.setPen(QPen(QColor(color), 4))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(18, 20, 28, 27, 180 * 16, 180 * 16)
    painter.drawLine(32, 47, 32, 54)
    painter.drawLine(24, 54, 40, 54)
    if state in {'MUET', 'DEAFEN'}:
        painter.drawLine(14, 13, 50, 51)
    painter.end()
    return QIcon(pixmap)
