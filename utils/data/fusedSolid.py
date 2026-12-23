"""The whole model as one closed solid, for exporting it as a single object
rather than one part per color.

The per-color parts (pixelComponents.py) are made to be printed separately
and slotted together, so there is a clearance gap around every tube. Simply
unioning them leaves those gaps in, and pieces that never touch. Here the
solid is built from the height map itself instead: every pixel fills its
whole grid cell up to its height, with the same bulged caps on top. The base
plate fills every empty cell, so with it the result is always one connected
body; exported without it, parts that don't touch stay separate bodies.

Everything is axis-aligned, so the solid is a grid of filled/empty boxes
(each pixel cut into a few strips, each height layer one box tall, or two
with the groove etched between colors - see _etched). That
makes "is this manifold?" an exact question about the 8 boxes around each
grid vertex, with no floating point tolerance in it - see _fillPinches."""

from itertools import combinations

import manifold3d
import numpy as np
from scipy import ndimage

# The strip a pinch point is filled with when there is no bulge to share its
# width with, as a fraction of a cell.
MIN_STRIP = 0.05
# Past this, bulges from either side of a one-pixel gap would meet and seal it.
MAX_BULGE = 0.45
# The groove etched along a border between colors: its full width as a
# fraction of a cell, and its depth as a fraction of a height layer.
ETCH_WIDTH = 0.1
ETCH_DEPTH = 0.1
MIN_WALL = 0.01  # a hollow pixel always keeps some wall


# -- which vertices are manifold -------------------------------------------------
# The 8 boxes around a grid vertex, as bits: bit = 4*y + 2*z + x.

def _connected(cells):
    """Whether these of the 8 boxes are all joined through shared faces."""
    cells = set(cells)
    if not cells:
        return True
    stack = [cells.pop()]
    while stack:
        cell = stack.pop()
        for bit in (1, 2, 4):
            if cell ^ bit in cells:
                cells.remove(cell ^ bit)
                stack.append(cell ^ bit)
    return not cells


def _isManifold(code):
    """The surface around the vertex is one single sheet exactly when both
    the filled and the empty boxes are connected. Two boxes meeting only
    along an edge, or only at a corner, fail it."""
    return (_connected(i for i in range(8) if code >> i & 1)
            and _connected(i for i in range(8) if not code >> i & 1))


_MANIFOLD = np.array([_isManifold(code) for code in range(256)])


def _fills(code):
    """Every set of empty boxes that would make this vertex manifold."""
    empty = [i for i in range(8) if not code >> i & 1]
    return [added for n in range(1, len(empty) + 1) for added in combinations(empty, n)
            if _MANIFOLD[code | sum(1 << i for i in added)]]


_FILLS = {code: _fills(code) for code in range(256) if not _MANIFOLD[code]}


# -- the solid as a grid of boxes ----------------------------------------------------

def _neighbor(heights, dz, dx):
    padded = np.pad(heights, 1)
    rows, cols = heights.shape
    return padded[1 + dz:1 + dz + rows, 1 + dx:1 + dx + cols]


def _etched(layer, above, colors, heights, level, side, middle):
    """Which boxes of this level's caps to lower for the groove between
    colors: those within half its width of a pixel's edge whose mirror image
    across that edge (or corner) is another color, also topping out here.
    Colors at different heights have a step between them already."""
    n = len(middle)

    def mirror(count):
        cell, k = np.divmod(np.arange(count * n), n)
        low, high = middle[k] < ETCH_WIDTH / 2, middle[k] > 1 - ETCH_WIDTH / 2
        across = np.where(low, cell * n - 1, np.where(high, (cell + 1) * n, -1)) + np.where(low, -k, n - 1 - k)
        here = np.arange(count * n)
        return np.where((low | high) & (across >= 0) & (across < count * n), across, here)

    rows, cols = heights.shape
    top = np.where(above < 0, layer, -1)
    mz, mx = mirror(rows), mirror(cols)
    etched = np.zeros(layer.shape, dtype=bool)
    for other in (top[mz], top[:, mx], top[mz][:, mx]):
        etched |= (other >= 0) & (other != top)
    # Where the bulges of two colors run into each other in an inside
    # corner, the border is in the little square they share.
    for dz in (-1, 1):
        for dx in (-1, 1):
            shared = ((heights < level) & (_neighbor(heights, dz, 0) == level) & (_neighbor(heights, 0, dx) == level)
                      & (_neighbor(colors, dz, 0) != _neighbor(colors, 0, dx)))
            etched |= np.kron(shared, np.outer(side == dz, side == dx))
    return etched & (top >= 0)


