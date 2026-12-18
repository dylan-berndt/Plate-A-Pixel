import numpy as np
import pytest
from PIL import Image

from utils.controllers.appController import AppController
from utils.tools.paintState import PaintState
from utils.tools.paintTools import (
    BrushColorTool, BucketColorTool, EyedropperColorTool,
    BrushLayerTool, BucketLayerTool, EyedropperLayerTool,
)
from utils.tools.strokeTool import cellsBetween as _cellsBetween
from .fixtures import make_pixel_art, BACKGROUND, RED, GREEN, RED_BLOCK, RED_ISLAND


def _colorIndex(canvas, rgb):
    return canvas.palette.indexOf(rgb)


# -- PaintState --------------------------------------------------------------

def test_paint_state_notifies_only_on_a_real_change():
    state = PaintState()
    calls = []
    state.subscribe(lambda: calls.append(1))

    state.setColor(0)  # already 0
    state.setLayer(1)  # already 1
    assert calls == []

    state.setColor(2)
    state.setLayer(3)
    assert calls == [1, 1]


def test_paint_state_layer_never_goes_below_zero():
    state = PaintState(layer=1)
    state.setLayer(-5)
    assert state.layer == 0


def test_paint_state_color_for_clamps_into_a_smaller_palette():
    state = PaintState(color=9)
    assert state.colorFor(range(3)) == 2


# -- _cellsBetween -----------------------------------------------------------

def test_cells_between_includes_both_ends_with_no_gaps():
    cells = _cellsBetween((0, 0), (0, 5))
    assert cells == [(0, c) for c in range(6)]


def test_cells_between_a_diagonal_steps_both_axes():
    assert _cellsBetween((0, 0), (3, 3)) == [(0, 0), (1, 1), (2, 2), (3, 3)]


def test_cells_between_same_cell_is_just_that_cell():
    assert _cellsBetween((2, 2), (2, 2)) == [(2, 2)]


# -- brushes -----------------------------------------------------------------

def test_brush_color_press_paints_the_active_color(controller):
    canvas = controller.project.canvas
    green = _colorIndex(canvas, GREEN)
    state = PaintState(color=green)
    tool = BrushColorTool(state)
    tool.selections["size"] = 1

    tool.onPress(controller.canvasController, (3, 3))

    assert canvas.map[3, 3] == green
    assert (canvas.map == green).sum() == 1 + 2  # the stamp plus the two green cells already there


def test_brush_color_size_paints_a_circle_like_brush_select(controller):
    canvas = controller.project.canvas
    green = _colorIndex(canvas, GREEN)
    tool = BrushColorTool(PaintState(color=green))
    tool.selections["size"] = 2
    before = canvas.map.copy()

    tool.onPress(controller.canvasController, (3, 3))

    painted = canvas.map != before
    expected, top, left = canvas.brushOutlineMask((3, 3), 2)
    # Everything the preview outlines changed (the center cells were
    # background, so every stamped cell flips to green)
    assert painted[top:top + expected.shape[0], left:left + expected.shape[1]][expected].all()
    assert painted.sum() == expected.sum()


def test_brush_color_drag_fills_the_gap_a_fast_stroke_would_skip(controller):
    canvas = controller.project.canvas
    green = _colorIndex(canvas, GREEN)
    tool = BrushColorTool(PaintState(color=green))
    tool.selections["size"] = 1
    tool.onPress(controller.canvasController, (3, 0))

    tool.onDrag(controller.canvasController, (3, 5))  # skipped cells 1..4 in between
    tool.onRelease(controller.canvasController, (3, 5))

    assert all(canvas.map[3, c] == green for c in range(6))


def test_brush_color_drag_in_the_same_cell_does_no_work(controller):
    tool = BrushColorTool(PaintState(color=1))
    tool.onPress(controller.canvasController, (3, 3))
    invalidated = []
    controller.meshInvalidated.connect(lambda: invalidated.append(1))

    tool.onDrag(controller.canvasController, (3, 3))

    assert invalidated == []


