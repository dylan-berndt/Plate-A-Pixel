"""The splash screen: the title art with a loading bar under it.

Sits next to main.py, not in utils/: importing anything from utils loads
numpy, scipy and trimesh, which is the wait this is here to cover. So it
imports nothing but Qt."""

from pathlib import Path

from PySide6.QtCore import QEventLoop, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

IMAGE = Path(__file__).resolve().parent / "assets" / "sprites" / "splash.png"
# The PNG is exported at 4 pixels per art pixel; the app draws at 2 (see
# STANDARD_SCALE in utils/ui/sprites.py).
IMAGE_SCALE = 4
STANDARD_SCALE = 2
BAR_HEIGHT = 10  # art pixels, including its border

# From the art itself (all in assets/lospec500.gpl).
BORDER = QColor("#ffffff")
TROUGH = QColor("#10121c")
FILL = QColor("#ec273f")
FILL_SHADE = QColor("#ac2847")


class SplashScreen(QWidget):
    def __init__(self):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint)
        # Closing this must never count as closing the app's last window.
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self._image = QPixmap(str(IMAGE))
        self._progress = 0.0

        artWidth = self._image.width() // IMAGE_SCALE
        artHeight = self._image.height() // IMAGE_SCALE
        area = QApplication.primaryScreen().availableGeometry()
        self._scale = STANDARD_SCALE if artWidth * STANDARD_SCALE <= area.width() else 1
        self._imageRect = QRect(0, 0, artWidth * self._scale, artHeight * self._scale)
        self.setFixedSize(self._imageRect.width(), self._imageRect.height() + BAR_HEIGHT * self._scale)
        self.move(area.center() - self.rect().center())

    def progress(self):
        return self._progress

    def setProgress(self, progress: float):
        """Moves the bar to `progress` (0 to 1) and draws it right away -
        the event loop isn't running yet while the app loads."""
        self._progress = min(max(progress, 0.0), 1.0)
        self.repaint()
        QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)

    def paintEvent(self, event):
        s = self._scale
        painter = QPainter(self)
        painter.drawPixmap(self._imageRect, self._image)
        # The image's own bottom border is the bar's top one.
        bar = QRect(0, self._imageRect.height(), self.width(), BAR_HEIGHT * s)
        painter.fillRect(bar, BORDER)
        trough = bar.adjusted(s, 0, -s, -s)
        painter.fillRect(trough, TROUGH)
        room = trough.adjusted(s, s, -s, -s)
        # Whole art pixels, so the end of the bar stays on the art's grid.
        width = round(room.width() // s * self._progress) * s
        painter.fillRect(QRect(room.x(), room.y(), width, room.height()), FILL)
        painter.fillRect(QRect(room.x(), room.bottom() + 1 - 2 * s, width, 2 * s), FILL_SHADE)
