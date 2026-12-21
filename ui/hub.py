"""Спільні сигнали між сторінками: щоб «Бажане», «Порівняння» й «Угоди» оновлювались одразу,
коли щось додали зі сторінки скіна (вона відкривається окремим вікном)."""
from PySide6.QtCore import QObject, Signal


class Hub(QObject):
    watch_changed = Signal()
    compare_changed = Signal()
    deals_changed = Signal()
    open_page = Signal(str)        # ключ сторінки головного вікна (напр. "compare")


hub = Hub()
