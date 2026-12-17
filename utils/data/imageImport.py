"""Turning an image file into a new Canvas, as the Import Image dialog
sets it up: pixelated at a block size (see pixelate.py), then given a
palette - the image's own colors, a .gpl file's (kept whole, so the rest
of it can be painted with later), or colors generated to fit (see
quantize.py) - with every pixel matched to its nearest palette color in
LAB (see colorSpace.py). With a palette and Mode, each block's mode is
taken first and then matched.

ImageImport caches the slow parts per setting, so a dialog can call it
on every change. Pure numpy, no Qt - domain layer."""

from copy import deepcopy
from dataclasses import dataclass

import numpy as np
from PIL import Image

from .canvas import Canvas
from .colorNaming import autoNamesForUnnamed
from .palette import Palette
from .pixelate import gridSize, losslessScale, mixedBlocks, pixelate
from .quantize import generatePalette

OWN, GPL, GENERATE = "own", "gpl", "generate"
PALETTE_SOURCES = (OWN, GPL, GENERATE)
# The default palette is the image's own colors up to this many, else this
# many generated ones. Both are only defaults: every source stays open.
DEFAULT_COLORS = 32


def loadImage(path):
    """(h, w, 3) uint8 RGB, whatever the file's own mode."""
    return np.array(Image.open(path).convert("RGB"))


@dataclass
class ImportSettings:
    scale: int
    method: str = "nearest"
    palette: str = OWN
    gplPalette: Palette = None
    colorCount: int = DEFAULT_COLORS


class ImageImport:
    """One image on its way in: the dialog's model."""

    def __init__(self, image):
        self.image = np.asarray(image, dtype=np.uint8)
        self.losslessScale = losslessScale(self.image)
        self._pixelated = {}
        self._mixed = {}
        self._generated = {}

    @property
    def maxScale(self):
        return min(self.image.shape[:2])

    def resultSize(self, scale):
        """(width, height) of the pixel art at `scale`."""
        rows, cols = gridSize(self.image.shape, scale)
        return cols, rows

    def needsMethod(self, scale):
        """Whether any block at `scale` mixes colors, so the pixelation
        method changes the result."""
        if scale not in self._mixed:
            self._mixed[scale] = bool(scale > 1 and mixedBlocks(self.image, scale).any())
        return self._mixed[scale]

    def pixelated(self, scale, method):
        """The pixel art at `scale` before any palette. Where no block
        mixes colors every method gives the same result, so it's cached once."""
        key = (scale, method if self.needsMethod(scale) else None)
        if key not in self._pixelated:
            self._pixelated[key] = pixelate(self.image, scale, method)
        return self._pixelated[key]

    def distinctColors(self, scale, method):
        return len(np.unique(self.pixelated(scale, method).reshape(-1, 3), axis=0))

    def defaults(self):
        """Where the dialog starts: the lossless scale, and the image's own
        colors unless there are more than DEFAULT_COLORS of them."""
        settings = ImportSettings(scale=self.losslessScale)
        if self.distinctColors(settings.scale, settings.method) > DEFAULT_COLORS:
            settings.palette = GENERATE
        return settings

    def palette(self, settings):
        """The new project's Palette for `settings` (a fresh object each
        time), every unnamed color auto-named."""
        if settings.palette == GPL:
            if settings.gplPalette is None:
                raise ValueError("No .gpl palette chosen")
            palette = deepcopy(settings.gplPalette)
        else:
            pixels = self.pixelated(settings.scale, settings.method)
            if settings.palette == OWN:
                colors = np.unique(pixels.reshape(-1, 3), axis=0)
            elif settings.palette == GENERATE:
                key = (settings.scale, settings.method if self.needsMethod(settings.scale) else None,
                       settings.colorCount)
                if key not in self._generated:
                    self._generated[key] = generatePalette(pixels, settings.colorCount)
                colors = self._generated[key]
            else:
                raise ValueError(f"Unknown palette source {settings.palette!r}")
            palette = Palette(colors)
        for index, name in autoNamesForUnnamed(palette).items():
            palette.rename(index, name)
        return palette

    def result(self, settings):
        """(palette, colorMap): the palette and each pixel's index into it."""
        palette = self.palette(settings)
        colorMap = palette.nearestIndices(self.pixelated(settings.scale, settings.method)).astype(np.int32)
        return palette, colorMap

    def preview(self, settings):
        """(rows, cols, 3) uint8: the picture the project would start with."""
        palette, colorMap = self.result(settings)
        return palette.colors[colorMap]

    def canvas(self, settings):
        palette, colorMap = self.result(settings)
        return Canvas(palette.colors[colorMap], scale=settings.scale, palette=palette, colorMap=colorMap)
