"""The color and layer tools: a brush, a bucket and an eyedropper for each
(the eyedroppers set what the brushes and buckets then draw with), next
to the selection brush/bucket in brushSelectTool.py/wandTool.py. Together
that's the 3x3 of modality (color / layer / selection) by action (brush /
bucket / eyedropper) the tool rail is laid out as - minus a selection
eyedropper, which has no meaning.

What the paint tools draw with is a shared PaintState (paintState.py):
`color` for the color tools, `layer` for the layer tools. Every edit here
changes the mesh (color picks which component a cell belongs to, layer is
its height), so each wraps itself in `editing(affectsMesh=True)` - unlike
the selection tools, which only announce `selectionChanged`."""

import numpy as np

from .tool import Options, FunctionalTool
from .paintState import PaintState


def _cellsBetween(start, end):
    """Every (row, col) from `start` to `end` inclusive, in order, one per
    step along the longer axis - the straight line a fast drag skipped
    over. Mouse-move events arrive sparsely, so a brush that only stamped
    at each reported position would leave gaps in a quick stroke."""
    (y0, x0), (y1, x1) = start, end
    count = max(abs(y1 - y0), abs(x1 - x0)) + 1
    rows = np.rint(np.linspace(y0, y1, count)).astype(int)
    cols = np.rint(np.linspace(x0, x1, count)).astype(int)
    return list(zip(rows.tolist(), cols.tolist()))


# -- brushes -----------------------------------------------------------------

class _PaintBrushTool(FunctionalTool):
    """`secondary` (a right-click gesture) only means something to the
    color brush - it draws the secondary color; the layer brush has no
    secondary layer yet and so declares `supportsSecondary = False`
    below.

    Press stamps a circle (the same shape BrushSelectTool selects - see
    Canvas._circleMask - so the hover preview is exactly what gets
    painted); dragging stamps along the line from the previous position.
    The whole stroke is one undo step (ToolController's gesture), and
    one mesh rebuild request per drag event rather than per stamped cell.
    Ignores `useLayers`: a spatial stamp means the same thing on either
    pane. With a selection, only selected cells are painted (see
    Canvas.editMask)."""

    brushPreview = True
    supportsSecondary = True

    def __init__(self, name: str, paintState: PaintState):
        super().__init__(
            name=name,
            options={"size": Options("Brush Size", "slider", {"Minimum": 1, "Maximum": 35})},
            selections={"size": 1},
        )
        self.paintState = paintState
        self._lastPos = None

    def _stamp(self, canvas, pos, secondary):
        raise NotImplementedError

    def _stroke(self, controller, cells, secondary):
        if not cells:
            return
        canvas = controller.project.canvas
        with controller.projectController.editing(affectsMesh=True):
            for cell in cells:
                self._stamp(canvas, cell, secondary)

    def onPress(self, controller, pos, useLayers=False, secondary=False):
        self._lastPos = pos
        self._stroke(controller, [pos], secondary)

    def onDrag(self, controller, pos, useLayers=False, secondary=False):
        # [1:] - the first cell is where the last stamp already landed.
        cells = _cellsBetween(self._lastPos, pos)[1:] if self._lastPos is not None else [pos]
        self._lastPos = pos
        self._stroke(controller, cells, secondary)

    def onRelease(self, controller, pos, useLayers=False, secondary=False):
        self._lastPos = None


class BrushColorTool(_PaintBrushTool):
    paintInputs = ("color",)
    pane = "color"

    def __init__(self, paintState: PaintState):
        super().__init__("brushColor", paintState)

    def _stamp(self, canvas, pos, secondary):
        canvas.brushPaintColor(
            pos, self.selections["size"], self.paintState.colorFor(canvas.palette, secondary),
        )


class BrushLayerTool(_PaintBrushTool):
    """Three modes. "draw" paints the active layer number - layer 0 is
    "empty", so that's also the eraser. "raise" and "lower" ignore the
    active layer and move every brushed cell up or down by exactly one,
    once per stroke however often the stroke passes over it (see
    Canvas.brushShiftLayer)."""

    paintInputs = ("layer",)
    pane = "layer"
    supportsSecondary = False

    def __init__(self, paintState: PaintState):
        super().__init__("brushLayer", paintState)
        self.options["mode"] = Options("Mode", "dropdown", {"Draw": "draw", "Raise": "raise", "Lower": "lower"})
        self.selections["mode"] = "draw"
        self._shifted = None  # cells raise/lower already moved this stroke

    def onPress(self, controller, pos, useLayers=False, secondary=False):
        self._shifted = np.zeros(controller.project.canvas.layers.shape, dtype=bool)
        super().onPress(controller, pos, useLayers, secondary)

    def onRelease(self, controller, pos, useLayers=False, secondary=False):
        super().onRelease(controller, pos, useLayers, secondary)
        self._shifted = None

    def _stamp(self, canvas, pos, secondary):
        mode = self.selections["mode"]
        if mode == "draw":
            canvas.brushPaintLayer(pos, self.selections["size"], self.paintState.layer)
        else:
            canvas.brushShiftLayer(pos, self.selections["size"], 1 if mode == "raise" else -1, self._shifted)


