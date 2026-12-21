"""Зимовий настрій: сніг, що падає, і снігові шапки на картках та фото.

* SnowOverlay — прозорий шар поверх вікна. Не перехоплює мишку, тож кнопки й таблиці
  працюють як завжди. Сніжинки мають три «глибини» (далекі дрібні й повільні,
  близькі більші й розмиті), м'яко погойдуються і летять під легким вітром.
  Перемальовуються лише маленькі ділянки навколо сніжинок, тож процесор майже не
  навантажується; коли вікно згорнуте чи сховане в трей — сніг зупиняється.
* Снігові шапки малюються зверху на кожній картці (QFrame#Card) і на фото предметів.

Налаштування «Сніг» (ключ snow): off / light / heavy, змінна CS2_SNOW — для тестів.
"""
import math
import os
import random

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPixmap, QRadialGradient, QRegion
from PySide6.QtWidgets import QFrame, QWidget

SNOW_KEY = "snow"
SNOW_MODES = {"light": "Легкий сніг", "heavy": "Снігопад", "off": "Вимкнено"}
DEFAULT_SNOW = "light"
FLAKES = {"light": 70, "heavy": 160, "off": 0}
FPS = 30

_mode_cache = None


def snow_mode():
    global _mode_cache
    if _mode_cache is None:
        name = os.environ.get("CS2_SNOW")
        if not name:
            try:
                import db
                name = db.get_setting(SNOW_KEY)
            except Exception:
                name = None
        _mode_cache = name if name in SNOW_MODES else DEFAULT_SNOW
    return _mode_cache


def snow_enabled():
    return snow_mode() != "off"


# ------------------------------------------------------------------ снігова шапка

