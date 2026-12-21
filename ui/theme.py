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

# ---- основні кольори
BG = "#0b0b0d"           # фон вікна
SIDEBAR = "#0b0b0d"      # ліва панель з меню
SURFACE = "#141417"      # картки, таблиці
SURFACE_2 = "#1c1c20"    # поля вводу, кнопки, наведення
BORDER = "#1f1f24"       # тонкі рамки
BORDER_STRONG = "#2c2c33"
TEXT = "#f2f2f4"         # основний текст (теплий білий)
TEXT_2 = "#a9a9b2"       # другорядний текст
MUTED = "#74747e"        # підписи, підказки
JUNK = "#4e4e57"         # дешеві предмети без статистики

# ---- кольори зі змістом
GREEN = "#32d17c"        # ріст
RED = "#ff5a52"          # падіння
AMBER = "#f0b545"        # попередження, «захист обміну»
ACCENT = TEXT            # вибрані кнопки — світлі на темному

# ---- лінії маркетів на графіках
MARKET_COLORS = {
    "skinport": "#6f9fd8",
    "csgomarket": "#c9a24a",
    "csfloat": "#d27a52",
    "dmarket": "#5fb3a3",
}
PORTFOLIO_LINE = TEXT

IS_MAC = sys.platform == "darwin"
FONT_FAMILY = ".AppleSystemUIFont" if IS_MAC else "Segoe UI Variable Text"
MONO_FAMILY = "Menlo" if IS_MAC else "Consolas"
# На Mac «пункт» шрифту дрібніший, ніж на Windows (72 проти 96 точок на дюйм) — збільшуємо
FONT_SCALE = 1.3 if IS_MAC else 1.0

STYLESHEET = f"""
QWidget {{ font-family: "{FONT_FAMILY}", "Segoe UI"; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QStackedWidget > QWidget {{ background: {BG}; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER_STRONG}; padding: 5px; }}

/* ---- ліва панель */
QFrame#Sidebar {{ background: {SIDEBAR}; border-right: 1px solid #16161a; }}
QLabel#AppName {{ font-size: 12pt; font-weight: 600; }}
QLabel#AppSub {{ color: {MUTED}; font-size: 8.5pt; }}
QPushButton#NavButton {{
    text-align: left; padding: 8px 12px; border: none; border-radius: 8px;
    background: transparent; color: {MUTED}; font-size: 10.5pt;
}}
QPushButton#NavButton:hover {{ background: {SURFACE}; color: {TEXT}; }}
QPushButton#NavButton:checked {{ background: {SURFACE_2}; color: {TEXT}; font-weight: 500; }}
QFrame#StatusBox {{ background: transparent; border: 1px solid {BORDER}; border-radius: 12px; }}
QLabel#StatusText {{ color: {TEXT_2}; font-size: 9pt; }}

/* ---- верхня смуга сторінки */
QLabel#PageTitle {{ font-size: 20pt; font-weight: 600; letter-spacing: -0.3px; }}
QLabel#PageSub {{ color: {MUTED}; }}

/* ---- картки */
QFrame#Card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px; }}
QLabel#CardCaption {{ color: {MUTED}; font-size: 9pt; }}
QLabel#CardValue {{ font-size: 21pt; font-weight: 600; letter-spacing: -0.3px; }}
QLabel#CardNote {{ color: {MUTED}; font-size: 9pt; }}
QLabel#SectionTitle {{ font-size: 12pt; font-weight: 600; }}
QLabel#Hint {{ color: {MUTED}; }}

/* ---- таблиці */
QTableView, QTableWidget {{
    background: {SURFACE}; alternate-background-color: {SURFACE};
    border: 1px solid {BORDER}; border-radius: 14px; gridline-color: transparent;
    selection-background-color: #222228; selection-color: {TEXT};
}}
QTableView::item {{ padding: 2px 8px; border-bottom: 1px solid #1a1a1e; }}
QHeaderView::section {{
    background: {SURFACE}; color: {MUTED}; padding: 10px 8px; border: none;
    border-bottom: 1px solid {BORDER}; font-size: 9pt; font-weight: 400;
}}
QTableCornerButton::section {{ background: {SURFACE}; border: none; }}

/* ---- поля вводу і кнопки */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 10px;
    padding: 6px 10px; selection-background-color: #3a3a44;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: #4a4a55; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; selection-background-color: #26262d;
    outline: none;
}}
QPushButton {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 10px;
    padding: 6px 14px; color: {TEXT};
}}
QPushButton:hover {{ background: #222227; border-color: #3a3a42; }}
QPushButton:pressed {{ background: #18181c; }}
QPushButton:disabled {{ color: #55555e; border-color: {BORDER}; }}
QPushButton#Primary {{ background: {ACCENT}; color: #0b0b0d; border: 1px solid {ACCENT}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: #ffffff; }}
QPushButton#Primary:disabled {{ background: #3a3a42; border-color: #3a3a42; color: #2a2a2a; }}
QPushButton#Segment {{ border-radius: 8px; padding: 5px 12px; background: transparent; border: 1px solid transparent; color: {TEXT_2}; }}
QPushButton#Segment:hover {{ background: {SURFACE_2}; }}
QPushButton#Segment:checked {{ background: {SURFACE_2}; border-color: {BORDER_STRONG}; color: {TEXT}; font-weight: 500; }}

QCheckBox {{ spacing: 8px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0; border: none; }}

QGroupBox {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px;
    margin-top: 16px; padding: 14px 12px 10px; font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {TEXT_2}; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2a2a31; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #2a2a31; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QSplitter::handle {{ background: transparent; }}
QProgressBar {{ border: none; border-radius: 2px; background: {SURFACE_2}; max-height: 4px; }}
QProgressBar::chunk {{ background: {TEXT_2}; border-radius: 2px; }}
QMenu {{ background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: #26262d; }}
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
    palette.setColor(QPalette.AlternateBase, QColor("#121215"))
    palette.setColor(QPalette.ToolTipBase, QColor(SURFACE_2))
    palette.setColor(QPalette.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.Text, QColor(TEXT))
    palette.setColor(QPalette.Button, QColor(SURFACE_2))
    palette.setColor(QPalette.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.BrightText, QColor(RED))
    palette.setColor(QPalette.Link, QColor(TEXT))
    palette.setColor(QPalette.Highlight, QColor("#222228"))
    palette.setColor(QPalette.HighlightedText, QColor(TEXT))
    palette.setColor(QPalette.PlaceholderText, QColor(MUTED))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor("#55555e"))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#55555e"))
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
