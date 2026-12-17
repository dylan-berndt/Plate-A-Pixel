from PySide6.QtWidgets import QVBoxLayout, QGridLayout, QButtonGroup

from .elements import ToolTileButton, SectionLabel, Panel, Theme, EDGE_INSET
from .toolOptionsBar import ToolOptionsBar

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


class ToolRail(Panel):
    """The left rail: tool selection, grouped by what the tool works on
    (Color / Layer / Selection - see TOOL_GROUPS) and drawn with the
    hand-made sprites. Follows ToolController: clicking a tile activates
    that tool, and the tile of whichever tool is active is highlighted."""

    def __init__(self, toolController, theme: Theme = None, **kwargs):
        theme = theme or Theme()
        super().__init__(theme.clay400, ("right",), theme=theme, **kwargs)
        self._toolController = toolController

        layout = QVBoxLayout(self)
        layout.setSpacing(6)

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

        layout.addStretch(1)
        # Lowered so the first heading (Color) is level with the options
        # bar's first label (Mode), both centred in the bar's height.
        headingHeight = layout.itemAt(0).widget().sizeHint().height()
        top = (ToolOptionsBar.HEIGHT - theme.borderWidth - headingHeight) // 2
        layout.setContentsMargins(EDGE_INSET, top, EDGE_INSET, EDGE_INSET)

        self._toolController.activeToolChanged.connect(self._onActiveToolChanged)
        self._onActiveToolChanged(self._toolController.registry.activeTool)

    def _onActiveToolChanged(self, tool):
        if tool is None:
            return
        button = self._toolButtons.get(tool.name)
        if button is not None:
            button.setChecked(True)
