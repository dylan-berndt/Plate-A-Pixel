import numpy as np
from OpenGL import GL
from OpenGL.GL import shaders as GLShaders
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtCore import Qt

from .ui import *
from .data import *

# The base plate isn't a palette color (see Mesh._calculateMesh - it's
# appended past the real palette, len(palette)) - this is just a fixed
# tan to render it as, sampled from design/ui-mockup.html's base plate.
BASE_COLOR = (196, 168, 140)

VERTEX_SHADER = """
#version 150
in vec3 position;
in vec3 normal;
uniform mat4 uMVP;
out vec3 vNormal;
void main() {
    vNormal = normal;
    gl_Position = uMVP * vec4(position, 1.0);
}
"""

FRAGMENT_SHADER = """
#version 150
in vec3 vNormal;
uniform vec3 uColor;
uniform vec3 uLightDir;
out vec4 fragColor;
void main() {
    vec3 n = normalize(vNormal);
    // abs(), not max(dot, 0): per-triangle normals aren't consistently
    // outward-facing (see the no-culling note in initializeGL - the same
    // trimesh winding inconsistency would otherwise light a real chunk of
    // faces as if they pointed away from the light, rendering them near-
    // black instead of matching their neighbors).
    float diffuse = abs(dot(n, normalize(-uLightDir)));
    vec3 lit = uColor * 0.4 + uColor * diffuse * 0.7;
    fragColor = vec4(min(lit, vec3(1.0)), 1.0);
}
"""


def _perspective(fovYRadians, aspect, near, far):
    f = 1.0 / np.tan(fovYRadians / 2.0)
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = f / max(aspect, 1e-6)
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = (2 * far * near) / (near - far)
    m[3, 2] = -1.0
    return m


def _lookAt(eye, target, up):
    eye = np.asarray(eye, dtype=np.float32)
    target = np.asarray(target, dtype=np.float32)
    up = np.asarray(up, dtype=np.float32)
    forward = target - eye
    norm = np.linalg.norm(forward)
    forward = forward / norm if norm > 1e-8 else np.array([0, 0, -1], dtype=np.float32)
    side = np.cross(forward, up)
    sideNorm = np.linalg.norm(side)
    side = side / sideNorm if sideNorm > 1e-8 else np.array([1, 0, 0], dtype=np.float32)
    trueUp = np.cross(side, forward)

    m = np.eye(4, dtype=np.float32)
    m[0, :3], m[1, :3], m[2, :3] = side, trueUp, -forward
    m[0, 3] = -np.dot(side, eye)
    m[1, 3] = -np.dot(trueUp, eye)
    m[2, 3] = np.dot(forward, eye)
    return m


def _trianglesToArrays(triangles):
    """An (N, 3) triangle-soup array (3 rows per triangle - see
    Mesh.meshes) into (positions, normals) float32 arrays. Normals are
    flat per-triangle (the same face normal repeated for all 3 corners)
    rather than vertex-averaged - these are boxy, axis-aligned pixel
    solids (pixelComponents.py), so a hard-edged low-poly look is the
    correct one, not smoothed shading.

    Vectorized across every triangle at once rather than one Python-level
    np.cross/np.linalg.norm call per triangle - this runs on the GUI
    thread (paintGL, via _rebuildBuffers), on the *whole* mesh every time
    any part of it changes, so the per-triangle-call version turns into
    real, scene-total-triangle-count-scaled UI unresponsiveness on
    anything but a tiny mesh (measured: ~2.2s for 89k triangles, blocking
    the GUI thread for that whole span)."""
    positions = np.asarray(triangles, dtype=np.float32)
    a, b, c = positions[0::3], positions[1::3], positions[2::3]
    faceNormals = np.cross(b - a, c - a)
    lengths = np.linalg.norm(faceNormals, axis=1, keepdims=True)
    faceNormals = np.divide(faceNormals, lengths, out=np.zeros_like(faceNormals), where=lengths > 1e-8)
    normals = np.repeat(faceNormals, 3, axis=0)
    return positions, normals