def test_brush_color_with_an_out_of_range_color_clamps_instead_of_crashing(controller):
    canvas = controller.project.canvas
    tool = BrushColorTool(PaintState(color=99))
    tool.onPress(controller.canvasController, (3, 3))
    assert canvas.map[3, 3] == len(canvas.palette) - 1


def test_brush_layer_press_sets_the_active_layer(controller):
    canvas = controller.project.canvas
    tool = BrushLayerTool(PaintState(layer=4))
    tool.selections["size"] = 1

    tool.onPress(controller.canvasController, (2, 2))

    assert canvas.layers[2, 2] == 4
    assert (canvas.layers == 4).sum() == 1


def test_brush_layer_zero_erases(controller):
    canvas = controller.project.canvas
    canvas.layers[:] = 3
    tool = BrushLayerTool(PaintState(layer=0))
    tool.selections["size"] = 1

    tool.onPress(controller.canvasController, (2, 2))

    assert canvas.layers[2, 2] == 0
    assert (canvas.layers == 3).sum() == canvas.layers.size - 1


def test_brush_stroke_is_one_gesture_but_each_press_without_one_is_its_own_edit(controller):
    tool = BrushColorTool(PaintState(color=1))
    tool.onPress(controller.canvasController, (3, 3))
    tool.onPress(controller.canvasController, (3, 4))
    assert len(controller._undoStack) == 2


# -- buckets -----------------------------------------------------------------

def test_bucket_color_contiguous_fills_only_the_connected_region(controller):
    canvas = controller.project.canvas
    green = _colorIndex(canvas, GREEN)
    tool = BucketColorTool(PaintState(color=green))
    tool.selections.update(contiguous=True, diagonal=False)

    tool.onPress(controller.canvasController, (0, 0))

    for pos in RED_BLOCK:
        assert canvas.map[pos] == green
    assert canvas.map[RED_ISLAND] == _colorIndex(canvas, RED)  # disconnected, untouched


def test_bucket_color_non_contiguous_fills_every_cell_of_that_color(controller):
    canvas = controller.project.canvas
    green = _colorIndex(canvas, GREEN)
    tool = BucketColorTool(PaintState(color=green))
    tool.selections.update(contiguous=False)

    tool.onPress(controller.canvasController, (0, 0))

    assert canvas.map[RED_ISLAND] == green
    assert not (canvas.map == _colorIndex(canvas, RED)).any()


def test_bucket_color_on_the_layer_canvas_matches_by_height(controller):
    canvas = controller.project.canvas
    green = _colorIndex(canvas, GREEN)
    canvas.layers[:] = 1
    canvas.layers[RED_ISLAND] = 9
    tool = BucketColorTool(PaintState(color=green))
    tool.selections.update(contiguous=False)

    tool.onPress(controller.canvasController, (0, 0), useLayers=True)

    assert canvas.map[RED_ISLAND] == _colorIndex(canvas, RED)  # height 9: not matched
    assert (canvas.map == green).sum() == canvas.map.size - 1


def test_bucket_layer_assigns_a_height_to_a_color_region(controller):
    canvas = controller.project.canvas
    tool = BucketLayerTool(PaintState(layer=5))
    tool.selections.update(contiguous=True, diagonal=False)

    tool.onPress(controller.canvasController, (0, 0))  # color canvas: region = the red block

    for pos in RED_BLOCK:
        assert canvas.layers[pos] == 5
    assert canvas.layers[RED_ISLAND] != 5
    assert (canvas.layers == 5).sum() == len(RED_BLOCK)


def test_bucket_layer_on_the_layer_canvas_refills_a_height_region(controller):
    canvas = controller.project.canvas
    canvas.layers[:] = 2
    canvas.layers[0, :] = 7
    tool = BucketLayerTool(PaintState(layer=1))
    tool.selections.update(contiguous=True, diagonal=False)

    tool.onPress(controller.canvasController, (3, 3), useLayers=True)

    assert (canvas.layers[1:] == 1).all()
    assert (canvas.layers[0] == 7).all()


# -- eyedroppers -------------------------------------------------------------

