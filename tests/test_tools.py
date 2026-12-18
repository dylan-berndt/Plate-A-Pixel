import pytest

from utils.tools.tool import Tool, FunctionalTool, ToolRegistry
from utils.tools.wandTool import WandTool
from utils.tools.brushSelectTool import BrushSelectTool
from .fixtures import RED_BLOCK, RED_ISLAND, GREEN_DIAGONAL_PAIR


def test_functional_tool_onpress_is_unimplemented_by_default():
    tool = FunctionalTool("bare", {}, {})
    with pytest.raises(NotImplementedError):
        tool.onPress(controller=None, pos=(0, 0))


def test_functional_tool_ondrag_and_onrelease_default_to_no_ops():
    tool = FunctionalTool("bare", {}, {})
    assert tool.onDrag(controller=None, pos=(0, 0)) is None
    assert tool.onRelease(controller=None, pos=(0, 0)) is None


def test_wand_tool_is_a_tool_with_its_own_default_selections():
    tool = WandTool()
    assert isinstance(tool, Tool)
    assert tool.name == "wand"
    assert tool.selections == {"mode": "replace", "contiguous": False, "diagonal": True}


def test_wand_tool_press_non_contiguous_selects_every_matching_color(controller):
    tool = WandTool()
    tool.selections["contiguous"] = False

    tool.onPress(controller.canvasController, (0, 0))

    canvas = controller.project.canvas
    for pos in RED_BLOCK:
        assert canvas.selection[pos]
    assert canvas.selection[RED_ISLAND]  # non-contiguous grabs the disconnected red pixel too


def test_wand_tool_press_contiguous_stops_at_the_color_boundary(controller):
    tool = WandTool()
    tool.selections["contiguous"] = True

    tool.onPress(controller.canvasController, (0, 0))

    canvas = controller.project.canvas
    for pos in RED_BLOCK:
        assert canvas.selection[pos]
    assert not canvas.selection[RED_ISLAND]


def test_wand_tool_press_with_use_layers_selects_by_height_not_color(controller):
    # RED_BLOCK and RED_ISLAND share a color but, here, not a height;
    # useLayers=True must group purely by canvas.layers.
    tool = WandTool()
    tool.selections["contiguous"] = False
    canvas = controller.project.canvas
    canvas.layers[:] = 1
    canvas.layers[RED_ISLAND] = 9

    tool.onPress(controller.canvasController, (0, 0), useLayers=True)

    for pos in RED_BLOCK:
        assert canvas.selection[pos]
    assert not canvas.selection[RED_ISLAND]
    assert canvas.selection[5, 0]  # different color, same height - included


def test_wand_tool_press_respects_diagonal_option(controller):
    tool = WandTool()
    tool.selections["contiguous"] = True
    tool.selections["diagonal"] = False

    tool.onPress(controller.canvasController, GREEN_DIAGONAL_PAIR[0])

    canvas = controller.project.canvas
    assert canvas.selection[GREEN_DIAGONAL_PAIR[0]]
    assert not canvas.selection[GREEN_DIAGONAL_PAIR[1]]


def test_brush_select_tool_press_stamps_a_selection_around_the_position(controller):
    tool = BrushSelectTool()
    tool.selections["size"] = 2  # size=1 is just the one cell now - see Canvas._circleMask

    tool.onPress(controller.canvasController, (0, 0))

    canvas = controller.project.canvas
    assert canvas.selection[0, 0]
    assert canvas.selection[0, 1]
    assert canvas.selection[1, 0]
    assert canvas.selection[1, 1]
    assert canvas.selection.sum() == 4


DIAGONAL = [(i, i) for i in range(6)]


def test_brush_select_tool_drag_adds_a_gapless_stroke(controller):
    tool = BrushSelectTool()
    tool.selections["size"] = 1  # smallest real brush - just the one cell
    tool.selections["mode"] = "add"

    tool.onPress(controller.canvasController, (0, 0))
    tool.onDrag(controller.canvasController, (5, 5))  # one fast jump: (1, 1)..(4, 4) skipped by the mouse

    canvas = controller.project.canvas
    assert all(canvas.selection[cell] for cell in DIAGONAL)
    assert canvas.selection.sum() == len(DIAGONAL)


def test_brush_select_tool_drag_after_a_replace_press_still_builds_up_the_stroke(controller):
    tool = BrushSelectTool()
    tool.selections["size"] = 1  # smallest real brush - just the one cell
    tool.selections["mode"] = "replace"
    controller.project.canvas.selection[5, 0] = True  # selected before the stroke

    tool.onPress(controller.canvasController, (0, 0))
    tool.onDrag(controller.canvasController, (5, 5))

    # The press replaces the old selection; a naive "replace" on every
    # stamp would leave only (5, 5) selected.
    canvas = controller.project.canvas
    assert not canvas.selection[5, 0]
    assert all(canvas.selection[cell] for cell in DIAGONAL)
    assert canvas.selection.sum() == len(DIAGONAL)


def test_brush_select_tool_subtract_stroke_is_gapless_too(controller):
    canvas = controller.project.canvas
    canvas.selectAll()
    tool = BrushSelectTool()
    tool.selections.update(size=1, mode="subtract")

    tool.onPress(controller.canvasController, (0, 0))
    tool.onDrag(controller.canvasController, (5, 5))

    assert not any(canvas.selection[cell] for cell in DIAGONAL)
    assert canvas.selection.sum() == 36 - len(DIAGONAL)


def test_tool_registry_defaults_to_the_first_tool():
    registry = ToolRegistry([WandTool()])
    assert registry.activeTool.name == "wand"


def test_tool_registry_set_active_tool_switches_by_name():
    wand = WandTool()
    registry = ToolRegistry([wand])

    registry.setActiveTool("wand")

    assert registry.activeTool is wand


def test_tool_registry_set_active_tool_rejects_an_unknown_name():
    registry = ToolRegistry([WandTool()])
    with pytest.raises(ValueError):
        registry.setActiveTool("nonexistent")


def test_empty_tool_registry_has_no_active_tool():
    registry = ToolRegistry([])
    assert registry.activeTool is None