def cap_path(x, y, width, seed, thick=6.0, drips=True):
    """Контур снігової шапки вздовж верхнього краю (x..x+width на висоті y).

    Зверху сніг трохи горбиться над краєм, знизу — нерівний край з бурульками-краплями.
    """
    rnd = random.Random(seed)
    path = QPainterPath()
    if width < 24:
        return path
    step = 9.0
    n = max(4, int(width / step))
    left, right = x, x + width
    # верхній край: горбики (вище за лінію картки)
    top = []
    phase = rnd.random() * 6.28
    for i in range(n + 1):
        t = i / n
        taper = math.sin(math.pi * t) ** 0.6          # на кінцях шапка тоншає до нуля
        bump = (0.6 + 0.3 * math.sin(t * 7 + phase) + 0.1 * rnd.random()) * thick * 0.7
        top.append(QPointF(left + width * t, y - bump * taper))
    # нижній край: хвиляста лінія + кілька крапель
    bottom = []
    drip_at = set(rnd.sample(range(2, n - 1), min(max(1, n // 14), max(0, n - 3)))) if drips and n > 6 else set()
    for i in range(n, -1, -1):
        t = i / n
        taper = math.sin(math.pi * t) ** 0.6
        depth = (0.45 + 0.35 * math.sin(t * 13 + phase * 1.7) + 0.2 * rnd.random()) * thick * 0.6
        if i in drip_at:
            depth += thick * (1.0 + rnd.random() * 0.7)
        elif i - 1 in drip_at or i + 1 in drip_at:
            depth += thick * 0.35          # округла «крапля», а не гострий шип
        bottom.append(QPointF(left + width * t, y + depth * taper))
    path.moveTo(left, y)
    _smooth(path, top)
    path.lineTo(right, y)
    _smooth(path, bottom)
    path.closeSubpath()
    return path


def _smooth(path, points):
    """Плавна крива через точки (середини відрізків як опорні точки)."""
    if not points:
        return
    path.lineTo(points[0])
    for a, b in zip(points, points[1:]):
        mid = QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)
        path.quadTo(a, mid)
    path.lineTo(points[-1])


def paint_cap(p, x, y, width, seed, thick=6.0, drips=True):
    path = cap_path(x, y, width, seed, thick, drips)
    if path.isEmpty():
        return
    p.save()
    p.setPen(Qt.NoPen)
    # м'яка тінь під снігом
    p.translate(0, 1.6)
    p.fillPath(path, QColor(0, 0, 20, 60))
    p.translate(0, -1.6)
    g = QLinearGradient(0, y - thick, 0, y + thick * 1.6)
    g.setColorAt(0, QColor(255, 255, 255, 250))
    g.setColorAt(0.55, QColor(240, 244, 255, 240))
    g.setColorAt(1, QColor(200, 212, 245, 225))
    p.fillPath(path, g)
    # блиск зверху
    p.setClipPath(path)
    shine = QLinearGradient(0, y - thick, 0, y)
    shine.setColorAt(0, QColor(255, 255, 255, 120))
    shine.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillRect(QRectF(x, y - thick, width, thick), shine)
    p.restore()


def add_photo_cap(p, width, height, radius):
    """Маленька шапка зверху на фото предмета (викликається при підготовці фото)."""
    if not snow_enabled() or width < 40:
        return
    thick = max(3.0, min(6.0, height * 0.07))
    paint_cap(p, radius * 0.6, thick * 0.75, width - radius * 1.2, int(width * 7 + height), thick, drips=width > 90)


# ------------------------------------------------------------------ сніжинки

def _sprite(radius, soft):
    """Готова картинка сніжинки (кругла, з м'яким краєм)."""
    size = int(radius * 2 + 4)
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QPointF(size / 2, size / 2)
    g = QRadialGradient(c, radius + 1)
    g.setColorAt(0, QColor(255, 255, 255, 255))
    g.setColorAt(0.45 if soft else 0.7, QColor(240, 245, 255, 210))
    g.setColorAt(1, QColor(230, 238, 255, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(c, radius + 1, radius + 1)
    p.end()
    return pm


class Flake:
    __slots__ = ("x", "y", "speed", "sway", "phase", "layer", "alpha", "rect")


class SnowOverlay(QWidget):
    """Прозорий шар із падаючим снігом і шапками на картках."""

    LAYERS = (  # радіус, швидкість (пікс/с), прозорість, розмитість
        (1.1, 22, 120, False),
        (1.7, 38, 170, False),
        (2.6, 60, 200, True),
    )

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.sprites = [_sprite(r, soft) for r, _s, _a, soft in self.LAYERS]
        self.flakes = []
        self.cards = []        # (QRect у координатах шару, seed)
        self.wind = 0.0
        self.t = 0.0
        self.count = FLAKES.get(snow_mode(), 0)
        host.installEventFilter(self)
        self.setGeometry(host.rect())
        self.raise_()

        self.timer = QTimer(self)
        self.timer.setInterval(int(1000 / FPS))
        self.timer.timeout.connect(self.tick)
        self.card_timer = QTimer(self)
        self.card_timer.setInterval(400)
        self.card_timer.timeout.connect(self.refresh_cards)
        if self.count:
            self.timer.start()
            self.card_timer.start()
        else:
            self.hide()

    # ---------------------------------------------------- розміри й картки

    def eventFilter(self, obj, event):
        if obj is self.host and event.type() == QEvent.Resize:
            self.setGeometry(self.host.rect())
            self.raise_()
            self.reseed()
            self.refresh_cards()
        elif obj is self.host and event.type() == QEvent.ChildAdded:
            QTimer.singleShot(0, self.raise_)
        return False

    def reseed(self):
        w, h = max(self.width(), 1), max(self.height(), 1)
        rnd = random.Random()
        old = len(self.flakes)
        while len(self.flakes) < self.count:
            f = Flake()
            f.layer = rnd.choices((0, 1, 2), weights=(5, 3, 1.4))[0]
            f.x = rnd.random() * w
            f.y = rnd.random() * h if old == 0 else -10.0
            f.speed = self.LAYERS[f.layer][1] * (0.75 + rnd.random() * 0.5)
            f.sway = 6 + rnd.random() * 18
            f.phase = rnd.random() * 6.28
            f.alpha = self.LAYERS[f.layer][2] / 255 * (0.7 + rnd.random() * 0.3)
            f.rect = QRect()
            self.flakes.append(f)

    def refresh_cards(self):
        if not self.isVisible():
            return
        found = []
        for card in self.host.findChildren(QFrame, "Card"):
            if not card.isVisible() or card.width() < 60:
                continue
            top_left = card.mapTo(self.host, card.rect().topLeft())
            r = QRect(top_left, card.size())
            # картка частково прокручена за межі видимої області — шапку не малюємо
            clip = card.visibleRegion().boundingRect()
            if clip.isEmpty() or clip.top() > 0:
                continue
            found.append((r, card.width() * 31 + card.height()))
        found.sort(key=lambda item: (item[0].y(), item[0].x()))
        if found != self.cards:
            dirty = QRegion()
            for r, _seed in self.cards + found:
                dirty += QRect(r.x() - 2, r.y() - 12, r.width() + 4, 34)
            self.cards = found
            self.update(dirty)

    # ---------------------------------------------------- анімація

    def tick(self):
        win = self.window()
        if not win.isVisible() or win.isMinimized() or not self.isVisible():
            return
        if not self.flakes:
            self.reseed()
        dt = 1 / FPS
        self.t += dt
        self.wind = 8 * math.sin(self.t * 0.13) + 4 * math.sin(self.t * 0.41)
        w, h = self.width(), self.height()
        dirty = QRegion()
        for f in self.flakes:
            if not f.rect.isNull():
                dirty += f.rect
            f.y += f.speed * dt
            f.phase += dt * (0.8 + f.layer * 0.25)
            f.x += (self.wind * (0.5 + f.layer * 0.4)) * dt
            if f.y > h + 8:
                f.y = -8
                f.x = random.random() * w
            if f.x < -20:
                f.x += w + 40
            elif f.x > w + 20:
                f.x -= w + 40
            px = f.x + math.sin(f.phase) * f.sway
            size = self.sprites[f.layer].width() // 2
            f.rect = QRect(int(px - size / 2) - 1, int(f.y - size / 2) - 1, size + 2, size + 2)
            dirty += f.rect
        self.update(dirty)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        area = event.rect()
        for r, seed in self.cards:
            band = QRect(r.x(), r.y() - 12, r.width(), 34)
            if band.intersects(area):
                paint_cap(p, r.x() + 8, r.y() + 0.5, r.width() - 16, seed, thick=8)
        for f in self.flakes:
            if f.rect.isNull() or not f.rect.intersects(area):
                continue
            p.setOpacity(f.alpha)
            p.drawPixmap(f.rect.x() + 1, f.rect.y() + 1, self.sprites[f.layer])
        p.end()


def attach_snow(host):
    """Додати сніг поверх віджета host (центральний віджет вікна)."""
    if not snow_enabled():
        return None
    return SnowOverlay(host)
