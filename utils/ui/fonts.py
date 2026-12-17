from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from .sprites import ASSETS_DIR

# The bundled font's native size: one font pixel per screen pixel. Only
# multiples of this are crisp. Theme.fontSize is 2x it, so text and sprites
# (STANDARD_SCALE) share a pixel size.
NATIVE_FONT_SIZE = 6


def applyAppStyle(theme):
    """App-wide setup a stylesheet can't do. Loads the bundled pixel font and makes it the application font.
    The family/size also come from Theme.stylesheet(), but QSS can't turn
    antialiasing off - widgets inherit that part from here. Also opts out of the
    system's dark mode: the theme is light, and native parts (lists, tab
    panes) would otherwise come out black."""
    QApplication.styleHints().setColorScheme(Qt.ColorScheme.Light)
    if theme.fontFamily not in QFontDatabase.families():
        QFontDatabase.addApplicationFont(str(ASSETS_DIR / "fonts" / "vidae-doe-plate.ttf"))
    font = QFont(theme.fontFamily)
    font.setPixelSize(theme.fontSize)
    font.setStyleStrategy(QFont.NoAntialias)
    font.setHintingPreference(QFont.PreferNoHinting)
    QApplication.setFont(font)
