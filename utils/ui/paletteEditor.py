"""Palette > Edit...: the palette editor."""

from copy import deepcopy

from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout
from PySide6.QtGui import QColor, QPainter, QImage, QPixmap
from PySide6.QtCore import Qt

from .elements import (
    PopupWindow, BubbleButton, BubbleLineEdit, TextButton, ColorSwatch, NumberField, labelled, row, Theme,
)
from .sprites import STANDARD_SCALE
from .swatches import SwatchGrid, hexColor
from ..data.colorNaming import autoNamesForUnnamed


class ColorPlane(QWidget):
    """Picks a color by eye: saturation (across) by value (down) for one
    hue, with the hue strip beside it. Drawn in art pixels, so it reads as
    pixel art like everything else. Calls `onChange(QColor)` while clicked
    or dragged."""

    SIZE = 48  # art pixels
    STRIP = 6
    GAP = 2

    def __init__(self, onChange=None, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        theme = theme or Theme()
        self._onChange = onChange
        self._markColors = (QColor(theme.ink), QColor(theme.paper))
        self._hue, self._sat, self._val = 0.0, 0.0, 1.0
        self._dragging = None
        self._plane = None
        self._strip = self._render(1, lambda x, y: QColor.fromHsvF(self._hueAt(y), 1, 1))
        self.setFixedSize((self.SIZE + self.GAP + self.STRIP) * STANDARD_SCALE, self.SIZE * STANDARD_SCALE)
        self.setCursor(Qt.CrossCursor)

    def _hueAt(self, y):
        return min(y / (self.SIZE - 1), 0.999)

    def _render(self, width, colorAt):
        image = QImage(width, self.SIZE, QImage.Format_RGB32)
        for y in range(self.SIZE):
            for x in range(width):
                image.setPixelColor(x, y, colorAt(x, y))
        widthOut = (self.STRIP if width == 1 else width) * STANDARD_SCALE
        return QPixmap.fromImage(image.scaled(widthOut, self.SIZE * STANDARD_SCALE))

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
            last = self.SIZE - 1
            self._plane = self._render(self.SIZE, lambda x, y: QColor.fromHsvF(self._hue, x / last, 1 - y / last))
        s = STANDARD_SCALE
        side = self.SIZE * s
        stripX = (self.SIZE + self.GAP) * s
        ink, paper = self._markColors
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._plane)
        painter.drawPixmap(stripX, 0, self._strip)
        # A hollow 3x3 mark on the color, and a notch on the strip at its hue.
        x = round(self._sat * (side - s))
        y = round((1 - self._val) * (side - s))
        color = ink if self._val > 0.5 else paper
        for dx, dy in ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)):
            painter.fillRect(x + dx * s, y + dy * s, s, s, color)
        painter.fillRect(stripX, round(self._hue * (side - s)), self.STRIP * s, s, ink)
        painter.end()

    def _pick(self, pos):
        side = self.SIZE * STANDARD_SCALE
        fraction = lambda v: min(max(v / (side - 1), 0.0), 1.0)
        if self._dragging == "strip":
            self._hue = min(fraction(pos.y()), 0.999)
            self._plane = None
        else:
            self._sat, self._val = fraction(pos.x()), 1 - fraction(pos.y())
        self.update()
        if self._onChange is not None:
            self._onChange(self.color())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            pos = event.position().toPoint()
            self._dragging = "plane" if pos.x() < self.SIZE * STANDARD_SCALE else "strip"
            self._pick(pos)

    def mouseMoveEvent(self, event):
        if self._dragging is not None:
            self._pick(event.position().toPoint())

    def mouseReleaseEvent(self, event):
        self._dragging = None


