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
    assert np.array_equal(importer.preview(settings)[..., :3], _grid())
    assert (importer.preview(settings)[..., 3] == 255).all()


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
    assert np.array_equal(importer.preview(settings)[..., :3], _grid())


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


def test_load_image_gives_rgba(tmp_path):
    path = tmp_path / "gray.png"
    Image.fromarray(np.full((4, 4), 128, dtype=np.uint8), mode="L").save(path)
    image = loadImage(str(path))
    assert image.shape == (4, 4, 4) and image.dtype == np.uint8
    assert (image[..., 3] == 255).all()


# -- transparency ---------------------------------------------------------------------

def _rgba(image, transparent=()):
    rgba = np.concatenate([image, np.full(image.shape[:2] + (1,), 255, np.uint8)], axis=-1)
    for y, x in transparent:
        rgba[y, x] = (90, 90, 90, 0)  # hidden color under a transparent pixel
    return rgba


def test_load_image_turns_faint_pixels_transparent_and_clears_their_color(tmp_path):
    rgba = np.zeros((2, 2, 4), np.uint8)
    rgba[0, 0] = (200, 10, 10, 255)
    rgba[0, 1] = (200, 10, 10, 200)  # mostly opaque: kept, made opaque
    rgba[1, 0] = (200, 10, 10, 100)  # mostly transparent: transparent
    path = tmp_path / "alpha.png"
    Image.fromarray(rgba, mode="RGBA").save(path)
    image = loadImage(str(path))
    assert image[0, 1].tolist() == [200, 10, 10, 255]
    assert image[1, 0].tolist() == [0, 0, 0, 0] and image[1, 1].tolist() == [0, 0, 0, 0]


def test_transparent_pixels_come_in_as_nothing_and_are_not_colors():
    from utils.data.canvas import NOTHING
    image = _rgba(make_pixel_art(block_size=1), transparent=[(3, 3), (4, 4)])
    importer = ImageImport(image)
    settings = importer.defaults()
    assert settings.scale == 1
    canvas = importer.canvas(settings)
    assert canvas.map[3, 3] == NOTHING and canvas.map[4, 4] == NOTHING
    assert (canvas.map != NOTHING).sum() == 36 - 2
    assert len(canvas.palette) == 3  # the hidden gray is no color
    assert importer.preview(settings)[3, 3, 3] == 0


def test_a_transparent_border_does_not_stop_lossless_scaling():
    image = _rgba(make_pixel_art(block_size=4))
    image[:4, :4] = (12, 34, 56, 0)  # the whole top-left block see-through, color hidden
    image[0, 0, :3] = (99, 99, 99)   # ...with a different hidden color in one pixel
    importer = ImageImport(image)
    assert importer.losslessScale == 4
    assert importer.canvas(importer.defaults()).map[0, 0] == -1


@pytest.mark.parametrize("method, expectNothing", [("nearest", True), ("mode", True), ("average", True)])
def test_a_mostly_transparent_block_is_nothing_by_every_method(method, expectNothing):
    from utils.data.pixelate import pixelate
    block = np.zeros((3, 3, 4), np.uint8)
    block[0, 0] = block[0, 1] = (200, 30, 30, 255)  # 2 of 9 opaque, centre transparent
    assert (pixelate(block, 3, method)[0, 0, 3] == 0) == expectNothing


def test_average_ignores_transparent_pixels_in_a_mostly_opaque_block():
    from utils.data.pixelate import pixelate
    block = np.zeros((2, 2, 4), np.uint8)
    block[...] = (200, 30, 30, 255)
    block[0, 0] = (0, 0, 0, 0)  # 1 of 4 transparent: its black must not darken the average
    assert pixelate(block, 2, "average")[0, 0].tolist() == [200, 30, 30, 255]


def test_mode_counts_transparency_as_a_color():
    from utils.data.pixelate import pixelate
    block = np.zeros((3, 3, 4), np.uint8)
    block[...] = (0, 0, 0, 0)
    block[0] = (10, 200, 10, 255)  # 3 green, 6 transparent
    block[1, 1] = (10, 200, 10, 255)  # centre green: 4 green, 5 transparent
    assert pixelate(block, 3, "mode")[0, 0, 3] == 0
    block[2, 0] = (10, 200, 10, 255)  # 5 green, 4 transparent
    assert pixelate(block, 3, "mode")[0, 0].tolist() == [10, 200, 10, 255]


def test_a_fully_transparent_image_imports_as_all_nothing():
    importer = ImageImport(np.zeros((4, 4, 4), np.uint8))
    for source in (OWN, GENERATE):
        canvas = importer.canvas(ImportSettings(scale=1, palette=source))
        assert len(canvas.palette) == 0 and (canvas.map == -1).all()