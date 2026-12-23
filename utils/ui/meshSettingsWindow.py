from PySide6.QtCore import Qt

from .sprites import STANDARD_SCALE
from .elements import PopupWindow, SectionLabel, TickToggle, NumberField, Text, Debouncer, labelled, row, Theme


CELL_STEP = 1.0  # mm


def cellSizeFields(onWidth, onHeight, theme: Theme):
    """The "[w] Width X [h] Height" cell size row (mm) in the export
    window: returns (row, widthField, heightField)."""
    widthField, heightField = (
        NumberField(onChange=onChange, step=CELL_STEP, minimum=CELL_STEP, decimals=1, theme=theme)
        for onChange in (onWidth, onHeight)
    )
    sizeRow = row(widthField, SectionLabel("Width", theme=theme), Text("X"),
                  heightField, SectionLabel("Height", theme=theme), spacing=4)
    return sizeRow, widthField, heightField


class MeshSettingsWindow(PopupWindow):
    """The Mesh Settings popup (Mesh > Mesh Settings...): Solid, Single
    Object and its Etch Color Borders, base
    margin (cells), the export-only cellWidth/cellHeight (mm), and the
    structural geometry (tubeMargin/wallThickness/bulgeSize - percent of
    a cell, see Mesh/pixelComponents.py) - see CanvasController's table in
    ARCHITECTURE.md for why cellWidth/cellHeight don't touch the mesh
    itself, unlike everything else here. The drawn popup only has the first
    three; the geometry rows follow in the same style. Stays bound to the
    active project while hidden, so it's current whenever it opens.

    Every numeric field's controller call is debounced (a Debouncer):
    the field shows its new value immediately, but the actual
    CanvasController.setXxx() call - which pushes an undo snapshot and (for
    the mesh-geometry fields) kicks off ProjectController's own
    mesh-rebuild pipeline - only fires once DEBOUNCE_MS has passed with no
    further change to that same field. That's a separate debounce from
    ProjectController.MESH_DEBOUNCE_MS (which only delays when a queued
    rebuild actually *starts* computing): without this one, spinning a
    field's mouse wheel would push one undo snapshot per notch."""

    # tubeMargin/wallThickness/bulgeSize are fractions of one grid cell
    # (world units, not mm - see Mesh.tubeMargin and friends), shown and
    # typed here as percentages of one.
    GEOMETRY_STEP = 1

    DEBOUNCE_MS = 200
    OPEN_WIDTH = 200 * STANDARD_SCALE  # the content alone needs less
    FIELD_WIDTH = 26 * STANDARD_SCALE  # every field, so they line up

    def __init__(self, theme: Theme = None, parent=None):
        theme = theme or Theme()
        super().__init__("Mesh Settings", theme=theme, parent=parent)
        self._theme = theme
        self._boundProjectController = None
        self._debouncer = Debouncer(self.DEBOUNCE_MS, self)

        self._solidToggle = TickToggle("Solid", onToggle=self._setSolid, theme=theme)
        self.body.addWidget(self._solidToggle, 0, Qt.AlignLeft)

        self._singleObjectToggle = TickToggle("Single Object", onToggle=self._setSingleObject, theme=theme)
        self.body.addWidget(self._singleObjectToggle, 0, Qt.AlignLeft)
        # Only a single object has borders to etch: separate parts have real gaps.
        self._etchToggle = TickToggle("Etch Color Borders", onToggle=self._setEtchBorders, theme=theme)
        self.body.addWidget(self._etchToggle, 0, Qt.AlignLeft)

        self._marginField = NumberField(onChange=self._setMargin, width=self.FIELD_WIDTH, theme=theme)
        # A row with one field puts it at the right edge, so those fields line up.
        self.body.addWidget(labelled("Base Margin (Cells)", self._marginField, theme=theme, alignRight=True))

        # Width and height each get a row of their own under the heading,
        # their fields right-aligned with the rest.
        self.body.addWidget(SectionLabel("Dimensions (mm)", theme=theme))
        self._widthField, self._heightField = (
            NumberField(onChange=onChange, step=CELL_STEP, minimum=CELL_STEP, decimals=1, width=self.FIELD_WIDTH,
                        theme=theme)
            for onChange in (self._setCellWidth, self._setCellHeight)
        )
        self.body.addWidget(labelled("Cell Width", self._widthField, theme=theme, alignRight=True))
        self.body.addWidget(labelled("Cell Height", self._heightField, theme=theme, alignRight=True))

        self._geometryFields = {}
        for label, key in (("Tube Margin (%)", "tubeMargin"), ("Wall Thickness (%)", "wallThickness"),
                           ("Bulge Size (%)", "bulgeSize")):
            field = NumberField(onChange=lambda value, k=key: self._setGeometry(k, value),
                                step=self.GEOMETRY_STEP, maximum=100, decimals=2, width=self.FIELD_WIDTH, theme=theme)
            self._geometryFields[key] = field
            self.body.addWidget(labelled(label, field, theme=theme, alignRight=True))
        self.body.addStretch(1)

        self._refresh()

    def _fitToContent(self):
        super()._fitToContent()
        self.resize(max(self.width(), self.OPEN_WIDTH), self.height())

    # -- edits -----------------------------------------------------------

    def _edit(self, key, setterName, value):
        """Debounces CanvasController.<setterName>(value) on the bound project."""
        controller = self._boundProjectController
        if controller is not None:
            self._debouncer.call(key, lambda: getattr(controller.canvasController, setterName)(value))

    def _setSolid(self, solid):
        # Not debounced: a deliberate single click, not something ever
        # mashed like a wheel.
        if self._boundProjectController is not None:
            self._boundProjectController.canvasController.setHollow(not solid)

    def _setSingleObject(self, singleObject):
        self._etchToggle.setEnabled(singleObject)
        if self._boundProjectController is not None:
            self._boundProjectController.canvasController.setSingleObject(singleObject)

    def _setEtchBorders(self, etchBorders):
        if self._boundProjectController is not None:
            self._boundProjectController.canvasController.setEtchBorders(etchBorders)

    def _setMargin(self, value):
        self._edit("margin", "setMargin", int(value))

    def _setCellWidth(self, value):
        self._edit("cellWidth", "setCellWidth", value)

    def _setCellHeight(self, value):
        self._edit("cellHeight", "setCellHeight", value)

    def _setGeometry(self, key, value):
        # Shown as a percentage of a cell, kept as a fraction of one.
        self._edit(key, "set" + key[0].upper() + key[1:], round(value / 100, 6))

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
        self._debouncer.flush()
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
        settings = controller.project.viewSettings if controller is not None else None
        self._solidToggle.setEnabled(settings is not None)
        self._singleObjectToggle.setEnabled(settings is not None)
        self._etchToggle.setEnabled(settings is not None and settings.singleObject)
        if controller is None:
            for field in self._fields():
                field.setText("-")
            return

        for toggle, checked in (
            (self._solidToggle, not settings.hollow),
            (self._singleObjectToggle, settings.singleObject),
            (self._etchToggle, settings.etchBorders),
        ):
            toggle.blockSignals(True)
            toggle.setChecked(checked)
            toggle.blockSignals(False)
        # A field being typed in keeps what the user has typed so far.
        for field, value in (
            (self._marginField, settings.baseMargin),
            (self._widthField, settings.cellWidth),
            (self._heightField, settings.cellHeight),
            *((self._geometryFields[key], round(getattr(settings, key) * 100, 4)) for key in self._geometryFields),
        ):
            if not field.hasFocus():
                field.setValue(value)
