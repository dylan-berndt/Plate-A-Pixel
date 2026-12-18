import numpy as np
import pytest

from utils.data.colorSpace import rgbToLab, labToRgb, nearestIndices, nearestPaletteIndices
from utils.data.palette import Palette


# -- LAB -------------------------------------------------------------------------

@pytest.mark.parametrize("rgb, lab", [
    ((255, 255, 255), (100.0, 0.0, 0.0)),
    ((0, 0, 0), (0.0, 0.0, 0.0)),
    ((255, 0, 0), (53.24, 80.09, 67.20)),     # reference sRGB red, D65
    ((0, 0, 255), (32.30, 79.19, -107.86)),
    ((128, 128, 128), (53.59, 0.0, 0.0)),
])
def test_rgb_to_lab_matches_reference_values(rgb, lab):
    assert np.allclose(rgbToLab(rgb), lab, atol=0.05)


def test_lab_round_trips_every_color_of_a_random_sample():
    rgb = np.random.default_rng(0).integers(0, 256, (500, 3)).astype(np.uint8)
    assert np.array_equal(labToRgb(rgbToLab(rgb)), rgb)


def test_lab_to_rgb_clips_colors_outside_srgb():
    rgb = labToRgb([[50, 200, 0], [120, 0, 0], [-10, 0, 0]])
    assert rgb.dtype == np.uint8
    assert tuple(rgb[1]) == (255, 255, 255) and tuple(rgb[2]) == (0, 0, 0)


def test_conversions_keep_the_leading_shape():
    image = np.zeros((4, 5, 3), dtype=np.uint8)
    assert rgbToLab(image).shape == (4, 5, 3)
    assert labToRgb(rgbToLab(image)).shape == (4, 5, 3)


# -- matching ----------------------------------------------------------------------

def test_nearest_indices_picks_the_closest_palette_row_in_chunks():
    palette = np.array([[0, 0, 0], [50, 0, 0], [100, 0, 0]], dtype=float)
    labs = np.array([[10, 0, 0], [45, 5, 0], [99, 0, 0], [0, 0, 0]], dtype=float)
    assert nearestIndices(labs, palette, chunk=3).tolist() == [0, 1, 2, 0]


def test_nearest_palette_indices_keeps_the_image_shape():
    palette = np.array([[0, 0, 0], [255, 255, 255], [220, 40, 40]], dtype=np.uint8)
    image = np.array([[[10, 10, 10], [250, 250, 245]], [[200, 50, 40], [10, 10, 10]]], dtype=np.uint8)
    assert nearestPaletteIndices(image, palette).tolist() == [[0, 1], [2, 0]]


def test_matching_is_by_lab_not_rgb():
    # A deep blue against a teal-blue and a violet-blue: RGB distance
    # calls the teal nearer (6065 vs 40299), LAB the violet (about 1622 vs
    # 4695) - the hue counts for more than the brightness to the eye.
    palette = np.array([[13, 100, 144], [186, 90, 243]], dtype=np.uint8)
    color = np.array([[19, 23, 154]], dtype=np.uint8)
    rgbNearest = ((palette.astype(int) - color.astype(int)) ** 2).sum(axis=1).argmin()
    assert rgbNearest == 0
    assert nearestPaletteIndices(color, palette).tolist() == [1]


# -- GIMP palettes -------------------------------------------------------------------

def test_gpl_reads_colors_names_and_skips_headers_and_comments():
    palette = Palette.fromGpl(
        "GIMP Palette\nName: Test\nColumns: 4\n#\n# a comment\n"
        "255   0   0\tRed\n  0 128   0 Dark green\n 0 0 255\n 10 10 10\tUntitled\n\n"
    )
    assert [tuple(e.color) for e in palette] == [(255, 0, 0), (0, 128, 0), (0, 0, 255), (10, 10, 10)]
    assert [e.name for e in palette] == ["Red", "Dark green", "", ""]


def test_gpl_reads_the_bundled_palette():
    palette = Palette.loadGpl("assets/lospec500.gpl")
    assert len(palette) > 0
    assert tuple(palette[0].color) == (16, 18, 28)
    assert all(e.name == "" for e in palette)  # every entry there is "Untitled"


@pytest.mark.parametrize("text", [
    "",
    "JASC-PAL\n0100\n",
    "GIMP Palette\n# nothing but comments\n",
    "GIMP Palette\n255 0\n",
    "GIMP Palette\n255 0 300 Too red\n",
    "GIMP Palette\nred green blue\n",
])
def test_gpl_rejects_what_isnt_a_usable_gimp_palette(text):
    with pytest.raises(ValueError):
        Palette.fromGpl(text)


def test_palette_matches_colors_to_its_entries_in_lab():
    palette = Palette.fromGpl("GIMP Palette\n0 0 0 Black\n255 255 255 White\n")
    image = np.array([[[20, 20, 20], [240, 240, 240]]], dtype=np.uint8)
    assert palette.nearestIndices(image).tolist() == [[0, 1]]
