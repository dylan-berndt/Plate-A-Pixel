import numpy as np
import pytest
import trimesh

from utils.data import fusedSolid
from utils.data.canvas import Canvas
from utils.data.fusedSolid import fusedMesh, nonManifoldEdges
from utils.data.project import Project


def _assertOneManifoldBody(vertices, faces, bodies=1):
    # Weld by position, as a slicer or Blender's Merge by Distance would:
    # sharing indices isn't enough if two edges sit in the same place.
    welded, index = np.unique(np.round(vertices, 6), axis=0, return_inverse=True)
    assert len(welded) == len(vertices)
    faces = index.reshape(-1)[faces]
    edges = np.sort(faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
    assert set(np.unique(edges, axis=0, return_counts=True)[1].tolist()) == {2}
    assert nonManifoldEdges(faces) == 0
    solid = trimesh.Trimesh(welded, faces, process=False)
    assert solid.is_volume  # watertight, wound consistently, facing outward
    assert bodies is None or solid.body_count == bodies
    # Each vertex has a single fan of faces: as many faces as distinct neighbors.
    neighbors = np.bincount(np.unique(edges, axis=0).ravel(), minlength=len(welded))
    assert (neighbors == np.bincount(faces.ravel(), minlength=len(welded))).all()
    fans = solid.face_adjacency_edges
    for vertex in np.unique(fans)[:: max(1, len(welded) // 200)]:
        around = np.nonzero((faces == vertex).any(axis=1))[0]
        links = solid.face_adjacency[(fans == vertex).any(axis=1)]
        assert len(trimesh.graph.connected_components(links, nodes=around)) == 1
    return solid


@pytest.mark.parametrize("hollow", [False, True])
@pytest.mark.parametrize("bulge", [0.0, 0.1, 0.3, 2.0])
def test_noisy_models_always_fuse_into_one_manifold_body(hollow, bulge):
    rng = np.random.default_rng(1)
    for _ in range(12):
        shape = tuple(rng.integers(1, 9, 2))
        colors, heights = rng.integers(0, 3, shape), rng.integers(1, 6, shape)
        vertices, faces, _ = fusedMesh(colors, heights, hollow, 0.1, bulge)
        _assertOneManifoldBody(vertices, faces)


def test_diagonal_pillars_are_joined_rather_than_touching_along_an_edge():
    heights = np.array([[4, 1], [1, 4]])
    vertices, faces, _ = fusedMesh(np.zeros((2, 2), int), heights, False, 0.1, 0.0)
    solid = _assertOneManifoldBody(vertices, faces)
    assert 10 < solid.volume < 10.05  # the pillars, plus only a sliver joining them


def test_without_bulges_the_volume_is_exactly_the_height_map():
    heights = np.array([[1, 2, 3], [2, 2, 3]])
    vertices, faces, _ = fusedMesh(np.arange(6).reshape(2, 3), heights, False, 0.1, 0.0)
    assert _assertOneManifoldBody(vertices, faces).volume == pytest.approx(heights.sum())


def test_simplifying_keeps_every_colors_area(monkeypatch):
    rng = np.random.default_rng(2)
    args = (rng.integers(0, 3, (7, 7)), rng.integers(1, 5, (7, 7)), False, 0.1, 0.1)

    def areas(result):
        vertices, faces, colors = result
        a, b, c = (vertices[faces[:, k]] for k in range(3))
        return np.bincount(colors, np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2)

    simple = fusedMesh(*args)
    finished = fusedSolid._finished
    monkeypatch.setattr(fusedSolid, "_finished", lambda *a: finished(*a[:-1], False))
    exact = fusedMesh(*args)
    _assertOneManifoldBody(*exact[:2])
    assert len(simple[1]) < len(exact[1]) / 2
    assert areas(simple) == pytest.approx(areas(exact))


def test_non_manifold_edges_are_counted():
    tetrahedron = np.array([(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)])
    assert nonManifoldEdges(tetrahedron) == 0
    assert nonManifoldEdges(tetrahedron[:-1]) == 3


def test_the_written_file_is_one_manifold_object_with_every_color(tmp_path):
    rng = np.random.default_rng(3)
    img = np.array([(200, 30, 30), (30, 30, 200)], dtype=np.uint8)[rng.integers(0, 2, (8, 8))]
    canvas = Canvas(img, scale=1)
    canvas.layers[:] = rng.integers(-1, 5, (8, 8))
    project = Project(canvas)
    project.viewSettings.baseMargin = 1
    project.viewSettings.cellWidth = 0.7
    paths = project.exportSingleObj(str(tmp_path / "My Model"))

    assert sorted(p.name for p in (tmp_path / "My Model").iterdir()) == ["My Model.obj", "materials.mtl"]
    lines = open(paths[0]).read().splitlines()
    vertices = np.array([line.split()[1:] for line in lines if line.startswith("v ")], dtype=float)
    faces = np.array([line.split()[1:] for line in lines if line.startswith("f ")], dtype=int) - 1
    _assertOneManifoldBody(vertices, faces)
    assert sum(line.startswith("o ") for line in lines) == 1
    used = [line for line in lines if line.startswith("usemtl ")]
    assert len(used) == len(set(used)) == 3  # both colors and the base


def test_a_zero_area_triangle_is_flipped_away_without_moving_the_surface():
    # A tetrahedron with corner 4 halfway along edge 0-1, joined to it by a
    # flat triangle (0, 1, 4) on one side.
    points = np.array([(0, 0, 0), (2, 0, 0), (0, 2, 0), (0, 0, 2), (1, 0, 0)], dtype=float)
    faces = np.array([(0, 2, 1), (1, 2, 3), (0, 3, 2), (0, 4, 3), (4, 1, 3), (0, 1, 4)])
    assert nonManifoldEdges(faces) == 0
    fusedSolid._flipFlatTriangles(points, faces, np.zeros(6, int))
    assert not fusedSolid._flat(points, faces).any()
    assert _assertOneManifoldBody(points, faces).volume == pytest.approx(8 / 6)


@pytest.mark.parametrize("hollow", [False, True])
@pytest.mark.parametrize("bulge", [0.0, 0.1, 0.3, 2.0])
def test_models_with_empty_cells_are_manifold_too(hollow, bulge):
    rng = np.random.default_rng(4)
    for _ in range(12):
        shape = tuple(rng.integers(2, 9, 2))
        heights = rng.integers(0, 5, shape)
        heights[0, 0] = 2
        vertices, faces, _ = fusedMesh(rng.integers(0, 3, shape), heights, hollow, 0.1, bulge)
        _assertOneManifoldBody(vertices, faces, bodies=None)


def _exportWithoutBase(tmp_path, layers):
    layers = np.array(layers)
    canvas = Canvas(np.full((*layers.shape, 3), 200, dtype=np.uint8), scale=1)
    canvas.layers[:] = layers
    project = Project(canvas)
    project.viewSettings.baseMargin = 1
    path = project.exportSingleObj(str(tmp_path / "out"), includeBase=False)[0]
    lines = open(path).read().splitlines()
    vertices = np.array([line.split()[1:] for line in lines if line.startswith("v ")], dtype=float)
    faces = np.array([line.split()[1:] for line in lines if line.startswith("f ")], dtype=int) - 1
    assert "usemtl base" not in lines
    return vertices, faces


def test_leaving_the_base_out_keeps_only_the_picture(tmp_path):
    _assertOneManifoldBody(*_exportWithoutBase(tmp_path, [[2, 2, -1], [-1, 3, -1]]))


def test_without_the_base_parts_that_do_not_touch_are_separate_bodies(tmp_path):
    _assertOneManifoldBody(*_exportWithoutBase(tmp_path, [[2, -1, 2]]), bodies=2)


def test_a_model_that_is_all_base_has_nothing_to_export_without_it(tmp_path):
    with pytest.raises(ValueError, match="nothing to export"):
        _exportWithoutBase(tmp_path, [[-1, -1]])
    canvas = Canvas(np.zeros((1, 2, 3), dtype=np.uint8), scale=1)
    canvas.layers[:] = -1
    with pytest.raises(ValueError, match="nothing to export"):
        Project(canvas).exportObjs(str(tmp_path / "parts"), includeBase=False)


@pytest.mark.parametrize("hollow", [False, True])
@pytest.mark.parametrize("bulge", [0.0, 0.03, 0.05, 0.1, 0.3, 2.0])
def test_etched_models_are_manifold(hollow, bulge):
    rng = np.random.default_rng(5)
    for _ in range(12):
        shape = tuple(rng.integers(2, 9, 2))
        colors, heights = rng.integers(0, 3, shape), rng.integers(1, 4, shape)
        _assertOneManifoldBody(*fusedMesh(colors, heights, hollow, 0.1, bulge, etch=True)[:2])
        heights[rng.random(shape) < 0.3] = 0
        heights[0, 0] = 2
        _assertOneManifoldBody(*fusedMesh(colors, heights, hollow, 0.1, bulge, etch=True)[:2], bodies=None)


def _etchedVolume(colors, heights, bulge=0.0):
    """How much etching takes away."""
    args = (np.array(colors), np.array(heights), False, 0.1, bulge)
    plain, etched = (_assertOneManifoldBody(*fusedMesh(*args, etch=etch)[:2]).volume for etch in (False, True))
    return plain - etched


def test_etching_cuts_one_groove_along_a_border_between_colors():
    groove = fusedSolid.ETCH_WIDTH * fusedSolid.ETCH_DEPTH
    assert _etchedVolume([[0, 1], [0, 1]], [[2, 2], [2, 2]]) == pytest.approx(2 * groove)
    # ...right out through the bulged rim at both ends of it.
    assert _etchedVolume([[0, 1], [0, 1]], [[2, 2], [2, 2]], bulge=0.1) == pytest.approx(2.2 * groove)


def test_etching_leaves_one_color_and_height_steps_alone():
    assert _etchedVolume([[0, 0], [0, 0]], [[2, 2], [2, 2]], bulge=0.1) == pytest.approx(0)
    assert _etchedVolume([[0, 1]], [[2, 3]], bulge=0.1) == pytest.approx(0)


def test_a_groove_keeps_its_width_around_a_corner():
    width, depth = fusedSolid.ETCH_WIDTH, fusedSolid.ETCH_DEPTH
    # Around the one differing pixel: two arms, and the square where they meet.
    arms = 2 * (1 - width / 2) * width + width ** 2
    assert _etchedVolume([[0, 0], [0, 1]], [[1, 1], [1, 1]]) == pytest.approx(arms * depth)


# -- grooves next to a drop (regression: they ended in jagged little steps) --------------

@pytest.mark.parametrize("bulge", [0.02, 0.1, 0.25])
def test_the_diagonal_grooves_are_never_left_out(monkeypatch, bulge):
    # fusedMesh would fall back on doing without them if they went wrong.
    attempts = []
    finished = fusedSolid._finished
    monkeypatch.setattr(fusedSolid, "_finished", lambda *a: attempts.append(len(a[4])) or finished(*a))
    rng = np.random.default_rng(9)
    for _ in range(15):
        shape = tuple(rng.integers(3, 9, 2))
        attempts.clear()
        fusedMesh(rng.integers(0, 3, shape), rng.integers(0, 4, shape) + 1, False, 0.1, bulge, etch=True)
        assert len(attempts) == 1


def _etchedTops(colors, heights, bulge=0.1, size=2, pixels=80):
    """Straight down on a quarter of a pixel around the middle corner of a
    2x2 arrangement, each pixel `size` across: (is it a groove, color)."""
    spread = lambda grid: np.kron(np.array(grid), np.ones((size, size), int))
    vertices, faces, faceColors = fusedMesh(spread(colors), spread(heights), False, 0.1, bulge, etch=True)
    ticks = size - 0.25 + 0.5 * (np.arange(pixels) + 0.5) / pixels
    x, z = np.meshgrid(ticks, ticks)
    height, color = np.full(x.shape, -1.0), np.full(x.shape, -1)
    for (a, b, c), faceColor in zip(vertices[faces], faceColors):
        if np.cross(b - a, c - a)[1] <= 1e-12:
            continue
        sides = [(q[0] - p[0]) * (z - p[2]) - (q[2] - p[2]) * (x - p[0]) for p, q in ((a, b), (b, c), (c, a))]
        over = (np.all([s >= 0 for s in sides], 0) | np.all([s <= 0 for s in sides], 0)) & (a[1] > height)
        height[over], color[over] = a[1], faceColor
    return np.isclose(height % 1, 1 - fusedSolid.ETCH_DEPTH), color, x - size, z - size


def test_a_groove_runs_straight_out_over_a_drop():
    groove, color, x, z = _etchedTops([[0, 1], [2, 2]], [[3, 3], [2, 2]])
    level = z < 0.1  # the two caps, their bulge included
    assert (groove[level] == (np.abs(x) < fusedSolid.ETCH_WIDTH / 2)[level]).all()
    assert (color[level] == (x > 0)[level]).all()


@pytest.mark.parametrize("colors, heights, straight", [
    ([[0, 1], [2, 1]], [[3, 3], [2, 3]], lambda x, z, g: (np.abs(x) < g) & (z < 0)),
    ([[0, 0], [2, 1]], [[3, 3], [2, 3]], lambda x, z, g: (np.abs(z) < g) & (x > 0)),
    ([[0, 2], [2, 1]], [[3, 2], [2, 3]], lambda x, z, g: np.zeros(x.shape, bool)),
])
def test_a_groove_cuts_diagonally_through_an_inside_corner(colors, heights, straight):
    groove, color, x, z = _etchedTops(colors, heights)
    g = fusedSolid.ETCH_WIDTH / 2
    band = np.abs(x + z) < g * 2 ** 0.5
    through = (x < 0) | (heights[0][1] < 3)
    drop = ((x < -0.1) & (z > 0.1)) | ((heights[0][1] < 3) & (x > 0.1) & (z < -0.1))
    # Away from the bend itself, where the two grooves meet.
    clear = (np.abs(x) > g * 1.5) | (np.abs(z) > g * 1.5)
    expected = ((band & through & (np.abs(x + z) < 1)) | straight(x, z, g)) & ~drop
    assert (groove == expected)[clear].all()
    # Either side of the diagonal is the color of the pixel it belongs to.
    square = (x < -0.005) & (x > -0.1) & (z > 0.005) & (z < 0.1) & ~groove
    assert (color[square] == np.where(x + z < 0, colors[0][0], colors[1][1])[square]).all()


def test_a_hollow_single_object_only_has_walls_around_each_color():
    wall = 0.1
    # One color throughout: a wall round the outside, whatever the heights.
    vertices, faces, _ = fusedMesh(np.zeros((3, 4), int), np.full((3, 4), 3), True, wall, 0.0)
    assert _assertOneManifoldBody(vertices, faces).volume == pytest.approx(12 + 2 * (12 - 2.8 * 3.8))
    vertices, faces, _ = fusedMesh(np.zeros((1, 2), int), np.array([[2, 3]]), True, wall, 0.0)
    #  caps, the shared space on the lowest layer, and the taller one's own above it
    assert _assertOneManifoldBody(vertices, faces).volume == pytest.approx(2 + (2 - 0.8 * 1.8) + (1 - 0.8 * 0.8))
    # Two colors: a wall each where they meet.
    vertices, faces, _ = fusedMesh(np.array([[0, 0, 1, 1]]), np.full((1, 4), 2), True, wall, 0.0)
    assert _assertOneManifoldBody(vertices, faces).volume == pytest.approx(4 + (4 - 2 * 0.8 * 1.8))
