from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication


def clamp_rect(frame: QRect, areas: list[QRect]) -> QRect:
    """Keep the whole frame on the screen with the largest visible portion."""
    if not areas:
        return QRect(frame)

    def overlap(area: QRect) -> int:
        visible = frame.intersected(area)
        return visible.width() * visible.height() if not visible.isEmpty() else 0

    area = max(areas, key=overlap)
    result = QRect(frame)
    result.setWidth(min(frame.width(), area.width()))
    result.setHeight(min(frame.height(), area.height()))
    result.moveLeft(max(area.left(), min(frame.left(), area.right() - result.width() + 1)))
    result.moveTop(max(area.top(), min(frame.top(), area.bottom() - result.height() + 1)))
    return result


def clamp_window(window) -> None:
    if window.isMaximized() or window.isFullScreen():
        return
    frame = window.frameGeometry()
    target = clamp_rect(frame, [s.availableGeometry() for s in QApplication.screens()])
    if target == frame:
        return
    if target.size() != frame.size():
        window.resize(window.size() + target.size() - frame.size())
    window.move(target.topLeft())
