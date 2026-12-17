from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QColorDialog, QToolTip
from PySide6.QtGui import QColor, QPainter
from PySide6.QtCore import Qt, QEvent, QRect

from .elements import (
    SectionLabel, MonoText, TextButton, BubbleButton, BubbleLineEdit, PopupWindow, ToolTileButton, labelled, Theme,
)
from .sprites import sprite, STANDARD_SCALE

SHADOW = ToolTileButton.SHADOW  # every drop shadow in the drawn UI is the same offset


def _hex(color):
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
    color's name."""

    MIN_COLUMNS = 5

    def __init__(self, onSelect=None, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        theme = theme or Theme()
        self._onSelect = onSelect
        self._frame = sprite("palette/swatch_small", STANDARD_SCALE)
        self._cell = self._frame.width() + STANDARD_SCALE  # one art pixel between swatches
        self._shadowColor = QColor(theme.clay500)
        self._colors = []
        self._names = []
        self.setMinimumWidth(self.MIN_COLUMNS * self._cell + SHADOW)

    def setColors(self, entries):
        """entries: (color, name) pairs, color an (r, g, b) triple."""
        self._colors = [QColor(_hex(color)) for color, _ in entries]
        self._names = [name for _, name in entries]
        self._fitHeight()
        self.update()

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


class EditColorWindow(PopupWindow):
    """Palette > Edit...: renames and recolors the primary color, following
    it while open."""

    def __init__(self, getController, paintState, theme: Theme = None, parent=None):
        theme = theme or Theme()
        super().__init__("Edit Color", theme=theme, parent=parent)
        self._getController = getController
        self._paintState = paintState

        self._nameEdit = BubbleLineEdit(theme=theme)
        self._nameEdit.setPlaceholderText("Unnamed")
        self._nameEdit.setFixedWidth(60 * STANDARD_SCALE)
        self._nameEdit.editingFinished.connect(self._rename)
        self.body.addWidget(labelled("Name", self._nameEdit, theme=theme), 0, Qt.AlignLeft)
        self.body.addWidget(BubbleButton("Pick Color...", onClick=self._pickColor, theme=theme), 0, Qt.AlignLeft)
        self.body.addStretch(1)

    def _index(self):
        controller = self._getController()
        if controller is None or len(controller.project.canvas.palette) == 0:
            return controller, None
        return controller, self._paintState.colorFor(controller.project.canvas.palette)

    def refresh(self):
        controller, index = self._index()
        self._nameEdit.setEnabled(index is not None)
        if index is not None and not self._nameEdit.hasFocus():
            self._nameEdit.setText(controller.project.canvas.palette[index].name)

    def _rename(self):
        controller, index = self._index()
        if index is not None and self._nameEdit.text() != controller.project.canvas.palette[index].name:
            controller.canvasController.renameColor(index, self._nameEdit.text())

    def _pickColor(self):
        controller, index = self._index()
        if index is None:
            return
        current = QColor(_hex(controller.project.canvas.palette[index].color))
        color = QColorDialog.getColor(current, self, "Choose Color")
        if color.isValid():
            controller.canvasController.recolorColor(index, (color.red(), color.green(), color.blue()))


class PaletteRail(QWidget):
    """The right column, as drawn: the palette as a swatch grid, Edit...
    for the primary color, the primary/secondary swatches with a swap
    button, and the layer number the layer tools draw with. Everything here
    reads and writes the ToolController's PaintState (see
    utils/tools/paintState.py), which is shared by every paint tool and
    persists across tabs; the palette itself is the active project's.

    Without a ToolController (a bare rail in a test) the grid isn't
    clickable and the color/layer sections are left empty."""

    def __init__(self, theme: Theme = None, toolController=None, **kwargs):
        super().__init__(**kwargs)
        self._theme = theme or Theme()
        self._toolController = toolController
        self._paintState = toolController.paintState if toolController is not None else None
        self._boundProjectController = None
        self._editWindow = None

        layout = QVBoxLayout(self)
        pad = 4 * STANDARD_SCALE
        layout.setContentsMargins(pad, pad, pad, pad)
        layout.setSpacing(3 * STANDARD_SCALE)

        layout.addWidget(SectionLabel("Palette", theme=self._theme, divider=True))
        self._grid = SwatchGrid(
            onSelect=self._selectColor if self._paintState is not None else None, theme=self._theme,
        )
        layout.addWidget(self._grid)
        layout.addWidget(TextButton("Edit...", onClick=self._openEditor, theme=self._theme), 0, Qt.AlignLeft)

        colorRow = QHBoxLayout()
        self._currentColors = CurrentColors(theme=self._theme)
        colorRow.addWidget(self._currentColors)
        colorRow.addStretch(1)
        colorRow.addWidget(TextButton(spriteName="controls/swap", onClick=self._swapColors, tooltip="Swap colors",
                                      theme=self._theme))
        layout.addLayout(colorRow)

        rule = QWidget()
        rule.setFixedHeight(STANDARD_SCALE)
        rule.setStyleSheet(f"background: {self._theme.clay500};")
        rule.setAttribute(Qt.WA_StyledBackground, True)
        layout.addWidget(rule)

        layerRow = QHBoxLayout()
        layerRow.addWidget(SectionLabel("Layer", theme=self._theme, divider=True))
        layerRow.addStretch(1)
        self._layerLabel = MonoText("", theme=self._theme)
        layerRow.addWidget(self._layerLabel)
        layout.addLayout(layerRow)

        stepRow = QHBoxLayout()
        stepRow.setSpacing(2 * STANDARD_SCALE)
        self._layerUp = TextButton("+", onClick=lambda: self._stepLayer(1), tooltip="Layer up", theme=self._theme)
        self._layerDown = TextButton("-", onClick=lambda: self._stepLayer(-1), tooltip="Layer down", theme=self._theme)
        stepRow.addWidget(self._layerUp)
        stepRow.addWidget(self._layerDown)
        stepRow.addStretch(1)
        layout.addLayout(stepRow)
        layout.addStretch(1)

        if self._toolController is not None:
            self._toolController.paintStateChanged.connect(self._refreshPaintState)
        self._rebuild()

    # -- binding to whichever project is currently active --------------

    def bindProject(self, projectController):
        if self._boundProjectController is not None:
            self._boundProjectController.paletteChanged.disconnect(self._rebuild)
        self._boundProjectController = projectController
        if projectController is not None:
            projectController.paletteChanged.connect(self._rebuild)
        self._rebuild()

    def _palette(self):
        controller = self._boundProjectController
        return controller.project.canvas.palette if controller is not None else []

    def _rebuild(self):
        self._grid.setColors([(entry.color, entry.name) for entry in self._palette()])
        self._refreshPaintState()

    def _refreshPaintState(self):
        if self._paintState is None:
            return
        palette = self._palette()
        if len(palette):
            self._currentColors.setColors(
                _hex(palette[self._paintState.colorFor(palette)].color),
                _hex(palette[self._paintState.colorFor(palette, secondary=True)].color),
            )
        self._layerLabel.setText(str(self._paintState.layer))
        if self._editWindow is not None:
            self._editWindow.refresh()

    # -- actions ---------------------------------------------------------

    def _selectColor(self, index, secondary):
        if secondary:
            self._paintState.setSecondaryColor(index)
        else:
            self._paintState.setColor(index)

    def _swapColors(self):
        if self._paintState is not None:
            self._paintState.swapColors()

    def _stepLayer(self, delta):
        if self._paintState is not None:
            self._paintState.setLayer(self._paintState.layer + delta)

    def _openEditor(self):
        if self._paintState is None:
            return
        if self._editWindow is None:
            self._editWindow = EditColorWindow(
                lambda: self._boundProjectController, self._paintState, theme=self._theme, parent=self,
            )
        self._editWindow.refresh()
        self._editWindow.show()
        self._editWindow.raise_()
        self._editWindow.activateWindow()
