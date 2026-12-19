"""Значок програми: приціл зі стрілкою вгору (варіант 2 з макетів).

Малюємо його кодом, тому окремі файли картинок програмі не потрібні.
Для збірки .exe цей самий малюнок зберігається у файл assets/app.ico (див. build/make_icon.py).
"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

BACK = "#161616"
FRAME = "#2c2c2c"
WHITE = "#ece9e4"
ARROW = "#4cb782"


def draw_icon(size):
    """Намалювати значок розміром size×size пікселів."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 128, size / 128)     # малюємо в координатах 128×128

    small = size <= 24                  # на крихітних розмірах лінії товщі, деталей менше
    p.setPen(QPen(QColor(FRAME), 2) if not small else Qt.NoPen)
    p.setBrush(QColor(BACK))
    p.drawRoundedRect(QRectF(3, 3, 122, 122), 28, 28)

    line = 12 if small else 8
    pen = QPen(QColor(WHITE), line)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    radius = 36 if small else 34
    p.drawEllipse(QPointF(64, 64), radius, radius)
    if not small:
        p.drawLine(QPointF(64, 16), QPointF(64, 36))
        p.drawLine(QPointF(64, 92), QPointF(64, 112))
        p.drawLine(QPointF(16, 64), QPointF(36, 64))
        p.drawLine(QPointF(92, 64), QPointF(112, 64))

    arrow = QPainterPath()
    arrow.moveTo(46, 76)
    arrow.lineTo(64, 54)
    arrow.lineTo(82, 76)
    pen = QPen(QColor(ARROW), 14 if small else 10)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.drawPath(arrow)
    p.end()
    return pixmap


def make_app_icon():
    """QIcon з кількома розмірами — Windows сам вибере потрібний (панель задач, трей, вікно)."""
    icon = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        icon.addPixmap(draw_icon(size))
    return icon
