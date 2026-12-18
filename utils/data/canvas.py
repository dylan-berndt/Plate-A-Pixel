from collections import deque

import numpy as np
from PIL import Image
from PySide6.QtWidgets import QFileDialog

from .palette import Palette
from .colorNaming import autoNamesForUnnamed

# The color map's "no color": a pixel that isn't there at all. It is the
# same thing as an empty layer - a NOTHING pixel never has a layer, isn't
# printed, and shows as the checkerboard. Painting NOTHING clears the
# layer too, the layer tools skip NOTHING pixels, and deleting a palette
# color leaves its pixels NOTHING. (A colored pixel with no layer yet is
# still a pixel, just not given a height.)
NOTHING = -1


class Canvas:
    def __init__(self, image: np.array, scale: int = None, palette: Palette = None, layers: np.array = None,
                 colorMap: np.array = None):
        """Builds a Canvas from a raw image by default (auto-detecting scale
        and the palette from the image's own unique colors, each entry
        auto-named right away via colorNaming.autoNamesForUnnamed - see
        below - so a freshly imported image never sits with blank palette
        names until the user gets around to it). `scale`, `palette` and
        `layers` let a caller (Project.load) supply all three explicitly
        instead, reconstructing the exact canvas a save captured - matching
        pixels against the saved palette's own color order rather than
        re-deriving it, so a later recolor can't desync a reload from what
        was actually saved; a loaded palette's names (however they got set)
        are left exactly as saved, not re-run through auto-naming.

        `colorMap` (also Project.load's) is the saved per-pixel palette
        index, used as-is instead of being re-derived by matching `image`
        against the palette's colors. Re-deriving is lossy the moment the
        painting tools exist: two palette entries can end up the same RGB
        (so a pixel's index can't be recovered from its color), and
        `image` itself is only the import-time picture - see `map`
        below."""
        if scale is None:
            self.image, self.scale = Canvas.detectScale(image)
        else:
            self.image, self.scale = image, scale

        if palette is None:
            uniqueColors = np.unique(np.reshape(self.image, [-1, self.image.shape[-1]]), axis=0)
            palette = Palette(uniqueColors)
            for index, name in autoNamesForUnnamed(palette).items():
                palette.rename(index, name)
        self.palette = palette

        # `map` is the live source of truth for which palette entry every
        # pixel uses; `image` is only the array this Canvas was built from
        # (shape reference + palette detection) and goes stale as soon as
        # a pixel is painted or a palette entry recolored - anything that
        # needs the current picture uses renderImage() instead.
        layerShape = self.image.shape[:-1]
        if colorMap is not None:
            self.map = np.array(colorMap, dtype=np.int32)
        else:
            self.map = np.zeros(layerShape, dtype=np.int32)
            for c, color in enumerate(self.palette.colors):
                mask = np.all(self.image == color, axis=-1)
                self.map[mask] = c

        self.baseColor = None
        # -1 means "no pixel placed here yet" (empty space); valid printed
        # pixels have a height of 1 or more, set later via the height brush.
        self.layers = layers if layers is not None else np.full_like(self.map, -1, dtype=np.int32)
        self.layers[self.map == NOTHING] = -1  # a pixel that isn't there has no height

        self.selection = np.zeros_like(self.map, dtype=np.bool)

    @staticmethod
    def detectScale(image: np.array):
        h, w = image.shape[:2]
        g = np.gcd(h, w)
        for i in sorted((d for d in range(1, g + 1) if g % d == 0), reverse=True):
            if i == 1:
                return image, 1
            blocks = image.reshape(h // i, i, w // i, i, -1)
            sampled = blocks[:, i // 2, :, i // 2, :]
            blurred = blocks.mean(axis=(1, 3))
            if np.allclose(sampled, blurred):
                return sampled, i
        return image, 1


    # Raw image import - one entry point alongside Project.load for opening
    # a saved *.pap project (see project.py), which passes Canvas its
    # saved scale/palette/layers directly instead of re-detecting them.
    @staticmethod
    def loadNewCanvas(parent=None):
        filePath, _ = QFileDialog.getOpenFileName(parent, "Import Image", "", "PNG Files (*.png)")
        if not filePath:
            return None
        return Canvas.fromFilePath(filePath)

    @staticmethod
    def fromFilePath(filePath: str):
        # Force RGB regardless of the source PNG's actual mode (grayscale,
        # palette-indexed, RGBA, ...) - detectScale and the rest of Canvas
        # assume a 3-channel (H, W, 3) array throughout.
        image = np.array(Image.open(filePath).convert("RGB"))
        return Canvas(image)

    def positionValid(self, position):
        x = position[1]
        y = position[0]

        xValid = x > -1 and x < self.image.shape[1]
        yValid = y > -1 and y < self.image.shape[0]
        return xValid and yValid

    def validNeighbors(self, position, diagonal=True):
        x = position[1]
        y = position[0]

        neighbors = []
        if diagonal:
            for d in range(9):
                dy = (d // 3) - 1
                dx = (d % 3) - 1
                
                positionValid = self.positionValid((y + dy, x + dx))
                notCenter = dx != 0 or dy != 0
                if positionValid and notCenter:
                    neighbors.append((y + dy, x + dx))
        else:
            dx = 1
            dy = 0
            for i in range(4):
                positionValid = self.positionValid((y + dy, x + dx))
                notCenter = dx != 0 or dy != 0
                if positionValid and notCenter:
                    neighbors.append((y + dy, x + dx))

                if i == 1:
                    dx, dy = -dy, -dx
                else:
                    dx, dy = dy, dx

        return neighbors

    def alterSelection(self, selection, mode):
        if mode == "replace":
            self.selection = selection
        elif mode == "subtract":
            # AND-NOT, not XOR: XOR toggles, so a cell in `selection` that
            # wasn't already selected would flip on instead of staying
            # unselected - subtraction should only ever turn cells off.
            self.selection = np.logical_and(self.selection, np.logical_not(selection))
        elif mode == "add":
            self.selection = np.logical_or(self.selection, selection)
        elif mode == "intersect":
            self.selection = np.logical_and(self.selection, selection)
        else:
            raise NotImplementedError("You Goober")

    def regionMask(self, position, contiguous=True, diagonal=False, source=None, within=None):
        """Boolean mask of every cell that "matches" the one at `position`
        in `source` (`self.map` - color - by default; the layer canvas
        passes `self.layers` so matching means same height instead - see
        WandTool.onPress). `contiguous=False` is simply every cell equal
        to that value anywhere; `contiguous=True` is only the connected
        run containing `position` (4- or 8-connected per `diagonal`).
        Shared by every bucket-style tool - select, color fill, layer fill
        - which differ only in what they do with the mask.

        `within` (the paint buckets pass editMask()) limits the region to
        those cells: a contiguous run only spreads through them, so it
        can't leave the selection and come back in somewhere else, and
        starting outside them finds nothing."""
        source = self.map if source is None else source
        value = source[position]

        if not contiguous:
            return source == value if within is None else (source == value) & within

        mask = np.zeros_like(self.map, dtype=np.bool)
        if within is not None and not within[position]:
            return mask
        mask[position] = 1
        queue = deque([position])

        while queue:
            for pos in self.validNeighbors(queue.popleft(), diagonal):
                if source[pos] == value and not mask[pos] and (within is None or within[pos]):
                    mask[pos] = 1
                    queue.append(pos)

        return mask

    def bucketSelect(self, position, contiguous=True, diagonal=False, mode="replace", source=None):
        """`source` is the per-pixel array read for the "does this match"
        test - see regionMask."""
        self.alterSelection(self.regionMask(position, contiguous, diagonal, source), mode)

    def editMask(self):
        """Which cells a paint edit (the brushes and buckets below) may
        change: the selection - or, with nothing selected, every cell,
        so painting doesn't need a Select All first."""
        if self.selection.any():
            return self.selection
        return np.ones_like(self.selection)

    def layerEditMask(self):
        """editMask() without the NOTHING pixels: what a layer edit may
        change, since a pixel that isn't there can't be given a height."""
        return self.editMask() & (self.map != NOTHING)

    def _setColor(self, where, colorIndex):
        """Paints `colorIndex` on the cells `where` selects (a mask, or a
        (window, mask) pair) - and, painting NOTHING, clears their layers."""
        if isinstance(where, tuple):
            window, mask = where
            self.map[window][mask] = colorIndex
            if colorIndex == NOTHING:
                self.layers[window][mask] = -1
        else:
            self.map[where] = colorIndex
            if colorIndex == NOTHING:
                self.layers[where] = -1

    def bucketPaintColor(self, position, colorIndex, contiguous=True, diagonal=False, source=None):
        """Paint-bucket: every cell regionMask() picks out within
        editMask() becomes `colorIndex` (NOTHING empties them)."""
        self._setColor(self.regionMask(position, contiguous, diagonal, source, within=self.editMask()), colorIndex)

    def bucketPaintLayer(self, position, layer, contiguous=True, diagonal=False, source=None):
        """Same, but assigns height `layer` instead of a color - within
        layerEditMask(), so never to a NOTHING pixel."""
        self.layers[self.regionMask(position, contiguous, diagonal, source, within=self.layerEditMask())] = layer

    def _circleMask(self, position, radius):
        """Local boolean mask of every cell strictly within `radius`
        (Euclidean) of `position` - bounded to radius's own bounding box
        intersected with the canvas, not a full map.shape-sized array,
        since neither brushSelect below nor a hover preview (see
        BrushSelectTool/CanvasArtist) ever need cells evaluated nowhere
        near `position` - only large enough to place back at (top, left).
        Returns (mask, top, left).

        Strictly `<`, not `<=`: at radius=1 (the smallest a real brush
        can be - see BrushSelectTool's "size" slider, whose minimum is 1),
        `<=` also catches the four cardinal neighbors (distance exactly
        1), stamping a 5-cell plus shape for what a user would expect to
        be a single pixel. `<` fixes that (radius=1 selects only the
        center) at the cost of radius=0 now selecting nothing rather than
        just the center - not a real behavior change in practice, since
        the slider never goes below 1; only direct Canvas API callers
        (and their tests) could ever pass 0."""
        # `radius` is the brush size: its width in pixels. Small sizes are
        # 1 pixel, a 2x2 square, a cross in a 3x3 and a 4x4 without its
        # corners; larger ones round off into circles that wide. A cell is
        # in when its centre lies within (size / 2)^2 - 0.5 (squared) of
        # the stamp's centre, which sits on `position` for odd sizes and
        # at its bottom-right corner for even ones.
        size = int(radius)
        y, x = position
        rows, cols = self.map.shape
        if size < 1:
            return np.zeros((0, 0), dtype=bool), max(0, min(y, rows)), max(0, min(x, cols))
        top0, left0 = y - (size - 1) // 2, x - (size - 1) // 2
        centre = (size - 1) / 2.0
        offsets = np.arange(size) - centre
        full = offsets[:, None] ** 2 + offsets[None, :] ** 2 <= max((size / 2.0) ** 2 - 0.5, 0.0)
        top, left = max(0, top0), max(0, left0)
        bottom, right = min(rows, top0 + size), min(cols, left0 + size)
        if bottom <= top or right <= left:
            return np.zeros((0, 0), dtype=bool), top, left
        mask = full[top - top0:bottom - top0, left - left0:right - left0]
        return mask, top, left

    def brushSelect(self, position, radius, mode="replace"):
        """Every cell within `radius` of `position` (Euclidean, in grid
        cells) - color-blind, unlike bucketSelect, since a brush stamps an
        area rather than picking out one color."""
        mask, top, left = self._circleMask(position, radius)
        newSelection = np.zeros_like(self.map, dtype=np.bool)
        newSelection[top:top + mask.shape[0], left:left + mask.shape[1]] = mask
        self.alterSelection(newSelection, mode)

    def _paintStamp(self, position, radius, layer=False):
        """The cells a paint brush stamp at `position` changes: the
        _circleMask circle clipped to editMask() - or with `layer`, to
        layerEditMask(). Returns (window, mask) - `window` the slices of
        the circle's bounding box, `mask` a boolean array that shape - so
        `array[window][mask]` is the stamped cells."""
        mask, top, left = self._circleMask(position, radius)
        window = (slice(top, top + mask.shape[0]), slice(left, left + mask.shape[1]))
        allowed = self.layerEditMask() if layer else self.editMask()
        return window, mask & allowed[window]

    def brushPaintColor(self, position, radius, colorIndex):
        """Stamps `colorIndex` onto every cell brushSelect would select
        (same circle - see _circleMask) without touching the selection,
        only inside editMask(). NOTHING empties the cells."""
        self._setColor(self._paintStamp(position, radius), colorIndex)

    def brushPaintLayer(self, position, radius, layer):
        """Same stamp, assigning height `layer` to every pixel that's there
        (not NOTHING). A `layer` below 1 is "no height yet" (see `layers`),
        so this doubles as the layer eraser."""
        window, mask = self._paintStamp(position, radius, layer=True)
        self.layers[window][mask] = layer

    def brushShiftLayer(self, position, radius, direction, shifted):
        """Same stamp, raising (`direction` 1) or lowering (-1) each cell's
        height by exactly one - once per stroke: `shifted` is the stroke's
        own map.shape mask of cells already moved, updated here, so
        brushing back over an area doesn't keep stacking. An empty cell
        (below 1) counts as height 0, so raising it places a pixel at 1
        and lowering it does nothing; lowering a 1 empties the cell.
        NOTHING pixels are skipped."""
        window, mask = self._paintStamp(position, radius, layer=True)
        mask &= ~shifted[window]
        layers = self.layers[window]
        if direction > 0:
            layers[mask] = np.maximum(layers[mask], 0) + 1
        else:
            mask &= layers >= 1
            layers[mask] -= 1
        shifted[window] |= mask

    def replacePalette(self, palette, sources):
        """Swaps in `palette`, an edited copy of this one: its entry i came
        from old entry `sources[i]`, or is new if that's None. Pixels follow
        their color to its new index; pixels of a color that's gone (deleted)
        become NOTHING, losing their layer too. Returns the old-to-new index
        for every old entry, NOTHING for a deleted one."""
        remap = [NOTHING] * len(self.palette)
        for new, old in enumerate(sources):
            if old is not None:
                remap[old] = new
        # One extra slot at the end: map's NOTHING (-1) indexes it, and
        # stays NOTHING.
        self.map = np.array(remap + [NOTHING], dtype=np.int32)[self.map]
        self.layers[self.map == NOTHING] = -1
        self.palette = palette
        return remap

    def renderImage(self):
        """The current picture as an (H, W, 4) RGBA uint8 array: every
        pixel's palette color, opaque, and NOTHING pixels fully
        transparent. Unlike `image`, this reflects painting and recoloring;
        it's what Project.save writes and the canvas draws."""
        rgba = np.zeros(self.map.shape + (4,), dtype=np.uint8)
        there = self.map != NOTHING
        if len(self.palette):
            rgba[there, :3] = self.palette.colors[self.map[there]]
        rgba[there, 3] = 255
        return rgba

    def brushOutlineMask(self, position, radius):
        """Exactly the shape brushSelect above would stamp, without
        touching selection - what BrushSelectTool's hover preview (see
        CanvasArtist.setBrushPreview) traces an outline around, so the
        preview can never drift from what a click would actually select.
        Returns (mask, top, left) - see _circleMask."""
        return self._circleMask(position, radius)

    def transformSelection(self, direction=1):
        self.layers[self.selection & (self.map != NOTHING)] += direction

    def selectAll(self):
        self.selection = np.ones_like(self.map, dtype=np.bool)

    def deselectAll(self):
        self.selection = np.zeros_like(self.map, dtype=np.bool)

    def invertSelection(self):
        self.selection = np.logical_not(self.selection)
