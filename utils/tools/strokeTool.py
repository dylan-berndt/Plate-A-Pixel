"""What every brush shares: stamping along a drag without gaps."""

import numpy as np

from .tool import FunctionalTool


def cellsBetween(start, end):
    """Every (row, col) from `start` to `end` inclusive, in order, one per
    step along the longer axis - the straight line a fast drag skipped
    over. Mouse-move events arrive sparsely, so a brush that only stamped
    at each reported position would leave gaps in a quick stroke."""
    (y0, x0), (y1, x1) = start, end
    count = max(abs(y1 - y0), abs(x1 - x0)) + 1
    rows = np.rint(np.linspace(y0, y1, count)).astype(int)
    cols = np.rint(np.linspace(x0, x1, count)).astype(int)
    return list(zip(rows.tolist(), cols.tolist()))


class StrokeTool(FunctionalTool):
    """A brush: press stamps at the pointer, and each drag stamps every
    cell on the straight line from the previous position (cellsBetween),
    so throwing the mouse around still leaves an unbroken stroke. Used by
    the paint brushes (paintTools.py) and the selection brush
    (brushSelectTool.py).

    Subclasses implement `_stroke(controller, cells, secondary)`, called
    once per press or drag event with every cell to stamp, in order - one
    edit per event rather than per cell."""

    brushPreview = True

    def __init__(self, name: str, options: dict, selections: dict):
        super().__init__(name=name, options=options, selections=selections)
        self._lastPos = None

    def _stroke(self, controller, cells, secondary):
        raise NotImplementedError

    def onPress(self, controller, pos, useLayers=False, secondary=False):
        self._lastPos = pos
        self._stroke(controller, [pos], secondary)

    def onDrag(self, controller, pos, useLayers=False, secondary=False):
        # [1:] - the first cell is where the last stamp already landed.
        cells = cellsBetween(self._lastPos, pos)[1:] if self._lastPos is not None else [pos]
        self._lastPos = pos
        if cells:
            self._stroke(controller, cells, secondary)

    def onRelease(self, controller, pos, useLayers=False, secondary=False):
        self._lastPos = None
