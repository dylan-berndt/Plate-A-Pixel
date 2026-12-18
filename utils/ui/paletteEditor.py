"""Palette > Edit...: the palette editor."""

from copy import deepcopy

import numpy as np
from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QLineEdit, QScrollArea, QFileDialog
from PySide6.QtGui import QColor, QPainter, QImage, QPixmap
from PySide6.QtCore import Qt, QEvent

from .elements import (
    PopupWindow, MessageWindow, BubbleButton, BubbleLineEdit, TextButton, ColorSwatch, NumberField, labelled, row,
    Theme,
)
from .sprites import STANDARD_SCALE
from .swatches import hexColor
from ..data.colorNaming import autoNamesForUnnamed
from ..data.palette import Palette

S = STANDARD_SCALE


class ColorPlane(QWidget):
    """Picks a color by eye: saturation (across) by value (down) for one
    hue, with the hue strip beside it, `width` x `height` art pixels in
    all. Drawn in art pixels, so it reads as pixel art like everything
    else. Calls `onChange(QColor)` while clicked or dragged."""

    STRIP = 6  # art pixels
    GAP = 2

    def __init__(self, width: int = 56, height: int = 48, onChange=None, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        theme = theme or Theme()
        self._onChange = onChange
        self._markColors = (QColor(theme.ink), QColor(theme.paper))
        self._planeSize = (width - self.GAP - self.STRIP, height)
        self._hue, self._sat, self._val = 0.0, 0.0, 1.0
        self._dragging = None
        self._plane = None
        hues = [QColor.fromHsvF(min(y / (height - 1), 0.999), 1, 1) for y in range(height)]
        self._strip = self._pixmap(np.array([[c.red(), c.green(), c.blue()] for c in hues], np.uint8)[:, None, :],
                                   self.STRIP)
        self.setFixedSize(width * S, height * S)
        self.setCursor(Qt.CrossCursor)

    @staticmethod
    def _pixmap(rgb, width=None):
        """An (h, w, 3) array as a pixmap at art scale - `width` art pixels
        wide if given, stretching each column."""
        rgb = np.ascontiguousarray(rgb)
        h, w, _ = rgb.shape
        image = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        return QPixmap.fromImage(image.scaled((width or w) * S, h * S))

    def _renderPlane(self):
        w, h = self._planeSize
        pure = QColor.fromHsvF(self._hue, 1, 1)
        pure = np.array([pure.red(), pure.green(), pure.blue()], float)
        sat = np.linspace(0, 1, w)[None, :, None]
        val = np.linspace(1, 0, h)[:, None, None]
        rgb = val * (255 * (1 - sat) + sat * pure)  # HSV with this hue, per art pixel
        return self._pixmap(np.round(rgb).astype(np.uint8))

    def color(self):
        return QColor.fromHsvF(self._hue, self._sat, self._val)

    def setColor(self, color: QColor):
        hue, sat, val, _ = color.getHsvF()
        if hue >= 0 and sat > 0 and hue != self._hue:  # a grey has no hue: keep the last one
            self._hue = hue
            self._plane = None
        self._sat, self._val = sat, val
        self.update()

    def paintEvent(self, event):
        if self._plane is None:
            self._plane = self._renderPlane()
        w, h = (n * S for n in self._planeSize)
        stripX = w + self.GAP * S
        ink, paper = self._markColors
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._plane)
        painter.drawPixmap(stripX, 0, self._strip)
        # A hollow 3x3 mark on the color, and a notch on the strip at its hue.
        x = round(self._sat * (w - S))
        y = round((1 - self._val) * (h - S))
        color = ink if self._val > 0.5 else paper
        for dx, dy in ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)):
            painter.fillRect(x + dx * S, y + dy * S, S, S, color)
        painter.fillRect(stripX, round(self._hue * (h - S)), self.STRIP * S, S, ink)
        painter.end()

    def _pick(self, pos):
        w, h = (n * S for n in self._planeSize)
        fraction = lambda v, size: min(max(v / (size - 1), 0.0), 1.0)
        if self._dragging == "strip":
            self._hue = min(fraction(pos.y(), h), 0.999)
            self._plane = None
        else:
            self._sat, self._val = fraction(pos.x(), w), 1 - fraction(pos.y(), h)
        self.update()
        if self._onChange is not None:
            self._onChange(self.color())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            pos = event.position().toPoint()
            self._dragging = "plane" if pos.x() < self._planeSize[0] * S else "strip"
            self._pick(pos)

    def mouseMoveEvent(self, event):
        if self._dragging is not None:
            self._pick(event.position().toPoint())

    def mouseReleaseEvent(self, event):
        self._dragging = None


