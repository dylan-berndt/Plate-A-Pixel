from PySide6.QtWidgets import QWidget, QHBoxLayout

from .elements import SpriteButton, Panel, Theme, buildOptionWidget, EDGE_INSET
from .sprites import STANDARD_SCALE


class ToolOptionsBar(Panel):
    """The bar directly under the tab strip: the active tool's own
    options (built generically off Tool.options - see
    utils/tools/tool.py's Options schema - so a new tool never needs
    hand-written UI here), plus Undo/Redo for whichever project is
    active. Options write straight back to tool.selections - a
    FunctionalTool's onPress/onDrag reads that dict directly at gesture
    time, so there's no controller call for a selection change. What the
    paint tools draw with (colors, layer) is in the palette column instead
    (see PaletteRail)."""

    HEIGHT = 18 * STANDARD_SCALE  # fixed, so switching tools never shifts the canvas

    def __init__(self, appController, toolController, theme: Theme = None, **kwargs):
        theme = theme or Theme()
        super().__init__(theme.clay400, ("bottom",), theme=theme, **kwargs)
        self._theme = theme
        self._appController = appController
        self._toolController = toolController
        self.setFixedHeight(self.HEIGHT)

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(EDGE_INSET, 0, EDGE_INSET, 0)
        self._layout.setSpacing(6)

        self._optionsContainer = QWidget()
        self._optionsLayout = QHBoxLayout(self._optionsContainer)
        self._optionsLayout.setContentsMargins(0, 0, 0, 0)
        self._optionsLayout.setSpacing(12)
        self._layout.addWidget(self._optionsContainer, 1)

        self._undoButton = SpriteButton("controls/button_undo", onClick=self._undo, tooltip="Undo")
        self._redoButton = SpriteButton("controls/button_redo", onClick=self._redo, tooltip="Redo")
        self._layout.addWidget(self._undoButton)
        self._layout.addWidget(self._redoButton)

        self._toolController.activeToolChanged.connect(self._rebuild)
        self._toolController.toolOptionsChanged.connect(self._onToolOptionsChanged)
        self._rebuild(self._toolController.registry.activeTool)

    def _onToolOptionsChanged(self, tool):
        if tool is self._toolController.registry.activeTool:
            self._rebuild(tool)

    def _rebuild(self, tool):
        while self._optionsLayout.count():
            item = self._optionsLayout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # deleteLater(), not setParent(None): takeAt() already
                # detaches the widget from the layout, so setParent(None)
                # here would just turn it into an orphaned, independent
                # top-level window (never shown, but never freed either)
                # instead of actually destroying it. deleteLater() destroys
                # it on the next event-loop tick while it's still parented,
                # so it never becomes a window at all.
                widget.deleteLater()

        if tool is None:
            return

        for key, option in tool.options.items():
            widget = buildOptionWidget(
                option, tool.selections[key],
                onChange=(lambda value, k=key: tool.selections.__setitem__(k, value)),
                theme=self._theme,
            )
            self._optionsLayout.addWidget(widget, 0)

        # Without this, leftover horizontal space in the bar gets
        # distributed across the option widgets themselves instead of
        # staying empty - every option would stretch to fill the bar.
        self._optionsLayout.addStretch(1)

    def _undo(self):
        controller = self._appController.activeController
        if controller is not None:
            controller.undo()
        self.refreshUndoRedo()

    def _redo(self):
        controller = self._appController.activeController
        if controller is not None:
            controller.redo()
        self.refreshUndoRedo()

    def refreshUndoRedo(self):
        controller = self._appController.activeController
        self._undoButton.setEnabled(controller is not None and controller.canUndo)
        self._redoButton.setEnabled(controller is not None and controller.canRedo)
