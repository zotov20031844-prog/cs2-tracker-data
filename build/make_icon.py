"""Зберегти значок програми у файл assets/app.ico (для .exe та інсталятора).

Запуск (лише при збірці):  python build/make_icon.py
Потрібен Pillow — тільки для збірки, у самій програмі він не використовується.
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui.app_icon import draw_icon  # noqa: E402

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def to_pil(size):
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    draw_icon(size).save(buffer, "PNG")
    return Image.open(io.BytesIO(bytes(buffer.data()))).convert("RGBA")


def main():
    app = QApplication.instance() or QApplication([])  # noqa: F841
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(root, "assets")
    os.makedirs(out_dir, exist_ok=True)
    images = [to_pil(size) for size in SIZES]
    big = images[-1]
    big.save(os.path.join(out_dir, "app.ico"), format="ICO", sizes=[(s, s) for s in SIZES],
             append_images=images[:-1])
    big.save(os.path.join(out_dir, "app.png"))
    print("assets/app.ico готово")


if __name__ == "__main__":
    main()
