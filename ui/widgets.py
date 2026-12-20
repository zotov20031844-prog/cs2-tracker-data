"""Спільні елементи інтерфейсу: фото скінів, міні-графіки в таблицях, панель «Де продати дорожче».

* IconCache — картинки предметів: беруться з диска (data/icons), а яких немає — тихо
  докачуються у фоні зі Steam (по кілька одночасно) і одразу з'являються в таблицях.
* PhotoDelegate / SparklineDelegate — як малювати фото і міні-графік у клітинці таблиці.
* SellPanel — картка «Де продати дорожче» зі смужками по маркетах для вибраного скіна.
"""
import hashlib
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QSizePolicy, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

import currency
import db
from api import steam
from ui.theme import BORDER, GREEN, MUTED, RED, SURFACE_2, TEXT, TEXT_2

ICON_DIR = os.path.join(db.DATA_DIR, "icons")
PHOTO_ROLE = Qt.UserRole + 20      # icon_url предмета
SPARK_ROLE = Qt.UserRole + 21      # список цін для міні-графіка


def icon_path(icon_url):
    name = hashlib.sha1(icon_url.encode("utf-8")).hexdigest() + ".png"
    return os.path.join(ICON_DIR, name)


# ---------------------------------------------------------------- картинки

class IconCache(QObject):
    """Один на всю програму. pixmap(url) повертає картинку або None (і ставить її в чергу)."""

    loaded = Signal(str)
    _instance = None
    MAX_IN_MEMORY = 4000

    @classmethod
    def instance(cls):
        if cls._instance is None:
            cls._instance = IconCache()
        return cls._instance

    def __init__(self):
        super().__init__()
        self.memory = {}
        self.failed = set()
        self.pending = set()
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="icons")
        self.stopped = False

    def pixmap(self, icon_url):
        if not icon_url:
            return None
        pix = self.memory.get(icon_url)
        if pix is not None:
            return pix
        path = icon_path(icon_url)
        if os.path.exists(path):
            pix = QPixmap(path)
            if not pix.isNull():
                if len(self.memory) > self.MAX_IN_MEMORY:
                    self.memory.clear()
                self.memory[icon_url] = pix
                return pix
        self.request(icon_url)
        return None

    def request(self, icon_url):
        with self.lock:
            if self.stopped or icon_url in self.pending or icon_url in self.failed:
                return
            self.pending.add(icon_url)
        self.pool.submit(self._download, icon_url)

    def _download(self, icon_url):
        content = steam.download_image(icon_url)
        ok = False
        if content:
            try:
                os.makedirs(ICON_DIR, exist_ok=True)
                with open(icon_path(icon_url), "wb") as f:
                    f.write(content)
                ok = True
            except OSError:
                ok = False
        with self.lock:
            self.pending.discard(icon_url)
            if not ok:
                self.failed.add(icon_url)
        if ok and not self.stopped:
            self.loaded.emit(icon_url)

    def shutdown(self):
        self.stopped = True
        self.pool.shutdown(wait=False, cancel_futures=True)


def rounded_photo(pix, width, height, radius=6):
    """Фото на темній плашці із заокругленими кутами (як у макеті)."""
    canvas = QPixmap(width, height)
    canvas.fill(Qt.transparent)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, width, height), radius, radius)
    p.fillPath(path, QColor(SURFACE_2))
    if pix is not None and not pix.isNull():
        scaled = pix.scaled(int(width * 0.92), int(height * 0.92), Qt.KeepAspectRatio,
                            Qt.SmoothTransformation)
        p.drawPixmap(int((width - scaled.width()) / 2), int((height - scaled.height()) / 2), scaled)
    p.end()
    return canvas


