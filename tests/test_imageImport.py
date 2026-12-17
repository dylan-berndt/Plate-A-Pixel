import numpy as np
import pytest
from PIL import Image

from utils.data.imageImport import (
    DEFAULT_COLORS, GENERATE, GPL, OWN, ImageImport, ImportSettings, loadImage,
)
from utils.data.palette import Palette
from .fixtures import BACKGROUND, GREEN, GRID, RED, make_pixel_art


def _grid():
    return np.array(GRID, dtype=np.uint8)


def test_clean_pixel_art_starts_lossless_with_its_own_colors():
    importer = ImageImport(make_pixel_art(block_size=4))
    settings = importer.defaults()
    assert settings.scale == 4 and settings.palette == OWN
    assert not importer.needsMethod(4)
    assert importer.resultSize(4) == (6, 6)
    assert np.array_equal(importer.preview(settings), _grid())


def test_own_colors_map_every_pixel_exactly():
    importer = ImageImport(make_pixel_art(block_size=2))
    canvas = importer.canvas(importer.defaults())
    assert canvas.scale == 2
    assert len(canvas.palette) == 3
    assert np.array_equal(canvas.renderImage()[..., :3], _grid())
    assert all(entry.name for entry in canvas.palette)  # auto-named
    assert (canvas.layers == -1).all()


def test_an_image_with_many_colors_defaults_to_generating_them():
    photo = np.random.default_rng(0).integers(0, 256, (40, 40, 3)).astype(np.uint8)
    importer = ImageImport(photo)
    settings = importer.defaults()
    assert settings.scale == 1 and settings.palette == GENERATE and settings.colorCount == DEFAULT_COLORS
    palette, colorMap = importer.result(settings)
    assert 1 <= len(palette) <= DEFAULT_COLORS
    assert colorMap.shape == (40, 40) and colorMap.max() < len(palette)


def test_every_palette_source_stays_open_whatever_the_default():
    photo = np.random.default_rng(1).integers(0, 256, (20, 20, 3)).astype(np.uint8)
    importer = ImageImport(photo)
    own = importer.palette(ImportSettings(scale=1, palette=OWN))
    assert len(own) == len(np.unique(photo.reshape(-1, 3), axis=0))


def test_a_gpl_palette_is_kept_whole_and_pixels_match_it_in_lab():
    gpl = Palette.fromGpl(
        "GIMP Palette\n0 0 0 Ink\n255 255 255\n200 30 30 Brick\n30 160 80 Leaf\n90 90 250 Sky\n"
    )
    importer = ImageImport(make_pixel_art(block_size=3))
    palette, colorMap = importer.result(ImportSettings(scale=3, palette=GPL, gplPalette=gpl))
    assert [tuple(e.color) for e in palette] == [tuple(e.color) for e in gpl]  # all five, unused ones too
    assert palette[0].name == "Ink" and palette[1].name  # unnamed ones get auto-named
    grid = _grid()
    assert (colorMap[np.all(grid == RED, axis=-1)] == 2).all()
    assert (colorMap[np.all(grid == GREEN, axis=-1)] == 3).all()
    assert (colorMap[np.all(grid == BACKGROUND, axis=-1)] == 0).all()
    assert gpl[1].name == ""  # the chosen palette itself isn't changed


def test_gpl_without_a_palette_is_refused():
    with pytest.raises(ValueError):
        ImageImport(make_pixel_art()).palette(ImportSettings(scale=4, palette=GPL))


def test_noisy_pixel_art_takes_each_blocks_mode_before_matching():
    clean = make_pixel_art(block_size=4)
    noisy = clean.copy()
    rng = np.random.default_rng(2)
    for y in range(0, noisy.shape[0], 4):
        for x in range(0, noisy.shape[1], 4):
            noisy[y, x] = rng.integers(0, 256, 3)
    importer = ImageImport(noisy)
    assert importer.losslessScale == 1
    assert importer.needsMethod(4)
    settings = ImportSettings(scale=4, method="mode", palette=OWN)
    assert np.array_equal(importer.preview(settings), _grid())


def test_the_method_only_matters_where_blocks_mix():
    importer = ImageImport(make_pixel_art(block_size=4))
    first = importer.pixelated(4, "nearest")
    assert importer.pixelated(4, "average") is first  # cached once: every method agrees


def test_generated_palettes_are_cached_per_setting():
    photo = np.random.default_rng(3).integers(0, 256, (30, 30, 3)).astype(np.uint8)
    importer = ImageImport(photo)
    settings = ImportSettings(scale=3, method="average", palette=GENERATE, colorCount=8)
    first = importer.palette(settings)
    second = importer.palette(settings)
    assert first is not second  # a fresh Palette each time...
    assert [e.color for e in first] == [e.color for e in second]  # ...of the same colors
    assert len(importer._generated) == 1


def test_a_trimmed_scale_shrinks_the_result():
    importer = ImageImport(np.zeros((25, 17, 3), dtype=np.uint8))
    assert importer.resultSize(4) == (4, 6)
    assert importer.canvas(ImportSettings(scale=4)).map.shape == (6, 4)


def test_load_image_forces_rgb(tmp_path):
    path = tmp_path / "gray.png"
    Image.fromarray(np.full((4, 4), 128, dtype=np.uint8), mode="L").save(path)
    image = loadImage(str(path))
    assert image.shape == (4, 4, 3) and image.dtype == np.uint8
