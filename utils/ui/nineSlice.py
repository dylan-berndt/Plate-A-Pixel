from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QPainter, QPixmap

from .sprites import sprite, STANDARD_SCALE


class NineSlice:
    """A small source image cut into corners (drawn as-is, only magnified),
    edges (tiled, not stretched) and a center (stretched), so it can be
    painted at any size and stay crisp."""

    def __init__(self, source: QPixmap, cornerSize: int):
        self.cornerSize = cornerSize
        edgeWidth = source.width() - 2 * cornerSize
        edgeHeight = source.height() - 2 * cornerSize
        if edgeWidth <= 0 or edgeHeight <= 0:
            raise ValueError(
                f"cornerSize={cornerSize} leaves no room for edges in a "
                f"{source.width()}x{source.height()} source image"
            )

        c = cornerSize
        self.topLeft = source.copy(0, 0, c, c)
        self.topRight = source.copy(c + edgeWidth, 0, c, c)
        self.bottomLeft = source.copy(0, c + edgeHeight, c, c)
        self.bottomRight = source.copy(c + edgeWidth, c + edgeHeight, c, c)
        self.top = source.copy(c, 0, edgeWidth, c)
        self.bottom = source.copy(c, c + edgeHeight, edgeWidth, c)
        self.left = source.copy(0, c, c, edgeHeight)
        self.right = source.copy(c + edgeWidth, c, c, edgeHeight)
        self.center = source.copy(c, c, edgeWidth, edgeHeight)

    def borderThickness(self, scale: int) -> int:
        return self.cornerSize * scale

    @staticmethod
    def _upscale(pixmap: QPixmap, width: int, height: int) -> QPixmap:
        # FastTransformation = nearest-neighbor, not the smooth/bilinear
        # default - the entire point of drawing pixel art through this
        # class instead of QSS's own border-image is keeping hard pixel
        # edges when magnified, not blurring them away.
        return pixmap.scaled(width, height, Qt.IgnoreAspectRatio, Qt.FastTransformation)

    def paint(self, painter: QPainter, rect: QRect, scale: int = 1):
        """Paints into `rect` and nothing outside it."""
        c = self.borderThickness(scale)
        midWidth = rect.width() - 2 * c
        midHeight = rect.height() - 2 * c

        painter.drawPixmap(rect.left(), rect.top(), self._upscale(self.topLeft, c, c))
        painter.drawPixmap(rect.right() - c + 1, rect.top(), self._upscale(self.topRight, c, c))
        painter.drawPixmap(rect.left(), rect.bottom() - c + 1, self._upscale(self.bottomLeft, c, c))
        painter.drawPixmap(rect.right() - c + 1, rect.bottom() - c + 1, self._upscale(self.bottomRight, c, c))

        if midWidth > 0:
            painter.drawTiledPixmap(
                QRect(rect.left() + c, rect.top(), midWidth, c),
                self._upscale(self.top, self.top.width() * scale, c),
            )
            painter.drawTiledPixmap(
                QRect(rect.left() + c, rect.bottom() - c + 1, midWidth, c),
                self._upscale(self.bottom, self.bottom.width() * scale, c),
            )
        if midHeight > 0:
            painter.drawTiledPixmap(
                QRect(rect.left(), rect.top() + c, c, midHeight),
                self._upscale(self.left, c, self.left.height() * scale),
            )
            painter.drawTiledPixmap(
                QRect(rect.right() - c + 1, rect.top() + c, c, midHeight),
                self._upscale(self.right, c, self.right.height() * scale),
            )
        if midWidth > 0 and midHeight > 0:
            painter.drawPixmap(
                QRect(rect.left() + c, rect.top() + c, midWidth, midHeight),
                self._upscale(self.center, midWidth, midHeight),
            )


# Outline, highlight and one pixel of fill: what's left between is flat.
BUBBLE_CORNER = 3
BUBBLE_BORDER = 2 * STANDARD_SCALE  # outline + highlight, for text margins
_bubbles = {}


def _bubble(shape: str, selected: bool) -> NineSlice:
    name = f"controls/segment_{shape}" + ("_selected" if selected else "")
    if name not in _bubbles:
        _bubbles[name] = NineSlice(sprite(name), BUBBLE_CORNER)
    return _bubbles[name]


def paintBubble(painter: QPainter, rect: QRect, selected=False, joinLeft=False, joinRight=False):
    """The drawn bubble - the one look for every bordered control - at any
    size: cream, or blue when `selected`. A joined side is square and, on
    the left, leaves its outline to the neighbour so the two share one."""
    if joinLeft:
        rect = rect.adjusted(-STANDARD_SCALE, 0, 0, 0)
    half = rect.width() // 2
    for joined, clip in (
        (joinLeft, QRect(rect.left(), rect.top(), half, rect.height())),
        (joinRight, rect.adjusted(half, 0, 0, 0)),
    ):
        painter.save()
        painter.setClipRect(clip)
        _bubble("square" if joined else "round", selected).paint(painter, rect, STANDARD_SCALE)
        painter.restore()