class _ColorBuffer:
    """One color's worth of GPU geometry - every component sharing that
    color gets concatenated into a single VBO, since they all draw with
    the same uColor anyway (see MeshElement._rebuildBuffers)."""

    def __init__(self, color, positions, normals, positionLoc, normalLoc):
        self.color = tuple(c / 255.0 for c in color)
        self.vertexCount = len(positions)
        self.vao = GL.glGenVertexArrays(1)
        GL.glBindVertexArray(self.vao)

        # positionLoc/normalLoc come from glGetAttribLocation on the
        # linked program (see initializeGL), not hardcoded 0/1: the
        # shader declares "in vec3 position"/"in vec3 normal" with no
        # explicit layout(location=...), so the GLSL linker is free to
        # assign their attribute locations in whatever order it likes -
        # that's implementation-defined, not part of the spec. NVIDIA's
        # linker happened to assign them in declaration order (0, 1);
        # assuming that held on every vendor silently fed position data
        # into the normal slot and vice versa on at least one Intel Arc
        # driver, collapsing the rendered geometry into the unit-vector
        # range while the camera framed itself around the real (correct,
        # Python-computed) bounding box - i.e. a mesh that's invisible
        # because it's not where the camera is looking, not because
        # nothing was drawn.
        self.positionVbo = GL.glGenBuffers(1)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.positionVbo)
        GL.glBufferData(GL.GL_ARRAY_BUFFER, positions.nbytes, positions, GL.GL_STATIC_DRAW)
        GL.glEnableVertexAttribArray(positionLoc)
        GL.glVertexAttribPointer(positionLoc, 3, GL.GL_FLOAT, GL.GL_FALSE, 0, None)

        self.normalVbo = GL.glGenBuffers(1)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.normalVbo)
        GL.glBufferData(GL.GL_ARRAY_BUFFER, normals.nbytes, normals, GL.GL_STATIC_DRAW)
        GL.glEnableVertexAttribArray(normalLoc)
        GL.glVertexAttribPointer(normalLoc, 3, GL.GL_FLOAT, GL.GL_FALSE, 0, None)

        GL.glBindVertexArray(0)

    def destroy(self):
        GL.glDeleteBuffers(2, [self.positionVbo, self.normalVbo])
        GL.glDeleteVertexArrays(1, [self.vao])


