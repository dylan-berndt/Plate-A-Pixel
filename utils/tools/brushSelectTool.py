from .tool import Options
from .strokeTool import StrokeTool


class BrushSelectTool(StrokeTool):
    """Drag-to-select: stamps every cell within a radius of the pointer
    into the selection, along the same gapless stroke the paint brushes
    use (see StrokeTool), so a fast drag selects a continuous band.
    Ignores useLayers (see FunctionalTool.onPress) - Canvas.brushSelect
    is a pure radius stamp with no color/height test at all, so it
    already means the same thing on the color and layer canvases."""

    def __init__(self):
        super().__init__(
            name="brushSelect",
            options={
                "size": Options("Brush Size", "slider", {"Minimum": 1, "Maximum": 64}),
                "mode": Options(
                    "Mode", "dropdown",
                    {"Addition": "add", "Subtraction": "subtract", "Replacement": "replace", "Intersection": "intersect"},
                ),
            },
            selections={"size": 4, "mode": "add"},
        )
        self._strokeMode = None

    def onPress(self, controller, pos, useLayers=False, secondary=False):
        self._strokeMode = self.selections["mode"]
        super().onPress(controller, pos, useLayers, secondary)

    def _stroke(self, controller, cells, secondary):
        canvas = controller.project.canvas
        with controller.projectController.editing(signal=controller.projectController.selectionChanged):
            for cell in cells:
                canvas.brushSelect(cell, self.selections["size"], mode=self._strokeMode)
                # Only the stroke's first stamp replaces - each later one
                # replacing too would wipe out everything stamped earlier
                # in the same stroke, leaving just the latest stamp.
                if self._strokeMode == "replace":
                    self._strokeMode = "add"
