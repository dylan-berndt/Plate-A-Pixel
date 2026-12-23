import os
import sys
import traceback

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QFileDialog
from PySide6.QtCore import Qt, QTimer

from .ui.base import Theme
from .ui.sprites import STANDARD_SCALE
from .ui.elements import (
    PopupWindow, MessageWindow, BubbleButton, BubbleLineEdit, Debouncer, SectionLabel, Text, TickToggle,
    labelled, row,
)
from .ui.meshSettingsWindow import cellSizeFields
from .data import *
from .meshElement import MeshElement


def _count(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def pieceSummary(pieces, palette):
    """One line per color that prints as more than one piece or has
    single-pixel pieces, by name, in palette order with the base plate
    last: "Black: 152 pieces, 62 single pixels". `pieces` is
    Mesh.pieces ({color: (pieces, singlePixels)}, the base plate at
    len(palette))."""
    lines = []
    for color in sorted(pieces):
        count, singles = pieces[color]
        if count <= 1 and not singles:
            continue
        name = "Base" if color >= len(palette) else (palette[color].name or f"Color {color + 1}")
        line = f"{name}: {_count(count, 'piece')}"
        if singles:
            line += f", {_count(singles, 'single pixel')}"
        lines.append(line)
    return lines


class ExportDialog(PopupWindow):
    """File > Export: a live mesh preview (the main 3D view's MeshElement,
    smaller), the folder to write into, the cell size (the same
    CanvasController setters Mesh Settings uses, debounced the same way),
    and every check export needs: every color named, no two colors sharing
    a name (export writes one file per part into one folder, so they would
    collide). "Single Object" writes the whole model as one fused solid
    instead (Project.exportSingleObj), where names don't matter, and
    which "Etch Color Borders" can cut a groove between colors in. "Include
    Base" leaves the base plate out of either kind of export, and out of the
    preview, when unticked. Modal: main.py exec()s it.

    How many pieces each color prints as (see pieceSummary) can be shown
    under the checks too, but is off for now (SHOW_PIECES): printing one
    color at a time, a color in many pieces is normal."""

    SHOW_PIECES = False
    PREVIEW_SIZE = 280
    DEBOUNCE_MS = 200
    PREVIEW_POLL_MS = 50

    def __init__(self, projectController, theme: Theme = None, parent=None):
        self._theme = theme or Theme()
        super().__init__(f"Export - {projectController.project.name}", theme=self._theme, parent=parent)
        self.setModal(True)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self._pc = projectController
        self._parentDir = os.path.expanduser("~")
        self._debouncer = Debouncer(self.DEBOUNCE_MS, self)
        theme = self._theme

        columns = QHBoxLayout()
        columns.setSpacing(6 * STANDARD_SCALE)
        self.body.addLayout(columns)

        self._preview = MeshElement(theme=theme)
        # Smoothed edges: etched grooves are thin enough to break up without.
        previewFormat = self._preview.format()
        previewFormat.setSamples(4)
        self._preview.setFormat(previewFormat)
        self._preview.setFixedSize(self.PREVIEW_SIZE, self.PREVIEW_SIZE)
        self._preview.bindProject(projectController)
        columns.addWidget(self._preview, 0, Qt.AlignTop)
        self._previewStatus = Text("Updating preview...", parent=self._preview)
        self._previewStatus.move(4 * STANDARD_SCALE, 4 * STANDARD_SCALE)
        self._previewStatus.hide()
        # Single object previews by (include base, etch): the window is
        # modal, so the model can't change under them.
        self._fusedPreviews = {}
        self._fusedFuture = self._fusedKey = None
        self._previewTimer = QTimer(self)
        self._previewTimer.setInterval(self.PREVIEW_POLL_MS)
        self._previewTimer.timeout.connect(self._pollPreview)

        form = QVBoxLayout()
        form.setSpacing(4 * STANDARD_SCALE)
        columns.addLayout(form, 1)

        self._folderNameEdit = BubbleLineEdit(projectController.project.name, theme=theme)
        self._folderNameEdit.setFixedHeight(BubbleButton.HEIGHT)
        self._folderNameEdit.textChanged.connect(self._refreshValidation)
        form.addWidget(labelled("Folder", self._folderNameEdit, theme=theme))
        self._destPreview = self._wrappedText(theme.ink)
        form.addWidget(self._destPreview)
        form.addWidget(BubbleButton("Choose Location...", onClick=self._chooseParentDir, theme=theme), 0, Qt.AlignLeft)

        form.addWidget(SectionLabel("Dimensions (mm)", theme=theme))
        sizeRow, self._widthField, self._heightField = cellSizeFields(
            lambda value: self._debouncer.call("cellWidth", lambda: self._pc.canvasController.setCellWidth(value)),
            lambda value: self._debouncer.call("cellHeight", lambda: self._pc.canvasController.setCellHeight(value)),
            theme,
        )
        form.addWidget(sizeRow, 0, Qt.AlignLeft)

        # Off: one file per color, printed separately and slotted together.
        self._singleObjectToggle = TickToggle("Single Object", onToggle=self._refreshValidation, theme=theme)
        form.addWidget(self._singleObjectToggle, 0, Qt.AlignLeft)
        # Only a single object has borders to etch; separate parts have real gaps.
        self._etchToggle = TickToggle("Etch Color Borders", theme=theme)
        self._etchToggle.hide()
        self._singleObjectToggle.toggled.connect(self._etchToggle.setVisible)
        form.addWidget(self._etchToggle, 0, Qt.AlignLeft)
        self._includeBaseToggle = TickToggle("Include Base", checked=True, onToggle=self._preview.setShowBase, theme=theme)
        form.addWidget(self._includeBaseToggle, 0, Qt.AlignLeft)
        for toggle in (self._singleObjectToggle, self._etchToggle, self._includeBaseToggle):
            toggle.toggled.connect(self._refreshPreview)

        self._validationLabel = self._wrappedText("#a33")
        form.addWidget(self._validationLabel)

        if self.SHOW_PIECES:
            form.addWidget(SectionLabel("Pieces", theme=theme))
            self._piecesLabel = self._wrappedText(theme.ink)
            form.addWidget(self._piecesLabel)
        form.addStretch(1)

        self._exportButton = BubbleButton("Export", onClick=self._doExport, theme=theme)
        form.addWidget(row(None, BubbleButton("Cancel", onClick=self.reject, theme=theme), self._exportButton))

        projectController.viewSettingsChanged.connect(self._refreshCellSizes)
        if self.SHOW_PIECES:
            projectController.meshReady.connect(self._refreshPieces)
        projectController.paletteChanged.connect(self._refreshValidation)

        self._refreshCellSizes()
        if self.SHOW_PIECES:
            self._refreshPieces()
        self._refreshValidation()

    def _wrappedText(self, color):
        label = Text("")
        label.setAlignment(Qt.AlignLeft)
        label.setWordWrap(True)
        label.setFixedWidth(self.PREVIEW_SIZE)
        label.setStyleSheet(f"color: {color};")
        return label

    def done(self, result):
        # An edit still waiting out its debounce was meant to land.
        self._debouncer.flush()
        self._dropPendingPreview()
        super().done(result)

    # -- preview ----------------------------------------------------------

    def _refreshPreview(self, *_):
        """Previews a single object as the very mesh the export would write,
        grooves and all. It takes a moment, so what was showing stays until
        it's ready."""
        self._dropPendingPreview()
        if not self._singleObjectToggle.isChecked():
            self._preview.setMeshes(None)
            return
        key = (self._includeBaseToggle.isChecked(), self._etchToggle.isChecked())
        if key in self._fusedPreviews:
            self._preview.setMeshes(*self._fusedPreviews[key])
            return
        self._fusedKey, self._fusedFuture = key, self._pc.submitFusedPreview(*key)
        self._previewStatus.show()
        self._previewTimer.start()

    def _dropPendingPreview(self):
        self._previewTimer.stop()
        self._previewStatus.hide()
        if self._fusedFuture is not None:
            self._fusedFuture.cancel()  # one already running finishes, unused
            self._fusedFuture = None

    def _pollPreview(self):
        if not self._fusedFuture.done():
            return
        future, key = self._fusedFuture, self._fusedKey
        self._dropPendingPreview()
        try:
            self._fusedPreviews[key] = future.result()
        except Exception:
            traceback.print_exc(file=sys.stderr)  # the export itself will say what's wrong
            return
        self._preview.setMeshes(*self._fusedPreviews[key])

    # -- destination ------------------------------------------------------

    def _chooseParentDir(self):
        chosen = QFileDialog.getExistingDirectory(self, "Choose Export Location", self._parentDir)
        if chosen:
            self._parentDir = chosen
            self._refreshValidation()

    def _destinationPath(self):
        return os.path.join(self._parentDir, self._folderNameEdit.text().strip())

    # -- cell size ---------------------------------------------------------

    def _refreshCellSizes(self):
        settings = self._pc.project.viewSettings
        for field, value in ((self._widthField, settings.cellWidth), (self._heightField, settings.cellHeight)):
            if not field.hasFocus():
                field.setValue(value)

    # -- validation -------------------------------------------------------

    def _refreshValidation(self, *_):
        palette = self._pc.project.canvas.palette
        # Color names only have to work as file names when each color gets a file.
        single = self._singleObjectToggle.isChecked()
        unnamed = [] if single else unnamedColorIndices(palette)
        duplicates = [] if single else duplicateColorNames(palette)

        problems = []
        if unnamed:
            problems.append("Name every color before exporting: " + ", ".join(f"color {i}" for i in unnamed))
        if duplicates:
            problems.append("These names are used by more than one color: " + ", ".join(duplicates))
        self._validationLabel.setText("\n".join(problems))
        self._validationLabel.setVisible(bool(problems))

        self._destPreview.setText(self._destinationPath())
        self._exportButton.setEnabled(not problems and bool(self._folderNameEdit.text().strip()))

    # -- pieces -------------------------------------------------------

    def _refreshPieces(self):
        canvas = self._pc.project.canvas
        self._piecesLabel.setText("\n".join(pieceSummary(self._pc.project.mesh.pieces, canvas.palette))
                                    or "Every color prints as one piece")

    # -- export -------------------------------------------------------

    def _doExport(self):
        self._debouncer.flush()
        outputDir = self._destinationPath()
        try:
            project = self._pc.project
            includeBase = self._includeBaseToggle.isChecked()
            if self._singleObjectToggle.isChecked():
                paths = project.exportSingleObj(outputDir, includeBase=includeBase, etch=self._etchToggle.isChecked())
            else:
                paths = project.exportObjs(outputDir, includeBase=includeBase)
        except Exception as error:
            MessageWindow.ask(self, "Export Failed", str(error), theme=self._theme)
            return
        MessageWindow.ask(self, "Export Complete", f"Wrote {len(paths)} file(s) to:\n{outputDir}",
                          theme=self._theme)
        self.accept()
