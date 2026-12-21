"""Оформлення всієї програми: кольори, шрифти, стилі віджетів.

Мінімалістична тема (у дусі Apple / Linear): майже чорний фон, сірі картки з тонкою рамкою,
багато повітря, системний шрифт, без градієнтів і світіння.
Колір використовується лише там, де він щось означає: зелений — ріст, червоний — падіння.
Усі кольори зібрані тут, щоб інші файли брали їх звідси, а не вписували самі.
"""
import re
import sys

import pyqtgraph as pg
from PySide6.QtGui import QColor, QFont, QPalette

# ---- палітри (вибирається в «Налаштуваннях», застосовується після перезапуску)
PALETTES = {
    "indigo": {   # «Нічне індиго» — глибокий синьо-фіолетовий, як Linear
        "title": "Нічне індиго",
        "BG": "#0c0d14", "SIDEBAR": "#0a0b11", "SURFACE": "#13151f", "SURFACE_2": "#1b1e2b",
        "BORDER": "#1f2231", "BORDER_STRONG": "#2b2f43", "TEXT": "#eef0fa", "TEXT_2": "#a8adc4",
        "MUTED": "#727892", "JUNK": "#4c5068", "ACCENT": "#7c83ff", "ACCENT_TEXT": "#ffffff", "ACCENT_2": "#b07cff",
        "SELECT": "#23284a", "GREEN": "#3ddc97", "RED": "#ff6b6b", "AMBER": "#ffc65c",
    },
    "ocean": {    # «Океан» — темний синьо-зелений з бірюзовим акцентом
        "title": "Океан",
        "BG": "#0a1114", "SIDEBAR": "#080e10", "SURFACE": "#101a1e", "SURFACE_2": "#162329",
        "BORDER": "#1a2a30", "BORDER_STRONG": "#25393f", "TEXT": "#ecf5f6", "TEXT_2": "#a3b8bd",
        "MUTED": "#6c858b", "JUNK": "#465b60", "ACCENT": "#2dd4bf", "ACCENT_TEXT": "#062421", "ACCENT_2": "#38bdf8",
        "SELECT": "#163a3a", "GREEN": "#4ade80", "RED": "#fb7185", "AMBER": "#fbbf24",
    },
    "aurora": {   # «Аврора» — темно-сливовий з рожево-фіолетовим акцентом
        "title": "Аврора",
        "BG": "#100c14", "SIDEBAR": "#0d0a11", "SURFACE": "#18131e", "SURFACE_2": "#211a29",
        "BORDER": "#2a2033", "BORDER_STRONG": "#382b44", "TEXT": "#f5eff9", "TEXT_2": "#bcaec8",
        "MUTED": "#857593", "JUNK": "#5b4e66", "ACCENT": "#c084fc", "ACCENT_TEXT": "#1a0b26", "ACCENT_2": "#fb7185",
        "SELECT": "#33224a", "GREEN": "#34d399", "RED": "#fb7185", "AMBER": "#fcd34d",
    },
    "graphite": {  # «Графіт» — нейтральний сірий (як у версії 1.1)
        "title": "Графіт",
        "BG": "#0b0b0d", "SIDEBAR": "#0b0b0d", "SURFACE": "#141417", "SURFACE_2": "#1c1c20",
        "BORDER": "#1f1f24", "BORDER_STRONG": "#2c2c33", "TEXT": "#f2f2f4", "TEXT_2": "#a9a9b2",
        "MUTED": "#74747e", "JUNK": "#4e4e57", "ACCENT": "#f2f2f4", "ACCENT_TEXT": "#0b0b0d", "ACCENT_2": "#8a8a96",
        "SELECT": "#222228", "GREEN": "#32d17c", "RED": "#ff5a52", "AMBER": "#f0b545",
    },
}
DEFAULT_PALETTE = "indigo"
PALETTE_KEY = "theme_palette"


def _chosen_palette():
    """Палітра з налаштувань (або з змінної середовища CS2_THEME — для тестів)."""
    import os
    name = os.environ.get("CS2_THEME")
    if not name:
        try:
            import db
            name = db.get_setting(PALETTE_KEY)
        except Exception:      # бази ще немає (перший запуск) — береться стандартна
            name = None
    return name if name in PALETTES else DEFAULT_PALETTE


PALETTE_NAME = _chosen_palette()
_P = PALETTES[PALETTE_NAME]

