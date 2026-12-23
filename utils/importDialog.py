import sys
import traceback
from copy import deepcopy

import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF, QThread, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from .ui.base import Theme
from .ui.sprites import STANDARD_SCALE
from .ui.swatches import paintNothing
from .ui.elements import (
    PopupWindow, MessageWindow, BubbleButton, NumberField, SectionLabel, SegmentedControl, Text, labelled, row,
)
from .data.imageImport import ImageImport, OWN, GPL, GENERATE
from .data.palette import Palette
from .data.pixelate import METHODS


class _PixelPreview(QWidget):
    """The result, scaled to fit: by a whole number when it's smaller than
    the box, so its pixels stay sharp and even. Its transparent pixels show
    the checkerboard, as on the canvas.

    Like the canvas, the wheel zooms in and out around the pointer (whole
    zooms from 1x up, so pixels stay crisp, plus the fit when the result is
    bigger than the box) and dragging pans; a double-click goes back to the
    fit. Changing a setting keeps the view unless the result's size
    changes."""

    MAX_ZOOM = 64

    def __init__(self, size, theme: Theme, **kwargs):
        super().__init__(**kwargs)
        self.setFixedSize(size, size)
        self.setToolTip("Scroll to zoom, drag to move, double-click to fit")
        self.setCursor(Qt.OpenHandCursor)
        self._theme = theme
        self._fill = QColor(theme.clay300)
        self._line = QColor(theme.ink)
        self._image = None
        self._buffer = None
        self._zoom = None              # None: fit the box
        self._offset = QPointF(0, 0)   # the image centre's distance from the box centre
        self._dragFrom = None

    def setPixels(self, rgba):
        previous = self._buffer.shape[:2] if self._buffer is not None else None
        self._buffer = np.ascontiguousarray(rgba, dtype=np.uint8)  # QImage doesn't copy what it wraps
        rows, cols = self._buffer.shape[:2]
        self._image = QImage(self._buffer.data, cols, rows, cols * 4, QImage.Format_RGBA8888)
        if previous != (rows, cols):
            self.resetView()
        self.update()

    def resetView(self):
        self._zoom = None
        self._offset = QPointF(0, 0)
        self.update()

    def _inner(self):
        line = STANDARD_SCALE
        return self.rect().adjusted(line, line, -line, -line)

    def fitZoom(self):
        """In screen pixels per image pixel, like every zoom here."""
        inner = self._inner()
        fit = min(inner.width() / self._image.width(), inner.height() / self._image.height()) * self.devicePixelRatioF()
        return int(fit) if fit >= 1 else fit

    def zoom(self):
        return self._zoom if self._zoom is not None else self.fitZoom()

    def _target(self):
        inner = QRectF(self._inner())
        zoom = self.zoom() / self.devicePixelRatioF()
        width, height = self._image.width() * zoom, self._image.height() * zoom
        centre = inner.center() + self._offset
        return QRectF(centre.x() - width / 2, centre.y() - height / 2, width, height)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._line)
        inner = self._inner()
        painter.fillRect(inner, self._fill)
        if self._image is not None:
            painter.setClipRect(inner)
            target = self._target()
            painter.setRenderHint(QPainter.SmoothPixmapTransform, self.zoom() < 1)
            # Transparent pixels come in as nothing: the checkerboard shows
            # through (only where it's on screen - zoomed in, the image is huge).
            painter.save()
            painter.setClipRect(target.intersected(QRectF(inner)))
            paintNothing(painter, target.toAlignedRect().intersected(inner), self._theme)
            painter.restore()
            painter.drawImage(target, self._image)
        painter.end()

    # -- zoom and pan ---------------------------------------------------------

    def _zoomSteps(self):
        fit = self.fitZoom()
        return ([fit] if fit < 1 else []) + list(range(1, self.MAX_ZOOM + 1))

    def wheelEvent(self, event):
        if self._image is None:
            return
        steps = self._zoomSteps()
        current = self.zoom()
        if event.angleDelta().y() > 0:
            newZoom = next((z for z in steps if z > current), current)
        else:
            newZoom = next((z for z in reversed(steps) if z < current), current)
        if newZoom != current:
            # Keep the image point under the pointer where it is.
            pointer = event.position()
            centre = QRectF(self._inner()).center() + self._offset
            self._offset += (pointer - centre) * (1 - newZoom / current)
            self._zoom = newZoom
            self.update()
        event.accept()

    def mousePressEvent(self, event):
        if event.button() in (Qt.LeftButton, Qt.MiddleButton):
            self._dragFrom = event.position()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._dragFrom is not None:
            self._offset += event.position() - self._dragFrom
            self._dragFrom = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        self._dragFrom = None
        self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, event):
        self.resetView()


