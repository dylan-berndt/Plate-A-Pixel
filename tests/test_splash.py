import subprocess
import sys
import time

from PySide6.QtGui import QColor

from splash import IMAGE_SCALE, TROUGH, SplashScreen

BUBBLE_BLUE = QColor("#3388de")


def _barColorAt(splash, fraction):
    image = splash.grab().toImage()
    scale = image.width() / splash.width()  # the screen's own pixel ratio
    point = splash._trough.center()
    return QColor(image.pixel(int(splash.width() * fraction * scale), int(point.y() * scale)))


def test_the_bar_fills_up_to_its_progress():
    splash = SplashScreen(minimumSeconds=0)
    assert not splash._image.isNull() and not splash._bubble.isNull()
    assert splash._image.width() % IMAGE_SCALE == splash._image.height() % IMAGE_SCALE == 0

    assert _barColorAt(splash, 0.1) == TROUGH
    splash.setProgress(0.5)
    assert _barColorAt(splash, 0.4) == BUBBLE_BLUE
    assert _barColorAt(splash, 0.6) == TROUGH
    splash.setProgress(1.5)
    assert splash.progress() == 1.0
    assert _barColorAt(splash, 0.95) == BUBBLE_BLUE


def test_a_fast_load_is_held_to_the_minimum_time():
    start = time.perf_counter()
    splash = SplashScreen(minimumSeconds=0.3)
    splash.setProgress(0.9)
    assert splash.progress() < 0.9
    splash.finish()
    assert splash.progress() == 1.0
    assert time.perf_counter() - start >= 0.29


def test_a_slow_load_is_not_made_any_longer():
    splash = SplashScreen(minimumSeconds=0.05)
    time.sleep(0.1)
    splash.setProgress(0.5)
    assert splash.progress() == 0.5  # follows the real loading, not the clock
    start = time.perf_counter()
    splash.finish()
    assert splash.progress() == 1.0
    assert time.perf_counter() - start < 0.05


def test_nothing_slow_loads_before_the_splash_screen():
    # A fresh interpreter: this one has long since imported everything.
    code = "import sys, main; print([m for m in ('utils', 'numpy', 'scipy', 'trimesh') if m in sys.modules])"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "[]"
