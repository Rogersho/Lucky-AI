"""A ring around the mouse while Lucky AI works, with a pulse on every click. It never receives input."""
import time

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import native

SIZE, PULSE = 130, 0.6
ACCENT = "#E08A54"


class Pointer(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(SIZE, SIZE)
        self.pulse_at = 0.0
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.follow)

    def set_active(self, on: bool) -> None:
        if on and not self.isVisible():
            self.follow()
            self.show()
            native.hide_from_screenshots(int(self.winId()))
            self.timer.start()
        elif not on:
            self.timer.stop()
            self.hide()

    def pulse(self) -> None:
        self.pulse_at = time.monotonic()

    def follow(self) -> None:
        self.move(QCursor.pos() - self.rect().center())
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        center = QPointF(self.rect().center())
        color = QColor(ACCENT)
        painter.setPen(QPen(color, 3))
        color.setAlpha(45)
        painter.setBrush(color)
        painter.drawEllipse(center, 22, 22)
        t = (time.monotonic() - self.pulse_at) / PULSE
        if t < 1:
            color.setAlpha(round(255 * (1 - t)))
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(color, 5))
            painter.drawEllipse(center, 22 + 38 * t, 22 + 38 * t)