# ---- основні кольори
BG = _P["BG"]                 # фон вікна
SIDEBAR = _P["SIDEBAR"]       # ліва панель з меню
SURFACE = _P["SURFACE"]       # картки, таблиці
SURFACE_2 = _P["SURFACE_2"]   # поля вводу, кнопки, наведення
BORDER = _P["BORDER"]         # тонкі рамки
BORDER_STRONG = _P["BORDER_STRONG"]
TEXT = _P["TEXT"]             # основний текст
TEXT_2 = _P["TEXT_2"]         # другорядний текст
MUTED = _P["MUTED"]           # підписи, підказки
JUNK = _P["JUNK"]             # дешеві предмети без статистики
SELECT = _P["SELECT"]         # вибраний рядок

def _rgba(color, alpha):
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


GLASS = _rgba(SURFACE, 0.82)      # картки й таблиці: трохи прозорі, фон ледь проступає
GLASS_2 = _rgba(SURFACE_2, 0.85)
SIDEBAR_GLASS = _rgba(SIDEBAR, 0.55)

# ---- кольори зі змістом
GREEN = _P["GREEN"]           # ріст
RED = _P["RED"]               # падіння
AMBER = _P["AMBER"]           # попередження, «захист обміну»
ACCENT = _P["ACCENT"]         # головна кнопка, вибраний пункт меню
ACCENT_TEXT = _P["ACCENT_TEXT"]

# ---- лінії маркетів на графіках
MARKET_COLORS = {
    "skinport": "#6ea8ff",
    "csgomarket": "#f5b94a",
    "csfloat": "#d27a52",
    "dmarket": "#5fb3a3",
}
PORTFOLIO_LINE = ACCENT

IS_MAC = sys.platform == "darwin"
FONT_FAMILY = ".AppleSystemUIFont" if IS_MAC else "Segoe UI Variable Text"
MONO_FAMILY = "Menlo" if IS_MAC else "Consolas"
# На Mac «пункт» шрифту дрібніший, ніж на Windows (72 проти 96 точок на дюйм) — збільшуємо
FONT_SCALE = 1.3 if IS_MAC else 1.0

STYLESHEET = f"""
QWidget {{ font-family: "{FONT_FAMILY}", "Segoe UI"; font-size: 10pt; color: {TEXT}; }}
QMainWindow {{ background: {BG}; }}
QStackedWidget, QStackedWidget > QWidget {{ background: transparent; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER_STRONG}; padding: 5px; }}

/* ---- ліва панель */
QFrame#Sidebar {{ background: {SIDEBAR_GLASS}; border-right: 1px solid {BORDER}; }}
QLabel#AppName {{ font-size: 12pt; font-weight: 600; }}
QLabel#AppSub {{ color: {MUTED}; font-size: 8.5pt; }}
QPushButton#NavButton {{
    text-align: left; padding: 8px 12px; border: none; border-radius: 8px;
    background: transparent; color: {MUTED}; font-size: 10.5pt;
}}
QPushButton#NavButton:hover {{ background: {SURFACE}; color: {TEXT}; }}
QPushButton#NavButton:checked {{ background: {SELECT}; color: {TEXT}; font-weight: 500; }}
QFrame#StatusBox {{ background: transparent; border: 1px solid {BORDER}; border-radius: 12px; }}
QLabel#StatusText {{ color: {TEXT_2}; font-size: 9pt; }}

/* ---- верхня смуга сторінки */
QLabel#PageTitle {{ font-size: 20pt; font-weight: 600; letter-spacing: -0.3px; }}
QLabel#PageSub {{ color: {MUTED}; }}

/* ---- картки */
QFrame#Card {{ background: {GLASS}; border: 1px solid {BORDER}; border-radius: 14px; }}
QLabel#CardCaption {{ color: {MUTED}; font-size: 9pt; }}
QLabel#CardValue {{ font-size: 21pt; font-weight: 600; letter-spacing: -0.3px; }}
QLabel#CardNote {{ color: {MUTED}; font-size: 9pt; }}
QLabel#SectionTitle {{ font-size: 12pt; font-weight: 600; }}
QLabel#Hint {{ color: {MUTED}; }}

/* ---- таблиці */
QTableView, QTableWidget {{
    background: {GLASS}; alternate-background-color: transparent;
    border: 1px solid {BORDER}; border-radius: 14px; gridline-color: transparent;
    selection-background-color: {SELECT}; selection-color: {TEXT};
}}
QTableView::item {{ padding: 2px 8px; border-bottom: 1px solid {BORDER}; }}
QHeaderView::section {{
    background: transparent; color: {MUTED}; padding: 10px 8px; border: none;
    border-bottom: 1px solid {BORDER}; font-size: 9pt; font-weight: 400;
}}
QTableCornerButton::section {{ background: {SURFACE}; border: none; }}

/* ---- поля вводу і кнопки */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 10px;
    padding: 6px 10px; selection-background-color: #3a3a44;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; selection-background-color: {SELECT};
    outline: none;
}}
QPushButton {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 10px;
    padding: 6px 14px; color: {TEXT};
}}
QPushButton:hover {{ background: {SURFACE_2}; border-color: {BORDER_STRONG}; }}
QPushButton:pressed {{ background: {SURFACE}; }}
QPushButton:disabled {{ color: {JUNK}; border-color: {BORDER}; }}
QPushButton#Primary {{ background: {ACCENT}; color: {ACCENT_TEXT}; border: 1px solid {ACCENT}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {ACCENT}; border-color: {TEXT}; }}
QPushButton#Primary:disabled {{ background: {BORDER_STRONG}; border-color: {BORDER_STRONG}; color: {MUTED}; }}
QPushButton#Segment {{ border-radius: 8px; padding: 5px 12px; background: transparent; border: 1px solid transparent; color: {TEXT_2}; }}
QPushButton#Segment:hover {{ background: {SURFACE_2}; }}
QPushButton#Segment:checked {{ background: {SELECT}; border-color: {ACCENT}; color: {TEXT}; font-weight: 500; }}

QCheckBox {{ spacing: 8px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0; border: none; }}

QGroupBox {{
    background: {GLASS}; border: 1px solid {BORDER}; border-radius: 14px;
    margin-top: 16px; padding: 14px 12px 10px; font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {TEXT_2}; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER_STRONG}; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_STRONG}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QSplitter::handle {{ background: transparent; }}
QProgressBar {{ border: none; border-radius: 2px; background: {SURFACE_2}; max-height: 4px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 2px; }}
QMenu {{ background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {SELECT}; }}
QMessageBox {{ background: {SURFACE}; }}
"""


