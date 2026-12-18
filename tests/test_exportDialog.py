from utils.data.palette import Palette
from utils.exportDialog import pieceSummary


def _palette():
    palette = Palette([(0, 0, 0), (255, 0, 0), (0, 0, 255)])
    for index, name in enumerate(("Black", "Red", "")):
        palette.rename(index, name)
    return palette


def test_piece_summary_names_each_color_that_breaks_up():
    pieces = {0: (152, 62), 1: (1, 0), 2: (3, 0), 3: (2, 1)}
    assert pieceSummary(pieces, _palette()) == [
        "Black: 152 pieces, 62 single pixels",
        "Color 3: 3 pieces",                     # unnamed: its number, counted from 1
        "Base: 2 pieces, 1 single pixel",        # the plate, last
    ]


def test_piece_summary_keeps_a_lone_single_pixel_and_uses_singular_words():
    assert pieceSummary({1: (1, 1)}, _palette()) == ["Red: 1 piece, 1 single pixel"]


def test_piece_summary_is_empty_when_every_color_is_one_piece():
    assert pieceSummary({0: (1, 0), 1: (1, 0), 3: (1, 0)}, _palette()) == []