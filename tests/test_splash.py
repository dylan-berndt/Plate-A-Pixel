import subprocess
import sys

from PySide6.QtGui import QColor

from splash import BAR_HEIGHT, FILL, IMAGE_SCALE, TROUGH, SplashScreen


def _barColorAt(splash, fraction):
    image = splash.grab().toImage()
    scale = image.width() / splash.width()  # the screen's own pixel ratio
    x = splash.width() * fraction
    y = splash.height() - BAR_HEIGHT * splash._scale / 2
    return QColor(image.pixel(int(x * scale), int(y * scale)))


def test_the_bar_fills_up_to_its_progress():
    splash = SplashScreen()
    assert not splash._image.isNull()
    assert splash._image.width() % IMAGE_SCALE == splash._image.height() % IMAGE_SCALE == 0

    assert _barColorAt(splash, 0.1) == TROUGH
    splash.setProgress(0.5)
    assert _barColorAt(splash, 0.4) == FILL
    assert _barColorAt(splash, 0.6) == TROUGH
    splash.setProgress(1.5)
    assert splash.progress() == 1.0
    assert _barColorAt(splash, 0.95) == FILL


def test_nothing_slow_loads_before_the_splash_screen():
    # A fresh interpreter: this one has long since imported everything.
    code = "import sys, main; print([m for m in ('utils', 'numpy', 'scipy', 'trimesh') if m in sys.modules])"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "[]"
