"""Задній фон вікон: кілька стилів, малюються один раз у картинку (без навантаження при роботі).

Стиль вибирається в «Налаштуваннях» (ключ theme_background) або змінною CS2_BG для тестів.
Картки і таблиці трохи прозорі, тож фон ледь проступає крізь них — ефект «скла».
"""
import math
import os
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget

from ui import theme

BACKGROUNDS = {
    "glow": "Сяйво",
    "dots": "Сітка з точок",
    "waves": "Хвилі",
    "gradient": "Градієнт",
    "mesh": "Кольорові плями",
    "plain": "Без візерунка",
}
BACKGROUND_KEY = "theme_background"
DEFAULT_BACKGROUND = "mesh"


def chosen_background():
    name = os.environ.get("CS2_BG")
    if not name:
        try:
            import db
            name = db.get_setting(BACKGROUND_KEY)
        except Exception:
            name = None
    return name if name in BACKGROUNDS else DEFAULT_BACKGROUND


def _with_alpha(color, alpha):
    c = QColor(color)
    c.setAlpha(alpha)
    return c


def _glow(p, center, radius, color, alpha):
    g = QRadialGradient(center, radius)
    g.setColorAt(0, _with_alpha(color, alpha))
    g.setColorAt(0.55, _with_alpha(color, int(alpha * 0.35)))
    g.setColorAt(1, _with_alpha(color, 0))
    p.fillRect(QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2), g)


def paint_background(p, w, h, style):
    bg = QColor(theme.BG)
    accent = QColor(theme.ACCENT)
    second = QColor(theme.PALETTES[theme.PALETTE_NAME].get("ACCENT_2", "#c084fc"))
    p.fillRect(QRectF(0, 0, w, h), bg)
    if style == "plain":
        return
    if style in ("glow", "dots", "waves"):
        _glow(p, QPointF(w * 0.12, -h * 0.05), max(w, h) * 0.6, accent, 90)
        _glow(p, QPointF(w * 0.95, h * 1.02), max(w, h) * 0.55, second, 70)
        if style == "glow":
            _glow(p, QPointF(w * 0.62, h * 0.38), max(w, h) * 0.35, accent, 30)
    if style == "mesh":
        m = max(w, h)
        _glow(p, QPointF(w * 0.18, h * 0.15), m * 0.45, accent, 95)
        _glow(p, QPointF(w * 0.78, h * 0.12), m * 0.4, second, 80)
        _glow(p, QPointF(w * 0.55, h * 0.85), m * 0.45, QColor("#3fb8d8"), 55)
        _glow(p, QPointF(w * 0.05, h * 0.95), m * 0.3, second, 50)
    if style == "dots":
        p.setPen(Qt.NoPen)
        step = 22
        for y in range(step // 2, int(h), step):
            for x in range(step // 2, int(w), step):
                # точки яскравіші біля верхнього лівого кута і згасають донизу
                fade = max(0.0, 1 - (y / h) * 0.85 - (x / w) * 0.3)
                p.setBrush(_with_alpha("#ffffff", int(16 + 34 * fade)))
                p.drawEllipse(QPointF(x, y), 1.2, 1.2)
    if style == "waves":
        rnd = random.Random(7)
        for i in range(14):
            base = h * (0.18 + i * 0.06)
            amp = 18 + rnd.random() * 26
            freq = 1.2 + rnd.random() * 1.1
            phase = rnd.random() * math.pi * 2
            path = QPainterPath(QPointF(0, base))
            for x in range(0, int(w) + 20, 20):
                path.lineTo(x, base + amp * math.sin(x / w * math.pi * freq + phase)
                            + amp * 0.4 * math.sin(x / w * math.pi * freq * 2.7 + phase * 1.3))
            color = accent if i % 2 == 0 else second
            p.setPen(QPen(_with_alpha(color, 60 - i * 3), 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
    if style == "gradient":
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0, _with_alpha(accent, 85))
        g.setColorAt(0.5, _with_alpha(bg, 0))
        g.setColorAt(1, _with_alpha(second, 75))
        p.fillRect(QRectF(0, 0, w, h), g)
    # легка віньєтка по краях
    v = QRadialGradient(QPointF(w / 2, h / 2), max(w, h) * 0.75)
    v.setColorAt(0.6, _with_alpha("#000000", 0))
    v.setColorAt(1, _with_alpha("#000000", 70))
    p.fillRect(QRectF(0, 0, w, h), v)


class Backdrop(QWidget):
    """Віджет-підкладка: малює фон за всім вмістом вікна."""

    def __init__(self, parent=None, style=None):
        super().__init__(parent)
        self.style_name = style or chosen_background()
        self.cache = None
        self.setAttribute(Qt.WA_StyledBackground, False)

    def resizeEvent(self, event):
        self.cache = None
        super().resizeEvent(event)

    def paintEvent(self, _event):
        dpr = self.devicePixelRatioF()
        if self.cache is None or self.cache.size() != self.size() * dpr:
            self.cache = QPixmap(self.size() * dpr)
            self.cache.setDevicePixelRatio(dpr)
            painter = QPainter(self.cache)
            painter.setRenderHint(QPainter.Antialiasing)
            paint_background(painter, self.width(), self.height(), self.style_name)
            painter.end()
        p = QPainter(self)
        p.drawPixmap(0, 0, self.cache)
        p.end()