class PaletteEditorWindow(PopupWindow):
    """The whole palette on the left - click a color to edit it, + adds a
    color (a copy of the selected one), X deletes the selected one - and the
    selected color's name and color on the right, picked on the ColorPlane
    or typed as R/G/B or hex.

    Edits are made on a copy of the palette and reach the project only on
    Apply, all at once as one undo step (CanvasController.replacePalette);
    Cancel drops them. Selecting a color here doesn't change what the paint
    tools draw with, but after Apply they follow their colors to wherever
    those ended up. A palette change from elsewhere while this is open
    (undo, another tab) reloads it, dropping anything not yet applied."""

    COLUMNS = 8

    def __init__(self, paintState, theme: Theme = None, parent=None):
        theme = theme or Theme()
        super().__init__("Palette", theme=theme, parent=parent)
        self._paintState = paintState
        self._controller = None
        self._palette = None  # the working copy
        self._sources = []  # the project palette index each working entry came from, None if new
        self._selected = 0
        self._changed = False
        S = STANDARD_SCALE

        columns = QHBoxLayout()
        columns.setSpacing(8 * S)
        self.body.addLayout(columns)

        left = QVBoxLayout()
        left.setSpacing(3 * S)
        self._grid = SwatchGrid(onSelect=lambda index, secondary: self._pick(index), markSelected=True, theme=theme)
        self._grid.setFixedWidth(self._grid.columnsWidth(self.COLUMNS))
        left.addWidget(self._grid)
        self._addButton = TextButton("+", onClick=self._add, tooltip="Add a color", theme=theme)
        self._deleteButton = TextButton("X", onClick=self._delete, tooltip="Delete this color", theme=theme)
        left.addWidget(row(self._addButton, self._deleteButton, None, spacing=2 * S))
        left.addStretch(1)
        columns.addLayout(left)

        right = QVBoxLayout()
        right.setSpacing(4 * S)
        self._nameEdit = BubbleLineEdit(theme=theme)
        self._nameEdit.setPlaceholderText("Unnamed")
        self._nameEdit.setFixedSize(60 * S, BubbleButton.HEIGHT)
        self._nameEdit.editingFinished.connect(self._rename)
        right.addWidget(labelled("Name", self._nameEdit, theme=theme), 0, Qt.AlignLeft)
        self._plane = ColorPlane(onChange=self._setColor, theme=theme)
        self._swatch = ColorSwatch(spriteName="palette/swatch_large")
        right.addWidget(row(self._plane, self._swatch, spacing=4 * S), 0, Qt.AlignLeft)
        self._channels = [
            NumberField(onChange=lambda value, i=i: self._setChannel(i, value), minimum=0, maximum=255,
                        width=24 * S, theme=theme)
            for i in range(3)
        ]
        right.addWidget(row(*(labelled(name, field, theme=theme) for name, field in zip("RGB", self._channels)),
                            spacing=4 * S), 0, Qt.AlignLeft)
        self._hexEdit = BubbleLineEdit(theme=theme)
        self._hexEdit.setFixedSize(48 * S, BubbleButton.HEIGHT)
        self._hexEdit.editingFinished.connect(self._setHex)
        right.addWidget(labelled("Hex", self._hexEdit, theme=theme), 0, Qt.AlignLeft)
        right.addStretch(1)
        columns.addLayout(right)

        self._cancelButton = BubbleButton("Cancel", onClick=self._cancel, theme=theme)
        self._applyButton = BubbleButton("Apply", onClick=self._apply, theme=theme)
        self.body.addWidget(row(None, self._cancelButton, self._applyButton))

    # -- the project ------------------------------------------------------

    def bindProject(self, controller):
        if self._controller is not None:
            self._controller.paletteChanged.disconnect(self._reload)
        self._controller = controller
        if controller is not None:
            controller.paletteChanged.connect(self._reload)
        self._reload()

    def startEditing(self):
        """Opens on a fresh copy of the palette, on the primary color."""
        self._reload()
        if self._palette is not None and len(self._palette):
            self._select(self._paintState.colorFor(self._palette))

    def _reload(self):
        palette = self._controller.project.canvas.palette if self._controller is not None else None
        self._palette = deepcopy(palette) if palette is not None else None
        self._sources = list(range(len(palette))) if palette is not None else []
        self._setChanged(False)
        self._showPalette()

    def _apply(self):
        self._rename()
        if not self._changed or self._controller is None:
            return
        primary, secondary = self._paintState.color, self._paintState.secondaryColor
        remap = self._controller.canvasController.replacePalette(deepcopy(self._palette), list(self._sources))
        # The paint tools keep drawing with the same colors, wherever they moved.
        if primary < len(remap):
            self._paintState.setColor(remap[primary])
        if secondary < len(remap):
            self._paintState.setSecondaryColor(remap[secondary])

    def _cancel(self):
        self._reload()
        self.close()

    def _setChanged(self, changed):
        self._changed = changed
        self._applyButton.setEnabled(changed)
        self._cancelButton.setText("Cancel" if changed else "Close")

    # -- the working copy ---------------------------------------------------

    def _showPalette(self):
        entries = [(entry.color, entry.name) for entry in self._palette] if self._palette is not None else []
        self._grid.setColors(entries)
        self._selected = min(self._selected, max(len(entries) - 1, 0))
        enabled = bool(entries)
        for widget in (self._nameEdit, self._plane, self._hexEdit, self._addButton, *self._channels):
            widget.setEnabled(enabled)
        self._deleteButton.setEnabled(len(entries) > 1)  # every pixel needs a color to fall back on
        if enabled:
            self._select(self._selected)

    def _pick(self, index):
        self._rename()  # a name still being typed belongs to the color it was typed for
        self._select(index)

    def _select(self, index):
        self._selected = index
        self._grid.setSelected(index)
        entry = self._palette[index]
        self._nameEdit.setText(entry.name)
        color = QColor(hexColor(entry.color))
        self._plane.setColor(color)
        self._showColor(color)

    def _showColor(self, color):
        for field, value in zip(self._channels, (color.red(), color.green(), color.blue())):
            field.setValue(value)
        self._hexEdit.setText(color.name())
        self._swatch.setColor(color.name())

    def _setColor(self, color):
        """A new color for the selected entry (the plane shows it already)."""
        self._palette.setColor(self._selected, (color.red(), color.green(), color.blue()))
        self._showColor(color)
        self._grid.setColors([(entry.color, entry.name) for entry in self._palette])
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

    def _rename(self):
        if self._palette is not None and self._nameEdit.text() != self._palette[self._selected].name:
            self._palette.rename(self._selected, self._nameEdit.text())
            self._grid.setColors([(entry.color, entry.name) for entry in self._palette])
            self._setChanged(True)

    def _add(self):
        self._rename()
        index = self._palette.add(self._palette[self._selected].color)
        self._palette.rename(index, autoNamesForUnnamed(self._palette).get(index, ""))
        self._sources.append(None)
        self._selected = index
        self._setChanged(True)
        self._showPalette()

    def _delete(self):
        if len(self._palette) < 2:
            return
        self._rename()
        self._palette.remove(self._selected)
        del self._sources[self._selected]
        self._setChanged(True)
        self._showPalette()
