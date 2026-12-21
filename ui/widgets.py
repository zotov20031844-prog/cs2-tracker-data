"""Спільні елементи інтерфейсу: фото скінів, міні-графіки в таблицях, панель «Де продати дорожче».

* IconCache — картинки предметів: беруться з диска (data/icons), а яких немає — тихо
  докачуються у фоні зі Steam (по кілька одночасно) і одразу з'являються в таблицях.
* PhotoDelegate / SparklineDelegate — як малювати фото і міні-графік у клітинці таблиці.
* SellPanel — картка «Де продати дорожче» зі смужками по маркетах для вибраного скіна.
"""
import hashlib
import os
import threading
import time
from collections import OrderedDict, deque

import requests

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QRadialGradient)
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QSizePolicy, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

import currency
import db
from api import steam
from ui.theme import BORDER, GREEN, MUTED, RED, SURFACE_2, TEXT, TEXT_2

ICON_DIR = os.path.join(db.DATA_DIR, "icons")
PHOTO_ROLE = Qt.UserRole + 20      # icon_url предмета
SPARK_ROLE = Qt.UserRole + 21      # список цін для міні-графіка
RARITY_ROLE = Qt.UserRole + 22     # колір рідкості предмета (#rrggbb) або None

# Розміри картинок зі Steam: маленька — для таблиць, велика — для сторінки скіна
SIZES = {"s": "128fx96f", "l": "512fx384f"}


def icon_path(icon_url, size="s"):
    """Файл картинки на диску. Старі файли (до версії 1.2, 256×192) — без суфікса."""
    digest = hashlib.sha1(icon_url.encode("utf-8")).hexdigest()
    return os.path.join(ICON_DIR, f"{digest}_{size}.png" if size else f"{digest}.png")


# ---------------------------------------------------------------- картинки

