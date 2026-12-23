"""Everything in the app's own windows is made of whole art pixels: two by
two screen pixels, all one color (see QT_SCALE_FACTOR in main.py)."""

import os
import subprocess
import sys

import pytest

SCRIPT = """
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
app = QApplication([])
from utils.controllers.appController import AppController
from utils.ui.base import Theme
from utils.ui.elements import BubbleLineEdit, MessageWindow, NumberField
from utils.ui.fonts import applyAppStyle
from utils.ui.meshSettingsWindow import MeshSettingsWindow
theme = Theme()
applyAppStyle(theme)
app.setStyleSheet(theme.stylesheet())

def show(widget):
    widget.setAttribute(Qt.WA_DontShowOnScreen)
    widget.show()

def check(widget, what):
    image = widget.grab().toImage().convertToFormat(QImage.Format_RGB888)
    assert image.width() == 2 * widget.width(), "not at 2x"
    pixels = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())
    pixels = pixels[:, :3 * image.width()].reshape(image.height() // 2, 2, image.width() // 2, 2, 3)
    assert (pixels == pixels[:, :1, :, :1]).all(), what

for text in ("0.12", "1234.5", "a rather long folder name"):
    for field in (BubbleLineEdit(text), NumberField(theme=theme)):
        field.setText(text)
        field.setFixedSize(26, 13)
        show(field)
        for key in [Qt.Key_Left] * len(text) + [Qt.Key_Right] * len(text) + [Qt.Key_Backspace] * (len(text) - 1):
            check(field, (text, field.cursorPosition(), field.text()))
            QTest.keyClick(field, key)

window = MeshSettingsWindow(theme=theme)
show(window)
check(window, "Mesh Settings")
message = MessageWindow("Unsaved Changes", "Save changes to this before closing it?", ("Save", "Cancel"), theme=theme)
show(message)
check(message, "a message")
print("ok")
"""


# Qt's headless mode places letters at fractions of a pixel, which the
# system's own text drawing doesn't.
@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows' text drawing")
def test_text_and_windows_are_made_of_whole_art_pixels():
    # Its own process: the scale can only be set before the QApplication is made.
    result = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True,
                            env={**os.environ, "QT_QPA_PLATFORM": "windows", "QT_SCALE_FACTOR": "2"})
    assert result.stdout.strip() == "ok", result.stderr[-2000:]
