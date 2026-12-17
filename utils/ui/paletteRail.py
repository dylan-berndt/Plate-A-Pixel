from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QToolTip
from PySide6.QtGui import QColor, QPainter, QImage, QPixmap
from PySide6.QtCore import Qt, QEvent, QRect

from .elements import (
    SectionLabel, MonoText, TextButton, BubbleButton, BubbleLineEdit, PopupWindow, ToolTileButton, ColorSwatch,
    NumberField, Debouncer, labelled, row, Theme,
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


class EditColorWindow(PopupWindow):
    """Palette > Edit...: the primary color's name, and its color - picked
    on the ColorPlane or typed as R/G/B or hex. Follows the primary color
    while open. Color edits apply as you go, debounced so a drag across the
    plane is one undo step."""

    DEBOUNCE_MS = 250

    def __init__(self, getController, paintState, theme: Theme = None, parent=None):
        theme = theme or Theme()
        super().__init__("Edit Color", theme=theme, parent=parent)
        self._getController = getController
        self._paintState = paintState
        self._debouncer = Debouncer(self.DEBOUNCE_MS, self)
        self._color = QColor()
        self._editedIndex = None

        self._nameEdit = BubbleLineEdit(theme=theme)
        self._nameEdit.setPlaceholderText("Unnamed")
        self._nameEdit.setFixedWidth(60 * STANDARD_SCALE)
        self._nameEdit.editingFinished.connect(self._rename)
        self.body.addWidget(labelled("Name", self._nameEdit, theme=theme), 0, Qt.AlignLeft)

        self._plane = ColorPlane(onChange=lambda color: self._setColor(color, edited=True), theme=theme)
        self._swatch = ColorSwatch(spriteName="palette/swatch_large")
        self.body.addWidget(row(self._plane, self._swatch, spacing=4 * STANDARD_SCALE), 0, Qt.AlignLeft)

        self._channels = [
            NumberField(onChange=lambda value, i=i: self._setChannel(i, value), minimum=0, maximum=255,
                        width=24 * STANDARD_SCALE, theme=theme)
            for i in range(3)
        ]
        self.body.addWidget(row(*(labelled(name, field, theme=theme) for name, field in zip("RGB", self._channels)),
                                spacing=4 * STANDARD_SCALE), 0, Qt.AlignLeft)

        self._hexEdit = BubbleLineEdit(theme=theme)
        self._hexEdit.setFixedSize(48 * STANDARD_SCALE, BubbleButton.HEIGHT)
        self._hexEdit.editingFinished.connect(self._setHex)
        self.body.addWidget(labelled("Hex", self._hexEdit, theme=theme), 0, Qt.AlignLeft)
        self.body.addStretch(1)

    def _index(self):
        controller = self._getController()
        if controller is None or len(controller.project.canvas.palette) == 0:
            return controller, None
        return controller, self._paintState.colorFor(controller.project.canvas.palette)

    def refresh(self):
        controller, index = self._index()
        if (controller, index) != self._editedIndex:
            self._debouncer.flush()  # an edit still waiting belongs to the color it was made on
            self._editedIndex = (controller, index)
        for widget in (self._nameEdit, self._plane, self._hexEdit, *self._channels):
            widget.setEnabled(index is not None)
        if index is None:
            return
        entry = controller.project.canvas.palette[index]
        if not self._nameEdit.hasFocus():
            self._nameEdit.setText(entry.name)
        # While an edit is waiting, the palette is behind what's shown here.
        if not self._debouncer.pending():
            self._setColor(QColor(_hex(entry.color)))

    def _setColor(self, color, edited=False):
        """Shows `color` everywhere but the plane while it's being dragged,
        and if `edited`, queues it as the primary color's new color."""
        self._color = QColor(color)
        if not edited:
            self._plane.setColor(color)
        for field, value in zip(self._channels, (color.red(), color.green(), color.blue())):
            if not field.hasFocus():
                field.setValue(value)
        if not self._hexEdit.hasFocus():
            self._hexEdit.setText(color.name())
        self._swatch.setColor(color.name())
        controller, index = self._index()
        if edited and index is not None:
            rgb = (color.red(), color.green(), color.blue())
            self._debouncer.call("color", lambda: controller.canvasController.recolorColor(index, rgb))

    def _setChannel(self, channel, value):
        rgb = [self._color.red(), self._color.green(), self._color.blue()]
        rgb[channel] = int(value)
        color = QColor(*rgb)
        self._plane.setColor(color)
        self._setColor(color, edited=True)

    def _setHex(self):
        text = self._hexEdit.text().strip()
        color = QColor(text if text.startswith("#") else "#" + text)
        if not color.isValid():
            self._hexEdit.setText(self._color.name())
            return
        self._plane.setColor(color)
        self._setColor(color, edited=True)

    def _rename(self):
        controller, index = self._index()
        if index is not None and self._nameEdit.text() != controller.project.canvas.palette[index].name:
            controller.canvasController.renameColor(index, self._nameEdit.text())

    def hideEvent(self, event):
        self._debouncer.flush()
        super().hideEvent(event)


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
