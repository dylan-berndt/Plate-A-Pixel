import io
import json
import os
import zipfile
from dataclasses import dataclass, asdict

import numpy as np
from PIL import Image

from .canvas import Canvas
from .palette import Palette
from .mesh import Mesh
from .pixelComponents import TUBE_MARGIN, WALL_THICKNESS, BULGE_SIZE
from .objExport import exportMeshObjs, exportFusedObj, MM_PER_UNIT

# Bumped whenever project.json's shape changes in a way Project.load needs
# to branch on. Project.load rejects a file from a newer version outright
# rather than guessing at a shape it's never seen.
FORMAT_VERSION = 1


@dataclass
class ViewSettings:
    """Per-project print/view settings - the "how" of turning a Canvas
    into a mesh and an export, as opposed to the canvas data itself."""

    hollow: bool = False
    # How many grid cells the base plate extends past the canvas's own
    # extent on every side (see Mesh.baseMargin).
    baseMargin: int = 0
    # Millimeters per grid cell in X/Z - a pixel's printed footprint.
    cellWidth: float = MM_PER_UNIT
    # Millimeters per height-layer in Y - one layer's printed thickness.
    cellHeight: float = MM_PER_UNIT
    # Structural geometry (see Mesh.tubeMargin/wallThickness/bulgeSize and
    # pixelComponents.py) - world-unit fractions of one grid cell, not mm.
    tubeMargin: float = TUBE_MARGIN
    wallThickness: float = WALL_THICKNESS
    bulgeSize: float = BULGE_SIZE
    # The whole model as one fused solid (see fusedSolid.py) rather than a
    # part per color, and whether it has a groove along color borders.
    singleObject: bool = False
    etchBorders: bool = False

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d):
        return ViewSettings(
            hollow=d.get("hollow", False),
            baseMargin=d.get("baseMargin", 0),
            cellWidth=d.get("cellWidth", MM_PER_UNIT),
            cellHeight=d.get("cellHeight", MM_PER_UNIT),
            tubeMargin=d.get("tubeMargin", TUBE_MARGIN),
            wallThickness=d.get("wallThickness", WALL_THICKNESS),
            bulgeSize=d.get("bulgeSize", BULGE_SIZE),
            singleObject=d.get("singleObject", False),
            etchBorders=d.get("etchBorders", False),
        )


