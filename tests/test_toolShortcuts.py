"""Each paint brush and bucket works only on its own pane (the
eyedroppers on both), and the keyboard commands that step brush size,
color/layer and undo/redo."""

import pytest
from PIL import Image

from utils.controllers.appController import AppController
from utils.controllers.keymapController import KeymapController
from utils.data.canvas import NOTHING
from utils.data.preferences import Preferences, COMMANDS
from .fixtures import make_pixel_art, RED, GREEN


@pytest.fixture
def app(tmp_path):
    path = tmp_path / "sprite.png"
    Image.fromarray(make_pixel_art()).save(path)
    appController = AppController()
    appController.newProjectFromImage(str(path))
    # An isolated preferences file - never the user's real keybinds.
    appController.keymapController = KeymapController(
        appController, preferences=Preferences(path=str(tmp_path / "preferences.json")),
    )
    return appController


def _trigger(app, commandId):
    app.keymapController.actions[commandId].trigger()


# -- each tool on its own pane -------------------------------------------------

@pytest.mark.parametrize("name, ownPane", [
    ("brushColor", False), ("bucketColor", False),
    ("brushLayer", True), ("bucketLayer", True),
])
def test_paint_tools_start_only_on_their_own_pane(app, name, ownPane):
    tc = app.toolController
    tc.setActiveTool(name)
    controller = app.activeController
    canvas = controller.project.canvas
    before = (canvas.map.copy(), canvas.layers.copy(), tc.paintState.color, tc.paintState.layer)

    assert tc.press((3, 3), useLayers=not ownPane) is False
    tc.drag((3, 4), useLayers=not ownPane)
    tc.release((3, 4), useLayers=not ownPane)

    assert (canvas.map == before[0]).all() and (canvas.layers == before[1]).all()
    assert (tc.paintState.color, tc.paintState.layer) == before[2:]
    assert not controller.canUndo

    assert tc.press((3, 3), useLayers=ownPane) is True
    tc.release((3, 3), useLayers=ownPane)


@pytest.mark.parametrize("useLayers", [False, True])
def test_eyedroppers_sample_their_own_property_on_either_pane(app, useLayers):
    tc = app.toolController
    canvas = app.activeController.project.canvas
    canvas.layers[0, 0] = 6  # a red pixel at height 6
    tc.paintState.setColor(canvas.palette.indexOf(GREEN))
    tc.paintState.setLayer(1)

    tc.setActiveTool("eyedropperLayer")
    assert tc.press((0, 0), useLayers=useLayers) is True
    tc.release((0, 0), useLayers=useLayers)
    assert tc.paintState.layer == 6
    assert tc.paintState.color == canvas.palette.indexOf(GREEN)

    tc.setActiveTool("eyedropperColor")
    assert tc.press((0, 0), useLayers=useLayers) is True
    tc.release((0, 0), useLayers=useLayers)
    assert tc.paintState.color == canvas.palette.indexOf(RED)
    assert tc.paintState.layer == 6


@pytest.mark.parametrize("name", ["wand", "brushSelect"])
def test_selection_tools_work_on_both_panes(app, name):
    tc = app.toolController
    tc.setActiveTool(name)
    for useLayers in (False, True):
        assert tc.press((3, 3), useLayers=useLayers) is True
        tc.release((3, 3), useLayers=useLayers)


# -- brush size ----------------------------------------------------------------

def test_brush_size_commands_step_the_active_brush_and_announce_it(app):
    tc = app.toolController
    tc.setActiveTool("brushColor")
    tool = tc.registry.activeTool
    tool.selections["size"] = 5
    seen = []
    tc.toolOptionsChanged.connect(seen.append)

    _trigger(app, "brushSizeUp")
    assert tool.selections["size"] == 6
    _trigger(app, "brushSizeDown")
    _trigger(app, "brushSizeDown")
    assert tool.selections["size"] == 4
    assert seen == [tool, tool, tool]


def test_brush_size_stops_at_the_sliders_bounds(app):
    tc = app.toolController
    tc.setActiveTool("brushLayer")
    tool = tc.registry.activeTool
    tool.selections["size"] = 1
    seen = []
    tc.toolOptionsChanged.connect(seen.append)

    _trigger(app, "brushSizeDown")
    assert tool.selections["size"] == 1
    tool.selections["size"] = 64
    _trigger(app, "brushSizeUp")
    assert tool.selections["size"] == 64
    assert seen == []  # nothing changed, nothing announced


def test_brush_size_does_nothing_for_a_tool_without_a_size(app):
    tc = app.toolController
    tc.setActiveTool("bucketColor")
    before = dict(tc.registry.activeTool.selections)
    _trigger(app, "brushSizeUp")
    assert tc.registry.activeTool.selections == before


def test_options_bar_shows_a_size_changed_by_shortcut(app):
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    from utils.ui.elements import NumberField, Slider
    from utils.ui.toolOptionsBar import ToolOptionsBar
    tc = app.toolController
    tc.setActiveTool("brushSelect")
    bar = ToolOptionsBar(app, tc)

    _trigger(app, "brushSizeUp")
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    size = tc.registry.activeTool.selections["size"]
    assert bar.findChild(Slider).value() == size
    assert bar.findChild(NumberField).text() == str(size)


# -- color / layer -------------------------------------------------------------