def _boxGrid(colors, heights, hollow, wallThickness, bulgeSize, etch=False):
    """(owner, xs, ys, zs): owner[y, z, x] is the color of each box, -1 if
    empty, between those grid lines. Has an empty box layer above and below."""
    bulge = min(max(bulgeSize, 0.0), MAX_BULGE)
    strip = bulge or MIN_STRIP
    wall = max(wallThickness, MIN_WALL)
    hollow = hollow and wall < 0.5
    cuts = {0.0, strip, 1 - strip} | ({wall, 1 - wall} if hollow else set())
    if etch:
        cuts |= {ETCH_WIDTH / 2, 1 - ETCH_WIDTH / 2}
    cuts = np.array(sorted({round(cut, 9) for cut in cuts}))
    n = len(cuts)
    middle = (cuts + np.append(cuts[1:], 1.0)) / 2

    # An empty pixel all round, for the outermost bulges to go in.
    colors, heights = np.pad(colors.astype(np.int32), 1), np.pad(heights.astype(np.int32), 1)
    rows, cols = heights.shape
    fine = lambda grid: np.repeat(np.repeat(grid, n, axis=0), n, axis=1)
    fineHeights, fineColors = fine(heights), fine(colors)
    inCavity = (middle > wall) & (middle < 1 - wall)
    cavity = np.tile(np.outer(inCavity, inCavity), (rows, cols))

    # Where in its own cell each box is: -1, 0, 1 for the low strip, the
    # middle, the high strip.
    side = np.where(middle < strip, -1, np.where(middle > 1 - strip, 1, 0))

    top = int(heights.max())
    owner = np.full((top + 2, rows * n, cols * n), -1, dtype=np.int32)
    for level in range(1, top + 1):
        layer = np.where(fineHeights >= level, fineColors, -1)
        if hollow:
            layer[cavity & (fineHeights > level)] = -1
        if bulge > 0:
            # A cap at this level reaches one strip into each lower neighbor.
            for dz in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dz == dx == 0:
                        continue
                    reached = (_neighbor(heights, dz, dx) == level) & (heights < level)
                    if not reached.any():
                        continue
                    strips = np.outer(side == dz if dz else np.ones(n, bool), side == dx if dx else np.ones(n, bool))
                    boxes = fine(reached) & np.tile(strips, (rows, cols)) & (layer < 0)
                    layer[boxes] = fine(_neighbor(colors, dz, dx))[boxes]
        owner[level] = layer

    ys = np.arange(-1.0, top + 2)
    if etch:
        # Each level in two: its body, and the thin top the groove is cut in.
        split = [owner[0]]
        for level in range(1, top + 1):
            groove = _etched(owner[level], owner[level + 1], colors, heights, level, side, middle)
            split += [owner[level], np.where(groove, -1, owner[level])]
        owner = np.stack([*split, owner[-1]])
        ys = np.sort(np.append(ys, np.arange(1, top + 1) - ETCH_DEPTH))

    lines = lambda count: np.append((np.arange(count)[:, None] - 1 + cuts).ravel(), count - 1.0)
    return owner, lines(cols), ys, lines(rows)