def test_eyedropper_color_loads_the_color_under_the_pointer(controller):
    canvas = controller.project.canvas
    state = PaintState(color=0)
    EyedropperColorTool(state).onPress(controller.canvasController, (0, 0))
    assert state.color == _colorIndex(canvas, RED)


def test_eyedropper_layer_loads_the_height_under_the_pointer(controller):
    controller.project.canvas.layers[2, 2] = 6
    state = PaintState(layer=1)
    EyedropperLayerTool(state).onPress(controller.canvasController, (2, 2))
    assert state.layer == 6


def test_eyedropper_layer_loads_empty_as_zero(controller):
    assert controller.project.canvas.layers[0, 0] == -1
    state = PaintState(layer=4)
    EyedropperLayerTool(state).onPress(controller.canvasController, (0, 0))
    assert state.layer == 0


def test_eyedropper_drag_keeps_sampling(controller):
    canvas = controller.project.canvas
    state = PaintState()
    tool = EyedropperColorTool(state)
    tool.onPress(controller.canvasController, (0, 0))
    tool.onDrag(controller.canvasController, (3, 3))
    assert state.color == _colorIndex(canvas, BACKGROUND)


# -- through ToolController ----------------------------------------------------

@pytest.fixture
def app(tmp_path):
    path = tmp_path / "sprite.png"
    Image.fromarray(make_pixel_art()).save(path)
    app = AppController()
    app.newProjectFromImage(str(path))
    return app


def test_tool_controller_registers_every_paint_tool(app):
    names = {tool.name for tool in app.toolController.registry.tools}
    assert names == {
        "wand", "brushSelect",
        "brushColor", "bucketColor", "eyedropperColor",
        "brushLayer", "bucketLayer", "eyedropperLayer",
    }


def test_paint_tools_share_the_one_paint_state(app):
    state = app.toolController.paintState
    for tool in app.toolController.registry.tools:
        if tool.paintInputs:
            assert tool.paintState is state


def test_paint_state_changes_surface_as_a_controller_signal(app):
    calls = []
    app.toolController.paintStateChanged.connect(lambda: calls.append(1))
    app.toolController.paintState.setLayer(8)
    assert calls == [1]


def test_eyedropper_press_neither_dirties_the_project_nor_costs_an_undo_step(app):
    project = app.activeController
    app.toolController.setActiveTool("eyedropperColor")

    app.toolController.press((0, 0))
    app.toolController.release((0, 0))

    assert not project.isDirty
    assert not project.canUndo
    assert app.toolController.paintState.color == project.project.canvas.palette.indexOf(RED)


def test_eyedropper_then_brush_paints_the_picked_color(app):
    controller = app.activeController
    canvas = controller.project.canvas
    app.toolController.setActiveTool("eyedropperColor")
    app.toolController.press((0, 0))
    app.toolController.release((0, 0))
    app.toolController.setActiveTool("brushColor")

    app.toolController.press((3, 3))
    app.toolController.release((3, 3))

    assert canvas.map[3, 3] == canvas.palette.indexOf(RED)


def test_a_whole_paint_stroke_undoes_as_one_step_and_restores_the_color_map(app):
    controller = app.activeController
    canvas = controller.project.canvas
    before = canvas.map.copy()
    app.toolController.paintState.setColor(canvas.palette.indexOf(GREEN))
    app.toolController.setActiveTool("brushColor")

    app.toolController.press((3, 0))
    for col in range(1, 6):
        app.toolController.drag((3, col))
    app.toolController.release((3, 5))

    assert not np.array_equal(canvas.map, before)
    assert len(controller._undoStack) == 1

    controller.undo()

    assert np.array_equal(canvas.map, before)


def test_paint_edits_invalidate_the_mesh(app):
    controller = app.activeController
    invalidated = []
    controller.meshInvalidated.connect(lambda: invalidated.append(1))
    app.toolController.setActiveTool("bucketLayer")

    app.toolController.press((0, 0), useLayers=True)
    app.toolController.release((0, 0), useLayers=True)

    assert invalidated


# -- secondary (right-click) color ---------------------------------------------

