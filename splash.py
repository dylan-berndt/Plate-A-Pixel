"""The splash screen: the title art with a loading bar under it.

Sits next to main.py, not in utils/: importing anything from utils loads
numpy, scipy and trimesh, which is the wait this is here to cover. So it
imports nothing but Qt."""

from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QEventLoop, QRect, Qt, QThread
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

SPRITES_DIR = Path(__file__).resolve().parent / "assets" / "sprites"
# The PNG is exported at 4 pixels per art pixel; the app draws at 2 (see
# STANDARD_SCALE in utils/ui/sprites.py).
IMAGE_SCALE = 4
STANDARD_SCALE = 2
# The blue bubble's columns that are drawn as they are at each end; the
# ones between are stretched (as BUBBLE_CORNER in utils/ui/nineSlice.py).
BUBBLE_CORNER = 3
BORDER = QColor("#ffffff")  # the image's own
TROUGH = QColor("#10121c")

# The splash stays up at least this long, however fast the app loads.
MINIMUM_SECONDS = 6.0


class SplashScreen(QWidget):
    def __init__(self, minimumSeconds: float = MINIMUM_SECONDS):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint)
        # Closing this must never count as closing the app's last window.
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self._image = QPixmap(str(SPRITES_DIR / "splash.png"))
        self._bubble = QPixmap(str(SPRITES_DIR / "controls" / "segment_round_selected.png"))
        self._progress = 0.0
        self._minimumSeconds = minimumSeconds
        self._clock = QElapsedTimer()
        self._clock.start()

        artWidth = self._image.width() // IMAGE_SCALE
        artHeight = self._image.height() // IMAGE_SCALE
        area = QApplication.primaryScreen().availableGeometry()
        self._scale = STANDARD_SCALE if artWidth * STANDARD_SCALE <= area.width() else 1
        s = self._scale
        self._imageRect = QRect(0, 0, artWidth * s, artHeight * s)
        # Inside the white frame; the image's bottom border is its top side.
        self._trough = QRect(s, artHeight * s, (artWidth - 2) * s, self._bubble.height() * s)
        self.setFixedSize(self._imageRect.width(), self._imageRect.height() + self._trough.height() + s)
        self.move(area.center() - self.rect().center())

    def progress(self):
        return self._progress

    def setProgress(self, progress: float):
        """Moves the bar to `progress` (0 to 1), but no further than a
        MINIMUM_SECONDS-long load would have got by now, so a fast load
        doesn't jump to the end and sit there. Draws it right away: the
        event loop isn't running yet while the app loads."""
        if self._minimumSeconds > 0:
            progress = min(progress, self._clock.elapsed() / 1000 / self._minimumSeconds)
        self._progress = min(max(progress, 0.0), 1.0)
        self.repaint()
        QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)

    def finish(self):
        """Fills the rest of the bar, over whatever is left of the minimum
        time - no wait at all if loading already took that long."""
        self.setProgress(1.0)
        while self._progress < 1.0:
            QThread.msleep(15)
            self.setProgress(1.0)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), BORDER)
        painter.drawPixmap(self._imageRect, self._image)
        painter.fillRect(self._trough, TROUGH)
        self._paintBubble(painter)

    def _paintBubble(self, painter):
        s, c = self._scale, BUBBLE_CORNER
        # Whole art pixels, so the end of the bar stays on the art's grid.
        width = round(self._trough.width() // s * self._progress)
        if width < 2 * c:
            return  # too short to have both round ends
        x, y, h = self._trough.x(), self._trough.y(), self._bubble.height()
        for left, w, sourceLeft, sourceWidth in (
            (0, c, 0, c),
            (c, width - 2 * c, c, self._bubble.width() - 2 * c),
            (width - c, c, self._bubble.width() - c, c),
        ):
            painter.drawPixmap(
                QRect(x + left * s, y, w * s, h * s), self._bubble, QRect(sourceLeft, 0, sourceWidth, h),
            )