class PaletteRow(QWidget):
    """One color in the palette editor's list: its swatch, its name (typed
    in place) and an X to delete it. Clicking the row, or into its name,
    calls `onSelect()`; a selected row has the white outline."""

    HEIGHT = 12 * S

    def __init__(self, color, name, onSelect, onRename, onDelete, theme: Theme, **kwargs):
        super().__init__(**kwargs)
        self._onSelect = onSelect
        self._markColor = QColor(theme.paper)
        self._selected = False
        self.setFixedHeight(self.HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3 * S, 0, 2 * S, 0)
        layout.setSpacing(3 * S)
        self._swatch = ColorSwatch(spriteName="palette/swatch_small")
        layout.addWidget(self._swatch)
        self.nameEdit = QLineEdit(name)
        self.nameEdit.setPlaceholderText("Unnamed")
        self.nameEdit.setFrame(False)
        self.nameEdit.setStyleSheet(f"QLineEdit {{ background: transparent; border: none; color: {theme.ink}; }}")
        self.nameEdit.editingFinished.connect(lambda: onRename(self.nameEdit.text()))
        self.nameEdit.installEventFilter(self)
        layout.addWidget(self.nameEdit, 1)
        self.deleteButton = TextButton("X", onClick=lambda: onDelete(), divider=False, tooltip="Delete this color",
                                       theme=theme)
        layout.addWidget(self.deleteButton)
        self.setColor(color)

    def setColor(self, color):
        self._swatch.setColor(hexColor(color))

    def setSelected(self, selected: bool):
        self._selected = selected
        self.update()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.FocusIn:
            self._onSelect()
        return False

    def mousePressEvent(self, event):
        self._onSelect()

    def paintEvent(self, event):
        if self._selected:
            painter = QPainter(self)
            r = self.rect()
            for edge in ((0, 0, r.width(), S), (0, r.height() - S, r.width(), S),
                         (0, 0, S, r.height()), (r.width() - S, 0, S, r.height())):
                painter.fillRect(*edge, self._markColor)
            painter.end()


