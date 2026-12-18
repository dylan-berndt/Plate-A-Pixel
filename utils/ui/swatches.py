"""The drawn palette swatches, shared by the palette column and the
palette editor."""

from PySide6.QtWidgets import QWidget, QToolTip
from PySide6.QtGui import QColor, QPainter
from PySide6.QtCore import Qt, QEvent, QRect

from .elements import ToolTileButton, Theme
from .sprites import sprite, STANDARD_SCALE

SHADOW = ToolTileButton.SHADOW  # every drop shadow in the drawn UI is the same offset


def hexColor(color):
    r, g, b = (int(c) for c in color)
    return f"#{r:02x}{g:02x}{b:02x}"


NOTHING_TIP = "Nothing (erases the pixel)"


def paintNothing(painter, rect, theme):
    """The "nothing" color: the canvas's checkerboard, in two-art-pixel
    checks, as what shows through a pixel that isn't there."""
    painter.fillRect(rect, QColor(theme.paper))
    check = 2 * STANDARD_SCALE
    light = QColor(theme.clay200)
    for y in range(0, rect.height(), check):
        for x in range((y // check) % 2 * check, rect.width(), 2 * check):
            painter.fillRect(QRect(rect.x() + x, rect.y() + y, check, check).intersected(rect), light)


def paintSelectedOutline(painter, rect, theme):
    """The swatch frame's outer square in white instead of black: marks a
    swatch as the primary or secondary color (the corner mark stays)."""
    line = STANDARD_SCALE
    white = QColor(theme.paper)
    for edge in ((0, 0, rect.width(), line), (0, rect.height() - line, rect.width(), line),
                 (0, 0, line, rect.height()), (rect.width() - line, 0, line, rect.height())):
        painter.fillRect(QRect(rect.x() + edge[0], rect.y() + edge[1], edge[2], edge[3]), white)


def _paintSwatches(painter, swatches, frame, shadowColor, theme, selected=()):
    """`swatches` as (QRect, color) pairs, color None for "nothing": one
    drop shadow under them all, then each color in the drawn `frame`, the
    ones at positions in `selected` with a white outline. A swatch's
    shadow is moved by SHADOW and one art pixel larger, so neighbours'
    shadows join up."""
    grow = STANDARD_SCALE
    for rect, _ in swatches:
        painter.fillRect(rect.translated(SHADOW, SHADOW).adjusted(0, 0, grow, grow), shadowColor)
    for position, (rect, color) in enumerate(swatches):
        if color is None:
            paintNothing(painter, rect, theme)
        else:
            painter.fillRect(rect, color)
        painter.drawPixmap(rect.topLeft(), frame)
        if position in selected:
            paintSelectedOutline(painter, rect, theme)


class SwatchGrid(QWidget):
    """The palette's colors as a grid of small drawn swatches, as many
    columns as fit, after a "nothing" swatch (a checkerboard - painting it
    erases pixels, see Canvas.NOTHING) once there are colors. Left click
    calls `onSelect(index, False)` (primary), right click `onSelect(index,
    True)` (secondary), with NOTHING for the nothing swatch. Hovering shows
    the color's name."""

    MIN_COLUMNS = 5

    def __init__(self, onSelect=None, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        self._theme = theme or Theme()
        self._onSelect = onSelect
        self._frame = sprite("palette/swatch_small", STANDARD_SCALE)
        self._cell = self._frame.width() + STANDARD_SCALE  # one art pixel between swatches
        self._shadowColor = QColor(self._theme.clay500)
        self._colors = []  # by slot: None (nothing) first, then the palette's
        self._names = []
        self._selected = set()  # palette indices outlined in white (primary, secondary)
        self.setMinimumWidth(self.MIN_COLUMNS * self._cell + SHADOW)

    def setColors(self, entries):
        """entries: (color, name) pairs, color an (r, g, b) triple."""
        nothing = [None] if entries else []
        self._colors = nothing + [QColor(hexColor(color)) for color, _ in entries]
        self._names = [NOTHING_TIP] * len(nothing) + [name or "Unnamed" for _, name in entries]
        self._fitHeight()
        self.update()

    def setSelected(self, indices):
        """Outlines the swatches of these palette indices (NOTHING
        included) in white - the primary and secondary colors."""
        indices = set(indices)
        if indices != self._selected:
            self._selected = indices
            self.update()

    @staticmethod
    def _colorIndex(slot):
        """The palette index a slot stands for: slot 0 is NOTHING."""
        return slot - 1

    def _columns(self):
        return max(1, (self.width() - SHADOW) // self._cell)

    def _fitHeight(self):
        rows = -(-len(self._colors) // self._columns())
        self.setFixedHeight(rows * self._cell + SHADOW if rows else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fitHeight()

    def _rect(self, index):
        row, column = divmod(index, self._columns())
        return QRect(column * self._cell, row * self._cell, self._frame.width(), self._frame.height())

    def _slotAt(self, pos):
        for slot in range(len(self._colors)):
            if self._rect(slot).contains(pos):
                return slot
        return None

    def indexAt(self, pos):
        """The palette index under `pos` - NOTHING on the nothing swatch -
        or None off the swatches."""
        slot = self._slotAt(pos)
        return None if slot is None else self._colorIndex(slot)

    def paintEvent(self, event):
        painter = QPainter(self)
        _paintSwatches(
            painter, [(self._rect(i), color) for i, color in enumerate(self._colors)], self._frame, self._shadowColor,
            self._theme, selected={slot for slot in range(len(self._colors)) if self._colorIndex(slot) in self._selected},
        )
        painter.end()

    def mousePressEvent(self, event):
        index = self.indexAt(event.position().toPoint())
        if self._onSelect is not None and index is not None and event.button() in (Qt.LeftButton, Qt.RightButton):
            self._onSelect(index, event.button() == Qt.RightButton)
            event.accept()
            return
        super().mousePressEvent(event)

    def event(self, event):
        if event.type() == QEvent.ToolTip:
            slot = self._slotAt(event.pos())
            if slot is not None:
                QToolTip.showText(event.globalPos(), self._names[slot], self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)


class CurrentColors(QWidget):
    """The primary and secondary colors, as two large drawn swatches on one
    shadow - a checkerboard for "nothing". Display only."""

    GAP = 3 * STANDARD_SCALE

    def __init__(self, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        self._theme = theme or Theme()
        self._frame = sprite("palette/swatch_large", STANDARD_SCALE)
        self._shadowColor = QColor(self._theme.clay500)
        self._colors = [QColor(self._theme.paper), QColor(self._theme.paper)]
        size = self._frame.size()
        self.setFixedSize(2 * size.width() + self.GAP + SHADOW + STANDARD_SCALE, size.height() + SHADOW + STANDARD_SCALE)

    def setColors(self, primary, secondary):
        """Each a color name ("#rrggbb"), or None for "nothing"."""
        self._colors = [None if color is None else QColor(color) for color in (primary, secondary)]
        self.update()

    def paintEvent(self, event):
        size = self._frame.size()
        rects = [QRect(0, 0, size.width(), size.height()),
                 QRect(size.width() + self.GAP, 0, size.width(), size.height())]
        painter = QPainter(self)
        # One block of shadow under the pair, gap included.
        painter.fillRect(rects[0].united(rects[1]).translated(SHADOW, SHADOW).adjusted(0, 0, STANDARD_SCALE, STANDARD_SCALE),
                         self._shadowColor)
        for rect, color in zip(rects, self._colors):
            if color is None:
                paintNothing(painter, rect, self._theme)
            else:
                painter.fillRect(rect, color)
            painter.drawPixmap(rect.topLeft(), self._frame)
        painter.end()
