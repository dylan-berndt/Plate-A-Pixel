import time

import numpy as np
import pytest

from utils.data.colorSpace import rgbToLab, nearestIndices
from utils.data.quantize import generatePalette, SAMPLE_COLORS

CLUSTERS = np.array([(20, 20, 30), (220, 40, 40), (40, 180, 90), (240, 230, 200)], dtype=np.uint8)


def _noisyClusters(perCluster=400, spread=12, seed=0):
    rng = np.random.default_rng(seed)
    pixels = [np.clip(center.astype(int) + rng.integers(-spread, spread + 1, (perCluster, 3)), 0, 255)
              for center in CLUSTERS]
    return np.concatenate(pixels).astype(np.uint8).reshape(-1, 40, 3)


def _labError(image, palette):
    labs = rgbToLab(image.reshape(-1, 3)).astype(np.float64)
    paletteLabs = rgbToLab(palette).astype(np.float64)
    nearest = nearestIndices(labs, paletteLabs)
    return ((labs - paletteLabs[nearest]) ** 2).sum(axis=1).mean()


def test_an_image_with_few_colors_keeps_exactly_those_dark_to_light():
    image = np.array([[(255, 255, 255), (0, 0, 0)], [(220, 40, 40), (0, 0, 0)]], dtype=np.uint8)
    palette = generatePalette(image, 8)
    assert [tuple(c) for c in palette] == [(0, 0, 0), (220, 40, 40), (255, 255, 255)]


@pytest.mark.parametrize("noiseSeed", range(6))
def test_it_finds_the_colors_a_noisy_image_is_made_of(noiseSeed):
    image = _noisyClusters(seed=noiseSeed)
    palette = generatePalette(image, 4)
    assert len(palette) == 4
    # Each cluster's own mean in LAB - what the fit minimises towards (not
    # the RGB color it was made around: LAB isn't linear in RGB).
    clusterLabs = rgbToLab(image.reshape(len(CLUSTERS), -1, 3)).mean(axis=1)
    for clusterLab in clusterLabs:
        distances = np.sqrt(((rgbToLab(palette) - clusterLab) ** 2).sum(axis=1))
        assert distances.min() < 1.5  # just its rounding back to 8-bit RGB


def test_the_same_image_always_gives_the_same_palette():
    image = np.random.default_rng(3).integers(0, 256, (60, 60, 3)).astype(np.uint8)
    assert np.array_equal(generatePalette(image, 16), generatePalette(image, 16))


def test_it_beats_naive_palettes_on_lab_error():
    image = np.random.default_rng(4).integers(0, 256, (80, 80, 3)).astype(np.uint8)
    fitted = generatePalette(image, 16)
    rng = np.random.default_rng(5)
    randomPick = image.reshape(-1, 3)[rng.choice(80 * 80, 16, replace=False)]
    grayRamp = np.repeat(np.linspace(0, 255, 16).astype(np.uint8)[:, None], 3, axis=1)
    assert _labError(image, fitted) < _labError(image, randomPick)
    assert _labError(image, fitted) < _labError(image, grayRamp)


def test_a_photo_with_many_colors_is_fitted_on_a_sample_quickly():
    image = np.random.default_rng(6).integers(0, 256, (400, 400, 3)).astype(np.uint8)
    assert len(np.unique(image.reshape(-1, 3), axis=0)) > SAMPLE_COLORS
    start = time.perf_counter()
    palette = generatePalette(image, 32)
    assert time.perf_counter() - start < 5
    assert 1 <= len(palette) <= 32
    assert palette.dtype == np.uint8


def test_a_palette_needs_at_least_one_color():
    with pytest.raises(ValueError):
        generatePalette(np.zeros((2, 2, 3), np.uint8), 0)
