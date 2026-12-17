from PySide6.QtCore import QObject, Signal

from ..tools.tool import ToolRegistry
from ..tools.wandTool import WandTool
from ..tools.brushSelectTool import BrushSelectTool
from ..tools.paintState import PaintState
from ..tools.paintTools import (
    BrushColorTool, BucketColorTool, EyedropperColorTool,
    BrushLayerTool, BucketLayerTool, EyedropperLayerTool,
)


class ToolController(QObject):
    """Owns the ToolRegistry and routes canvas press/drag/release events
    to the active tool. Lives on AppController, not ProjectController -
    the selected tool and its options (e.g. "contiguous" on) persist
    across tabs, like a normal image editor's tool state does.

    A press/drag/.../release sequence is one gesture: press resolves and
    holds onto whichever ProjectController is active at that moment and
    brackets the whole sequence in beginGesture()/endGesture() so it
    undoes as one step, and every call in between - even if the active
    tab somehow changes mid-drag - keeps targeting that same controller
    rather than re-resolving a possibly different one. Tools themselves
    only ever call canvasController methods (selection, height, hollow/
    margin - see CanvasController), so that's what actually gets handed
    to onPress/onDrag/onRelease, not the ProjectController itself.

    `useLayers` (set by CanvasArea depending on which pane - color or
    layer canvas - sent the event) rides along on every call and is
    forwarded to the tool unchanged; see FunctionalTool.onPress for what
    a tool does with it.

    Also owns the one PaintState (the color index and layer number the
    paint tools draw with, and the eyedroppers set) - app-wide for the
    same reason the selected tool is - and re-announces its changes as
    `paintStateChanged` for views that show it."""

    activeToolChanged = Signal(object)  # Tool
    paintStateChanged = Signal()

    def __init__(self, appController, parent=None):
        super().__init__(parent)
        self.appController = appController
        self.paintState = PaintState()
        self.paintState.subscribe(self.paintStateChanged.emit)
        # Order is only "which is active first" (the registry defaults to
        # index 0) - how tools are grouped on screen is ToolRail's
        # business. "wand" is the selection bucket and "brushSelect" the
        # selection brush; the paint tools are named modality-first
        # (brushColor, bucketLayer, ...) to match.
        self.registry = ToolRegistry([
            WandTool(), BrushSelectTool(),
            BrushColorTool(self.paintState), BucketColorTool(self.paintState),
            EyedropperColorTool(self.paintState),
            BrushLayerTool(self.paintState), BucketLayerTool(self.paintState),
            EyedropperLayerTool(self.paintState),
        ])
        self._gestureController = None
        self._gestureOpen = False

    def setActiveTool(self, name):
        self.registry.setActiveTool(name)
        self.activeToolChanged.emit(self.registry.activeTool)

    def press(self, pos, useLayers=False, secondary=False):
        """Starts a gesture. `secondary` is a right-click gesture: it
        only starts if the active tool `supportsSecondary` - otherwise
        nothing happens and this returns False, so the caller knows not to
        route the drag/release that follows."""
        tool = self.registry.activeTool
        if secondary and (tool is None or not tool.supportsSecondary):
            return False
        self._gestureController = self.appController.activeController
        # A tool that never edits the project (an eyedropper) must not
        # open an undo gesture - beginGesture() pushes a snapshot and
        # marks the project dirty unconditionally.
        self._gestureOpen = (
            self._gestureController is not None and tool is not None and tool.editsProject
        )
        if self._gestureOpen:
            self._gestureController.beginGesture()
        self._dispatch("onPress", pos, useLayers, secondary)
        return True

    def drag(self, pos, useLayers=False, secondary=False):
        self._dispatch("onDrag", pos, useLayers, secondary)

    def release(self, pos, useLayers=False, secondary=False):
        self._dispatch("onRelease", pos, useLayers, secondary)
        if self._gestureOpen:
            self._gestureController.endGesture()
        self._gestureController = None
        self._gestureOpen = False

    def _dispatch(self, handlerName, pos, useLayers=False, secondary=False):
        tool = self.registry.activeTool
        controller = self._gestureController or self.appController.activeController
        if tool is None or controller is None:
            return
        # Only a tool that declared supportsSecondary has handlers that
        # accept the keyword - the rest never see it.
        extra = {"secondary": True} if secondary else {}
        getattr(tool, handlerName)(controller.canvasController, pos, useLayers=useLayers, **extra)
