from ..data.canvas import NOTHING


class PaintState:
    """What the paint tools draw with: two palette indexes - `color`
    (primary, left click) and `secondaryColor` (right click) - and a
    layer number (`layer`). One of these is shared by every paint tool in
    the app - the brushes and buckets read it, the eyedroppers write it -
    so it lives next to the tools rather than on any one of them, and
    like tool options it persists across tabs.

    `color` is an index into whichever project's palette is active when a
    tool runs, not a color value. The palette editor moves these along when
    it adds or deletes colors (see CanvasController.replacePalette), but an
    index can still be out of range for a *different*, smaller project
    after a tab switch, so tools go through `colorFor(palette)` rather
    than reading `color` raw. A color can also be NOTHING (see
    Canvas.NOTHING): painting it empties pixels, color and layer both.

    `layer` is a height. Below 1 means "no pixel here" (see
    Canvas.layers), so 0 is "empty" and a layer brush set to it erases.

    Pure Python, no Qt - ToolController turns `subscribe` callbacks into
    a Qt signal for the views."""

    MIN_LAYER = 0

    def __init__(self, color: int = 0, layer: int = 1, secondaryColor: int = 1):
        self.color = color
        self.secondaryColor = secondaryColor
        self.layer = layer
        self._listeners = []

    def subscribe(self, listener):
        self._listeners.append(listener)

    def _notify(self):
        for listener in self._listeners:
            listener()

    def setColor(self, index: int):
        index = max(NOTHING, int(index))
        if index != self.color:
            self.color = index
            self._notify()

    def setSecondaryColor(self, index: int):
        index = max(NOTHING, int(index))
        if index != self.secondaryColor:
            self.secondaryColor = index
            self._notify()

    def swapColors(self):
        """Primary becomes secondary and the other way round."""
        if self.color != self.secondaryColor:
            self.color, self.secondaryColor = self.secondaryColor, self.color
            self._notify()

    def setLayer(self, layer: int):
        layer = max(self.MIN_LAYER, int(layer))
        if layer != self.layer:
            self.layer = layer
            self._notify()

    def colorFor(self, palette, secondary: bool = False) -> int:
        """The primary (or, with `secondary`, secondary) color, clamped
        into `palette`'s range. NOTHING stays NOTHING."""
        color = self.secondaryColor if secondary else self.color
        return color if color == NOTHING else min(color, len(palette) - 1)