def apply_dark_theme(app):
    """Увімкнути тему для всієї програми."""
    app.setStyle("Fusion")
    app.setFont(QFont(FONT_FAMILY, round(10 * FONT_SCALE)))
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(BG))
    palette.setColor(QPalette.WindowText, QColor(TEXT))
    palette.setColor(QPalette.Base, QColor(SURFACE))
    palette.setColor(QPalette.AlternateBase, QColor(SURFACE))
    palette.setColor(QPalette.ToolTipBase, QColor(SURFACE_2))
    palette.setColor(QPalette.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.Text, QColor(TEXT))
    palette.setColor(QPalette.Button, QColor(SURFACE_2))
    palette.setColor(QPalette.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.BrightText, QColor(RED))
    palette.setColor(QPalette.Link, QColor(TEXT))
    palette.setColor(QPalette.Highlight, QColor(SELECT))
    palette.setColor(QPalette.HighlightedText, QColor(TEXT))
    palette.setColor(QPalette.PlaceholderText, QColor(MUTED))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor(JUNK))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(JUNK))
    app.setPalette(palette)
    app.setStyleSheet(scaled_css(STYLESHEET))
    pg.setConfigOptions(antialias=True, background=SURFACE, foreground=TEXT_2)


def scaled_css(css):
    """Розміри шрифтів у стилях: на Mac трохи більші, щоб текст виглядав як на Windows."""
    if FONT_SCALE == 1.0:
        return css
    return re.sub(r"(\d+(?:\.\d+)?)pt", lambda m: f"{float(m.group(1)) * FONT_SCALE:.1f}pt", css)


def style_plot(plot):
    """Однаковий вигляд графіків pyqtgraph: фон картки, тихі осі, ледь помітна сітка."""
    plot.setBackground(SURFACE)
    item = plot.getPlotItem()
    item.showGrid(x=False, y=True, alpha=0.08)
    for side in ("left", "bottom"):
        axis = plot.getAxis(side)
        axis.setPen(pg.mkPen(BORDER))
        axis.setTextPen(pg.mkPen(MUTED))
        axis.setStyle(tickLength=0, tickTextOffset=8)
    plot.getAxis("left").setWidth(64)
    return plot


def fill_brush(color, alpha=40):
    """Напівпрозора заливка під лінією графіка."""
    c = QColor(color)
    c.setAlpha(alpha)
    return pg.mkBrush(c)
