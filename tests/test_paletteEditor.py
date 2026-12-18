from copy import deepcopy

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import Qt, QPoint, QEvent
from PySide6.QtGui import QFocusEvent
from PySide6.QtTest import QTest

from utils.controllers.appController import AppController
from utils.data.canvas import Canvas
from utils.data.palette import Palette
from utils.ui.paletteRail import PaletteRail
from .fixtures import make_pixel_art


# -- the data layer -----------------------------------------------------------

def _canvas():
    canvas = Canvas(make_pixel_art())
    assert len(canvas.palette) >= 3
    return canvas


def test_replace_palette_keeps_pixels_on_their_colors():
    canvas = _canvas()
    before = canvas.renderImage()
    palette = deepcopy(canvas.palette)
    palette.add((1, 2, 3), "New")
    remap = canvas.replacePalette(palette, list(range(len(palette) - 1)) + [None])
    assert remap == list(range(len(remap)))
    assert np.array_equal(canvas.renderImage(), before)


def test_replace_palette_leaves_a_deleted_colors_pixels_as_nothing():
    from utils.data.canvas import NOTHING
    canvas = _canvas()
    old = deepcopy(canvas.palette)
    used = int(canvas.map.flat[0])
    deletedPixels = canvas.map == used
    canvas.layers[:] = 3
    palette = deepcopy(old)
    palette.remove(used)
    sources = [i for i in range(len(old)) if i != used]
    remap = canvas.replacePalette(palette, sources)

    assert remap[used] == NOTHING
    for oldIndex in sources:
        assert remap[oldIndex] == sources.index(oldIndex)
    assert (canvas.map[deletedPixels] == NOTHING).all()
    assert (canvas.layers[deletedPixels] == -1).all()  # gone, height and all
    assert (canvas.layers[~deletedPixels] == 3).all()
    assert canvas.map.max() < len(palette)
    assert (canvas.renderImage()[deletedPixels, 3] == 0).all()


def test_replace_palette_keeps_nothing_pixels_nothing():
    from utils.data.canvas import NOTHING
    canvas = _canvas()
    canvas.map[0, 0] = NOTHING
    palette = deepcopy(canvas.palette)
    palette.add((1, 2, 3), "New")
    canvas.replacePalette(palette, list(range(len(palette) - 1)) + [None])
    assert canvas.map[0, 0] == NOTHING


def test_palette_add_remove_and_nearest():
    palette = Palette([(0, 0, 0), (255, 255, 255)])
    assert palette.add((250, 250, 250), "Almost White") == 2
    assert palette.nearestIndex((240, 240, 240)) == 2
    palette.remove(2)
    assert len(palette) == 2
    assert palette.nearestIndex((240, 240, 240)) == 1


# -- the editor ---------------------------------------------------------------

@pytest.fixture
def appController(tmp_path):
    path = tmp_path / "sprite.png"
    Image.fromarray(make_pixel_art()).save(path)
    app = AppController()
    app.newProjectFromImage(str(path))
    return app


@pytest.fixture
def editor(appController):
    rail = PaletteRail(toolController=appController.toolController)
    rail.bindProject(appController.activeController)
    rail._openEditor()
    window = rail._editWindow
    yield window
    window.close()


def _palette(appController):
    return appController.activeController.project.canvas.palette


def test_editor_opens_on_the_primary_color(appController, editor):
    paintState = appController.toolController.paintState
    paintState.setColor(1)
    editor.startEditing(appController.activeController)
    assert editor._selected == 1
    assert [r._selected for r in editor._rows] == [i == 1 for i in range(len(editor._rows))]


def test_the_list_has_a_row_per_color(appController, editor):
    palette = _palette(appController)
    assert len(editor._rows) == len(palette)
    assert [r.nameEdit.text() for r in editor._rows] == [e.name for e in palette]


def test_selecting_a_row_does_not_change_the_paint_colors(appController, editor):
    paintState = appController.toolController.paintState
    before = (paintState.color, paintState.secondaryColor)
    QTest.mouseClick(editor._rows[2], Qt.LeftButton, pos=QPoint(2, 2))
    assert editor._selected == 2
    editor._rows[1].nameEdit.setFocus()
    editor._rows[1].eventFilter(editor._rows[1].nameEdit, QFocusEvent(QEvent.FocusIn))
    assert editor._selected == 1
    assert (paintState.color, paintState.secondaryColor) == before


def test_edits_wait_for_apply_and_apply_is_one_undo_step(appController, editor):
    controller = appController.activeController
    original = deepcopy(_palette(appController))
    undoDepth = len(controller._undoStack)

    editor._rows[1].nameEdit.setText("Moss")
    editor._rows[1].nameEdit.editingFinished.emit()
    editor._select(1)
    editor._channels[0]._commit(200)
    assert editor._rows[1]._swatch._color.red() == 200  # the list shows it straight away
    editor._add()
    assert [e.color for e in _palette(appController)] == [e.color for e in original]
    assert _palette(appController)[1].name == original[1].name
    assert editor._applyButton.isEnabled() and editor._cancelButton.text() == "Cancel"

    editor._apply()
    palette = _palette(appController)
    assert palette[1].name == "Moss" and palette[1].color[0] == 200
    assert len(palette) == len(original) + 1
    assert palette[len(original)].name  # the added color was given a name
    assert len(controller._undoStack) == undoDepth + 1
    assert not editor._applyButton.isEnabled() and editor._cancelButton.text() == "Close"

    controller.undo()
    assert [e.color for e in _palette(appController)] == [e.color for e in original]


