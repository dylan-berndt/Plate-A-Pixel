"""Turning an image into pixel art at a chosen scale: one output pixel per
`scale` x `scale` block of the source. A scale that doesn't divide the
image trims the leftover rows and columns, split evenly between the two
edges. Where every block is one flat color the result is exact; where a
block mixes colors, a method decides its one color:

  * "nearest" - the block's centre pixel
  * "average" - the mean of its pixels, taken in LAB (see colorSpace)
  * "mode"    - its most common color; on a tie, the centre pixel's color
                if that is among the most common, else the lowest by RGB

Pure numpy, no Qt - domain layer."""

import numpy as np

from .colorSpace import rgbToLab, labToRgb

METHODS = ("nearest", "average", "mode")


def gridSize(shape, scale):
    """(rows, cols) of the result for an image of `shape` at `scale`."""
    return shape[0] // scale, shape[1] // scale


def trimmed(image, scale):
    """`image` cut down to a whole number of blocks, the leftover split
    between opposite edges (the extra pixel, if odd, from the bottom/right)."""
    rows, cols = gridSize(image.shape, scale)
    top = (image.shape[0] - rows * scale) // 2
    left = (image.shape[1] - cols * scale) // 2
    return image[top:top + rows * scale, left:left + cols * scale]


def blocks(image, scale):
    """(rows, cols, scale * scale, channels): each block's pixels, in
    row-major order, of the trimmed image."""
    image = trimmed(image, scale)
    rows, cols = gridSize(image.shape, scale)
    channels = image.shape[2]
    return (image.reshape(rows, scale, cols, scale, channels)
            .transpose(0, 2, 1, 3, 4)
            .reshape(rows, cols, scale * scale, channels))


def mixedBlocks(image, scale):
    """(rows, cols) bool: which blocks hold more than one color - where a
    pixelation method makes a difference."""
    b = blocks(image, scale)
    return (b != b[:, :, :1, :]).any(axis=(2, 3))


def isLossless(image, scale):
    """Whether `scale` keeps every source pixel: it divides the image and
    every block is one flat color."""
    h, w = image.shape[:2]
    return h % scale == 0 and w % scale == 0 and not mixedBlocks(image, scale).any()


def losslessScale(image):
    """The largest scale at which the image loses nothing (see isLossless):
    what the importer starts at. 1 when nothing larger works."""
    h, w = image.shape[:2]
    g = int(np.gcd(h, w))
    for scale in sorted((d for d in range(2, g + 1) if g % d == 0), reverse=True):
        if isLossless(image, scale):
            return scale
    return 1


_TRANSPARENT = -1  # a transparent pixel, packed (see _pack)


def _pack(pixels):
    """(..., 3 or 4) uint8 -> (...) int32, one integer per color; with an
    alpha channel, every transparent pixel is _TRANSPARENT."""
    rgb = pixels[..., :3].astype(np.int32)
    packed = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
    if pixels.shape[-1] == 4:
        packed = np.where(pixels[..., 3] == 0, _TRANSPARENT, packed)
    return packed


def _unpack(packed, channels):
    out = np.stack([(packed >> 16) & 255, (packed >> 8) & 255, packed & 255], axis=-1).astype(np.uint8)
    if channels == 4:
        transparent = packed == _TRANSPARENT
        out[transparent] = 0
        out = np.concatenate([out, np.where(transparent, 0, 255).astype(np.uint8)[..., None]], axis=-1)
    return out


def _centre(b, scale):
    """Each block's centre pixel, from blocks()' layout."""
    return b[:, :, (scale // 2) * scale + scale // 2, :]


def _mode(b, scale):
    packed = _pack(b)                                    # (rows, cols, n)
    flat = packed.reshape(-1, packed.shape[-1])
    ordered = np.sort(flat, axis=1)
    n = ordered.shape[1]
    # Length of the run of equal colors ending at each position.
    positions = np.arange(n)
    starts = np.concatenate([np.ones((len(ordered), 1), bool), ordered[:, 1:] != ordered[:, :-1]], axis=1)
    runStart = np.maximum.accumulate(np.where(starts, positions, 0), axis=1)
    runLength = positions - runStart + 1
    best = runLength.argmax(axis=1)                      # first longest run: the lowest color among ties
    modeColor = ordered[np.arange(len(ordered)), best]
    modeCount = runLength.max(axis=1)
    centre = _pack(_centre(b, scale)).reshape(-1)
    centreCount = (flat == centre[:, None]).sum(axis=1)
    chosen = np.where(centreCount == modeCount, centre, modeColor)
    return _unpack(chosen.reshape(packed.shape[:2]), b.shape[-1])


def _average(image, scale, pixelsPerStrip=1 << 20):
    image = trimmed(image, scale)
    rows, cols = gridSize(image.shape, scale)
    channels = image.shape[2]
    out = np.zeros((rows, cols, channels), dtype=np.uint8)
    # A strip of block rows at a time, so a large photo never needs a
    # full-size float copy in LAB.
    stripRows = max(1, pixelsPerStrip // max(1, image.shape[1] * scale))
    for start in range(0, rows, stripRows):
        stop = min(rows, start + stripRows)
        b = blocks(image[start * scale:stop * scale], scale)
        lab = rgbToLab(np.ascontiguousarray(b[..., :3]))
        if channels == 3:
            out[start:stop] = labToRgb(lab.mean(axis=2))
            continue
        # With transparency: a block more than half transparent is
        # transparent; otherwise the mean of its opaque pixels alone.
        opaque = b[..., 3] > 0
        count = opaque.sum(axis=2)
        mean = (lab * opaque[..., None]).sum(axis=2) / np.maximum(count, 1)[..., None]
        keep = count * 2 >= b.shape[2]
        strip = out[start:stop]
        strip[keep, :3] = labToRgb(mean[keep])
        strip[keep, 3] = 255
    return out


def normalizeAlpha(image):
    """(h, w, 4) RGBA with every pixel fully opaque or fully transparent:
    under half opacity is transparent, and a transparent pixel's hidden
    color is cleared to 0 - so it can't count as a color, or make a block
    look mixed. RGB (3 channels) is returned unchanged."""
    image = np.asarray(image, dtype=np.uint8)
    if image.shape[-1] != 4:
        return image
    transparent = image[..., 3] < 128
    out = image.copy()
    out[transparent] = 0
    out[~transparent, 3] = 255
    return out


def pixelate(image, scale, method="nearest"):
    """(rows, cols, channels) uint8: `image` (h, w, 3 uint8 RGB, or 4 with
    alpha - see normalizeAlpha) as pixel art at `scale`, by `method` (one of
    METHODS). Flat blocks come out the same whichever method is used. With
    alpha, a block comes out transparent by the same method: its centre,
    the most common (transparent counts as a color), or more than half."""
    if method not in METHODS:
        raise ValueError(f"Unknown pixelation method {method!r}")
    if scale < 1:
        raise ValueError("Scale must be at least 1")
    image = normalizeAlpha(image)
    if scale == 1:
        return image.copy()
    if method == "average":
        return _average(image, scale)
    b = blocks(image, scale)
    if method == "nearest":
        return _centre(b, scale).copy()
    return _mode(b, scale)
