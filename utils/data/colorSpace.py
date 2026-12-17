"""CIE LAB, the color space the importer compares and averages colors in:
equal distances in it are roughly equal differences to the eye, which
plain RGB distances are not (see Theme's docstring for where that went
wrong once). sRGB with a D65 white point, as PNGs are.

Pure numpy, no Qt - domain layer."""

import numpy as np

# sRGB (linear) -> XYZ, D65.
_RGB_TO_XYZ = np.array([
    [0.4124564, 0.3575761, 0.1804375],
    [0.2126729, 0.7151522, 0.0721750],
    [0.0193339, 0.1191920, 0.9503041],
])
_XYZ_TO_RGB = np.linalg.inv(_RGB_TO_XYZ)
_WHITE = np.array([0.95047, 1.0, 1.08883])  # D65
_EPSILON = 216 / 24389
_KAPPA = 24389 / 27


_C = np.arange(256) / 255.0
# sRGB's gamma undone for every 8-bit channel value, looked up rather than
# computed: the power function is most of the conversion's cost on a photo.
# 8-bit input is worked in float32, which is faster and still converts
# every one of the 16.7M colors back to itself exactly.
_LINEAR32 = np.where(_C <= 0.04045, _C / 12.92, ((_C + 0.055) / 1.055) ** 2.4).astype(np.float32)
_TO_XYZ32 = (_RGB_TO_XYZ.T / _WHITE).astype(np.float32)


def rgbToLab(rgb):
    """(..., 3) 0-255 sRGB -> (..., 3) float LAB (L 0-100)."""
    rgb = np.asarray(rgb)
    if rgb.dtype == np.uint8:
        xyz = _LINEAR32[rgb] @ _TO_XYZ32
    else:
        c = rgb.astype(np.float64) / 255.0
        linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
        xyz = linear @ _RGB_TO_XYZ.T / _WHITE
    f = np.where(xyz > _EPSILON, np.cbrt(xyz), (_KAPPA * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def labToRgb(lab):
    """(..., 3) LAB -> (..., 3) uint8 sRGB, clipped into range (an average
    or a fitted color can sit just outside what sRGB can show)."""
    lab = np.asarray(lab, dtype=np.float64)
    fy = (lab[..., 0] + 16) / 116
    fx = fy + lab[..., 1] / 500
    fz = fy - lab[..., 2] / 200
    f = np.stack([fx, fy, fz], axis=-1)
    xyz = np.where(f ** 3 > _EPSILON, f ** 3, (116 * f - 16) / _KAPPA) * _WHITE
    linear = np.clip(xyz @ _XYZ_TO_RGB.T, 0, 1)
    c = np.where(linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055)
    return np.clip(np.rint(c * 255), 0, 255).astype(np.uint8)


def nearestIndices(labs, paletteLabs, chunk=65536):
    """For each row of `labs` (n, 3), the index of the nearest row of
    `paletteLabs` (k, 3) by LAB distance. Worked in chunks so a large
    image never builds an n x k x 3 array all at once."""
    labs = np.asarray(labs, dtype=np.float64).reshape(-1, 3)
    paletteLabs = np.asarray(paletteLabs, dtype=np.float64).reshape(-1, 3)
    result = np.empty(len(labs), dtype=np.int32)
    for start in range(0, len(labs), chunk):
        part = labs[start:start + chunk]
        distances = ((part[:, None, :] - paletteLabs[None, :, :]) ** 2).sum(axis=-1)
        result[start:start + chunk] = distances.argmin(axis=1)
    return result


def nearestPaletteIndices(rgb, paletteRgb):
    """`nearestIndices` for RGB inputs: each (..., 3) color's nearest
    palette entry in LAB, shaped like `rgb` without its last axis. Each
    distinct color is converted and matched once."""
    rgb = np.asarray(rgb, dtype=np.uint8)
    flat = rgb.reshape(-1, 3)
    unique, inverse = np.unique(flat, axis=0, return_inverse=True)
    indices = nearestIndices(rgbToLab(unique), rgbToLab(paletteRgb))
    return indices[inverse.reshape(-1)].reshape(rgb.shape[:-1])