class IconCache(QObject):
    """Один на всю програму: фото скінів з диска, а яких немає — докачуються у фоні.

    Чому швидко:
    * усе, що вже скачано, лежить у data/icons і більше ніколи не качається;
    * у таблицях використовується маленька картинка (128×96, ~10 КБ), а велика — лише на сторінці скіна;
    * 10 потоків тримають з'єднання з сервером Steam відкритим (не відкривають нове на кожне фото);
    * першими качаються ті фото, які видно на екрані зараз (останній запит — першим);
    * у вільний час програма сама докачує фото ваших скінів і популярних скінів ринку;
    * готові зменшені картинки тримаються в пам'яті, таблиця при прокручуванні їх не перераховує.
    """

    loaded = Signal(str)        # icon_url (сигнал завжди в головному потоці)
    _instance = None
    WORKERS = 10
    MAX_SCALED = 6000           # скільки зменшених картинок тримати в пам'яті
    RETRY_AFTER = 600           # невдале фото пробуємо ще раз через 10 хв

    @classmethod
    def instance(cls):
        if cls._instance is None:
            cls._instance = IconCache()
        return cls._instance

    def __init__(self):
        super().__init__()
        self.raw = OrderedDict()          # (url, size) -> QPixmap
        self.scaled_cache = OrderedDict()  # (url, size, w, h, dpr, radius, color) -> QPixmap
        self.failed = {}                  # (url, size) -> час невдачі
        self.pending = set()
        self.urgent = deque()             # те, що видно на екрані (LIFO)
        self.background = deque()         # попереднє завантаження (FIFO)
        self.done = deque()               # готові (url, size) для головного потоку
        self.cond = threading.Condition()
        self.stopped = False
        self.local = threading.local()
        os.makedirs(ICON_DIR, exist_ok=True)
        self.threads = [threading.Thread(target=self._worker, name=f"icons-{i}", daemon=True)
                        for i in range(self.WORKERS)]
        for thread in self.threads:
            thread.start()
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self._flush)
        self.timer.start()

    # ---- для інтерфейсу (головний потік)

    def pixmap(self, icon_url, size="s"):
        """Картинка або None (тоді вона стає в чергу і прийде сигналом loaded)."""
        if not icon_url:
            return None
        key = (icon_url, size)
        pix = self.raw.get(key)
        if pix is not None:
            self.raw.move_to_end(key)
            return pix
        path = icon_path(icon_url, size)
        if os.path.exists(path):
            pix = QPixmap(path)
            if not pix.isNull():
                self._remember_raw(key, pix)
                return pix
        legacy = icon_path(icon_url, None)          # фото, скачане старою версією (256×192)
        if os.path.exists(legacy):
            pix = QPixmap(legacy)
            if not pix.isNull():
                if size == "s":
                    self._remember_raw(key, pix)    # для таблиць його достатньо
                else:
                    self.request(icon_url, size)    # велике — докачуємо, поки показуємо це
                return pix
        self.request(icon_url, size)
        return None

    def scaled(self, icon_url, width, height, dpr=1.0, size="s", radius=6, glow=None):
        """Готова картинка для клітинки: плашка із заокругленими кутами + фото (+ світіння рідкості)."""
        key = (icon_url, size, width, height, round(dpr, 2), radius, glow)
        pix = self.scaled_cache.get(key)
        if pix is not None:
            self.scaled_cache.move_to_end(key)
            return pix
        raw = self.pixmap(icon_url, size) if icon_url else None
        pix = rounded_photo(raw, width, height, radius, dpr=dpr, glow=glow)
        if raw is not None:
            self.scaled_cache[key] = pix
            if len(self.scaled_cache) > self.MAX_SCALED:
                self.scaled_cache.popitem(last=False)
        return pix

    def request(self, icon_url, size="s", urgent=True):
        key = (icon_url, size)
        with self.cond:
            if self.stopped or key in self.pending:
                if urgent and key in self.pending:
                    try:                      # знову видно на екрані — підняти в черзі
                        self.urgent.remove(key)
                        self.urgent.append(key)
                    except ValueError:
                        pass
                return
            failed_at = self.failed.get(key)
            if failed_at and time.time() - failed_at < self.RETRY_AFTER:
                return
            self.pending.add(key)
            (self.urgent if urgent else self.background).append(key)
            self.cond.notify()

    def prefetch(self, icon_urls, size="s"):
        """Тихо докачати картинки наперед (тих, яких ще немає на диску)."""
        urls = [u for u in dict.fromkeys(icon_urls) if u]
        if not urls:
            return

        def check():
            for url in urls:
                if self.stopped:
                    return
                if not os.path.exists(icon_path(url, size)) and not (
                        size == "s" and os.path.exists(icon_path(url, None))):
                    self.request(url, size, urgent=False)
        threading.Thread(target=check, name="icons-prefetch", daemon=True).start()

    def queue_size(self):
        with self.cond:
            return len(self.pending)

    def shutdown(self):
        with self.cond:
            self.stopped = True
            self.urgent.clear()
            self.background.clear()
            self.cond.notify_all()

    # ---- внутрішнє

    def _remember_raw(self, key, pix):
        self.raw[key] = pix
        if len(self.raw) > self.MAX_SCALED:
            self.raw.popitem(last=False)

    def _session(self):
        session = getattr(self.local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update(steam.HEADERS)
            adapter = requests.adapters.HTTPAdapter(pool_connections=2, pool_maxsize=2, max_retries=1)
            session.mount("https://", adapter)
            self.local.session = session
        return session

    def _worker(self):
        while True:
            with self.cond:
                while not self.stopped and not self.urgent and not self.background:
                    self.cond.wait()
                if self.stopped:
                    return
                key = self.urgent.pop() if self.urgent else self.background.popleft()
            url, size = key
            ok = False
            path = icon_path(url, size)
            try:
                if os.path.exists(path):
                    ok = True
                else:
                    response = self._session().get(steam.image_url(url, SIZES[size]), timeout=20)
                    if response.status_code != 200 or not response.content:
                        # запасний варіант — розмір, який точно працював у версії 1.1
                        response = self._session().get(steam.image_url(url), timeout=20)
                    if response.status_code == 200 and response.content:
                        tmp = path + ".part"
                        with open(tmp, "wb") as f:
                            f.write(response.content)
                        os.replace(tmp, path)
                        ok = True
            except (requests.exceptions.RequestException, OSError):
                ok = False
            with self.cond:
                self.pending.discard(key)
                if ok:
                    self.failed.pop(key, None)
                    self.done.append(key)
                else:
                    self.failed[key] = time.time()

    def _flush(self):
        """Головний потік: повідомити інтерфейс про скачані картинки (пачкою, без «бурі» перемальовок)."""
        with self.cond:
            if not self.done:
                return
            ready = list(self.done)
            self.done.clear()
        for url, size in ready:
            self.raw.pop((url, size), None)
            for key in [k for k in self.scaled_cache if k[0] == url]:
                del self.scaled_cache[key]
        for url in dict.fromkeys(u for u, _ in ready):
            self.loaded.emit(url)


def rounded_photo(pix, width, height, radius=6, dpr=1.0, glow=None):
    """Фото на темній плашці із заокругленими кутами; glow — колір рідкості (м'яке світіння знизу)."""
    canvas = QPixmap(int(width * dpr), int(height * dpr))
    canvas.setDevicePixelRatio(dpr)
    canvas.fill(Qt.transparent)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, width, height), radius, radius)
    p.fillPath(path, QColor(SURFACE_2))
    if glow:
        color = QColor(glow)
        gradient = QRadialGradient(QPointF(width / 2, height * 1.05), max(width, height) * 0.75)
        inner = QColor(color)
        inner.setAlpha(95)
        outer = QColor(color)
        outer.setAlpha(0)
        gradient.setColorAt(0, inner)
        gradient.setColorAt(1, outer)
        p.fillPath(path, gradient)
        p.save()
        p.setClipPath(path)
        p.fillRect(QRectF(0, height - 3, width, 3), color)
        p.restore()
    if pix is not None and not pix.isNull():
        target_w, target_h = int(width * 0.92 * dpr), int(height * 0.92 * dpr)
        scaled = pix.scaled(target_w, target_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(dpr)
        sw, sh = scaled.width() / dpr, scaled.height() / dpr
        p.drawPixmap(QPointF((width - sw) / 2, (height - sh) / 2), scaled)
    p.end()
    return canvas


class PhotoDelegate(QStyledItemDelegate):
    """Клітинка з фото предмета (icon_url — PHOTO_ROLE, колір рідкості — RARITY_ROLE).

    Готова зменшена картинка береться з пам'яті, тому прокручування не гальмує.
    """

    def __init__(self, parent=None, size=QSize(64, 46)):
        super().__init__(parent)
        self.size = size

    def paint(self, painter, option, index):
        self.initStyleOption(option, index)
        option.text = ""
        option.icon = option.icon.__class__()
        option.widget.style().drawControl(QStyle.CE_ItemViewItem, option, painter, option.widget)
        url = index.data(PHOTO_ROLE)
        glow = index.data(RARITY_ROLE)
        w, h = self.size.width(), self.size.height()
        dpr = painter.device().devicePixelRatioF() if painter.device() else 1.0
        pix = IconCache.instance().scaled(url, w, h, dpr, "s", 6, glow)
        r = option.rect
        painter.drawPixmap(r.x() + (r.width() - w) // 2, r.y() + (r.height() - h) // 2, pix)

    def sizeHint(self, option, index):
        return QSize(self.size.width() + 12, self.size.height() + 8)


class NameDelegate(QStyledItemDelegate):
    """Назва скіна у два рядки, як на маркетах:
    верхній — модель (★ / StatTrak™ кольором), нижній — якість і рідкість кольором рідкості."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cache = {}

    def parts(self, text):
        meta_id = id(db.load_meta())          # опис скінів оновився — старі підписи вже не актуальні
        if meta_id != getattr(self, "meta_id", None):
            self.cache.clear()
            self.meta_id = meta_id
        found = self.cache.get(text)
        if found is None:
            star, prefix, base, wear = db.split_name(text)
            meta = db.get_item_meta(text)
            bits = []
            if wear:
                bits.append(db.WEAR_UA.get(wear, wear))
            if meta.get("rarity_ua") and meta.get("rarity") not in ("Base Grade", "Default"):
                bits.append(meta["rarity_ua"])
            elif not wear and meta.get("type_ua"):
                bits.append(meta["type_ua"])
            plain = meta.get("rarity") in ("Base Grade", "Default")
            found = (star + base, prefix.strip(), " · ".join(bits), None if plain else meta.get("rarity_color"))
            if len(self.cache) > 20000:
                self.cache.clear()
            self.cache[text] = found
        return found

    def paint(self, painter, option, index):
        self.initStyleOption(option, index)
        text = option.text
        option.text = ""
        option.widget.style().drawControl(QStyle.CE_ItemViewItem, option, painter, option.widget)
        if not text:
            return
        title, prefix, sub, color = self.parts(text)
        r = option.rect.adjusted(8, 0, -6, 0)
        fg = option.palette.text().color() if not index.data(Qt.ForegroundRole) else \
            index.data(Qt.ForegroundRole).color()
        painter.save()
        font = QFont(option.font)
        font.setWeight(QFont.DemiBold)
        metrics = QFontMetrics(font)
        top_h = metrics.height()
        sub_font = QFont(option.font)
        sub_font.setPointSizeF(option.font.pointSizeF() * 0.86)
        sub_metrics = QFontMetrics(sub_font)
        total = top_h + (sub_metrics.height() if sub else 0)
        y = r.y() + (r.height() - total) / 2
        x = r.x()
        if prefix:
            painter.setFont(font)
            painter.setPen(QColor("#cf6a32" if prefix.startswith("StatTrak") else "#d9b84a"))
            label = prefix + " "
            painter.drawText(QRectF(x, y, r.width(), top_h), Qt.AlignLeft | Qt.AlignVCenter, label)
            x += metrics.horizontalAdvance(label)
        painter.setFont(font)
        painter.setPen(fg)
        painter.drawText(QRectF(x, y, r.right() - x, top_h), Qt.AlignLeft | Qt.AlignVCenter,
                         metrics.elidedText(title, Qt.ElideRight, int(r.right() - x)))
        if sub:
            painter.setFont(sub_font)
            sx = r.x()
            if color:                       # кольорова крапка рідкості (сам текст — спокійний)
                dot = sub_metrics.height() * 0.42
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(color))
                painter.drawEllipse(QRectF(sx, y + top_h + (sub_metrics.height() - dot) / 2, dot, dot))
                sx += dot + 6
            painter.setPen(QColor(MUTED))
            painter.drawText(QRectF(sx, y + top_h, r.right() - sx, sub_metrics.height()),
                             Qt.AlignLeft | Qt.AlignVCenter,
                             sub_metrics.elidedText(sub, Qt.ElideRight, int(r.right() - sx)))
        painter.restore()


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
        dpr = self.devicePixelRatioF()
        self.photo.setPixmap(IconCache.instance().scaled(self.icon_url, 58, 42, dpr, "s", 6,
                                                         db.rarity_color(self.name)))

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
        width = min(max(self.photo.width(), 300), 356)
        self.photo.setPixmap(IconCache.instance().scaled(
            self.icon_url, width, 150, self.devicePixelRatioF(), "l", 10, db.rarity_color(self.name)))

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
