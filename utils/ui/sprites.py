from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

ASSETS_DIR = Path(__file__).resolve().parent.parent.parent / "assets"
# The 1x PNGs exported from assets/work/ by assets/export_sprites.lua. Names
# are the manifest's: "tools/brush_color", "controls/radio_on", ...
SPRITES_DIR = ASSETS_DIR / "sprites"

# Screen pixels per art pixel, for everything drawn in the app - art at two
# different scales side by side reads as broken.
STANDARD_SCALE = 2

_cache = {}


def sprite(name: str, scale: int = 1) -> QPixmap:
    """The pixmap for `name` (path under assets/sprites/, no extension),
    enlarged by an integer `scale` without smoothing. Loaded once."""
    key = (name, scale)
    if key not in _cache:
        pixmap = QPixmap(str(SPRITES_DIR / f"{name}.png"))
        if pixmap.isNull():
            raise ValueError(f"Could not load sprite '{name}' from {SPRITES_DIR}")
        if scale != 1:
            pixmap = pixmap.scaled(
                pixmap.width() * scale, pixmap.height() * scale, Qt.IgnoreAspectRatio, Qt.FastTransformation,
            )
        _cache[key] = pixmap
    return _cache[key]
