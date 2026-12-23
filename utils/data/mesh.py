import numpy as np
from .canvas import *
from .pixelPlan import planGrid, fusedPairs, diagonalPairs
from .pixelComponents import componentTriangles, componentTrianglesFast, TUBE_MARGIN, WALL_THICKNESS, BULGE_SIZE

BASE_HEIGHT = 1


def baseFilledGrid(map_, layers, paletteLen, margin):
    """(colors, heights) of the canvas with the base plate filled in: a
    border of `margin` cells, and every empty cell, as base material - the
    color one past every real palette color, so it never collides with an
    actual color index."""
    rows, cols = map_.shape
    gridMap = np.full((rows + 2 * margin, cols + 2 * margin), paletteLen, dtype=map_.dtype)
    gridLayers = np.full(gridMap.shape, -1, dtype=layers.dtype)
    gridMap[margin:margin + rows, margin:margin + cols] = map_
    gridLayers[margin:margin + rows, margin:margin + cols] = layers

    # Every cell still empty at this point - a hole inside the canvas, or
    # anywhere in the margin border - becomes base material: literally
    # another color, at height 1, run through the exact same
    # classification as everything else. A real pixel taller than it gets
    # a completely ordinary bulged wall against it, and the base cells
    # fuse with each other exactly like any same-color same-height
    # neighbors always do.
    emptyMask = gridLayers < 1
    gridMap[emptyMask] = paletteLen
    gridLayers[emptyMask] = BASE_HEIGHT
    return gridMap, gridLayers


def computeMeshData(map_, layers, paletteLen, hollow, fastPreview, baseMargin, tubeMargin, wallThickness, bulgeSize):
    """The actual grouping + triangulation work, as a plain function over
    arrays and numbers rather than a Canvas/Mesh - Mesh._calculateMesh
    calls this in-process, and ProjectController's live-preview worker
    submits it to a separate process instead (see its own module), since
    a module-level function is what a process pool needs to pickle as a
    call target. Returns (meshes, pieces), matching Mesh.meshes/
    .pieces."""
    gridMap, gridLayers = baseFilledGrid(map_, layers, paletteLen, baseMargin)
    plans = planGrid(gridMap, gridLayers)

    parent = {pos: pos for pos in plans}

    def find(p):
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for a, b in fusedPairs(gridMap, gridLayers):
        union(a, b)
    for a, b in diagonalPairs(gridMap, gridLayers):
        union(a, b)

    groups = {}
    for pos, plan in plans.items():
        key = (plan.color, find(pos))
        groups.setdefault(key, []).append(plan)

    colorCount = paletteLen + 1  # +1 for the base color
    meshes = [[] for _ in range(colorCount)]
    perColorRoots = {}
    for (color, root), groupPlans in groups.items():
        if fastPreview:
            triangles = componentTrianglesFast(
                groupPlans, hollow, tubeMargin=tubeMargin, wallThickness=wallThickness, bulgeSize=bulgeSize,
            )
        else:
            triangles = componentTriangles(
                groupPlans, hollow, tubeMargin=tubeMargin, wallThickness=wallThickness, bulgeSize=bulgeSize,
            )
        meshes[color].append(triangles)
        perColorRoots.setdefault(color, []).append(root)

    # How many separate pieces each color comes out as, and how many of
    # those are a single pixel: {color: (pieces, singlePixels)}, the base
    # color (paletteLen) included. Counts, not messages - the export
    # dialog words them with the colors' names.
    pieces = {}
    for (color, root), groupPlans in groups.items():
        count, singles = pieces.get(color, (0, 0))
        pieces[color] = (count + 1, singles + (len(groupPlans) == 1))

    return meshes, pieces