class _PreviewWorker(QThread):
    """Works out one preview off the UI thread. Always reports back - with
    pixels None and the error if the work failed - since the dialog waits
    for this one to finish before starting the next."""

    finishedPreview = Signal(object, object, int, bool, str)  # settings, pixels, palette size, blocks mix, error

    def __init__(self, importer, settings, parent=None):
        super().__init__(parent)
        self._importer = importer
        self._settings = settings

    def run(self):
        try:
            needsMethod = self._importer.needsMethod(self._settings.scale)
            palette, colorMap = self._importer.result(self._settings)
            pixels = ImageImport._render(palette, colorMap)
        except Exception as error:
            traceback.print_exc(file=sys.stderr)
            self.finishedPreview.emit(self._settings, None, 0, False, str(error) or type(error).__name__)
            return
        self.finishedPreview.emit(self._settings, pixels, len(palette), needsMethod, "")


class ImportImageDialog(PopupWindow):
    """File > Open Image... (and the + tab): how an image becomes a new
    project, with a live preview - the block size (starting at the largest
    that loses nothing), how a block that mixes colors becomes one pixel,
    and the palette: the image's own colors, a .gpl file's, or generated
    ones (see utils/data/imageImport.py). Modal; after exec(), `canvas` is
    the new Canvas, or None if cancelled."""

    PREVIEW_SIZE = 170 * STANDARD_SCALE
    MAX_GENERATED = 256

    def __init__(self, image, name, theme: Theme = None, parent=None):
        theme = theme or Theme()
        super().__init__(f"Open Image - {name}", theme=theme, parent=parent)
        self.setModal(True)
        self._theme = theme
        self._importer = ImageImport(image)
        self._settings = self._importer.defaults()
        self._worker = None
        self._pending = False
        self._shown = None  # the settings the preview shows
        self._gplName = ""
        self.canvas = None

        columns = QHBoxLayout()
        columns.setSpacing(6 * STANDARD_SCALE)
        self.body.addLayout(columns)
        self._preview = _PixelPreview(self.PREVIEW_SIZE, theme)
        columns.addWidget(self._preview, 0, Qt.AlignTop)

        form = QVBoxLayout()
        form.setSpacing(4 * STANDARD_SCALE)
        columns.addLayout(form, 1)

        self._scaleField = NumberField(onChange=self._setScale, minimum=1, maximum=self._importer.maxScale,
                                       theme=theme)
        form.addWidget(labelled("Block Size", self._scaleField, theme=theme, alignRight=True))
        height, width = self._importer.image.shape[:2]
        self._sizeText = self._leftText("")
        form.addWidget(row(SectionLabel(f"Original: {width} x {height}", theme=theme, divider=True), self._sizeText,
                           None))

        self._methodControl = SegmentedControl(
            {method.capitalize(): method for method in METHODS}, selected=self._settings.method,
            onChange=self._setMethod, theme=theme,
        )
        form.addWidget(labelled("Pixelation", self._methodControl, theme=theme))

        self._paletteControl = SegmentedControl(
            {"Own Colors": OWN, ".gpl File": GPL, "Generate": GENERATE}, selected=self._settings.palette,
            onChange=self._setPaletteSource, theme=theme,
        )
        form.addWidget(labelled("Palette", self._paletteControl, theme=theme))

        self._ownText = self._leftText("")
        self._gplText = self._leftText("")
        self._gplRow = row(BubbleButton("Choose .gpl...", onClick=self._chooseGpl, theme=theme), self._gplText)
        self._countField = NumberField(onChange=self._setColorCount, minimum=1, maximum=self.MAX_GENERATED,
                                       theme=theme)
        self._countField.setValue(self._settings.colorCount)
        self._countRow = labelled("Colors", self._countField, theme=theme, alignRight=True)
        for detail in (self._ownText, self._gplRow, self._countRow):
            form.addWidget(detail)
        form.addStretch(1)

        self._errorText = self._leftText("")
        self._errorText.setWordWrap(True)
        self._errorText.setVisible(False)
        form.addWidget(self._errorText)

        self._importButton = BubbleButton("Import", onClick=self._import, theme=theme)
        form.addWidget(row(None, BubbleButton("Cancel", onClick=self.reject, theme=theme), self._importButton))

        self._scaleField.setValue(self._settings.scale)
        self._refreshControls()
        self._recompute()

    def _leftText(self, text):
        label = Text(text)
        label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        label.setStyleSheet(f"color: {self._theme.ink};")
        return label

    # -- settings ---------------------------------------------------------

    def _setScale(self, value):
        self._settings.scale = int(value)
        self._refreshControls()
        self._recompute()

    def _setMethod(self, method):
        self._settings.method = method
        self._recompute()

    def _setColorCount(self, value):
        self._settings.colorCount = int(value)
        self._recompute()

    def _setPaletteSource(self, source):
        if source == GPL and self._settings.gplPalette is None and not self._chooseGpl():
            self._paletteControl.setValue(self._settings.palette)  # no file: back to what it was
            return
        self._settings.palette = source
        self._refreshControls()
        self._recompute()

    def _chooseGpl(self):
        """Asks for a .gpl file and switches to it; False if none was loaded."""
        path, _ = QFileDialog.getOpenFileName(self, "Choose Palette", "", "GIMP Palettes (*.gpl)")
        if not path:
            return False
        try:
            palette = Palette.loadGpl(path)
        except (OSError, ValueError) as error:
            MessageWindow.ask(self, "Can't Use That Palette", str(error), theme=self._theme)
            return False
        self._settings.gplPalette = palette
        self._gplName = path.replace("\\", "/").rsplit("/", 1)[-1]
        self._settings.palette = GPL
        self._paletteControl.setValue(GPL)
        self._refreshControls()
        self._recompute()
        return True

    def _refreshControls(self):
        width, height = self._importer.resultSize(self._settings.scale)
        self._sizeText.setText(f"Compressed: {width} x {height}")
        source = self._settings.palette
        self._ownText.setVisible(source == OWN)
        self._gplRow.setVisible(source == GPL)
        self._countRow.setVisible(source == GENERATE)
        gpl = self._settings.gplPalette
        if gpl is not None:
            self._gplText.setText(f"{self._gplName}, {len(gpl)} colors")

    # -- preview ------------------------------------------------------------

    def _recompute(self):
        """Starts a preview for the current settings - or, while one is
        still working, marks that another is wanted once it's done."""
        self._importButton.setEnabled(False)
        if self._worker is not None:
            self._pending = True
            return
        self._worker = _PreviewWorker(self._importer, deepcopy(self._settings), self)
        self._worker.finishedPreview.connect(self._showPreview)
        self._worker.start()

    def _showPreview(self, settings, pixels, paletteSize, needsMethod, error):
        self._worker.wait()
        self._worker.deleteLater()
        self._worker = None
        if self._pending:
            self._pending = False
            self._recompute()
            return
        self._errorText.setText(f"Couldn't make a preview: {error}")
        self._errorText.setVisible(bool(error))
        if pixels is None:
            return  # Import stays off: there's nothing to import
        self._shown = settings
        self._preview.setPixels(pixels)
        self._methodControl.setEnabled(needsMethod)  # off when every block is one color
        if settings.palette == OWN:
            self._ownText.setText(f"{paletteSize} colors")
        self._importButton.setEnabled(True)

    def waitForPreview(self):
        """Blocks until the preview is up to date (for tests)."""
        while self._worker is not None:
            self._worker.wait()
            from PySide6.QtWidgets import QApplication
            QApplication.processEvents()

    # -- result -------------------------------------------------------------

    def _import(self):
        self.canvas = self._importer.canvas(self._shown)
        self.accept()

    def done(self, result):
        if self._worker is not None:
            self._worker.wait()
        super().done(result)
