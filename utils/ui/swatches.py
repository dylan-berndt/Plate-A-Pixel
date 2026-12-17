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


def _paintSwatches(painter, swatches, frame, shadowColor):
    """`swatches` as (QRect, color) pairs: one drop shadow under them all,
    then each color in the drawn `frame`. A swatch's shadow is moved by
    SHADOW and one art pixel larger, so neighbours' shadows join up."""
    grow = STANDARD_SCALE
    for rect, _ in swatches:
        painter.fillRect(rect.translated(SHADOW, SHADOW).adjusted(0, 0, grow, grow), shadowColor)
    for rect, color in swatches:
        painter.fillRect(rect, color)
        painter.drawPixmap(rect.topLeft(), frame)


class SwatchGrid(QWidget):
    """The palette's colors as a grid of small drawn swatches, as many
    columns as fit. Left click calls `onSelect(index, False)` (primary),
    right click `onSelect(index, True)` (secondary). Hovering shows the
    color's name. With `markSelected`, `setSelected(index)` outlines one
    swatch (the palette editor's) - a stand-in until there's drawn art for
    it; the grid is then inset by the outline's width so it fits at the
    edges."""

    MIN_COLUMNS = 5

    def __init__(self, onSelect=None, markSelected: bool = False, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        theme = theme or Theme()
        self._onSelect = onSelect
        self._inset = STANDARD_SCALE if markSelected else 0
        self._selected = None
        self._markColor = QColor(theme.paper)
        self._frame = sprite("palette/swatch_small", STANDARD_SCALE)
        self._cell = self._frame.width() + STANDARD_SCALE  # one art pixel between swatches
        self._shadowColor = QColor(theme.clay500)
        self._colors = []
        self._names = []
        self.setMinimumWidth(self.columnsWidth(self.MIN_COLUMNS))

    def columnsWidth(self, columns):
        """The width that fits exactly `columns` swatches across."""
        return 2 * self._inset + columns * self._cell + SHADOW

    def setSelected(self, index):
        self._selected = index
        self.update()

    def setColors(self, entries):
        """entries: (color, name) pairs, color an (r, g, b) triple."""
        self._colors = [QColor(hexColor(color)) for color, _ in entries]
        self._names = [name for _, name in entries]
        self._fitHeight()
        self.update()

    def _columns(self):
        return max(1, (self.width() - 2 * self._inset - SHADOW) // self._cell)

    def _fitHeight(self):
        rows = -(-len(self._colors) // self._columns())
        self.setFixedHeight(2 * self._inset + rows * self._cell + SHADOW if rows else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fitHeight()

    def _rect(self, index):
        row, column = divmod(index, self._columns())
        return QRect(self._inset + column * self._cell, self._inset + row * self._cell,
                     self._frame.width(), self._frame.height())

    def indexAt(self, pos):
        for index in range(len(self._colors)):
            if self._rect(index).contains(pos):
                return index
        return None

    def paintEvent(self, event):
        painter = QPainter(self)
        _paintSwatches(
            painter, [(self._rect(i), color) for i, color in enumerate(self._colors)], self._frame, self._shadowColor,
        )
        if self._selected is not None and self._selected < len(self._colors):
            rect = self._rect(self._selected).adjusted(-self._inset, -self._inset, self._inset, self._inset)
            painter.setPen(Qt.NoPen)
            for edge in (rect.adjusted(0, 0, 0, -rect.height() + self._inset),
                         rect.adjusted(0, rect.height() - self._inset, 0, 0),
                         rect.adjusted(0, 0, -rect.width() + self._inset, 0),
                         rect.adjusted(rect.width() - self._inset, 0, 0, 0)):
                painter.fillRect(edge, self._markColor)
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
            index = self.indexAt(event.pos())
            if index is not None:
                QToolTip.showText(event.globalPos(), self._names[index] or "Unnamed", self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)


class CurrentColors(QWidget):
    """The primary and secondary colors, as two large drawn swatches on one
    shadow. Display only."""

    GAP = 3 * STANDARD_SCALE

    def __init__(self, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        theme = theme or Theme()
        self._frame = sprite("palette/swatch_large", STANDARD_SCALE)
        self._shadowColor = QColor(theme.clay500)
        self._colors = [QColor(theme.paper), QColor(theme.paper)]
        size = self._frame.size()
        self.setFixedSize(2 * size.width() + self.GAP + SHADOW + STANDARD_SCALE, size.height() + SHADOW + STANDARD_SCALE)

    def setColors(self, primary: str, secondary: str):
        self._colors = [QColor(primary), QColor(secondary)]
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
            painter.fillRect(rect, color)
            painter.drawPixmap(rect.topLeft(), self._frame)
        painter.end()