def _fillPinches(owner, xs, ys, zs):
    """Fills, in place, the smallest boxes that make every grid vertex
    manifold: wherever two parts would touch only along an edge or at a
    corner (diagonal pixels, mostly), they get joined by a little real
    material instead. Filling one can make another, so this repeats until
    there are none; it only ever adds, so it always ends."""
    widths, tall, depths = np.diff(xs), np.diff(ys), np.diff(zs)
    levels = owner.shape[0]
    while True:
        solid = owner >= 0
        code = np.zeros(tuple(size - 1 for size in owner.shape), dtype=np.uint8)
        for i in range(8):
            y, z, x = i >> 2, i >> 1 & 1, i & 1
            code |= solid[y:levels - 1 + y, z:owner.shape[1] - 1 + z, x:owner.shape[2] - 1 + x].astype(np.uint8) << i
        pinches = np.argwhere(~_MANIFOLD[code])
        if not len(pinches):
            return
        for y0, z0, x0 in pinches.tolist():
            boxes = [(y0 + (i >> 2), z0 + (i >> 1 & 1), x0 + (i & 1)) for i in range(8)]
            now = sum(1 << i for i, box in enumerate(boxes) if owner[box] >= 0)
            if _MANIFOLD[now]:
                continue  # an earlier fill in this pass already settled it
            # Never in the empty layers above and below the model.
            allowed = [added for added in _FILLS[now] if all(0 < boxes[i][0] < levels - 1 for i in added)]
            volume = lambda added: sum(
                tall[boxes[i][0]] * depths[boxes[i][1]] * widths[boxes[i][2]] for i in added)
            for i in min(allowed, key=volume):
                beside = [boxes[i ^ bit] for bit in (1, 2, 4)] + boxes
                owner[boxes[i]] = next(owner[box] for box in beside if owner[box] >= 0)


def _fillPockets(owner):
    """Fills, in place, any air sealed inside the solid, which would be a
    second, inner surface. Rare: it takes pinches being filled around a
    narrow gap. Once there are no pinches this can't make a new one."""
    regions, count = ndimage.label(owner < 0)
    if count <= 1:
        return
    for region, box in enumerate(ndimage.find_objects(regions), start=1):
        if region == regions[0, 0, 0]:
            continue
        pocket = regions[box] == region
        # The box before its first one is solid; it takes that one's color.
        y, z, x = np.argwhere(regions == region)[0]
        owner[box][pocket] = owner[y, z, x - 1]


# -- its surface -------------------------------------------------------------------

def _surface(owner):
    """(corners, faces, faceColors): two triangles per exposed box side,
    corners as (x, y, z) grid line indices, wound to face outward."""
    solid = owner >= 0
    quads, colors = [], []
    for axis in range(3):  # y, z, x - owner's own order
        ahead = np.take(solid, range(1, solid.shape[axis]), axis)
        behind = np.take(solid, range(solid.shape[axis] - 1), axis)
        u, v = [((1, 2), (2, 0), (0, 1))[axis][k] for k in (0, 1)]
        for facingUp in (True, False):
            cells = np.argwhere(behind & ~ahead if facingUp else ahead & ~behind)
            inside = cells.copy()
            if not facingUp:
                inside[:, axis] += 1
            colors.append(owner[tuple(inside.T)])
            origin = cells.copy()
            origin[:, axis] += 1
            stepU, stepV = np.eye(3, dtype=int)[u], np.eye(3, dtype=int)[v]
            quad = np.stack([origin, origin + stepU, origin + stepU + stepV, origin + stepV], axis=1)
            # (y, z, x) is an even permutation of (x, y, z): same handedness.
            quads.append(quad if facingUp else quad[:, ::-1])
    quads, colors = np.concatenate(quads), np.concatenate(colors)
    # One number per corner: far quicker to sort than rows of three.
    shape = tuple(size + 1 for size in owner.shape)
    ids, index = np.unique(np.ravel_multi_index(tuple(quads.reshape(-1, 3).T), shape), return_inverse=True)
    corners = np.stack(np.unravel_index(ids, shape), axis=1)
    index = index.reshape(-1, 4)
    faces = np.concatenate([index[:, [0, 1, 2]], index[:, [0, 2, 3]]])
    return corners[:, [2, 0, 1]], faces, np.concatenate([colors, colors])


def _place(corners, lines):
    return np.stack([line[corners[:, k]] for k, line in enumerate(lines)], axis=1)