class Project:
    """One open document: a Canvas, its Palette (carried on canvas.palette),
    the Mesh derived from them, and the ViewSettings controlling both mesh
    generation and export scale. This is "one tab" - an app hosting several
    open projects just holds a list of these."""

    def __init__(self, canvas: Canvas, viewSettings: ViewSettings = None, name: str = "Untitled", filePath: str = None):
        self.name = name
        self.canvas = canvas
        self.viewSettings = viewSettings or ViewSettings()
        # Where this project was last loaded from or saved to - None for a
        # project that's never been saved. Lets a plain "Save" default to
        # this path instead of always requiring "Save As" behavior.
        self.filePath = filePath
        self.mesh = Mesh()
        self._syncMeshSettings()

    def _syncMeshSettings(self):
        self.mesh.canvas = self.canvas
        self.mesh.hollow = self.viewSettings.hollow
        self.mesh.baseMargin = self.viewSettings.baseMargin
        self.mesh.tubeMargin = self.viewSettings.tubeMargin
        self.mesh.wallThickness = self.viewSettings.wallThickness
        self.mesh.bulgeSize = self.viewSettings.bulgeSize

    def rebuildMesh(self):
        """Recomputes the mesh from the canvas's current state and this
        project's view settings, always with the exact (not fastPreview)
        generator - this is the export path (see exportObjs), and
        self.mesh may currently hold a fastPreview mesh swapped in by
        ProjectController's live-viewport worker. Forcing fastPreview off
        here is itself a change _checkForUpdate notices, so this always
        recomputes even if the canvas hasn't changed since that swap."""
        self._syncMeshSettings()
        self.mesh.fastPreview = False
        self.mesh._calculateMesh()
        return self.mesh

    @staticmethod
    def fromImagePath(filePath, name=None):
        """A new Project around a fresh image import, named after the file
        (minus extension) unless `name` is given."""
        canvas = Canvas.fromFilePath(filePath)
        projectName = name or os.path.splitext(os.path.basename(filePath))[0]
        return Project(canvas, name=projectName)

    def exportObjs(self, outputDir, includeBase=True):
        """Rebuilds the mesh if needed and writes one OBJ per component,
        scaled by this project's cellWidth (X/Z) and cellHeight (Y). The
        base plate is only written with `includeBase`."""
        self.rebuildMesh()
        return exportMeshObjs(
            self.mesh, outputDir, cellWidth=self.viewSettings.cellWidth, cellHeight=self.viewSettings.cellHeight,
            includeBase=includeBase,
        )

    def exportSingleObj(self, outputDir, includeBase=True):
        """Writes the whole model as one fused, manifold object, named
        after the folder: "{outputDir}/{folder name}.obj"."""
        self._syncMeshSettings()
        name = os.path.basename(os.path.normpath(outputDir))
        path = os.path.join(outputDir, f"{name}.obj")
        return exportFusedObj(self.canvas, self.viewSettings, path, includeBase=includeBase)

    def save(self, filePath):
        """Writes this project to a single *.pap file: a zip bundle of the
        canvas's (already scale-reduced) picture, its color map and
        height grid, and a JSON sidecar with the palette (colors, names) and view settings.
        That's everything Canvas needs to reconstruct the same canvas -
        and everything Mesh needs to rebuild the same mesh - on load.

        Also renames the project to match `filePath` (the same
        filename-minus-extension convention fromImagePath uses for a
        fresh import), the same way a "Save As" to a new name is expected
        to rename the document everywhere it's shown (the project tab, in
        particular - see AppWindow._rebuildTabs) - not just at the new
        location on disk. A plain "Save" that reuses the same filePath as
        before is a no-op rename, so this doesn't need to special-case
        "Save" vs. "Save As"."""
        self.name = os.path.splitext(os.path.basename(filePath))[0]

        metadata = {
            "formatVersion": FORMAT_VERSION,
            "name": self.name,
            "scale": self.canvas.scale,
            "viewSettings": self.viewSettings.to_dict(),
            "palette": self.canvas.palette.to_dict(),
        }

        with zipfile.ZipFile(filePath, "w", zipfile.ZIP_DEFLATED) as zf:
            imageBuffer = io.BytesIO()
            # renderImage(), not canvas.image: that's only the import-time
            # array and goes stale as soon as a pixel is painted or a
            # palette entry recolored. image.png is kept (it's the
            # human-inspectable picture, and what an older build reads),
            # while map.npy below is what load() actually trusts.
            Image.fromarray(self.canvas.renderImage()).save(imageBuffer, format="PNG")
            zf.writestr("image.png", imageBuffer.getvalue())

            mapBuffer = io.BytesIO()
            np.save(mapBuffer, self.canvas.map)
            zf.writestr("map.npy", mapBuffer.getvalue())

            layersBuffer = io.BytesIO()
            np.save(layersBuffer, self.canvas.layers)
            zf.writestr("layers.npy", layersBuffer.getvalue())

            zf.writestr("project.json", json.dumps(metadata, indent=2))

        self.filePath = filePath

    @staticmethod
    def load(filePath):
        """The inverse of save(): reopens a *.pap file, rebuilding the
        Canvas from its saved pieces (so pixels are matched against the
        palette that was actually saved, not re-derived from the image)
        and a fresh Project around it. Selection, active tool, and undo
        history are intentionally not part of the format - a reload
        always starts clean."""
        with zipfile.ZipFile(filePath, "r") as zf:
            metadata = json.loads(zf.read("project.json"))
            if metadata["formatVersion"] > FORMAT_VERSION:
                raise ValueError(
                    f"{filePath} was saved by a newer version of Plate-A-Pixel "
                    f"(format {metadata['formatVersion']}, this build supports up to {FORMAT_VERSION})."
                )

            image = np.array(Image.open(io.BytesIO(zf.read("image.png"))).convert("RGB"))
            layers = np.load(io.BytesIO(zf.read("layers.npy")))
            # Absent in files saved before the color tools existed - those
            # fall back to matching image.png's pixels against the palette
            # (FORMAT_VERSION stays 1: the file only gained an optional
            # member, nothing an older reader needs to branch on).
            colorMap = np.load(io.BytesIO(zf.read("map.npy"))) if "map.npy" in zf.namelist() else None

        palette = Palette.from_dict(metadata["palette"])
        canvas = Canvas(image, scale=metadata["scale"], palette=palette, layers=layers, colorMap=colorMap)
        viewSettings = ViewSettings.from_dict(metadata["viewSettings"])
        return Project(canvas, viewSettings=viewSettings, name=metadata.get("name", "Untitled"), filePath=filePath)