class PaletteEditorWindow(PopupWindow):
    """The palette editor: a scrolling list of the colors on the left -
    click a row to edit that color, type its name in place, X deletes it,
    + adds a copy of the selected one - and the selected color on the
    right, picked on the ColorPlane or typed as R/G/B or hex. The list's
    swatches show each change as it's made.

    Modal, and the only place the palette is edited. Edits are made on a
    copy and reach the project only on Apply, all at once as one undo step
    (CanvasController.replacePalette); Cancel drops them. Selecting a
    color here doesn't change what the paint tools draw with, but after
    Apply they follow their colors to wherever those ended up."""

    LIST_WIDTH = 92 * S

    def __init__(self, paintState, theme: Theme = None, parent=None):
        theme = theme or Theme()
        super().__init__("Palette", theme=theme, parent=parent)
        self.setModal(True)
        self._theme = theme
        self._paintState = paintState
        self._controller = None
        self._palette = None  # the working copy
        self._sources = []  # the project palette index each working entry came from, None if new
        self._rows = []
        self._selected = 0
        self._changed = False

        columns = QHBoxLayout()
        columns.setSpacing(6 * S)
        self.body.addLayout(columns)

        # The right column first: its height is the list's.
        right = QWidget()
        rightLayout = QVBoxLayout(right)
        rightLayout.setContentsMargins(0, 0, 0, 0)
        rightLayout.setSpacing(4 * S)
        self._channels = [
            NumberField(onChange=lambda value, i=i: self._setChannel(i, value), minimum=0, maximum=255,
                        width=24 * S, theme=theme)
            for i in range(3)
        ]
        channelRow = row(*(labelled(name, field, theme=theme) for name, field in zip("RGB", self._channels)),
                         spacing=4 * S)
        width = channelRow.sizeHint().width() // S  # the plane spans the column's full width
        self._plane = ColorPlane(width, width - ColorPlane.GAP - ColorPlane.STRIP, onChange=self._setColor,
                                 theme=theme)
        rightLayout.addWidget(self._plane)
        rightLayout.addWidget(channelRow)
        self._hexEdit = BubbleLineEdit(theme=theme)
        self._hexEdit.setFixedSize(48 * S, BubbleButton.HEIGHT)
        self._hexEdit.editingFinished.connect(self._setHex)
        # Alone on its row, so at the right edge - under the B field.
        rightLayout.addWidget(labelled("Hex", self._hexEdit, theme=theme, alignRight=True))

        left = QVBoxLayout()
        left.setSpacing(2 * S)
        self._list = QWidget()
        self._listLayout = QVBoxLayout(self._list)
        self._listLayout.setContentsMargins(0, 0, 0, 0)
        self._listLayout.setSpacing(0)
        self._scroll = QScrollArea()
        self._scroll.setWidget(self._list)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet(f"""
            QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}
            QScrollBar:vertical {{ background: {theme.clay500}; width: {3 * S}px; margin: 0; }}
            QScrollBar::handle:vertical {{ background: {theme.ink}; min-height: {6 * S}px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
        """)
        self._scroll.setFixedSize(self.LIST_WIDTH, right.sizeHint().height() - BubbleButton.HEIGHT - left.spacing())
        left.addWidget(self._scroll)
        left.addWidget(row(TextButton("+", onClick=self._add, tooltip="Add a color", theme=theme),
                           # A lambda: clicked() passes its `checked` flag, which must never
                           # reach _importGpl as a path (False opened the console: a crash).
                           TextButton("Import .gpl...", onClick=lambda: self._importGpl(), divider=False,
                                      tooltip="Add the colors of a GIMP palette that aren't here yet", theme=theme),
                           None, spacing=3 * S))
        columns.addLayout(left)
        columns.addWidget(right, 0, Qt.AlignTop)

        self._cancelButton = BubbleButton("Cancel", onClick=self.close, theme=theme)
        self._applyButton = BubbleButton("Apply", onClick=self._apply, theme=theme)
        self.body.addWidget(row(None, self._cancelButton, self._applyButton))

    # -- the project ------------------------------------------------------

    def startEditing(self, controller):
        """A fresh copy of `controller`'s palette, on the primary color."""
        self._controller = controller
        self._load()
        if self._palette is not None and len(self._palette):
            # "Nothing" isn't a palette entry to edit: start on the first color.
            self._select(max(0, self._paintState.colorFor(self._palette)))

    def _load(self):
        palette = self._controller.project.canvas.palette if self._controller is not None else None
        self._palette = deepcopy(palette) if palette is not None else None
        self._sources = list(range(len(palette))) if palette is not None else []
        self._setChanged(False)
        self._showPalette()

    def _apply(self):
        if not self._changed or self._controller is None:
            return
        primary, secondary = self._paintState.color, self._paintState.secondaryColor
        remap = self._controller.canvasController.replacePalette(deepcopy(self._palette), list(self._sources))
        # The paint tools keep drawing with the same colors, wherever they
        # moved - NOTHING if that color was deleted, and NOTHING stays NOTHING.
        if 0 <= primary < len(remap):
            self._paintState.setColor(remap[primary])
        if 0 <= secondary < len(remap):
            self._paintState.setSecondaryColor(remap[secondary])
        self._load()

    def _setChanged(self, changed):
        self._changed = changed
        self._applyButton.setEnabled(changed)
        self._cancelButton.setText("Cancel" if changed else "Close")

    # -- the working copy ---------------------------------------------------

    def _showPalette(self):
        """Rebuilds the list - after colors are added or deleted."""
        for old in self._rows:
            old.nameEdit.blockSignals(True)  # losing focus as it goes mustn't rename whatever now has its index
            old.deleteLater()
        self._rows = []
        entries = list(self._palette) if self._palette is not None else []
        while self._listLayout.count():
            self._listLayout.takeAt(0)
        for index, entry in enumerate(entries):
            paletteRow = PaletteRow(
                entry.color, entry.name, theme=self._theme,
                onSelect=lambda i=index: self._select(i),
                onRename=lambda name, i=index: self._rename(i, name),
                onDelete=lambda i=index: self._delete(i),
            )
            paletteRow.deleteButton.setEnabled(len(entries) > 1)  # every pixel needs a color to fall back on
            self._listLayout.addWidget(paletteRow)
            self._rows.append(paletteRow)
        self._listLayout.addStretch(1)
        for widget in (self._plane, self._hexEdit, *self._channels):
            widget.setEnabled(bool(entries))
        if entries:
            self._select(min(self._selected, len(entries) - 1))

    def _select(self, index):
        self._selected = index
        for i, paletteRow in enumerate(self._rows):
            paletteRow.setSelected(i == index)
        self._scroll.ensureWidgetVisible(self._rows[index], 0, 0)
        color = QColor(hexColor(self._palette[index].color))
        self._plane.setColor(color)
        self._showColor(color)

    def _showColor(self, color):
        for field, value in zip(self._channels, (color.red(), color.green(), color.blue())):
            field.setValue(value)
        self._hexEdit.setText(color.name())

    def _setColor(self, color):
        """A new color for the selected entry (the plane shows it already)."""
        rgb = (color.red(), color.green(), color.blue())
        self._palette.setColor(self._selected, rgb)
        self._rows[self._selected].setColor(rgb)
        self._showColor(color)
        self._setChanged(True)

    def _setChannel(self, channel, value):
        rgb = list(self._palette[self._selected].color)
        rgb[channel] = int(value)
        color = QColor(*rgb)
        self._plane.setColor(color)
        self._setColor(color)

    def _setHex(self):
        text = self._hexEdit.text().strip()
        color = QColor(text if text.startswith("#") else "#" + text)
        if not color.isValid():
            self._hexEdit.setText(QColor(hexColor(self._palette[self._selected].color)).name())
            return
        self._plane.setColor(color)
        self._setColor(color)

    def _rename(self, index, name):
        if index < len(self._palette) and name != self._palette[index].name:
            self._palette.rename(index, name)
            self._setChanged(True)

    def _add(self):
        index = self._palette.add(self._palette[self._selected].color)
        self._palette.rename(index, autoNamesForUnnamed(self._palette).get(index, ""))
        self._sources.append(None)
        self._selected = index
        self._setChanged(True)
        self._showPalette()

    def _importGpl(self, path=None):
        """Adds a GIMP palette's colors to the working copy - only those not
        already in it (see Palette.merge) - naming any it leaves unnamed.
        Like every edit here, it reaches the project on Apply."""
        if self._palette is None:
            return
        if not isinstance(path, str):
            path, _ = QFileDialog.getOpenFileName(self, "Import Palette", "", "GIMP Palettes (*.gpl)")
            if not path:
                return
        try:
            imported = Palette.loadGpl(path)
        except (OSError, ValueError) as error:
            MessageWindow.ask(self, "Can't Use That Palette", str(error), theme=self._theme)
            return
        added = self._palette.merge(imported)
        if not added:
            MessageWindow.ask(self, "Nothing New", f"All {len(imported)} colors in that palette are already here.",
                              theme=self._theme)
            return
        names = autoNamesForUnnamed(self._palette)
        for index in added:
            if index in names:
                self._palette.rename(index, names[index])
        self._sources.extend([None] * len(added))
        self._selected = added[0]
        self._setChanged(True)
        self._showPalette()

    def _delete(self, index):
        if len(self._palette) < 2:
            return
        self._palette.remove(index)
        del self._sources[index]
        if self._selected > index:
            self._selected -= 1
        self._setChanged(True)
        self._showPalette()