def test_paint_state_secondary_color_notifies_and_clamps():
    state = PaintState(color=0, secondaryColor=1)
    calls = []
    state.subscribe(lambda: calls.append(1))

    state.setSecondaryColor(1)  # unchanged
    assert calls == []
    state.setSecondaryColor(2)
    assert calls == [1] and state.secondaryColor == 2
    assert state.colorFor(range(3), secondary=True) == 2
    assert state.colorFor(range(2), secondary=True) == 1  # clamped
    assert state.colorFor(range(3)) == 0  # primary untouched


def test_only_the_color_tools_support_a_secondary_gesture(app):
    support = {t.name: t.supportsSecondary for t in app.toolController.registry.tools}
    assert support == {
        "wand": False, "brushSelect": False,
        "brushColor": True, "bucketColor": True, "eyedropperColor": True,
        "brushLayer": False, "bucketLayer": False, "eyedropperLayer": False,
    }


def test_brush_color_secondary_paints_the_secondary_color(controller):
    canvas = controller.project.canvas
    green, red = canvas.palette.indexOf(GREEN), canvas.palette.indexOf(RED)
    tool = BrushColorTool(PaintState(color=green, secondaryColor=red))
    tool.selections["size"] = 1

    tool.onPress(controller.canvasController, (3, 3), secondary=True)
    tool.onDrag(controller.canvasController, (3, 5), secondary=True)
    tool.onPress(controller.canvasController, (4, 3))  # primary

    assert all(canvas.map[3, c] == red for c in (3, 4, 5))
    assert canvas.map[4, 3] == green


def test_bucket_color_secondary_fills_the_secondary_color(controller):
    canvas = controller.project.canvas
    green, red = canvas.palette.indexOf(GREEN), canvas.palette.indexOf(RED)
    tool = BucketColorTool(PaintState(color=green, secondaryColor=red))
    tool.selections.update(contiguous=True, diagonal=False)

    tool.onPress(controller.canvasController, (3, 3), secondary=True)  # the background

    assert canvas.map[3, 3] == red


def test_eyedropper_color_secondary_sets_only_the_secondary(controller):
    canvas = controller.project.canvas
    state = PaintState(color=0, secondaryColor=0)
    EyedropperColorTool(state).onPress(controller.canvasController, (0, 0), secondary=True)
    assert state.secondaryColor == canvas.palette.indexOf(RED)
    assert state.color == 0


def test_secondary_press_on_a_tool_without_it_starts_nothing(app):
    app.toolController.setActiveTool("brushLayer")
    controller = app.activeController

    started = app.toolController.press((3, 3), secondary=True)

    assert started is False
    assert not controller.canUndo
    assert not controller.isDirty
    assert not (controller.project.canvas.layers == app.toolController.paintState.layer).any()


def test_secondary_press_on_a_color_tool_paints_the_secondary(app):
    canvas = app.activeController.project.canvas
    tc = app.toolController
    tc.paintState.setColor(canvas.palette.indexOf(GREEN))
    tc.paintState.setSecondaryColor(canvas.palette.indexOf(RED))
    tc.setActiveTool("brushColor")

    assert tc.press((3, 3), secondary=True) is True
    tc.drag((3, 4), secondary=True)
    tc.release((3, 4), secondary=True)

    assert canvas.map[3, 3] == canvas.palette.indexOf(RED)
    assert canvas.map[3, 4] == canvas.palette.indexOf(RED)
    assert len(app.activeController._undoStack) == 1


def test_swap_colors_exchanges_primary_and_secondary():
    state = PaintState(color=2, secondaryColor=5)
    seen = []
    state.subscribe(lambda: seen.append(True))
    state.swapColors()
    assert (state.color, state.secondaryColor) == (5, 2)
    assert seen == [True]
    state.setSecondaryColor(5)
    seen.clear()
    state.swapColors()  # same on both sides: nothing to announce
    assert seen == []


# -- layer brush raise / lower -------------------------------------------------

def _layerBrush(mode, size=1):
    tool = BrushLayerTool(PaintState(layer=9))
    tool.selections.update(mode=mode, size=size)
    return tool


