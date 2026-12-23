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

def test_the_export_dialog_hides_the_piece_list_for_now(tmp_path):
    from PIL import Image
    from utils.controllers.appController import AppController
    from utils.exportDialog import ExportDialog
    from .fixtures import make_pixel_art
    path = tmp_path / "sprite.png"
    Image.fromarray(make_pixel_art()).save(path)
    app = AppController()
    controller = app.newProjectFromImage(str(path))
    dialog = ExportDialog(controller)
    assert not ExportDialog.SHOW_PIECES
    assert not hasattr(dialog, "_piecesLabel")
    from utils.ui.elements import SectionLabel
    assert "Pieces" not in [label.text() for label in dialog.findChildren(SectionLabel)]

def test_single_object_exports_one_obj_without_needing_color_names(tmp_path, monkeypatch):
    from PIL import Image
    from utils.controllers.appController import AppController
    from utils.exportDialog import ExportDialog, MessageWindow
    from .fixtures import make_pixel_art
    monkeypatch.setattr(MessageWindow, "ask", lambda *args, **kwargs: None)
    path = tmp_path / "sprite.png"
    Image.fromarray(make_pixel_art()).save(path)
    controller = AppController().newProjectFromImage(str(path))
    controller.project.canvas.palette.rename(0, "")
    dialog = ExportDialog(controller)
    dialog._parentDir = str(tmp_path)
    dialog._refreshValidation()
    assert not dialog._exportButton.isEnabled()  # one file per color: they need names
    assert dialog._etchToggle.isHidden()  # nothing to etch in separate parts
    dialog._singleObjectToggle.setChecked(True)
    assert not dialog._etchToggle.isHidden()
    dialog._etchToggle.setChecked(True)
    assert dialog._exportButton.isEnabled()
    dialog._doExport()
    assert sorted(p.name for p in (tmp_path / "sprite").iterdir()) == ["materials.mtl", "sprite.obj"]


def test_include_base_is_on_by_default_and_drops_base_obj_when_off(tmp_path, monkeypatch):
    from PIL import Image
    from utils.controllers.appController import AppController
    from utils.exportDialog import ExportDialog, MessageWindow
    from .fixtures import make_pixel_art
    monkeypatch.setattr(MessageWindow, "ask", lambda *args, **kwargs: None)
    path = tmp_path / "sprite.png"
    Image.fromarray(make_pixel_art()).save(path)
    controller = AppController().newProjectFromImage(str(path))
    controller.project.viewSettings.baseMargin = 1
    controller.project.canvas.layers[:] = 2
    palette = controller.project.canvas.palette
    for index in range(len(palette)):
        palette.rename(index, f"Color {index}")
    for include in (True, False):
        dialog = ExportDialog(controller)
        assert dialog._includeBaseToggle.isChecked()
        dialog._parentDir = str(tmp_path)
        dialog._folderNameEdit.setText(f"out {include}")
        dialog._includeBaseToggle.setChecked(include)
        assert dialog._preview._showBase == include
        dialog._doExport()
        written = [p.name for p in (tmp_path / f"out {include}").iterdir()]
        assert ("base.obj" in written) == include
        assert "materials.mtl" in written and len(written) >= 2