class MeshElement(QOpenGLWidget):
    """The 3D print preview: one draw call per palette color (plus the
    base plate), each a flat-shaded solid built straight from
    Project.mesh.meshes (see data/mesh.py) - no separate scene graph,
    since a Mesh's own per-color grouping is already exactly the
    draw-call grouping this needs.

    Orbits on left-drag, pans on middle-drag (matching CanvasArea's own
    middle-mouse pan, for one consistent gesture across both views),
    zooms on the wheel."""

    def __init__(self, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        # Smoothed edges: etched grooves are thin enough to break up without.
        surfaceFormat = self.format()
        surfaceFormat.setSamples(4)
        self.setFormat(surfaceFormat)
        self._theme = theme or Theme()
        self._projectController = None
        self._colorBuffers = []
        self._program = None
        self._meshDirty = False
        # A layer's height over a cell's width: the mesh itself is in cells and
        # layers (see objExport.py), so this is what gives it its real shape.
        self._layerScale = 1.0
        self._showBase = True
        self._meshes = None  # drawn instead of the project's own, if set
        self._grooves = ()

        self.yaw = np.radians(45)
        self.pitch = np.radians(30)
        self.distance = 10.0
        self.target = np.zeros(3, dtype=np.float32)

        self._dragButton = None
        self._lastPos = None

    def bindProject(self, projectController):
        if self._projectController is not None:
            self._projectController.meshReady.disconnect(self._onMeshChanged)
            self._projectController.meshInvalidated.disconnect(self._onMeshChanged)
            self._projectController.viewSettingsChanged.disconnect(self._refreshLayerScale)
        self._projectController = projectController
        if projectController is not None:
            projectController.meshReady.connect(self._onMeshChanged)
            projectController.meshInvalidated.connect(self._onMeshChanged)
            projectController.viewSettingsChanged.connect(self._refreshLayerScale)
            self._refreshLayerScale()
        self._meshDirty = True
        self._resetCamera = True
        self.update()

    def _refreshLayerScale(self):
        """Follows the project's cell width and height, keeping the camera on
        the same part of the model."""
        settings = self._projectController.project.viewSettings
        scale = settings.cellHeight / settings.cellWidth
        if scale != self._layerScale:
            self.target = self.target * np.array([1.0, scale / self._layerScale, 1.0], dtype=np.float32)
            self._layerScale = scale
            self.update()

    def _onMeshChanged(self):
        self._meshDirty = True
        self.update()

    def setShowBase(self, show):
        """Whether the base plate is drawn - the export window hides it when
        it's left out of the export."""
        self._showBase = bool(show)
        self._onMeshChanged()

    # How bright a groove's floor is drawn. It faces the same way as the
    # surface it's cut into, so with no shadows it would look the same.
    GROOVE_SHADE = 0.4

    def setMeshes(self, meshes, grooves=()):
        """Draws `meshes` (shaped like Mesh.meshes) instead of the project's
        own mesh, with `grooves` like Mesh.grooves - the export window's
        single object without its base. None goes back."""
        self._meshes, self._grooves = meshes, grooves
        self._onMeshChanged()

    # -- GL lifecycle -----------------------------------------------------

    def initializeGL(self):
        GL.glEnable(GL.GL_DEPTH_TEST)
        # No face culling: trimesh's boolean union/difference output (see
        # componentTriangles in pixelComponents.py) doesn't guarantee
        # consistent CCW winding across a merged solid's triangles - measured
        # ~30% of a raised pixel's faces wound the "wrong" way after a
        # union. Culling on that basis would silently drop real, visible
        # geometry rather than just cost a bit of harmless overdraw on this
        # low-poly mesh.
        theme = self._theme
        # The same surround as the canvas and layer views.
        r, g, b = (int(theme.clay500[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
        GL.glClearColor(r, g, b, 1.0)
        self._program = GLShaders.compileProgram(
            GLShaders.compileShader(VERTEX_SHADER, GL.GL_VERTEX_SHADER),
            GLShaders.compileShader(FRAGMENT_SHADER, GL.GL_FRAGMENT_SHADER),
        )
        # See the note in _ColorBuffer.__init__ - these are the linker's
        # actual assigned locations, not assumed 0/1.
        self._positionLoc = GL.glGetAttribLocation(self._program, "position")
        self._normalLoc = GL.glGetAttribLocation(self._program, "normal")

    def resizeGL(self, w, h):
        scale = self.devicePixelRatioF()  # w and h are Qt's pixels, the viewport the screen's
        GL.glViewport(0, 0, max(1, round(w * scale)), max(1, round(h * scale)))

    def paintGL(self):
        if self._meshDirty:
            self._rebuildBuffers()
            self._meshDirty = False

        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        if not self._colorBuffers:
            return

        aspect = self.width() / max(1, self.height())
        view = self._viewMatrix()
        projection = _perspective(np.radians(45), aspect, 0.1, max(self.distance * 4, 10.0))
        mvp = projection @ view @ np.diag([1.0, self._layerScale, 1.0, 1.0])

        GL.glUseProgram(self._program)
        GL.glUniformMatrix4fv(GL.glGetUniformLocation(self._program, "uMVP"), 1, GL.GL_TRUE, mvp.astype(np.float32))
        GL.glUniform3f(GL.glGetUniformLocation(self._program, "uLightDir"), -0.4, -1.0, -0.3)
        colorLoc = GL.glGetUniformLocation(self._program, "uColor")

        for buffer in self._colorBuffers:
            GL.glUniform3f(colorLoc, *buffer.color)
            GL.glBindVertexArray(buffer.vao)
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, buffer.vertexCount)
        GL.glBindVertexArray(0)
        GL.glUseProgram(0)

    def _viewMatrix(self):
        eye = self.target + self.distance * np.array([
            np.cos(self.pitch) * np.sin(self.yaw),
            np.sin(self.pitch),
            np.cos(self.pitch) * np.cos(self.yaw),
        ], dtype=np.float32)
        return _lookAt(eye, self.target, up=(0, 1, 0))

    def _shownMeshes(self):
        """(meshes, grooves) as drawn: the ones set, or the project's own."""
        if self._meshes is not None or self._projectController is None:
            return self._meshes or [], self._grooves
        mesh = self._projectController.project.mesh
        return mesh.meshes, mesh.grooves

    def shownSize(self):
        """(x, y, z) size of what's shown, base plate only if it is, in
        cells across and layers up - or None with nothing to show."""
        if self._projectController is None:
            return None
        colors = len(self._projectController.project.canvas.palette) + self._showBase
        parts = [part for parts in self._shownMeshes()[0][:colors] for part in parts if len(part)]
        if not parts:
            return None
        low = np.min([part.min(axis=0) for part in parts], axis=0)
        high = np.max([part.max(axis=0) for part in parts], axis=0)
        return tuple((high - low).tolist())

    def _rebuildBuffers(self):
        for buffer in self._colorBuffers:
            buffer.destroy()
        self._colorBuffers = []

        if self._projectController is None:
            return
        meshes, grooves = self._shownMeshes()
        palette = self._projectController.project.canvas.palette

        allPositions = []
        shaded = [(*entry, 1.0) for entry in enumerate(meshes)]
        shaded += [(*entry, self.GROOVE_SHADE) for entry in enumerate(grooves)]
        for colorIndex, components, shade in shaded:
            if not components or (colorIndex >= len(palette) and not self._showBase):
                continue
            triangles = np.concatenate(components)
            if len(triangles) == 0:
                continue
            positions, normals = _trianglesToArrays(triangles)
            allPositions.append(positions)
            color = palette[colorIndex].color if colorIndex < len(palette) else BASE_COLOR
            self._colorBuffers.append(
                _ColorBuffer([channel * shade for channel in color], positions, normals, self._positionLoc, self._normalLoc)
            )

        if getattr(self, "_resetCamera", False) and allPositions:
            allPoints = np.concatenate(allPositions, axis=0)
            low, high = (end * (1.0, self._layerScale, 1.0) for end in (allPoints.min(axis=0), allPoints.max(axis=0)))
            self.target = (low + high) / 2.0
            self.distance = max(float(np.linalg.norm(high - low)), 1.0) * 1.4
            self._resetCamera = False

    def resetView(self):
        self._resetCamera = True
        self._meshDirty = True
        self.update()

    # -- navigation ---------------------------------------------------

    def orbit(self, dx, dy):
        self.yaw -= dx * 0.02
        self.pitch = min(np.radians(89), max(np.radians(-89), self.pitch + dy * 0.02))
        self.update()

    def pan(self, dx, dy):
        eye = self.target + self.distance * np.array([
            np.cos(self.pitch) * np.sin(self.yaw),
            np.sin(self.pitch),
            np.cos(self.pitch) * np.cos(self.yaw),
        ])
        forward = (self.target - eye)
        forward /= np.linalg.norm(forward)
        right = np.cross(forward, (0, 1, 0))
        right /= np.linalg.norm(right)
        up = np.cross(right, forward)
        scale = self.distance * 0.003
        self.target = self.target - right * dx * scale + up * dy * scale
        self.update()

    def travel(self, position, delta):
        """Move the camera by a screen-space delta at the given widget-
        local position - the general entry point mouseMoveEvent calls;
        orbit()/pan() are the named special cases of it."""
        self.orbit(delta[0], delta[1])

    def zoomBy(self, factor):
        self.distance = max(0.5, self.distance * factor)
        self.update()

    # -- Qt events -------------------------------------------------------

    def mousePressEvent(self, event):
        self._dragButton = event.button()
        self._lastPos = event.position()

    def mouseMoveEvent(self, event):
        if self._lastPos is None:
            return
        pos = event.position()
        dx, dy = pos.x() - self._lastPos.x(), pos.y() - self._lastPos.y()
        self._lastPos = pos
        if self._dragButton == Qt.LeftButton:
            self.travel((pos.x(), pos.y()), (dx, dy))
        elif self._dragButton == Qt.MiddleButton:
            self.pan(dx, dy)

    def mouseReleaseEvent(self, event):
        self._dragButton = None
        self._lastPos = None

    def wheelEvent(self, event):
        factor = 0.9 if event.angleDelta().y() > 0 else 1 / 0.9
        self.zoomBy(factor)