def _simplified(corners, faces, faceColors, lines):
    """The same surface with its flat areas in far fewer triangles; color
    borders stay where they are. None if that can't be done exactly."""
    order = np.argsort(faceColors, kind="stable")
    faces, faceColors = faces[order], faceColors[order]
    used, starts = np.unique(faceColors, return_index=True)
    firstId = manifold3d.Manifold.reserve_ids(len(used))
    solid = manifold3d.Manifold(manifold3d.Mesh64(
        vert_properties=_place(corners, lines), tri_verts=faces.astype(np.uint64),
        run_index=np.append(starts, len(faces)).astype(np.uint64) * 3,
        run_original_id=np.arange(firstId, firstId + len(used), dtype=np.uint32),
    ))
    if solid.status() != manifold3d.Error.NoError:
        return None
    # 0 is the default (no tolerance beyond the solid's own), but older
    # versions of manifold3d have no default and need it spelled out.
    mesh = solid.simplify(0.0).to_mesh64()
    runLengths = np.diff(np.asarray(mesh.run_index).astype(np.int64)) // 3
    colors = np.repeat(used[np.asarray(mesh.run_original_id).astype(np.int64) - firstId], runLengths)
    # Back onto the grid lines, so nothing depends on rounding.
    points = np.asarray(mesh.vert_properties)[:, :3]
    snapped = np.stack([np.searchsorted((line[1:] + line[:-1]) / 2, points[:, k])
                        for k, line in enumerate(lines)], axis=1)
    corners, index = np.unique(snapped, axis=0, return_inverse=True)
    faces = index.reshape(-1)[np.asarray(mesh.tri_verts).astype(np.int64)]
    _flipFlatTriangles(_place(corners, lines), faces, colors)
    return corners, faces, colors


def _flat(points, faces):
    """Which triangles have no area: their corners are all on one line."""
    a, b, c = (points[faces[:, k]] for k in range(3))
    return np.linalg.norm(np.cross(b - a, c - a), axis=1) <= 1e-12


def _flipFlatTriangles(points, faces, faceColors):
    """Removes, in place, the odd zero-area triangle simplifying leaves. Its
    middle corner is on its own longest side, so the triangle across that
    side is split there instead, which takes up both and moves nothing."""
    for _ in range(len(faces)):
        flat = np.nonzero(_flat(points, faces))[0]
        if not len(flat):
            return
        # The longest first, so that a run of them unwinds.
        spans = [np.ptp(points[faces[i]], axis=0).sum() for i in flat]
        face = flat[int(np.argmax(spans))]
        corners = faces[face].tolist()
        lengths = [np.linalg.norm(points[corners[k]] - points[corners[k - 2]]) for k in range(3)]
        k = int(np.argmax(lengths))
        start, end, middle = corners[k], corners[k - 2], corners[k - 1]
        across = np.nonzero(((faces == end) & (np.roll(faces, -1, axis=1) == start)).any(axis=1))[0]
        if len(across) != 1:
            return  # not a clean surface: _sound turns it down
        across = across[0]
        far = next(corner for corner in faces[across].tolist() if corner not in (start, end))
        faces[face], faces[across] = (end, middle, far), (middle, start, far)
        faceColors[face] = faceColors[across]


def nonManifoldEdges(faces):
    """How many edges are not shared by exactly two faces, running opposite
    ways along it."""
    edges = np.asarray(faces)[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2).astype(np.int64)
    size = int(edges.max()) + 1 if len(edges) else 1
    ways, counts = np.unique(edges[:, 0] * size + edges[:, 1], return_counts=True)
    back = ways % size * size + ways // size
    good = (counts == 1) & np.isin(back, ways) & (ways != back)
    return int(np.count_nonzero(~good))


def _sound(corners, faces, lines):
    return nonManifoldEdges(faces) == 0 and not _flat(_place(corners, lines), faces).any()


def fusedMesh(colors, heights, hollow, wallThickness, bulgeSize, etch=False):
    """(vertices, faces, faceColors) of the whole model as one manifold
    solid. `colors`/`heights` are the grid with the base plate filled in
    (see mesh.baseFilledGrid), or 0 high wherever nothing is wanted; vertices are in grid units like every other
    mesh here, each one shared by all the faces that meet there. `etch` cuts a shallow
    groove along the borders between colors at the same height."""
    owner, xs, ys, zs = _boxGrid(colors, heights, hollow, wallThickness, bulgeSize, etch)
    _fillPinches(owner, xs, ys, zs)
    _fillPockets(owner)
    lines = (xs, ys, zs)
    exact = _surface(owner)
    simple = _simplified(*exact, lines)
    corners, faces, faceColors = simple if simple and _sound(simple[0], simple[1], lines) else exact
    if not _sound(corners, faces, lines):
        raise RuntimeError("The fused mesh came out non-manifold, so it was not exported.")
    return _place(corners, lines), faces, faceColors