def test_cancel_drops_unapplied_edits(appController, editor):
    original = deepcopy(_palette(appController))
    editor._delete(0)
    editor._cancelButton.click()
    assert not editor.isVisible()
    assert len(_palette(appController)) == len(original)
    editor.startEditing(appController.activeController)
    assert len(editor._rows) == len(original)


def test_delete_keeps_the_paint_colors_on_their_colors(appController, editor):
    paintState = appController.toolController.paintState
    paintState.setColor(2)
    paintState.setSecondaryColor(0)
    primaryColor = _palette(appController)[2].color
    secondaryColor = _palette(appController)[0].color

    editor._rows[1].deleteButton.click()
    assert len(editor._rows) == len(_palette(appController)) - 1
    editor._apply()
    assert _palette(appController)[paintState.color].color == primaryColor
    assert _palette(appController)[paintState.secondaryColor].color == secondaryColor


def test_deleting_above_the_selection_keeps_the_same_color_selected(editor):
    editor._select(2)
    color = editor._palette[2].color
    editor._delete(0)
    assert editor._palette[editor._selected].color == color


def test_the_last_color_cannot_be_deleted(editor):
    while len(editor._palette) > 1:
        editor._delete(0)
    assert not editor._rows[0].deleteButton.isEnabled()
    editor._delete(0)
    assert len(editor._palette) == 1


def test_plane_and_hex_set_the_selected_color(editor):
    editor._select(0)
    plane = editor._plane
    QTest.mouseClick(plane, Qt.LeftButton, pos=QPoint(1, 1))  # QPoint(0, 0) would mean "the centre" to QTest
    assert min(editor._palette[0].color) >= 245  # the plane's top-left corner: no saturation, full value

    editor._hexEdit.setText("#102030")
    editor._hexEdit.editingFinished.emit()
    assert editor._palette[0].color == (16, 32, 48)
    editor._hexEdit.setText("nonsense")
    editor._hexEdit.editingFinished.emit()
    assert editor._hexEdit.text() == "#102030"


# -- importing a .gpl into an open project's palette ------------------------------------

def test_merge_adds_only_colors_that_are_new():
    palette = Palette([(0, 0, 0), (255, 255, 255)])
    palette.rename(0, "Ink")
    other = Palette.fromGpl("GIMP Palette\n0 0 0 Black\n200 30 30 Brick\n200 30 30 Brick again\n10 10 10\n")
    added = palette.merge(other)
    assert added == [2, 3]
    assert [tuple(e.color) for e in palette] == [(0, 0, 0), (255, 255, 255), (200, 30, 30), (10, 10, 10)]
    assert [e.name for e in palette] == ["Ink", "", "Brick", ""]  # existing names untouched
    assert palette.merge(other) == []  # all here now


def _gpl(tmp_path, text):
    path = tmp_path / "import.gpl"
    path.write_text(text)
    return str(path)


def test_importing_a_gpl_adds_its_new_colors_on_apply(appController, editor, tmp_path):
    palette = _palette(appController)
    before = [tuple(e.color) for e in palette]
    existing = before[0]
    text = "GIMP Palette\n{} {} {} Same\n1 2 3 Midnight\n250 250 250\n".format(*existing)
    editor._importGpl(_gpl(tmp_path, text))

    working = [tuple(e.color) for e in editor._palette]
    assert working == before + [(1, 2, 3), (250, 250, 250)]  # the matching one isn't duplicated
    assert editor._palette[len(before)].name == "Midnight"
    assert editor._palette[len(before) + 1].name  # an unnamed one gets a name
    assert editor._selected == len(before)  # the first new color
    assert [tuple(e.color) for e in _palette(appController)] == before  # not yet: waits for Apply

    editor._apply()
    assert [tuple(e.color) for e in _palette(appController)] == before + [(1, 2, 3), (250, 250, 250)]


def test_importing_nothing_new_says_so_and_changes_nothing(appController, editor, tmp_path, monkeypatch):
    from utils.ui import paletteEditor
    said = []
    monkeypatch.setattr(paletteEditor.MessageWindow, "ask", lambda *a, **k: said.append(a[2]))
    colors = [tuple(e.color) for e in _palette(appController)]
    text = "GIMP Palette\n" + "".join("{} {} {}\n".format(*c) for c in colors)
    editor._importGpl(_gpl(tmp_path, text))
    assert said and "already here" in said[0]
    assert len(editor._palette) == len(colors)
    assert not editor._changed


def test_a_bad_gpl_is_reported(editor, tmp_path, monkeypatch):
    from utils.ui import paletteEditor
    said = []
    monkeypatch.setattr(paletteEditor.MessageWindow, "ask", lambda *a, **k: said.append(a[1]))
    editor._importGpl(_gpl(tmp_path, "not a palette"))
    assert said == ["Can't Use That Palette"]

def test_the_import_button_asks_for_a_file_and_imports_it(appController, editor, tmp_path, monkeypatch):
    # Regression: the button's clicked(checked=False) reached _importGpl as
    # its path, skipping the file picker and opening False - stdin - which
    # crashed the app. This clicks the real button.
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from utils.ui import paletteEditor
    from utils.ui.elements import TextButton
    path = _gpl(tmp_path, "GIMP Palette\n1 2 3 Midnight\n")
    asked = []

    def pick(*args, **kwargs):
        asked.append(True)
        return path, ""

    monkeypatch.setattr(paletteEditor.QFileDialog, "getOpenFileName", pick)
    button = next(b for b in editor.findChildren(TextButton) if b.text() == "Import .gpl...")
    QTest.mouseClick(button, Qt.LeftButton)
    assert asked == [True]
    assert tuple(editor._palette[len(editor._palette) - 1].color) == (1, 2, 3)