# -- buckets -----------------------------------------------------------------

class _BucketFillTool(FunctionalTool):
    """Click fills the region Canvas.regionMask picks out - the same
    region WandTool would select. Like WandTool, *what counts as matching*
    follows the pane clicked: on the color canvas a region is cells of the
    same color, on the layer canvas cells of the same height. Each bucket
    only works on its own pane (see Tool.pane), so in practice the color
    bucket matches colors and the layer bucket heights. As with the
    brushes, only the color bucket takes a right click (it fills the
    secondary color).
    With a selection, the fill only covers and spreads through selected
    cells (see Canvas.editMask/regionMask)."""

    def __init__(self, name: str, paintState: PaintState):
        super().__init__(
            name=name,
            options={
                "contiguous": Options("Contiguous", "checkbox", {"True": True, "False": False}),
                "diagonal": Options("Diagonals", "checkbox", {"True": True, "False": False}),
            },
            selections={"contiguous": True, "diagonal": False},
        )
        self.paintState = paintState

    def _fill(self, canvas, pos, source, secondary):
        raise NotImplementedError

    def onPress(self, controller, pos, useLayers=False, secondary=False):
        canvas = controller.project.canvas
        with controller.projectController.editing(affectsMesh=True):
            self._fill(canvas, pos, canvas.layers if useLayers else canvas.map, secondary)


class BucketColorTool(_BucketFillTool):
    paintInputs = ("color",)
    pane = "color"
    supportsSecondary = True

    def __init__(self, paintState: PaintState):
        super().__init__("bucketColor", paintState)

    def _fill(self, canvas, pos, source, secondary):
        canvas.bucketPaintColor(
            pos, self.paintState.colorFor(canvas.palette, secondary),
            contiguous=self.selections["contiguous"], diagonal=self.selections["diagonal"], source=source,
        )


class BucketLayerTool(_BucketFillTool):
    paintInputs = ("layer",)
    pane = "layer"

    def __init__(self, paintState: PaintState):
        super().__init__("bucketLayer", paintState)

    def _fill(self, canvas, pos, source, secondary):
        canvas.bucketPaintLayer(
            pos, self.paintState.layer,
            contiguous=self.selections["contiguous"], diagonal=self.selections["diagonal"], source=source,
        )


# -- eyedroppers -------------------------------------------------------------

class _EyedropperTool(FunctionalTool):
    """Click (or drag) to load the value under the pointer into the shared
    PaintState. Changes no project data, so `editsProject` is False: no
    undo step, no dirty flag. Unlike the brushes and buckets, works on
    either pane, and always samples its own property - the layer
    eyedropper reads a pixel's height on the color pane too."""

    editsProject = False

    def __init__(self, name: str, paintState: PaintState):
        super().__init__(name=name, options={}, selections={})
        self.paintState = paintState

    def _pick(self, canvas, pos, secondary):
        raise NotImplementedError

    def onPress(self, controller, pos, useLayers=False, secondary=False):
        self._pick(controller.project.canvas, pos, secondary)

    def onDrag(self, controller, pos, useLayers=False, secondary=False):
        self._pick(controller.project.canvas, pos, secondary)


class EyedropperColorTool(_EyedropperTool):
    """Left click loads the primary color, right click the secondary."""

    paintInputs = ("color",)
    supportsSecondary = True

    def __init__(self, paintState: PaintState):
        super().__init__("eyedropperColor", paintState)

    def _pick(self, canvas, pos, secondary):
        if secondary:
            self.paintState.setSecondaryColor(canvas.map[pos])
        else:
            self.paintState.setColor(canvas.map[pos])


class EyedropperLayerTool(_EyedropperTool):
    """An empty cell (layer below 1) loads as 0, i.e. "empty" - so
    sampling nothing and then painting erases."""

    paintInputs = ("layer",)

    def __init__(self, paintState: PaintState):
        super().__init__("eyedropperLayer", paintState)

    def _pick(self, canvas, pos, secondary):
        self.paintState.setLayer(max(0, canvas.layers[pos]))
