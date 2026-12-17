import pytest
from PIL import Image

from utils.controllers.appController import AppController
from utils.ui.meshSettingsWindow import MeshSettingsWindow
from utils.ui.menuBar import MenuBar
from .fixtures import make_pixel_art


@pytest.fixture
def appController(tmp_path):
    path = tmp_path / "sprite.png"
    Image.fromarray(make_pixel_art()).save(path)
    app = AppController()
    app.newProjectFromImage(str(path))
    return app


@pytest.fixture
def window(appController):
    window = MeshSettingsWindow()
    window.bindProject(appController.activeController)
    return window


def _type(field, text):
    field.setText(text)
    field.editingFinished.emit()


def test_fields_show_the_projects_settings(window, appController):
    settings = appController.activeController.project.viewSettings
    assert window._marginField.text() == f"{settings.baseMargin:g}"
    assert window._widthField.text() == f"{settings.cellWidth:g}"
    assert window._solidToggle.isChecked() == (not settings.hollow)


def test_typed_values_reach_the_project_once_the_debounce_fires(window, appController):
    settings = appController.activeController.project.viewSettings
    _type(window._marginField, "4")
    _type(window._widthField, "12.5")
    _type(window._geometryFields["bulgeSize"], "0.3")
    window._flushDebounce()
    assert settings.baseMargin == 4
    assert settings.cellWidth == 12.5
    assert settings.bulgeSize == pytest.approx(0.3)


def test_several_changes_to_one_field_make_one_undo_step(window, appController):
    controller = appController.activeController
    before = controller.project.viewSettings.cellHeight
    for text in ("11", "12", "13"):
        _type(window._heightField, text)
    window._flushDebounce()
    assert controller.project.viewSettings.cellHeight == 13
    controller.undo()
    assert controller.project.viewSettings.cellHeight == before


def test_solid_toggle_sets_hollow(window, appController):
    settings = appController.activeController.project.viewSettings
    window._solidToggle.setChecked(not window._solidToggle.isChecked())
    assert settings.hollow == (not window._solidToggle.isChecked())


def test_a_value_below_the_minimum_is_raised_to_it(window):
    _type(window._widthField, "0")
    assert window._widthField.value() == MeshSettingsWindow.CELL_STEP


def test_without_a_project_the_fields_are_blank_and_disabled(window):
    window.bindProject(None)
    assert window._marginField.text() == "-"
    assert not window._marginField.isEnabled()


def test_mesh_menu_asks_for_mesh_settings(appController):
    bar = MenuBar(appController)
    meshMenu = next(a.menu() for a in bar.actions() if a.text() == "Mesh")
    fired = []
    bar.meshSettingsRequested.connect(lambda: fired.append(True))
    meshMenu.actions()[0].trigger()
    assert fired == [True]
