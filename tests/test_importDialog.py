import numpy as np
import pytest
from PIL import Image

from utils.controllers.appController import AppController
from utils.data.imageImport import GENERATE, GPL, OWN
from utils.importDialog import ImportImageDialog
from .fixtures import GRID, make_pixel_art


@pytest.fixture
def gplPath(tmp_path):
    path = tmp_path / "tiny.gpl"
    path.write_text("GIMP Palette\nName: Tiny\n0 0 0 Ink\n255 255 255 Paper\n200 30 30 Brick\n")
    return str(path)


def _dialog(image):
    dialog = ImportImageDialog(image, "test")
    dialog.waitForPreview()
    return dialog


def test_clean_pixel_art_opens_lossless_with_its_own_colors():
    dialog = _dialog(make_pixel_art(block_size=4))
    assert dialog._scaleField.value() == 4
    assert dialog._sizeText.text() == "Compressed: 6 x 6"
    assert not dialog._methodControl.isEnabled()  # no block mixes colors
    assert dialog._ownText.text() == "3 colors"
    assert dialog._importButton.isEnabled()


def test_import_builds_the_canvas_the_preview_showed():
    dialog = _dialog(make_pixel_art(block_size=4))
    dialog._import()
    assert dialog.canvas is not None
    assert np.array_equal(dialog.canvas.renderImage()[..., :3], np.array(GRID, dtype=np.uint8))


def test_a_larger_block_size_turns_the_method_on_and_shrinks_the_result():
    dialog = _dialog(make_pixel_art(block_size=4))
    dialog._scaleField.setText("8")
    dialog._scaleField.editingFinished.emit()
    dialog.waitForPreview()
    assert dialog._settings.scale == 8
    assert dialog._sizeText.text() == "Compressed: 3 x 3"
    assert dialog._methodControl.isEnabled()


def test_a_busy_photo_defaults_to_generated_colors():
    photo = np.random.default_rng(0).integers(0, 256, (48, 48, 3)).astype(np.uint8)
    dialog = _dialog(photo)
    assert dialog._settings.palette == GENERATE
    assert dialog._countRow.isVisibleTo(dialog) and not dialog._ownText.isVisibleTo(dialog)
    dialog._import()
    assert len(dialog.canvas.palette) <= 32


def test_choosing_a_gpl_switches_the_palette_to_it(monkeypatch, gplPath):
    from utils import importDialog
    monkeypatch.setattr(importDialog.QFileDialog, "getOpenFileName", lambda *a, **k: (gplPath, ""))
    dialog = _dialog(make_pixel_art(block_size=4))
    dialog._setPaletteSource(GPL)
    dialog.waitForPreview()
    assert dialog._settings.palette == GPL
    assert dialog._gplText.text() == "tiny.gpl, 3 colors"
    dialog._import()
    assert [e.name for e in dialog.canvas.palette] == ["Ink", "Paper", "Brick"]


def test_cancelling_the_gpl_picker_keeps_the_palette_it_had(monkeypatch):
    from utils import importDialog
    monkeypatch.setattr(importDialog.QFileDialog, "getOpenFileName", lambda *a, **k: ("", ""))
    dialog = _dialog(make_pixel_art(block_size=4))
    dialog._setPaletteSource(GPL)
    assert dialog._settings.palette == OWN
    assert dialog._paletteControl._buttons[OWN].isChecked()


def test_a_change_while_the_preview_works_is_not_lost():
    photo = np.random.default_rng(1).integers(0, 256, (64, 64, 3)).astype(np.uint8)
    dialog = ImportImageDialog(photo, "test")
    dialog._setColorCount(5)  # while the first preview may still be running
    dialog._setColorCount(6)
    dialog.waitForPreview()
    assert dialog._shown.colorCount == 6
    dialog._import()
    assert len(dialog.canvas.palette) <= 6


def test_open_image_makes_a_new_project_through_the_dialog(monkeypatch, tmp_path):
    from utils.ui.appWindow import AppWindow
    path = tmp_path / "sprite.png"
    Image.fromarray(make_pixel_art(block_size=4)).save(path)

    def accept(self):
        self.waitForPreview()
        self._import()

    monkeypatch.setattr(ImportImageDialog, "exec", accept)
    app = AppController()
    window = AppWindow(app)
    controller = window.openImage(str(path))
    assert controller is app.activeController
    assert controller.project.name == "sprite"
    assert controller.project.canvas.map.shape == (6, 6)


