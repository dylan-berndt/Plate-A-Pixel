import numpy as np
from PySide6.QtWidgets import QVBoxLayout, QGridLayout, QButtonGroup, QFrame
from PySide6.QtCore import Qt

from .elements import ToolTileButton, SectionLabel, Stepper, Panel, Theme

# What the rail shows, top to bottom: (group title, [(tool name, sprite,
# tooltip), ...]) - tool names are ToolController's registry names (the
# selection bucket is still called "wand", see ToolController). A group
# lays its tools out two to a row, so the third (an eyedropper) wraps
# onto its own row, as in the drawn UI.
TOOL_GROUPS = (
    ("Color", (
        ("brushColor", "tools/brush_color", "Color brush"),
        ("bucketColor", "tools/bucket_color", "Color bucket"),
        ("eyedropperColor", "tools/eyedropper_color", "Color eyedropper"),
    )),
    ("Layer", (
        ("brushLayer", "tools/brush_layer", "Layer brush"),
        ("bucketLayer", "tools/bucket_layer", "Layer bucket"),
        ("eyedropperLayer", "tools/eyedropper_layer", "Layer eyedropper"),
    )),
    ("Selection", (
        ("brushSelect", "tools/brush_selection", "Selection brush"),
        ("wand", "tools/bucket_selection", "Selection bucket"),
    )),
)
TOOLS_PER_ROW = 2


def selectionHeightText(canvas):
    """What the layer-height stepper should display for the current
    selection: the shared height when every selected cell agrees, "*"
    when they don't (mixed selection - no single value to show), "-"
    when nothing is selected at all."""
    if not canvas.selection.any():
        return "-"
    heights = canvas.layers[canvas.selection]
    if np.all(heights == heights[0]):
        return str(int(heights[0]))
    return "*"


class ToolRail(Panel):
    """The left rail: tool selection, grouped by what the tool works on
    (Color / Layer / Selection - see TOOL_GROUPS) and drawn with the
    hand-made sprites, plus the layer-height stepper, which is the view
    for CanvasController.transformSelectionLayer(delta) - it raises or
    lowers whatever is *selected*, which none of the paint tools do (they
    draw an absolute layer number), so it stays a separate control.

    Needs both appController (to resolve whichever project is active at
    click time, for the height buttons and tool switching) and
    toolController (to switch tools and know which one is active) since
    those live on AppController but aren't the same object."""

    def __init__(self, appController, toolController, theme: Theme = None, **kwargs):
        theme = theme or Theme()
        super().__init__(theme.clay400, ("right",), theme=theme, **kwargs)
        self._appController = appController
        self._toolController = toolController
        self._boundProjectController = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 8, 6, 8)
        layout.setSpacing(6)
        layout.setAlignment(layout.alignment())

        self._toolGroup = QButtonGroup(self)
        self._toolGroup.setExclusive(True)
        self._toolButtons = {}
        for title, tools in TOOL_GROUPS:
            label = SectionLabel(title, theme=theme, divider=True)
            layout.addWidget(label)
            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(4)
            for index, (name, spriteName, tooltip) in enumerate(tools):
                button = ToolTileButton(
                    spriteName, tooltip=tooltip, theme=theme,
                    onClick=(lambda checked, n=name: self._toolController.setActiveTool(n)),
                )
                self._toolGroup.addButton(button)
                self._toolButtons[name] = button
                grid.addWidget(button, index // TOOLS_PER_ROW, index % TOOLS_PER_ROW)
            # Left-aligned and not stretched: a ToolTileButton is a fixed
            # size, and a group with a lone tool in its last row would
            # otherwise center it.
            grid.setColumnStretch(TOOLS_PER_ROW, 1)
            layout.addLayout(grid)

        divider = QFrame()
        divider.setFixedHeight(theme.borderWidth)
        divider.setStyleSheet(f"background: {theme.clay500};")
        layout.addWidget(divider)

        layerLabel = SectionLabel("Layer", theme=theme)
        layerLabel.setAlignment(Qt.AlignCenter)
        layout.addWidget(layerLabel)
        self._layerStepper = Stepper(
            "-", onIncrement=self._raiseSelection, onDecrement=self._lowerSelection, theme=theme,
            vertical=True,
        )
        layout.addWidget(self._layerStepper)

        layout.addStretch(1)

        self._toolController.activeToolChanged.connect(self._onActiveToolChanged)
        self._onActiveToolChanged(self._toolController.registry.activeTool)

    def _onActiveToolChanged(self, tool):
        if tool is None:
            return
        button = self._toolButtons.get(tool.name)
        if button is not None:
            button.setChecked(True)

    def _raiseSelection(self):
        self._transformSelection(1)

    def _lowerSelection(self):
        self._transformSelection(-1)

    def _transformSelection(self, delta):
        controller = self._appController.activeController
        if controller is None:
            return
        controller.canvasController.transformSelectionLayer(delta)

    # -- binding to whichever project is currently active --------------

    def bindProject(self, projectController):
        if self._boundProjectController is not None:
            self._boundProjectController.selectionChanged.disconnect(self._refreshLayerStepper)
            self._boundProjectController.meshInvalidated.disconnect(self._refreshLayerStepper)
        self._boundProjectController = projectController
        if projectController is not None:
            projectController.selectionChanged.connect(self._refreshLayerStepper)
            # meshInvalidated, not meshReady: the "+"/"-" buttons go
            # through editing(affectsMesh=True), which mutates
            # canvas.layers synchronously and only *then* calls
            # rebuildMesh() - meshInvalidated fires immediately off the
            # back of that same call, while meshReady only fires once the
            # debounced background worker finishes recomputing actual mesh
            # geometry (up to MESH_DEBOUNCE_MS plus however long that
            # computation takes - a real, visible delay on a bigger
            # canvas). The number this stepper shows only ever reads
            # canvas.layers directly (see selectionHeightText), which is
            # already correct the instant the button click returns, so
            # waiting for the mesh pipeline to catch up was just an
            # unnecessary lag on top of already-current data.
            projectController.meshInvalidated.connect(self._refreshLayerStepper)
        self._refreshLayerStepper()

    def _refreshLayerStepper(self):
        if self._boundProjectController is None:
            self._layerStepper.setText("-")
            return
        canvas = self._boundProjectController.project.canvas
        self._layerStepper.setText(selectionHeightText(canvas))
