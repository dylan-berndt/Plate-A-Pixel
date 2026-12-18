from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout
from PySide6.QtCore import Qt

from .elements import SectionLabel, MonoText, TextButton, Theme
from .sprites import STANDARD_SCALE
from .swatches import SwatchGrid, CurrentColors, hexColor
from .paletteEditor import PaletteEditorWindow
from ..data.canvas import NOTHING


class PaletteRail(QWidget):
    """The right column, as drawn: the palette as a swatch grid, Edit...
    (the PaletteEditorWindow), the primary/secondary swatches with a swap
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
            def shown(index):  # a color name, or None for "nothing"
                return None if index == NOTHING else hexColor(palette[index].color)
            primary, secondary = self._paintState.colorFor(palette), self._paintState.colorFor(palette, secondary=True)
            self._currentColors.setColors(shown(primary), shown(secondary))
            self._grid.setSelected({primary, secondary})
        self._layerLabel.setText(str(self._paintState.layer))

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
            self._editWindow = PaletteEditorWindow(self._paintState, theme=self._theme, parent=self)
        self._editWindow.startEditing(self._boundProjectController)
        self._editWindow.show()
        self._editWindow.raise_()
        self._editWindow.activateWindow()