class PhotoDelegate(QStyledItemDelegate):
    """Клітинка з фото предмета (icon_url береться з PHOTO_ROLE)."""

    def __init__(self, parent=None, size=QSize(64, 46)):
        super().__init__(parent)
        self.size = size

    def paint(self, painter, option, index):
        self.initStyleOption(option, index)
        option.text = ""
        option.icon = option.icon.__class__()
        option.widget.style().drawControl(QStyle.CE_ItemViewItem, option, painter, option.widget)
        url = index.data(PHOTO_ROLE)
        pix = IconCache.instance().pixmap(url) if url else None
        w, h = self.size.width(), self.size.height()
        r = option.rect
        x = r.x() + (r.width() - w) // 2
        y = r.y() + (r.height() - h) // 2
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, w, h), 6, 6)
        painter.fillPath(path, QColor(SURFACE_2))
        if pix is not None:
            scaled = pix.scaled(int(w * 0.94), int(h * 0.94), Qt.KeepAspectRatio,
                                Qt.SmoothTransformation)
            painter.drawPixmap(x + (w - scaled.width()) // 2, y + (h - scaled.height()) // 2, scaled)
        painter.restore()

    def sizeHint(self, option, index):
        return QSize(self.size.width() + 12, self.size.height() + 8)


# ---------------------------------------------------------------- міні-графіки

def trend_color(values, muted=False):
    if muted or not values or len(values) < 2:
        return QColor(MUTED)
    if values[-1] > values[0] * 1.0005:
        return QColor(GREEN)
    if values[-1] < values[0] * 0.9995:
        return QColor(RED)
    return QColor(MUTED)


def paint_sparkline(painter, rect, values, color, fill=True, width=1.6):
    """Намалювати лінію з легкою заливкою донизу в межах rect."""
    if not values or len(values) < 2:
        return
    lo, hi = min(values), max(values)
    span = (hi - lo) or (abs(hi) * 0.01 or 1)
    n = len(values)
    left, top, w, h = rect.x(), rect.y() + 2, rect.width(), rect.height() - 4
    points = [QPointF(left + i * w / (n - 1), top + h * (1 - (v - lo) / span)) for i, v in enumerate(values)]
    line = QPainterPath(points[0])
    for pt in points[1:]:
        line.lineTo(pt)
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    if fill:
        area = QPainterPath(line)
        area.lineTo(points[-1].x(), rect.bottom())
        area.lineTo(points[0].x(), rect.bottom())
        area.closeSubpath()
        gradient = QLinearGradient(0, rect.top(), 0, rect.bottom())
        top_color = QColor(color)
        top_color.setAlpha(70)
        bottom_color = QColor(color)
        bottom_color.setAlpha(0)
        gradient.setColorAt(0, top_color)
        gradient.setColorAt(1, bottom_color)
        painter.fillPath(area, gradient)
    pen = QPen(color, width)
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.drawPath(line)
    painter.restore()


class SparklineDelegate(QStyledItemDelegate):
    """Клітинка з міні-графіком тренду (дані — SPARK_ROLE)."""

    def paint(self, painter, option, index):
        self.initStyleOption(option, index)
        values = index.data(SPARK_ROLE)
        option.text = "" if values else option.text
        option.widget.style().drawControl(QStyle.CE_ItemViewItem, option, painter, option.widget)
        if not values:
            return
        muted = bool(index.data(Qt.UserRole + 3))     # «сміття» в «Моїх скінах»
        rect = option.rect.adjusted(10, 9, -10, -9)
        paint_sparkline(painter, rect, values, trend_color(values, muted))


# ---------------------------------------------------------------- «Де продати дорожче»

class BarsWidget(QWidget):
    """Рядки «маркет ▬▬▬▬ ціна», найвигідніший — зеленим."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_rows(self, rows):
        self.rows = rows      # [(назва, ціна в доларах)], від найвищої
        self.setFixedHeight(max(len(rows), 1) * 26)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.rows:
            p.setPen(QColor(MUTED))
            p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, "Ордерів на купівлю поки немає")
            return
        top = max(v for _, v in self.rows) or 1
        label_w, value_w = 100, 86
        bar_left = label_w
        bar_w = max(self.width() - label_w - value_w - 10, 20)
        for i, (name, value) in enumerate(self.rows):
            y = i * 26
            best = i == 0
            p.setPen(QColor(TEXT_2))
            p.drawText(QRectF(0, y, label_w, 26), Qt.AlignLeft | Qt.AlignVCenter, name)
            track = QRectF(bar_left, y + 9, bar_w, 8)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(SURFACE_2))
            p.drawRoundedRect(track, 4, 4)
            p.setBrush(QColor(GREEN) if best else QColor("#6c6a65"))
            p.drawRoundedRect(QRectF(bar_left, y + 9, bar_w * value / top, 8), 4, 4)
            p.setPen(QColor(GREEN) if best else QColor(TEXT))
            p.drawText(QRectF(self.width() - value_w, y, value_w, 26), Qt.AlignRight | Qt.AlignVCenter,
                       currency.money(value))
        p.end()


class SellPanel(QFrame):
    """Картка «Де продати дорожче» для одного скіна."""

    def __init__(self, parent=None, title="Де продати дорожче"):
        super().__init__(parent)
        self.setObjectName("Card")
        self.name = None
        self.icon_url = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        caption = QLabel(title)
        caption.setObjectName("SectionTitle")
        head = QHBoxLayout()
        self.photo = QLabel()
        self.photo.setFixedSize(58, 42)
        self.item_label = QLabel("Виберіть скін у таблиці")
        self.item_label.setObjectName("CardNote")
        self.item_label.setWordWrap(True)
        head.addWidget(self.photo)
        head.addWidget(self.item_label, 1)
        self.bars = BarsWidget()
        self.note = QLabel()
        self.note.setObjectName("CardNote")
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.RichText)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {BORDER};")
        layout.addWidget(caption)
        layout.addLayout(head)
        layout.addWidget(self.bars)
        layout.addStretch(1)
        layout.addWidget(line)
        layout.addWidget(self.note)
        IconCache.instance().loaded.connect(self._on_icon)
        self.show_item(None)

    def _on_icon(self, url):
        if url == self.icon_url:
            self._set_photo()

    def _set_photo(self):
        pix = IconCache.instance().pixmap(self.icon_url)
        self.photo.setPixmap(rounded_photo(pix, 58, 42))

    def show_item(self, name, icon_url=None):
        self.name = name
        self.icon_url = icon_url
        self._set_photo()
        if not name:
            self.item_label.setText("Виберіть скін у таблиці")
            self.bars.set_rows([])
            self.note.setText("")
            return
        self.item_label.setText(name)
        prices = db.get_item_prices(name)
        orders = sorted(((p["title"], p["buy_order"]) for p in prices if p["buy_order"]),
                        key=lambda r: -r[1])[:6]
        self.bars.set_rows(orders)
        buys = [(p["price"], p["title"]) for p in prices if p["price"]]
        if buys:
            price, where = min(buys)
            text = f"Купити найдешевше: <b style='color:{TEXT}'>{currency.money(price)}</b> на {where}"
            if orders:
                spread = db.percent_change(price, orders[0][1])
                if spread is not None:
                    text += f" · різниця {abs(spread):.1f}%"
            self.note.setText(text)
        else:
            self.note.setText("Цін на інших маркетах для цього скіна ще немає.")


def schedule_once(owner, attr, delay_ms, callback):
    """Викликати callback один раз через delay_ms (повторні виклики до цього — ігноруються)."""
    timer = getattr(owner, attr, None)
    if timer is None:
        timer = QTimer(owner)
        timer.setSingleShot(True)
        timer.timeout.connect(callback)
        setattr(owner, attr, timer)
    if not timer.isActive():
        timer.start(delay_ms)


# ---------------------------------------------------------------- панель вибраного предмета

class SparkWidget(QWidget):
    """Більший міні-графік із заливкою і крапкою на останній ціні."""

    def __init__(self, parent=None, height=96):
        super().__init__(parent)
        self.values = []
        self.setFixedHeight(height)

    def set_values(self, values):
        self.values = values or []
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(2, 6, self.width() - 10, self.height() - 10)
        if len(self.values) < 2:
            p.setPen(QColor(MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Історії ціни поки мало — графік з'явиться згодом")
            return
        color = trend_color(self.values)
        paint_sparkline(p, rect, self.values, color, width=2.2)
        lo, hi = min(self.values), max(self.values)
        span = (hi - lo) or 1
        y = rect.y() + 2 + (rect.height() - 4) * (1 - (self.values[-1] - lo) / span)
        p.setPen(QPen(QColor("#1b1b1b"), 2))
        p.setBrush(color)
        p.drawEllipse(QPointF(rect.right(), y), 4.5, 4.5)
        p.end()


class ItemPanel(QFrame):
    """Праворуч від «Ринку»: велике фото, ціна, зміна за добу і графік за 30 днів."""

    open_chart = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.name = None
        self.icon_url = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(6)
        self.photo = QLabel()
        self.photo.setFixedHeight(150)
        self.photo.setAlignment(Qt.AlignCenter)
        self.title = QLabel("Виберіть скін у таблиці")
        self.title.setObjectName("SectionTitle")
        self.title.setWordWrap(True)
        self.sub = QLabel("")
        self.sub.setObjectName("CardNote")
        self.price = QLabel("")
        self.price.setObjectName("CardValue")
        self.price.setTextFormat(Qt.RichText)
        self.spark = SparkWidget()
        from PySide6.QtWidgets import QPushButton   # тут, щоб не тягнути зайве при імпорті
        self.chart_button = QPushButton("Повний графік →")
        self.chart_button.setCursor(Qt.PointingHandCursor)
        self.chart_button.clicked.connect(lambda: self.name and self.open_chart.emit(self.name))
        self.chart_button.setEnabled(False)
        layout.addWidget(self.photo)
        layout.addWidget(self.title)
        layout.addWidget(self.sub)
        layout.addWidget(self.price)
        layout.addWidget(self.spark)
        layout.addWidget(self.chart_button, 0, Qt.AlignRight)
        IconCache.instance().loaded.connect(self._on_icon)
        self._set_photo()

    def _on_icon(self, url):
        if url == self.icon_url:
            self._set_photo()

    def _set_photo(self):
        width = max(self.photo.width(), 300)
        pix = IconCache.instance().pixmap(self.icon_url) if self.icon_url else None
        self.photo.setPixmap(rounded_photo(pix, min(width, 356), 150, 8))

    def show_row(self, row, market):
        self.name = row["market_hash_name"]
        self.icon_url = row.get("icon_url")
        self._set_photo()
        self.title.setText(self.name)
        self.sub.setText(row.get("category") or "")
        change = row.get("change_24h")
        color = GREEN if (change or 0) > 0 else RED if (change or 0) < 0 else MUTED
        change_text = "" if change is None else (
            f"&nbsp;&nbsp;<span style='font-size:11pt;color:{color}'>{change:+.1f}% за 24 год</span>")
        self.price.setText(f"{currency.money(row.get('price'))}{change_text}")
        self.spark.set_values(db.get_sparklines([self.name], market).get(self.name))
        self.chart_button.setEnabled(True)
