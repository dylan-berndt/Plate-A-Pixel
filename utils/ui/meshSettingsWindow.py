from PySide6.QtWidgets import QWidget, QHBoxLayout
from PySide6.QtCore import Qt, QTimer

from .sprites import STANDARD_SCALE
from .elements import PopupWindow, SectionLabel, TickToggle, NumberField, Text, labelled, Theme


class MeshSettingsWindow(PopupWindow):
    """The Mesh Settings popup (Mesh > Mesh Settings...): Solid, base
    margin (cells), the export-only cellWidth/cellHeight (mm), and the
    structural geometry (tubeMargin/wallThickness/bulgeSize - fractions of
    a cell, see Mesh/pixelComponents.py) - see CanvasController's table in
    ARCHITECTURE.md for why cellWidth/cellHeight don't touch the mesh
    itself, unlike everything else here. The drawn popup only has the first
    three; the geometry rows follow in the same style. Stays bound to the
    active project while hidden, so it's current whenever it opens.

    Every numeric field's controller call is debounced (_debounce below):
    the field shows its new value immediately, but the actual
    CanvasController.setXxx() call - which pushes an undo snapshot and (for
    the mesh-geometry fields) kicks off ProjectController's own
    mesh-rebuild pipeline - only fires once DEBOUNCE_MS has passed with no
    further change to that same field. That's a separate debounce from
    ProjectController.MESH_DEBOUNCE_MS (which only delays when a queued
    rebuild actually *starts* computing): without this one, spinning a
    field's mouse wheel would push one undo snapshot per notch."""

    CELL_STEP = 1.0
    # tubeMargin/wallThickness/bulgeSize are fractions of one grid cell
    # (world units, not mm - see Mesh.tubeMargin and friends), so they
    # need a much finer step than the millimeter-scale cell size fields.
    GEOMETRY_STEP = 0.01

    DEBOUNCE_MS = 200

    def __init__(self, theme: Theme = None, parent=None):
        theme = theme or Theme()
        super().__init__("Mesh Settings", theme=theme, parent=parent)
        self._theme = theme
        self._boundProjectController = None
        self._debounceTimers = {}
        self._debouncePending = {}

        self._solidToggle = TickToggle("Solid", onToggle=self._setSolid, theme=theme)
        self.body.addWidget(self._solidToggle, 0, Qt.AlignLeft)

        self._marginField = NumberField(onChange=self._setMargin, theme=theme)
        self.body.addWidget(labelled("Base Margin", self._marginField, theme=theme), 0, Qt.AlignLeft)

        self.body.addWidget(SectionLabel("Dimensions (mm)", theme=theme))
        self._widthField = NumberField(onChange=self._setCellWidth, step=self.CELL_STEP, minimum=self.CELL_STEP,
                                       decimals=1, theme=theme)
        self._heightField = NumberField(onChange=self._setCellHeight, step=self.CELL_STEP, minimum=self.CELL_STEP,
                                        decimals=1, theme=theme)
        dimensions = QWidget()
        row = QHBoxLayout(dimensions)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for widget in (self._widthField, SectionLabel("Width", theme=theme), Text("X"),
                       self._heightField, SectionLabel("Height", theme=theme)):
            row.addWidget(widget)
        row.addStretch(1)
        self.body.addWidget(dimensions)

        self._geometryFields = {}
        for label, key in (("Tube Margin", "tubeMargin"), ("Wall Thickness", "wallThickness"),
                           ("Bulge Size", "bulgeSize")):
            field = NumberField(onChange=lambda value, k=key: self._setGeometry(k, value),
                                step=self.GEOMETRY_STEP, decimals=2, width=26 * STANDARD_SCALE, theme=theme)
            self._geometryFields[key] = field
            self.body.addWidget(labelled(label, field, theme=theme), 0, Qt.AlignLeft)
        self.body.addStretch(1)

        self._refresh()

    # -- edits -----------------------------------------------------------

    def _debounce(self, key, commit):
        """Delays `commit` until DEBOUNCE_MS has passed with no further
        call under this same `key` - see the class docstring. `commit`
        replaces whatever was pending under `key` (so only the *latest*
        requested value for that field ever actually fires) rather than
        queuing, and a pending commit is flushed - not dropped - if the
        bound project changes before its timer elapses (see bindProject/
        _flushDebounce): it was a real edit the user made, just not
        committed yet."""
        self._debouncePending[key] = commit
        timer = self._debounceTimers.get(key)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(self.DEBOUNCE_MS)
            timer.timeout.connect(lambda k=key: self._fireDebounce(k))
            self._debounceTimers[key] = timer
        timer.start()

    def _fireDebounce(self, key):
        commit = self._debouncePending.pop(key, None)
        if commit is not None:
            commit()

    def _flushDebounce(self):
        for key, timer in self._debounceTimers.items():
            if timer.isActive():
                timer.stop()
                self._fireDebounce(key)

    def _edit(self, key, setterName, value):
        """Debounces CanvasController.<setterName>(value) on the bound project."""
        controller = self._boundProjectController
        if controller is not None:
            self._debounce(key, lambda: getattr(controller.canvasController, setterName)(value))

    def _setSolid(self, solid):
        # Not debounced: a deliberate single click, not something ever
        # mashed like a wheel.
        if self._boundProjectController is not None:
            self._boundProjectController.canvasController.setHollow(not solid)

    def _setMargin(self, value):
        self._edit("margin", "setMargin", int(value))

    def _setCellWidth(self, value):
        self._edit("cellWidth", "setCellWidth", value)

    def _setCellHeight(self, value):
        self._edit("cellHeight", "setCellHeight", value)

    def _setGeometry(self, key, value):
        self._edit(key, "set" + key[0].upper() + key[1:], value)

    # -- binding to whichever project is currently active ----------------

    def bindProject(self, projectController):
        # viewSettingsChanged covers cellWidth/cellHeight (editing(signal=...)
        # in CanvasController); hollow/baseMargin go through editing(affectsMesh=True)
        # instead, which never emits viewSettingsChanged - only meshInvalidated
        # now and meshReady once the background recompute finishes - so both
        # need to be watched for this window to stay in sync.
        # Flush, not drop: a pending edit was a real change the user made
        # on the project we're about to leave - it should still land
        # there rather than vanish because a tab switch beat the debounce
        # window closing.
        self._flushDebounce()
        if self._boundProjectController is not None:
            self._boundProjectController.viewSettingsChanged.disconnect(self._refresh)
            self._boundProjectController.meshReady.disconnect(self._refresh)
        self._boundProjectController = projectController
        if projectController is not None:
            projectController.viewSettingsChanged.connect(self._refresh)
            projectController.meshReady.connect(self._refresh)
        self._refresh()

    def _fields(self):
        return (self._marginField, self._widthField, self._heightField, *self._geometryFields.values())

    def _refresh(self):
        controller = self._boundProjectController
        for field in self._fields():
            field.setEnabled(controller is not None)
        self._solidToggle.setEnabled(controller is not None)
        if controller is None:
            for field in self._fields():
                field.setText("-")
            return

        settings = controller.project.viewSettings
        self._solidToggle.blockSignals(True)
        self._solidToggle.setChecked(not settings.hollow)
        self._solidToggle.blockSignals(False)
        # A field being typed in keeps what the user has typed so far.
        for field, value in (
            (self._marginField, settings.baseMargin),
            (self._widthField, settings.cellWidth),
            (self._heightField, settings.cellHeight),
            *((self._geometryFields[key], getattr(settings, key)) for key in self._geometryFields),
        ):
            if not field.hasFocus():
                field.setValue(value)
