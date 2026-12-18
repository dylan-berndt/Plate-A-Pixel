"""NOTHING, the color map's "no color": a pixel that isn't there, which
never has a layer (see Canvas.NOTHING)."""

import numpy as np

from utils.data.canvas import Canvas, NOTHING
from utils.data.mesh import computeMeshData
from utils.data.project import Project
from utils.tools.paintState import PaintState
from utils.tools.paintTools import BrushColorTool, BucketColorTool, EyedropperColorTool
from .fixtures import make_pixel_art


def _canvas():
    canvas = Canvas(make_pixel_art())
    canvas.layers[:] = 2
    return canvas


# -- painting it ---------------------------------------------------------------------

def test_brushing_nothing_empties_color_and_layer():
    canvas = _canvas()
    canvas.brushPaintColor((3, 3), 1, NOTHING)
    assert canvas.map[3, 3] == NOTHING and canvas.layers[3, 3] == -1
    assert canvas.layers[3, 4] == 2  # only the stamp


def test_bucketing_nothing_empties_a_whole_region():
    canvas = _canvas()
    region = canvas.regionMask((0, 0))
    canvas.bucketPaintColor((0, 0), NOTHING)
    assert (canvas.map[region] == NOTHING).all() and (canvas.layers[region] == -1).all()
    assert (canvas.layers[~region] == 2).all()


def test_painting_a_color_back_onto_nothing_makes_a_pixel_with_no_height_yet():
    canvas = _canvas()
    canvas.brushPaintColor((3, 3), 1, NOTHING)
    canvas.brushPaintColor((3, 3), 1, 0)
    assert canvas.map[3, 3] == 0 and canvas.layers[3, 3] == -1


def test_the_paint_tools_paint_nothing_through_the_paint_state(controller):
    canvas = controller.project.canvas
    canvas.layers[:] = 2
    BrushColorTool(PaintState(color=NOTHING)).onPress(controller.canvasController, (3, 3))
    assert canvas.map[3, 3] == NOTHING and canvas.layers[3, 3] == -1
    BucketColorTool(PaintState(color=NOTHING)).onPress(controller.canvasController, (0, 0))
    assert canvas.map[0, 0] == NOTHING


def test_the_eyedropper_picks_up_nothing(controller):
    controller.project.canvas.map[2, 2] = NOTHING
    state = PaintState(color=0)
    EyedropperColorTool(state).onPress(controller.canvasController, (2, 2))
    assert state.color == NOTHING


def test_paint_state_holds_nothing_through_any_palette():
    state = PaintState()
    state.setColor(NOTHING)
    state.setSecondaryColor(-7)  # below NOTHING clamps to it
    assert state.colorFor(range(3)) == NOTHING
    assert state.colorFor(range(3), secondary=True) == NOTHING


# -- layers never land on it -----------------------------------------------------------

def test_layer_edits_skip_nothing_pixels():
    canvas = _canvas()
    canvas.map[3, :] = NOTHING
    canvas.layers[3, :] = -1

    canvas.brushPaintLayer((3, 3), 3, 7)
    assert (canvas.layers[3] == -1).all() and canvas.layers[2, 3] == 7

    canvas.bucketPaintLayer((0, 0), 9, contiguous=False, source=canvas.layers)
    assert (canvas.layers[3] == -1).all()

    shifted = np.zeros(canvas.layers.shape, bool)
    canvas.brushShiftLayer((3, 0), 2, 1, shifted)
    assert (canvas.layers[3] == -1).all()

    canvas.selectAll()
    canvas.transformSelection(1)
    assert (canvas.layers[3] == -1).all()


def test_a_loaded_canvas_never_has_a_layer_on_nothing():
    reference = _canvas()
    colorMap = reference.map.copy()
    colorMap[0, 0] = NOTHING
    canvas = Canvas(reference.image, scale=reference.scale, palette=reference.palette,
                    layers=np.full(colorMap.shape, 4, np.int32), colorMap=colorMap)
    assert canvas.layers[0, 0] == -1 and canvas.layers[0, 1] == 4


# -- drawing, saving, meshing ------------------------------------------------------------

def test_nothing_renders_transparent():
    canvas = _canvas()
    canvas.map[1, 1] = NOTHING
    rgba = canvas.renderImage()
    assert rgba[1, 1, 3] == 0
    assert (rgba[..., 3].sum() == 255 * (canvas.map.size - 1))


def test_nothing_survives_a_save_and_reload(tmp_path):
    canvas = _canvas()
    canvas.bucketPaintColor((0, 0), NOTHING)
    path = str(tmp_path / "holes.pap")
    Project(canvas, name="holes").save(path)
    loaded = Project.load(path).canvas
    assert np.array_equal(loaded.map, canvas.map)
    assert np.array_equal(loaded.layers, canvas.layers)


def test_a_nothing_pixel_builds_no_geometry():
    canvas = _canvas()
    full = computeMeshData(canvas.map.copy(), canvas.layers.copy(), len(canvas.palette),
                           False, True, 0, 0.1, 0.1, 0.1)
    canvas.brushPaintColor((3, 3), 1, NOTHING)
    holed = computeMeshData(canvas.map.copy(), canvas.layers.copy(), len(canvas.palette),
                            False, True, 0, 0.1, 0.1, 0.1)
    # The pixel becomes base material, as an empty layer always did: same
    # as clearing just its layer.
    canvas.map[3, 3] = 0
    layerOnly = computeMeshData(canvas.map.copy(), canvas.layers.copy(), len(canvas.palette),
                                False, True, 0, 0.1, 0.1, 0.1)
    assert len(holed[0]) == len(layerOnly[0])
    assert len(full[0]) >= 1