def test_layer_brush_defaults_to_draw_and_offers_raise_and_lower():
    tool = BrushLayerTool(PaintState())
    assert tool.selections["mode"] == "draw"
    assert set(tool.options["mode"].options.values()) == {"draw", "raise", "lower"}


def test_layer_brush_raise_moves_each_brushed_cell_up_by_one(controller):
    canvas = controller.project.canvas
    canvas.layers[3, :] = [1, 2, 3, 4, 5, 6]
    tool = _layerBrush("raise")

    tool.onPress(controller.canvasController, (3, 0))
    tool.onDrag(controller.canvasController, (3, 5))
    tool.onRelease(controller.canvasController, (3, 5))

    assert list(canvas.layers[3]) == [2, 3, 4, 5, 6, 7]
    assert (canvas.layers[:3] == -1).all() and (canvas.layers[4:] == -1).all()


def test_layer_brush_raise_counts_once_per_stroke_however_often_it_passes(controller):
    canvas = controller.project.canvas
    canvas.layers[:] = 2
    tool = _layerBrush("raise", size=2)

    tool.onPress(controller.canvasController, (3, 3))
    for pos in [(3, 4), (3, 3), (3, 2), (3, 3), (3, 3)]:
        tool.onDrag(controller.canvasController, pos)
    tool.onRelease(controller.canvasController, (3, 3))

    assert set(np.unique(canvas.layers)) == {2, 3}

    # A new stroke raises again.
    tool.onPress(controller.canvasController, (3, 3))
    tool.onRelease(controller.canvasController, (3, 3))
    assert canvas.layers[3, 3] == 4


def test_layer_brush_raise_on_an_empty_cell_places_layer_one(controller):
    canvas = controller.project.canvas
    assert canvas.layers[3, 3] == -1
    tool = _layerBrush("raise")
    tool.onPress(controller.canvasController, (3, 3))
    tool.onRelease(controller.canvasController, (3, 3))
    assert canvas.layers[3, 3] == 1


def test_layer_brush_lower_empties_a_one_and_leaves_empty_cells_alone(controller):
    canvas = controller.project.canvas
    canvas.layers[3, 1] = 1
    canvas.layers[3, 2] = 4
    tool = _layerBrush("lower")

    tool.onPress(controller.canvasController, (3, 0))
    tool.onDrag(controller.canvasController, (3, 2))
    tool.onRelease(controller.canvasController, (3, 2))

    assert canvas.layers[3, 0] == -1  # was empty, untouched
    assert canvas.layers[3, 1] == 0  # 1 lowered to empty
    assert canvas.layers[3, 2] == 3


def test_layer_brush_raise_stroke_undoes_as_one_step(app):
    controller = app.activeController
    canvas = controller.project.canvas
    canvas.layers[:] = 1
    tc = app.toolController
    tc.setActiveTool("brushLayer")
    tc.registry.activeTool.selections.update(mode="raise", size=1)

    tc.press((3, 0), useLayers=True)
    tc.drag((3, 5), useLayers=True)
    tc.release((3, 5), useLayers=True)
    assert (canvas.layers[3] == 2).all()

    controller.undo()
    assert (canvas.layers == 1).all()


# -- paint edits stay inside the selection -------------------------------------

def _selectColumns(canvas, cols):
    canvas.deselectAll()
    canvas.selection[:, cols] = True


def test_brush_color_paints_only_selected_cells(controller):
    canvas = controller.project.canvas
    green = _colorIndex(canvas, GREEN)
    before = canvas.map.copy()
    _selectColumns(canvas, slice(0, 3))
    tool = BrushColorTool(PaintState(color=green))
    tool.selections["size"] = 1

    tool.onPress(controller.canvasController, (3, 0))
    tool.onDrag(controller.canvasController, (3, 5))

    assert all(canvas.map[3, c] == green for c in range(3))
    assert np.array_equal(canvas.map[:, 3:], before[:, 3:])


