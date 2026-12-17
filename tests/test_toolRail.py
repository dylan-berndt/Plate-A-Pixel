import pytest
from PIL import Image
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from utils.controllers.appController import AppController
from utils.ui.elements import ToolTileButton, TextButton
from utils.ui.sprites import sprite, SPRITES_DIR, STANDARD_SCALE
from utils.ui.toolOptionsBar import ToolOptionsBar
from utils.ui.toolRail import ToolRail, TOOL_GROUPS
from .fixtures import make_pixel_art


@pytest.fixture
def appController(tmp_path):
    path = tmp_path / "sprite.png"
    Image.fromarray(make_pixel_art()).save(path)
    app = AppController()
    app.newProjectFromImage(str(path))
    return app


@pytest.fixture
def rail(appController):
    return ToolRail(appController.toolController)


@pytest.fixture
def optionsBar(appController):
    return ToolOptionsBar(appController, appController.toolController)


def _toolNames(rail_groups=TOOL_GROUPS):
    return [name for _, tools in rail_groups for name, _, _ in tools]


def test_every_rail_entry_is_a_registered_tool_and_every_tool_is_on_the_rail(appController):
    registered = {tool.name for tool in appController.toolController.registry.tools}
    assert set(_toolNames()) == registered
    assert len(_toolNames()) == len(set(_toolNames()))


def test_every_rail_sprite_exists_on_disk():
    for _, tools in TOOL_GROUPS:
        for _, spriteName, _ in tools:
            assert (SPRITES_DIR / f"{spriteName}.png").exists(), spriteName
    assert (SPRITES_DIR / "tools/active_corners.png").exists()


def test_sprite_loads_once_and_rejects_an_unknown_name():
    assert sprite("tools/brush_color") is sprite("tools/brush_color")
    assert sprite("tools/brush_color").width() == 18
    with pytest.raises(ValueError):
        sprite("tools/not_a_sprite")


def test_rail_has_a_button_per_tool(rail):
    assert set(rail._toolButtons) == set(_toolNames())
    assert all(isinstance(button, ToolTileButton) for button in rail._toolButtons.values())


def test_rail_highlights_the_active_tool(rail, appController):
    assert rail._toolButtons["wand"].isChecked()  # the registry's default
    appController.toolController.setActiveTool("brushLayer")
    assert rail._toolButtons["brushLayer"].isChecked()
    assert not rail._toolButtons["wand"].isChecked()


def test_clicking_a_rail_button_activates_that_tool(rail, appController):
    QTest.mouseClick(rail._toolButtons["bucketColor"], Qt.LeftButton)
    assert appController.toolController.registry.activeTool.name == "bucketColor"


def test_tile_button_footprint_covers_the_shadow(rail):
    assert rail._toolButtons["brushColor"].size().toTuple() == (42, 42)  # an 18px tile + 3px shadow, at 2x


def test_tile_button_paints_without_error_checked_and_unchecked(rail):
    for button in rail._toolButtons.values():
        button.grab()  # unchecked
        button.setChecked(True)
        button.grab()  # checked


# -- options bar -------------------------------------------------------------

def test_options_bar_shows_only_the_tools_own_options(optionsBar, appController):
    """Colors and layer moved to the palette column."""
    appController.toolController.setActiveTool("brushLayer")
    texts = {label.text() for label in optionsBar.findChildren(SectionLabel)}
    assert "Layer" not in texts and "Color" not in texts


# -- palette column ----------------------------------------------------------

from PySide6.QtWidgets import QWidget
from utils.ui.elements import SectionLabel
from utils.ui.paletteRail import PaletteRail, SwatchGrid, ColorPlane


@pytest.fixture
def paletteRail(appController):
    rail = PaletteRail(toolController=appController.toolController)
    rail.bindProject(appController.activeController)
    rail.resize(rail.sizeHint())
    return rail


def _clickSwatch(rail, index, button=Qt.LeftButton):
    QTest.mouseClick(rail._grid, button, pos=rail._grid._rect(index).center())


def test_palette_grid_has_a_swatch_per_color(paletteRail, appController):
    palette = appController.activeController.project.canvas.palette
    assert len(paletteRail._grid._colors) == len(palette)
    assert paletteRail._grid.indexAt(paletteRail._grid._rect(len(palette) - 1).center()) == len(palette) - 1


def test_left_click_on_a_swatch_sets_the_primary_color(paletteRail, appController):
    state = appController.toolController.paintState
    _clickSwatch(paletteRail, 2)
    assert state.color == 2


def test_right_click_on_a_swatch_sets_the_secondary_color(paletteRail, appController):
    state = appController.toolController.paintState
    state.setColor(0)
    _clickSwatch(paletteRail, 2, Qt.RightButton)
    assert state.secondaryColor == 2
    assert state.color == 0


