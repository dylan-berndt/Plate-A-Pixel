from PySide6.QtCore import QObject, Signal

from ..tools.tool import ToolRegistry
from ..tools.wandTool import WandTool
from ..tools.brushSelectTool import BrushSelectTool
from ..tools.paintState import PaintState
from ..data.canvas import NOTHING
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
    # A tool's selections changed from outside its options bar (a
    # keyboard shortcut - see stepBrushSize), so the bar shows it.
    toolOptionsChanged = Signal(object)  # Tool
    paintStateChanged = Signal()
    # A shortcut asked for the Canvas/Layer/Mesh view; AppWindow shows it.
    viewRequested = Signal(str)

    VIEWS = ("Canvas", "Layer", "Mesh")
    # Each paint action's (color, layer) tool: the one for the view you're
    # on, since the color brush and bucket only work on the Canvas view and
    # the layer ones on the Layer view (see Tool.pane).
    PANE_TOOLS = {
        "brush": ("brushColor", "brushLayer"),
        "bucket": ("bucketColor", "bucketLayer"),
        "eyedropper": ("eyedropperColor", "eyedropperLayer"),
    }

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
        self._gestureStarted = False
        self.view = "Canvas"

    def setActiveTool(self, name):
        self.registry.setActiveTool(name)
        self.activeToolChanged.emit(self.registry.activeTool)

    # -- views and the tool shortcuts ------------------------------------------

    def _paneTool(self, action):
        color, layer = self.PANE_TOOLS[action]
        return layer if self.view == "Layer" else color

    def selectAction(self, action):
        """The tool shortcuts B/G/I: `action` ("brush", "bucket" or
        "eyedropper") for the view you're on - the layer version on the
        Layer view, the color version on Canvas (and Mesh)."""
        self.setActiveTool(self._paneTool(action))

    def requestView(self, view):
        """The view shortcuts Z/X/C: asks AppWindow to show `view`."""
        if view in self.VIEWS:
            self.viewRequested.emit(view)

    def setView(self, view):
        """AppWindow tells this which view is showing, however it got there.
        A color or layer paint tool follows to its counterpart for the new
        view - brush stays brush - so the tool in hand works there. Mesh
        keeps the current tool (no paint tool works on it)."""
        self.view = view
        if view == "Mesh":
            return
        active = self.registry.activeTool
        for action, names in self.PANE_TOOLS.items():
            if active is not None and active.name in names:
                wanted = self._paneTool(action)
                if wanted != active.name:
                    self.setActiveTool(wanted)
                return

    def stepBrushSize(self, delta):
        """Grows (or with a negative `delta`, shrinks) the active tool's
        brush size within its slider's bounds. Nothing for a tool without
        a size (the buckets, the eyedroppers, the wand)."""
        tool = self.registry.activeTool
        if tool is None or "size" not in tool.options:
            return
        bounds = tool.options["size"].options
        size = min(bounds.get("Maximum", 100), max(bounds.get("Minimum", 1), tool.selections["size"] + delta))
        if size != tool.selections["size"]:
            tool.selections["size"] = size
            self.toolOptionsChanged.emit(tool)

    def stepPaintValue(self, delta):
        """Moves what the active paint tool draws with by `delta`: the
        primary color to a neighbour in palette order (stopping at either
        end) for a color tool, the layer number for a layer tool. Nothing
        for the selection tools, or for a color tool with no project open.
        "Nothing" comes first in the order, as on the palette grid."""
        tool = self.registry.activeTool
        if tool is None:
            return
        if "color" in tool.paintInputs:
            controller = self.appController.activeController
            if controller is None:
                return
            palette = controller.project.canvas.palette
            self.paintState.setColor(min(len(palette) - 1, max(NOTHING, self.paintState.colorFor(palette) + delta)))
        elif "layer" in tool.paintInputs:
            self.paintState.setLayer(self.paintState.layer + delta)

    def press(self, pos, useLayers=False, secondary=False):
        """Starts a gesture. `secondary` is a right-click gesture: it
        only starts if the active tool `supportsSecondary` - otherwise
        nothing happens and this returns False, so the caller knows not to
        route the drag/release that follows. Likewise a press on a pane
        the tool doesn't work on (see Tool.pane)."""
        tool = self.registry.activeTool
        if secondary and (tool is None or not tool.supportsSecondary):
            return False
        if tool is not None and not tool.worksOn(useLayers):
            return False
        self._gestureStarted = True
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

    # drag/release do nothing unless press started a gesture - a refused
    # press (see above) leaves the tool with no stroke to continue.
    def drag(self, pos, useLayers=False, secondary=False):
        if self._gestureStarted:
            self._dispatch("onDrag", pos, useLayers, secondary)

    def release(self, pos, useLayers=False, secondary=False):
        if not self._gestureStarted:
            return
        self._dispatch("onRelease", pos, useLayers, secondary)
        if self._gestureOpen:
            self._gestureController.endGesture()
        self._gestureController = None
        self._gestureOpen = False
        self._gestureStarted = False

    def _dispatch(self, handlerName, pos, useLayers=False, secondary=False):
        tool = self.registry.activeTool
        controller = self._gestureController or self.appController.activeController
        if tool is None or controller is None:
            return
        # Only a tool that declared supportsSecondary has handlers that
        # accept the keyword - the rest never see it.
        extra = {"secondary": True} if secondary else {}
        getattr(tool, handlerName)(controller.canvasController, pos, useLayers=useLayers, **extra)
