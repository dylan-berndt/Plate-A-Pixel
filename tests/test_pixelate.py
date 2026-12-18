import numpy as np
import pytest

from utils.data.canvas import Canvas
from utils.data.pixelate import (
    METHODS, blocks, gridSize, isLossless, losslessScale, mixedBlocks, pixelate, trimmed,
)
from .fixtures import GRID, make_pixel_art

RED, BLUE, WHITE, BLACK = (220, 40, 40), (40, 40, 220), (255, 255, 255), (0, 0, 0)


def _grid():
    return np.array(GRID, dtype=np.uint8)


# -- scale ---------------------------------------------------------------------------

@pytest.mark.parametrize("blockSize", [1, 2, 3, 4, 6])
def test_lossless_scale_finds_the_upscale_of_clean_pixel_art(blockSize):
    image = make_pixel_art(block_size=blockSize)
    assert losslessScale(image) == blockSize
    assert losslessScale(image) == Canvas.detectScale(image)[1]


def test_one_stray_pixel_drops_the_lossless_scale_to_one():
    image = make_pixel_art(block_size=4)
    image[5, 6] = (1, 2, 3)
    assert losslessScale(image) == 1


def test_a_scale_that_does_not_divide_is_never_lossless():
    image = np.zeros((12, 9, 3), dtype=np.uint8)  # flat, but 12 x 9 at scale 4 leaves a column
    assert not isLossless(image, 4)
    assert isLossless(image, 3)


def test_trim_splits_the_leftover_between_edges():
    image = np.arange(11 * 8 * 3, dtype=np.uint8).reshape(11, 8, 3)
    cut = trimmed(image, 3)
    assert cut.shape == (9, 6, 3)
    assert gridSize(image.shape, 3) == (3, 2)
    assert np.array_equal(cut, image[1:10, 1:7])


def test_blocks_lists_each_blocks_pixels_in_row_major_order():
    image = np.arange(4 * 4 * 1, dtype=np.uint8).reshape(4, 4, 1)
    b = blocks(image, 2)
    assert b.shape == (2, 2, 4, 1)
    assert b[0, 1, :, 0].tolist() == [2, 3, 6, 7]


def test_mixed_blocks_marks_only_blocks_with_two_colors():
    image = make_pixel_art(block_size=4)
    image[1, 1] = (1, 2, 3)  # inside block (0, 0)
    mixed = mixedBlocks(image, 4)
    assert mixed[0, 0] and mixed.sum() == 1


# -- methods -------------------------------------------------------------------------

@pytest.mark.parametrize("method", METHODS)
def test_every_method_reproduces_clean_pixel_art_exactly(method):
    assert np.array_equal(pixelate(make_pixel_art(block_size=4), 4, method), _grid())


def test_scale_one_returns_the_image_itself():
    image = make_pixel_art(block_size=2)
    for method in METHODS:
        assert np.array_equal(pixelate(image, 1, method), image)


def test_nearest_takes_each_blocks_centre_pixel():
    image = np.zeros((3, 3, 3), dtype=np.uint8)
    image[1, 1] = RED
    assert pixelate(image, 3, "nearest")[0, 0].tolist() == list(RED)


def test_average_is_taken_in_lab():
    image = np.array([[BLACK, WHITE], [BLACK, WHITE]], dtype=np.uint8)
    gray = pixelate(image, 2, "average")[0, 0]
    # Halfway in LAB lightness (L 50) is darker than halfway in RGB (128).
    assert gray[0] == gray[1] == gray[2]
    assert 115 <= gray[0] <= 122


def test_mode_takes_the_most_common_color():
    image = np.array([[RED, RED], [BLUE, RED]], dtype=np.uint8)
    assert pixelate(image, 2, "mode")[0, 0].tolist() == list(RED)


def test_mode_breaks_a_tie_with_the_centre_pixel():
    # 2x2: the centre is the bottom-right pixel.
    image = np.array([[RED, BLUE], [RED, BLUE]], dtype=np.uint8)
    assert pixelate(image, 2, "mode")[0, 0].tolist() == list(BLUE)
    image = np.array([[BLUE, RED], [BLUE, RED]], dtype=np.uint8)
    assert pixelate(image, 2, "mode")[0, 0].tolist() == list(RED)


def test_mode_cleans_noise_out_of_upscaled_pixel_art():
    rng = np.random.default_rng(0)
    clean = make_pixel_art(block_size=4)
    noisy = clean.copy()
    # Change 3 of the 16 pixels in every block to random colors.
    for y in range(0, noisy.shape[0], 4):
        for x in range(0, noisy.shape[1], 4):
            for dy, dx in ((0, 0), (1, 3), (3, 1)):
                noisy[y + dy, x + dx] = rng.integers(0, 256, 3)
    assert losslessScale(noisy) == 1
    assert np.array_equal(pixelate(noisy, 4, "mode"), _grid())


def test_large_images_average_in_strips_with_the_same_result():
    from utils.data.pixelate import _average
    image = np.random.default_rng(1).integers(0, 256, (40, 30, 3)).astype(np.uint8)
    assert np.array_equal(_average(image, 5, pixelsPerStrip=200), _average(image, 5))


def test_bad_arguments_are_refused():
    image = np.zeros((4, 4, 3), dtype=np.uint8)
    with pytest.raises(ValueError):
        pixelate(image, 2, "median")
    with pytest.raises(ValueError):
        pixelate(image, 0)
