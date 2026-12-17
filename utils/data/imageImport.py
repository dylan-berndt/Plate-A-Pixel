"""Turning an image file into a new Canvas, as the Import Image dialog
sets it up: pixelated at a block size (see pixelate.py), then given a
palette - the image's own colors, a .gpl file's (kept whole, so the rest
of it can be painted with later), or colors generated to fit (see
quantize.py) - with every pixel matched to its nearest palette color in
LAB (see colorSpace.py). With a palette and Mode, each block's mode is
taken first and then matched. Transparent pixels come in as NOTHING (see
Canvas.NOTHING), and only opaque ones count as colors.

ImageImport caches the slow parts per setting, so a dialog can call it
on every change. Pure numpy, no Qt - domain layer."""

from copy import deepcopy
from dataclasses import dataclass

import numpy as np
from PIL import Image

from .canvas import Canvas, NOTHING
from .colorNaming import autoNamesForUnnamed
from .palette import Palette
from .pixelate import gridSize, losslessScale, mixedBlocks, normalizeAlpha, pixelate
from .quantize import generatePalette

OWN, GPL, GENERATE = "own", "gpl", "generate"
PALETTE_SOURCES = (OWN, GPL, GENERATE)
# The default palette is the image's own colors up to this many, else this
# many generated ones. Both are only defaults: every source stays open.
DEFAULT_COLORS = 32


def loadImage(path):
    """(h, w, 4) uint8 RGBA, whatever the file's own mode, each pixel fully
    opaque or fully transparent (see pixelate.normalizeAlpha)."""
    return normalizeAlpha(np.array(Image.open(path).convert("RGBA")))


def _withAlpha(image):
    image = np.asarray(image, dtype=np.uint8)
    if image.shape[-1] == 3:
        return np.concatenate([image, np.full(image.shape[:2] + (1,), 255, np.uint8)], axis=-1)
    return normalizeAlpha(image)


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
        """`image`: (h, w, 3) RGB or (h, w, 4) RGBA uint8. Kept as RGBA,
        every pixel fully opaque or fully transparent."""
        self.image = _withAlpha(image)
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
        """The pixel art at `scale` before any palette, RGBA. Where no block
        mixes colors every method gives the same result, so it's cached once."""
        key = (scale, method if self.needsMethod(scale) else None)
        if key not in self._pixelated:
            self._pixelated[key] = pixelate(self.image, scale, method)
        return self._pixelated[key]

    def _opaqueColors(self, scale, method):
        """(n, 3) RGB of the pixel art's opaque pixels - the ones that are
        colors at all."""
        pixels = self.pixelated(scale, method)
        return pixels[pixels[..., 3] > 0][:, :3]

    def distinctColors(self, scale, method):
        return len(np.unique(self._opaqueColors(scale, method), axis=0))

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
            colors = self._opaqueColors(settings.scale, settings.method)
            if settings.palette == OWN:
                colors = np.unique(colors, axis=0)
            elif settings.palette == GENERATE:
                key = (settings.scale, settings.method if self.needsMethod(settings.scale) else None,
                       settings.colorCount)
                if key not in self._generated:
                    self._generated[key] = generatePalette(colors, settings.colorCount) if len(colors) else colors
                colors = self._generated[key]
            else:
                raise ValueError(f"Unknown palette source {settings.palette!r}")
            palette = Palette(colors)
        for index, name in autoNamesForUnnamed(palette).items():
            palette.rename(index, name)
        return palette

    def result(self, settings):
        """(palette, colorMap): the palette and each pixel's index into it,
        NOTHING where the pixel art is transparent."""
        palette = self.palette(settings)
        pixels = self.pixelated(settings.scale, settings.method)
        opaque = pixels[..., 3] > 0
        colorMap = np.full(pixels.shape[:2], NOTHING, dtype=np.int32)
        if len(palette) and opaque.any():
            colorMap[opaque] = palette.nearestIndices(pixels[opaque][:, :3])
        return palette, colorMap

    @staticmethod
    def _render(palette, colorMap):
        rgba = np.zeros(colorMap.shape + (4,), dtype=np.uint8)
        there = colorMap != NOTHING
        if len(palette):
            rgba[there, :3] = palette.colors[colorMap[there]]
        rgba[there, 3] = 255
        return rgba

    def preview(self, settings):
        """(rows, cols, 4) RGBA uint8: the picture the project would start
        with, transparent where it has nothing."""
        return self._render(*self.result(settings))

    def canvas(self, settings):
        palette, colorMap = self.result(settings)
        return Canvas(self._render(palette, colorMap), scale=settings.scale, palette=palette, colorMap=colorMap)