def test_next_and_previous_step_the_primary_color_in_palette_order(app):
    tc = app.toolController
    palette = app.activeController.project.canvas.palette
    tc.setActiveTool("brushColor")
    tc.paintState.setColor(0)
    tc.paintState.setSecondaryColor(2)

    _trigger(app, "nextPaint")
    assert tc.paintState.color == 1
    for _ in range(len(palette) + 2):
        _trigger(app, "nextPaint")
    assert tc.paintState.color == len(palette) - 1  # stops at the end
    for _ in range(len(palette) + 2):
        _trigger(app, "previousPaint")
    assert tc.paintState.color == NOTHING  # "nothing" comes first, as on the grid
    _trigger(app, "nextPaint")
    assert tc.paintState.color == 0
    assert tc.paintState.secondaryColor == 2  # untouched


def test_next_and_previous_step_the_layer_for_a_layer_tool(app):
    tc = app.toolController
    tc.setActiveTool("bucketLayer")
    tc.paintState.setLayer(1)
    color = tc.paintState.color

    _trigger(app, "nextPaint")
    _trigger(app, "nextPaint")
    assert tc.paintState.layer == 3
    for _ in range(5):
        _trigger(app, "previousPaint")
    assert tc.paintState.layer == 0  # "empty" is as low as it goes
    assert tc.paintState.color == color


def test_next_and_previous_do_nothing_for_a_selection_tool(app):
    tc = app.toolController
    tc.setActiveTool("wand")
    state = (tc.paintState.color, tc.paintState.layer)
    _trigger(app, "nextPaint")
    assert (tc.paintState.color, tc.paintState.layer) == state


# -- undo / redo -----------------------------------------------------------------

def test_undo_and_redo_are_bindable_commands(app):
    canvas = app.activeController.project.canvas
    tc = app.toolController
    tc.paintState.setColor(canvas.palette.indexOf(GREEN))
    tc.setActiveTool("brushColor")
    before = canvas.map.copy()
    tc.press((3, 3))
    tc.release((3, 3))
    painted = canvas.map.copy()

    _trigger(app, "undo")
    assert (canvas.map == before).all()
    _trigger(app, "redo")
    assert (canvas.map == painted).all()


def test_every_new_command_is_listed_with_its_default():
    defaults = {command.id: command.default for command in COMMANDS}
    assert defaults["undo"] == "Ctrl+Z" and defaults["redo"] == "Ctrl+Y"
    assert defaults["brushSizeUp"] == "=" and defaults["brushSizeDown"] == "-"
    assert defaults["nextPaint"] == "]" and defaults["previousPaint"] == "["


def test_the_main_window_holds_the_tool_shortcuts(app):
    from utils.ui.appWindow import AppWindow
    window = AppWindow(app)
    for commandId in KeymapController.TOOL_COMMANDS:
        assert app.keymapController.actions[commandId] in window.actions()


# -- view and tool shortcuts ---------------------------------------------------------------

@pytest.mark.parametrize("view, expected", [
    ("Canvas", ("brushColor", "bucketColor", "eyedropperColor")),
    ("Layer", ("brushLayer", "bucketLayer", "eyedropperLayer")),
    ("Mesh", ("brushColor", "bucketColor", "eyedropperColor")),
])
def test_brush_bucket_eyedropper_keys_pick_the_tool_for_the_view(app, view, expected):
    tc = app.toolController
    tc.view = view
    picked = []
    for command in ("toolBrush", "toolBucket", "toolEyedropper"):
        _trigger(app, command)
        picked.append(tc.registry.activeTool.name)
    assert tuple(picked) == expected


def test_selection_keys_pick_the_selection_tools_on_any_view(app):
    tc = app.toolController
    for view in ("Canvas", "Layer"):
        tc.view = view
        _trigger(app, "toolSelectBrush")
        assert tc.registry.activeTool.name == "brushSelect"
        _trigger(app, "toolSelectBucket")
        assert tc.registry.activeTool.name == "wand"


def test_changing_view_carries_a_paint_tool_to_its_counterpart(app):
    tc = app.toolController
    tc.setActiveTool("bucketColor")
    tc.setView("Layer")
    assert tc.registry.activeTool.name == "bucketLayer"
    tc.setView("Mesh")
    assert tc.registry.activeTool.name == "bucketLayer"  # Mesh leaves it be
    tc.setView("Canvas")
    assert tc.registry.activeTool.name == "bucketColor"
    tc.setActiveTool("wand")
    tc.setView("Layer")
    assert tc.registry.activeTool.name == "wand"  # works on both: stays


def test_view_keys_switch_the_windows_view_and_its_tabs(app):
    from utils.ui.appWindow import AppWindow
    window = AppWindow(app)
    window._appController.keymapController = app.keymapController
    for command, view, index in (("viewLayer", "Layer", 1), ("viewMesh", "Mesh", 2), ("viewCanvas", "Canvas", 0)):
        _trigger(app, command)
        assert window._centerStack.currentIndex() == index
        assert window._viewModeTabs._active == view
        assert app.toolController.view == view


def test_clicking_a_view_tab_tells_the_tools_too(app):
    from utils.ui.appWindow import AppWindow
    window = AppWindow(app)
    app.toolController.setActiveTool("brushColor")
    window._viewModeTabs._select("Layer")
    assert app.toolController.view == "Layer"
    assert app.toolController.registry.activeTool.name == "brushLayer"


def test_view_and_tool_keys_default_to_zxc_and_bgisw():
    defaults = {command.id: command.default for command in COMMANDS}
    assert [defaults[k] for k in ("viewCanvas", "viewLayer", "viewMesh")] == ["Z", "X", "C"]
    assert [defaults[k] for k in ("toolBrush", "toolBucket", "toolEyedropper", "toolSelectBrush",
                                  "toolSelectBucket")] == ["B", "G", "I", "S", "W"]
    assert len({c.default for c in COMMANDS if c.default}) == len([c for c in COMMANDS if c.default])  # no clashes