class Mesh:
    """Turns a Canvas's height field into one printable solid per color.
    planGrid (pixelPlan.py) classifies every cell into fused/bulged/
    plainWalls per side, componentTriangles (pixelComponents.py) turns one
    connected group's plans into a hull, and everything below wires those
    together - grouping pixels into physically connected pieces per color
    and counting each color's pieces along the way.

    fastPreview swaps that for componentTrianglesFast - a much cheaper but
    not-actually-watertight mesh, meant only for the live viewport while
    editing. Export always recomputes with fastPreview off (see
    Project.rebuildMesh)."""

    def __init__(self):
        self.canvas: Canvas = None

        self.hollow = False
        # Trades away real watertightness for speed (see componentTrianglesFast)
        # - only ever set for the live-preview worker, never for export.
        self.fastPreview = False
        # How many grid cells the base plate extends past the canvas's own
        # row/column extent on every side - 0 still fills every hole
        # inside the canvas, just without a border past its edge.
        self.baseMargin = 0
        # Structural geometry parameters passed straight through to
        # componentTriangles (see pixelComponents.py) - world-unit
        # fractions of one grid cell, not millimeters (cellWidth/cellHeight
        # only scale on export, see objExport.py). Defaults match
        # pixelComponents.py's own constants, so leaving these alone
        # reproduces the old fixed behavior exactly.
        self.tubeMargin = TUBE_MARGIN
        self.wallThickness = WALL_THICKNESS
        self.bulgeSize = BULGE_SIZE

        self.mapCache: np.array = None
        self.layerCache: np.array = None
        self.hollowCache = self.hollow
        self.fastPreviewCache = self.fastPreview
        self.baseMarginCache = self.baseMargin
        self.tubeMarginCache = self.tubeMargin
        self.wallThicknessCache = self.wallThickness
        self.bulgeSizeCache = self.bulgeSize

        # meshes[colorIndex] is a list of components - pixels of the same
        # color don't always end up physically connected (see the
        # piece counts below); each component is an
        # (N, 3) float array, 3 rows per triangle. The base plate isn't a color in
        # canvas.palette - it's appended as one extra entry past the real
        # colors (see _calculateMesh), so it comes back as just another
        # mesh, same as any color's.
        self.meshes = []
        # The floors of a single object's etched grooves, in the same shape
        # as meshes, which leaves them out (see objExport.fusedPreviewMeshes).
        self.grooves = []
        # {color: (pieces, singlePixels)} - see computeMeshData.
        self.pieces = {}

    def _checkForUpdate(self):
        if self.canvas is None:
            return False

        mapChanged = (
            self.mapCache is None
            or self.mapCache.shape != self.canvas.map.shape
            or not np.array_equal(self.mapCache, self.canvas.map)
        )
        layersChanged = (
            self.layerCache is None
            or self.layerCache.shape != self.canvas.layers.shape
            or not np.array_equal(self.layerCache, self.canvas.layers)
        )
        hollowChanged = self.hollow != self.hollowCache
        fastPreviewChanged = self.fastPreview != self.fastPreviewCache
        baseMarginChanged = self.baseMargin != self.baseMarginCache
        geometryChanged = (
            self.tubeMargin != self.tubeMarginCache
            or self.wallThickness != self.wallThicknessCache
            or self.bulgeSize != self.bulgeSizeCache
        )
        return (
            mapChanged or layersChanged or hollowChanged or fastPreviewChanged
            or baseMarginChanged or geometryChanged
        )

    def _refreshCaches(self):
        self.mapCache = self.canvas.map.copy()
        self.layerCache = self.canvas.layers.copy()
        self.hollowCache = self.hollow
        self.fastPreviewCache = self.fastPreview
        self.baseMarginCache = self.baseMargin
        self.tubeMarginCache = self.tubeMargin
        self.wallThicknessCache = self.wallThickness
        self.bulgeSizeCache = self.bulgeSize

    def _calculateMesh(self):
        if not self._checkForUpdate():
            return
        self._refreshCaches()
        self.grooves = []
        self.meshes, self.pieces = computeMeshData(
            self.canvas.map, self.canvas.layers, len(self.canvas.palette),
            self.hollow, self.fastPreview, self.baseMargin, self.tubeMargin, self.wallThickness, self.bulgeSize,
        )