def test_current_colors_follow_the_paint_state(paletteRail, appController):
    palette = appController.activeController.project.canvas.palette
    state = appController.toolController.paintState
    state.setColor(2)
    state.setSecondaryColor(0)
    shown = [color.name() for color in paletteRail._currentColors._colors]
    expected = ["#{:02x}{:02x}{:02x}".format(*(int(c) for c in palette[i].color)) for i in (2, 0)]
    assert shown == expected


def test_swap_button_swaps_primary_and_secondary(paletteRail, appController):
    state = appController.toolController.paintState
    state.setColor(2)
    state.setSecondaryColor(0)
    swap = next(b for b in paletteRail.findChildren(TextButton) if b.toolTip() == "Swap colors")
    QTest.mouseClick(swap, Qt.LeftButton)
    assert (state.color, state.secondaryColor) == (0, 2)


def test_layer_buttons_step_the_drawing_layer_only(paletteRail, appController):
    """+/- change the number the layer tools paint with, never the pixels."""
    state = appController.toolController.paintState
    canvas = appController.activeController.project.canvas
    canvas.selection[:] = True
    layersBefore = canvas.layers.copy()
    start = state.layer
    QTest.mouseClick(paletteRail._layerUp, Qt.LeftButton)
    QTest.mouseClick(paletteRail._layerUp, Qt.LeftButton)
    QTest.mouseClick(paletteRail._layerDown, Qt.LeftButton)
    assert state.layer == start + 1
    assert paletteRail._layerLabel.text() == str(start + 1)
    assert (canvas.layers == layersBefore).all()
    assert not appController.activeController.canUndo


def test_layer_number_follows_an_eyedropper_pick(paletteRail, appController):
    tc = appController.toolController
    appController.activeController.project.canvas.layers[2, 2] = 7
    tc.setActiveTool("eyedropperLayer")
    tc.press((2, 2))
    tc.release((2, 2))
    assert paletteRail._layerLabel.text() == "7"


def test_edit_window_renames_the_primary_color(paletteRail, appController):
    controller = appController.activeController
    appController.toolController.paintState.setColor(1)
    paletteRail._openEditor()
    window = paletteRail._editWindow
    try:
        window._nameEdit.setText("Moss")
        window._nameEdit.editingFinished.emit()
        assert controller.project.canvas.palette[1].name == "Moss"

        controller.canvasController.renameColor(0, "Rust")
        appController.toolController.paintState.setColor(0)
        assert window._nameEdit.text() == "Rust"
    finally:
        window.close()


def test_edit_window_recolors_the_primary_color_in_one_step(paletteRail, appController):
    controller = appController.activeController
    appController.toolController.paintState.setColor(1)
    paletteRail._openEditor()
    window = paletteRail._editWindow
    try:
        undoDepth = len(controller._undoStack)
        red, green, blue = window._channels
        red._commit(200)
        green._commit(300)  # clamped to 255
        window._hexEdit.setText("not a color")
        window._hexEdit.editingFinished.emit()
        assert window._hexEdit.text() == window._color.name()  # put back
        window._debouncer.flush()
        r, g, b = (int(c) for c in controller.project.canvas.palette[1].color)
        assert (r, g) == (200, 255)
        assert blue.value() == b
        assert len(controller._undoStack) == undoDepth + 1

        # The top-right of the plane is the current hue at full saturation and value.
        plane = window._plane
        corner = QPoint(ColorPlane.SIZE * STANDARD_SCALE - 1, 0)
        QTest.mouseClick(plane, Qt.LeftButton, pos=corner)
        window._debouncer.flush()
        picked = QColor(*(int(c) for c in controller.project.canvas.palette[1].color))
        assert picked.saturationF() == pytest.approx(1, abs=0.01) and picked.valueF() == pytest.approx(1, abs=0.01)
    finally:
        window.close()


def test_palette_grid_is_not_clickable_without_a_tool_controller(appController):
    rail = PaletteRail()
    rail.bindProject(appController.activeController)
    QTest.mouseClick(rail._grid, Qt.LeftButton, pos=rail._grid._rect(1).center())
    assert appController.toolController.paintState.color == 0


def test_palette_grid_fits_more_per_row_when_wider():
    grid = SwatchGrid()
    grid.setColors([((0, 0, 0), "")] * 12)
    grid.resize(grid.minimumWidth(), 10)
    grid.show()
    fiveAcross = grid.height()
    grid.resize(grid.minimumWidth() * 3, 10)
    assert grid.height() < fiveAcross
    grid.close()
