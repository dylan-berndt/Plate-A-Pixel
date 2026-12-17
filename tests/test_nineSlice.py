import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter

from utils.ui.nineSlice import NineSlice, paintBubble
from utils.ui.sprites import sprite

INK = (16, 18, 28, 255)
BLUE = (51, 136, 222, 255)


def _paintedBubble(width=60, height=26, **kwargs):
    image = QImage(width, height, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    paintBubble(painter, QRect(0, 0, width, height), **kwargs)
    painter.end()
    return image


def test_corner_size_leaving_no_room_for_edges_raises():
    with pytest.raises(ValueError):
        NineSlice(sprite("controls/segment_round"), cornerSize=4)  # 8 wide / 2 sides


def test_at_its_own_size_the_bubble_is_exactly_the_sprite():
    expected = sprite("controls/segment_round", 2).toImage().convertToFormat(QImage.Format_ARGB32)
    assert _paintedBubble(16, 26) == expected


def test_bubble_is_round_where_free_and_square_where_joined():
    free = _paintedBubble()
    assert free.pixelColor(0, 0).alpha() == 0
    assert free.pixelColor(59, 0).alpha() == 0

    joined = _paintedBubble(joinRight=True)
    assert joined.pixelColor(0, 0).alpha() == 0
    assert joined.pixelColor(59, 0).getRgb() == INK


def test_joined_left_side_leaves_its_outline_to_the_neighbour():
    assert _paintedBubble().pixelColor(0, 13).getRgb() == INK
    assert _paintedBubble(joinLeft=True).pixelColor(0, 13).getRgb() != INK


def test_selected_bubble_is_blue():
    assert _paintedBubble(selected=True).pixelColor(30, 13).getRgb() == BLUE