def test_brush_layer_draw_raise_and_lower_paint_only_selected_cells(controller):
    canvas = controller.project.canvas
    _selectColumns(canvas, slice(0, 3))
    for mode, expected in [("draw", 9), ("raise", 10), ("lower", 9)]:
        tool = _layerBrush(mode)
        tool.onPress(controller.canvasController, (3, 0))
        tool.onDrag(controller.canvasController, (3, 5))
        tool.onRelease(controller.canvasController, (3, 5))
        assert (canvas.layers[3, :3] == expected).all(), mode
        assert (canvas.layers[:, 3:] == -1).all(), mode


def test_bucket_color_fills_only_the_selected_part_of_the_region(controller):
    canvas = controller.project.canvas
    green = _colorIndex(canvas, GREEN)
    before = canvas.map.copy()
    _selectColumns(canvas, slice(0, 3))
    tool = BucketColorTool(PaintState(color=green))
    tool.selections.update(contiguous=True, diagonal=False)

    tool.onPress(controller.canvasController, (4, 0))  # background, inside the selection

    background = before == _colorIndex(canvas, BACKGROUND)
    assert (canvas.map[:, :3][background[:, :3]] == green).all()
    assert np.array_equal(canvas.map[:, 3:], before[:, 3:])


def test_contiguous_bucket_does_not_spread_through_unselected_cells(controller):
    canvas = controller.project.canvas
    canvas.deselectAll()
    canvas.selection[:, 0] = True
    canvas.selection[:, 2] = True  # column 1 between them is not selected
    tool = BucketLayerTool(PaintState(layer=5))
    tool.selections.update(contiguous=True, diagonal=True)

    tool.onPress(controller.canvasController, (3, 0), useLayers=True)  # every cell is -1

    assert (canvas.layers[:, 0] == 5).all()
    assert (canvas.layers[:, 1:] == -1).all()


def test_contiguous_bucket_started_outside_the_selection_fills_nothing(controller):
    canvas = controller.project.canvas
    _selectColumns(canvas, slice(0, 3))
    tool = BucketLayerTool(PaintState(layer=5))
    tool.selections.update(contiguous=True, diagonal=False)

    tool.onPress(controller.canvasController, (3, 4), useLayers=True)

    assert (canvas.layers == -1).all()


def test_bucket_layer_fills_only_selected_cells(controller):
    canvas = controller.project.canvas
    _selectColumns(canvas, slice(0, 1))
    tool = BucketLayerTool(PaintState(layer=5))
    tool.selections.update(contiguous=False, diagonal=False)

    tool.onPress(controller.canvasController, (3, 3), useLayers=True)  # every cell is -1

    assert (canvas.layers[:, 0] == 5).all()
    assert (canvas.layers[:, 1:] == -1).all()


def test_paint_tools_with_nothing_selected_paint_anywhere(controller):
    canvas = controller.project.canvas
    assert not canvas.selection.any()
    tool = BucketLayerTool(PaintState(layer=5))
    tool.selections.update(contiguous=False, diagonal=False)
    tool.onPress(controller.canvasController, (3, 3), useLayers=True)
    assert (canvas.layers == 5).all()


# -- eyedropper left / right through the controller ----------------------------

def test_eyedropper_left_sets_primary_and_right_sets_secondary(app):
    canvas = app.activeController.project.canvas
    tc = app.toolController
    tc.paintState.setColor(canvas.palette.indexOf(GREEN))
    tc.paintState.setSecondaryColor(canvas.palette.indexOf(GREEN))
    tc.setActiveTool("eyedropperColor")

    # Right click first: its release used to raise, leaving the gesture
    # stuck open so every later left click was ignored.
    assert tc.press((0, 0), secondary=True)
    tc.release((0, 0), secondary=True)
    assert tc.paintState.secondaryColor == canvas.palette.indexOf(RED)
    assert tc.paintState.color == canvas.palette.indexOf(GREEN)

    assert tc.press((3, 3))
    tc.release((3, 3))
    assert tc.paintState.color == canvas.palette.indexOf(BACKGROUND)
    assert tc.paintState.secondaryColor == canvas.palette.indexOf(RED)