def test_cancelling_the_dialog_opens_nothing(monkeypatch, tmp_path):
    from utils.ui.appWindow import AppWindow
    path = tmp_path / "sprite.png"
    Image.fromarray(make_pixel_art(block_size=4)).save(path)
    monkeypatch.setattr(ImportImageDialog, "exec", lambda self: self.reject())
    app = AppController()
    assert AppWindow(app).openImage(str(path)) is None
    assert app.projectControllers == []


def test_transparent_pixels_show_and_import_as_nothing():
    from utils.data.canvas import NOTHING
    art = make_pixel_art(block_size=2)
    image = np.concatenate([art, np.full(art.shape[:2] + (1,), 255, np.uint8)], axis=-1)
    image[:2, :2, 3] = 0  # the top-left pixel of the art, see-through
    dialog = _dialog(image)
    assert dialog._preview._buffer[0, 0, 3] == 0
    dialog._preview.grab()  # draws the checkerboard under it without raising
    dialog._import()
    assert dialog.canvas.map[0, 0] == NOTHING

# -- zooming and panning the preview -----------------------------------------------------

class _Wheel:
    """Just what _PixelPreview.wheelEvent reads."""

    def __init__(self, notches, x, y):
        from PySide6.QtCore import QPoint, QPointF
        self._delta, self._pos = QPoint(0, 120 * notches), QPointF(x, y)

    def angleDelta(self):
        return self._delta

    def position(self):
        return self._pos

    def accept(self):
        pass


def _imagePointAt(preview, x, y):
    target = preview._target()
    return ((x - target.x()) / preview.zoom(), (y - target.y()) / preview.zoom())


def test_the_preview_zooms_in_whole_steps_around_the_pointer():
    dialog = _dialog(make_pixel_art(block_size=4))  # 6 x 6 result
    preview = dialog._preview
    fit = preview.zoom()
    assert fit == int(fit) and fit > 1
    before = _imagePointAt(preview, 100, 120)
    preview.wheelEvent(_Wheel(1, 100, 120))
    assert preview.zoom() == fit + 1
    after = _imagePointAt(preview, 100, 120)
    assert after == pytest.approx(before)
    preview.wheelEvent(_Wheel(-1, 100, 120))
    preview.wheelEvent(_Wheel(-1, 100, 120))
    assert preview.zoom() == fit - 1


def test_a_big_result_starts_at_a_fit_below_one_then_steps_to_whole_zooms():
    photo = np.random.default_rng(2).integers(0, 256, (400, 400, 3)).astype(np.uint8)
    dialog = _dialog(photo)
    preview = dialog._preview
    assert preview.zoom() < 1
    preview.wheelEvent(_Wheel(1, 50, 50))
    assert preview.zoom() == 1
    preview.grab()  # paints a huge zoom without trouble


def test_dragging_pans_and_double_click_fits_again():
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    dialog = _dialog(make_pixel_art(block_size=4))
    preview = dialog._preview
    start = preview._target().topLeft()
    QTest.mousePress(preview, Qt.LeftButton, pos=QPoint(50, 50))
    QTest.mouseMove(preview, QPoint(80, 40))
    QTest.mouseRelease(preview, Qt.LeftButton, pos=QPoint(80, 40))
    moved = preview._target().topLeft()
    assert (moved.x() - start.x(), moved.y() - start.y()) == (30, -10)
    QTest.mouseDClick(preview, Qt.LeftButton, pos=QPoint(80, 40))
    assert preview._target().topLeft() == start and preview._zoom is None


def test_a_new_setting_keeps_the_view_unless_the_size_changes():
    dialog = _dialog(make_pixel_art(block_size=4))
    preview = dialog._preview
    preview.wheelEvent(_Wheel(1, 100, 100))
    zoomed = preview.zoom()
    dialog._setPaletteSource(GENERATE)
    dialog.waitForPreview()
    assert preview.zoom() == zoomed  # same 6 x 6 result: same view
    dialog._scaleField.setText("8")
    dialog._scaleField.editingFinished.emit()
    dialog.waitForPreview()
    assert preview._zoom is None  # 3 x 3 now: back to fit

def test_a_preview_that_fails_says_so_instead_of_waiting_forever(monkeypatch):
    from utils.data.imageImport import ImageImport

    def broken(self, settings):
        raise RuntimeError("out of colors")

    monkeypatch.setattr(ImageImport, "result", broken)
    dialog = ImportImageDialog(make_pixel_art(block_size=4), "test")
    dialog.waitForPreview()  # returns: the job reported back
    assert dialog._worker is None
    assert dialog._errorText.isVisibleTo(dialog)
    assert "out of colors" in dialog._errorText.text()
    assert not dialog._importButton.isEnabled()