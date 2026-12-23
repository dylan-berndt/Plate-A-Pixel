import pytest
from PIL import Image

from utils.controllers.appController import AppController
from utils.ui.meshSettingsWindow import MeshSettingsWindow, CELL_STEP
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
    _type(window._geometryFields["bulgeSize"], "30")
    window._debouncer.flush()
    assert settings.baseMargin == 4
    assert settings.cellWidth == 12.5
    assert settings.bulgeSize == pytest.approx(0.3)


def test_several_changes_to_one_field_make_one_undo_step(window, appController):
    controller = appController.activeController
    before = controller.project.viewSettings.cellHeight
    for text in ("11", "12", "13"):
        _type(window._heightField, text)
    window._debouncer.flush()
    assert controller.project.viewSettings.cellHeight == 13
    controller.undo()
    assert controller.project.viewSettings.cellHeight == before


def test_solid_toggle_sets_hollow(window, appController):
    settings = appController.activeController.project.viewSettings
    window._solidToggle.setChecked(not window._solidToggle.isChecked())
    assert settings.hollow == (not window._solidToggle.isChecked())


def test_a_value_below_the_minimum_is_raised_to_it(window):
    _type(window._widthField, "0")
    assert window._widthField.value() == CELL_STEP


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


def test_single_object_and_etching_are_project_settings(window, appController):
    settings = appController.activeController.project.viewSettings
    assert not window._singleObjectToggle.isChecked()
    assert not window._etchToggle.isEnabled()  # separate parts have no borders to etch
    window._singleObjectToggle.setChecked(True)
    assert settings.singleObject and window._etchToggle.isEnabled()
    window._etchToggle.setChecked(True)
    assert settings.etchBorders
    appController.activeController.undo()
    appController.activeController.undo()
    assert not appController.activeController.project.viewSettings.singleObject
    window._refresh()
    assert not window._singleObjectToggle.isChecked() and not window._etchToggle.isEnabled()


def test_every_field_is_the_same_size(window):
    assert len({(field.width(), field.height()) for field in window._fields()}) == 1


def test_the_window_opens_wider_than_its_content_needs(appController):
    from PySide6.QtWidgets import QApplication
    from utils.ui.base import Theme
    from utils.ui.fonts import applyAppStyle
    font = QApplication.font()
    applyAppStyle(Theme())  # the app's own font: what the content needs depends on it
    try:
        window = MeshSettingsWindow()
        window.bindProject(appController.activeController)
        window.show()
        assert window.width() == MeshSettingsWindow.OPEN_WIDTH > window.minimumWidth()
        window.close()
    finally:
        QApplication.setFont(font)


def test_geometry_is_a_percentage_from_0_to_100(window, appController):
    settings = appController.activeController.project.viewSettings
    field = window._geometryFields["tubeMargin"]
    assert field.text() == f"{settings.tubeMargin * 100:g}" == "12"
    _type(field, "12.34")
    window._debouncer.flush()
    assert settings.tubeMargin == pytest.approx(0.1234)
    window._refresh()
    assert field.text() == "12.34"
    _type(field, "250")
    window._debouncer.flush()
    assert settings.tubeMargin == 1.0 and field.text() == "100"


def test_leaving_a_percentage_as_it_was_changes_nothing(window, appController):
    controller = appController.activeController
    before = controller.canUndo
    for field in window._geometryFields.values():
        field.editingFinished.emit()
    window._debouncer.flush()
    assert controller.canUndo == before
