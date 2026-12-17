from PySide6.QtWidgets import QMenuBar, QMenu, QFileDialog
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter
from PySide6.QtCore import Signal, Qt

from .base import Theme
from .sprites import STANDARD_SCALE
from .elements import WindowControls, EDGE_INSET
from .frameless import WindowDragger, toggleMaximized


class ThemedMenu(QMenu):
    """A File/Edit/View dropdown in the app's colors."""

    def __init__(self, title: str, theme: Theme, parent=None):
        super().__init__(title, parent)
        self.setStyleSheet(f"""
            QMenu {{ background: {theme.paper}; color: {theme.ink}; border: {theme.borderWidth}px solid {theme.ink}; }}
            QMenu::item {{ padding: 5px 20px; }}
            QMenu::item:selected {{ background: {theme.clay200}; }}
        """)


class MenuBar(QMenuBar):
    """File/Edit/View/Mesh, and the window's drawn title bar (AppWindow is
    frameless). Every File action that mutates project state routes
    through AppController so it stays on the same undo/dirty/mesh
    pipeline as everything else - this class never touches a Project or
    Canvas directly.

    Save/Save As aren't guarded on unnamed colors the way Export still is
    (see ExportDialog) - ProjectController.save() auto-names anything
    still blank right before writing (CanvasController.
    autoNameUnnamedColors), so there's nothing for this class to block
    on; it just calls save() the same as any other edit path.

    "Close Tab" doesn't close anything itself - it emits
    closeActiveTabRequested, which AppWindow connects to its own
    _closeTab (the same method the tab strip's own close button calls),
    so there's exactly one place that actually closes a tab and confirms
    unsaved changes first, not two copies of that logic.

    The Edit menu's Select All / Deselect All / Invert Selection entries
    are AppController.keymapController's own QAction objects (see
    KeymapController), not built here - adding the same action a menu
    shows and a shortcut fires keeps both in sync automatically (the
    label always reflects the current keybind), rather than this class
    maintaining a second copy of "what shortcut does this" that could
    drift from what KeymapController/SettingsWindow actually have bound."""

    HEIGHT = 10 * STANDARD_SCALE
    # The names sit DIVIDER_GAP either side of each "|". Qt spaces the first
    # name from the edge the same as the rest, so the whole gap is in each
    # name's padding: EDGE_INSET on the left (the first name lines up with
    # the rail's headings), the rest on the right.
    DIVIDER_GAP = 4 * STANDARD_SCALE
    TEXT_TOP = 3 * STANDARD_SCALE  # as drawn; the item padding puts the names there, and the "|" matches
    PADDING_RIGHT = 2 * DIVIDER_GAP + STANDARD_SCALE - EDGE_INSET

    exportRequested = Signal()
    settingsRequested = Signal()
    meshSettingsRequested = Signal()
    closeActiveTabRequested = Signal()

    def __init__(self, appController, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        self._appController = appController
        theme = theme or Theme()
        self._dividerColor = QColor(theme.paper)

        # The mockup's top bar is the darkest brown in the app - distinct
        # from the lighter clay-800 tab strip directly below it (see
        # TabBar) - and it needs its own stylesheet to get that at all,
        # since the app-wide QWidget{background:...} rule (see Theme.
        # stylesheet) is light and would otherwise cascade here too.
        self.setStyleSheet(f"""
            QMenuBar {{ background: {theme.clay950}; color: {theme.paper}; padding: 0; spacing: 0; }}
            QMenuBar::item {{ background: transparent; padding: 4px {self.PADDING_RIGHT}px 0 {EDGE_INSET}px; }}
            QMenuBar::item:selected {{ background: rgba(255, 255, 255, 0.12); }}
        """)

        fileMenu = ThemedMenu("File", theme, self)
        self.addMenu(fileMenu)
        newAction = fileMenu.addAction("New From Image...")
        newAction.triggered.connect(self._newFromImage)
        openAction = fileMenu.addAction("Open...")
        openAction.setShortcut(QKeySequence.Open)
        openAction.triggered.connect(self._openProject)
        fileMenu.addSeparator()
        saveAction = fileMenu.addAction("Save")
        saveAction.setShortcut(QKeySequence.Save)
        saveAction.triggered.connect(self._save)
        saveAsAction = fileMenu.addAction("Save As...")
        saveAsAction.setShortcut(QKeySequence.SaveAs)
        saveAsAction.triggered.connect(self._saveAs)
        fileMenu.addSeparator()
        exportAction = fileMenu.addAction("Export...")
        exportAction.triggered.connect(self.exportRequested.emit)
        fileMenu.addSeparator()
        closeAction = fileMenu.addAction("Close Tab")
        closeAction.setShortcut(QKeySequence.Close)
        closeAction.triggered.connect(self.closeActiveTabRequested.emit)

        editMenu = ThemedMenu("Edit", theme, self)
        self.addMenu(editMenu)
        self._undoAction = editMenu.addAction("Undo")
        self._undoAction.setShortcut(QKeySequence.Undo)
        self._undoAction.triggered.connect(self._undo)
        self._redoAction = editMenu.addAction("Redo")
        self._redoAction.setShortcut(QKeySequence.Redo)
        self._redoAction.triggered.connect(self._redo)

        editMenu.addSeparator()
        keymapController = appController.keymapController
        editMenu.addAction(keymapController.actions["selectAll"])
        editMenu.addAction(keymapController.actions["deselectAll"])
        editMenu.addAction(keymapController.actions["invertSelection"])

        editMenu.addSeparator()
        settingsAction = editMenu.addAction("Settings...")
        settingsAction.triggered.connect(self.settingsRequested.emit)

        self._viewMenu = ThemedMenu("View", theme, self)
        self.addMenu(self._viewMenu)

        meshMenu = ThemedMenu("Mesh", theme, self)
        self.addMenu(meshMenu)
        meshMenu.addAction("Mesh Settings...").triggered.connect(self.meshSettingsRequested.emit)

        # The menu row is also the window's title bar: its controls at the
        # right, and dragging (or double-clicking) anywhere but a menu name.
        # As drawn: the row is 10 art pixels tall, the controls 2 down from its top.
        self.setFixedHeight(self.HEIGHT)
        controls = WindowControls()
        controls.setContentsMargins(0, 2 * STANDARD_SCALE, 0, 0)
        self.setCornerWidget(controls, Qt.TopRightCorner)
        WindowDragger(self, onDoubleClick=toggleMaximized, canStart=lambda pos: self.actionAt(pos) is None)

    def paintEvent(self, event):
        super().paintEvent(event)
        # The drawn "|" between menu names.
        painter = QPainter(self)
        for action in self.actions()[:-1]:
            rect = self.actionGeometry(action)
            painter.fillRect(
                rect.right() + 1 - self.PADDING_RIGHT + self.DIVIDER_GAP, self.TEXT_TOP,
                STANDARD_SCALE, 5 * STANDARD_SCALE, self._dividerColor,
            )
        painter.end()

    def viewMenu(self):
        """Lets a later-built widget (the canvas view, in particular) add
        its own View actions (zoom to fit, grid toggle, ...) without this
        class needing to know about it."""
        return self._viewMenu

    # -- File --------------------------------------------------------------

    def _newFromImage(self):
        filePath, _ = QFileDialog.getOpenFileName(self, "Import Image", "", "PNG Files (*.png)")
        if filePath:
            self._appController.newProjectFromImage(filePath)

    def _openProject(self):
        filePath, _ = QFileDialog.getOpenFileName(self, "Open Project", "", "Plate-A-Pixel Files (*.pap)")
        if filePath:
            self._appController.openProject(filePath)

    def _save(self):
        controller = self._appController.activeController
        if controller is None:
            return
        if controller.project.filePath is None:
            self._saveAs()
            return
        controller.save()

    def _saveAs(self):
        controller = self._appController.activeController
        if controller is None:
            return
        filePath, _ = QFileDialog.getSaveFileName(self, "Save Project", "", "Plate-A-Pixel Files (*.pap)")
        if filePath:
            controller.save(filePath)

    # -- Edit --------------------------------------------------------------

    def _undo(self):
        controller = self._appController.activeController
        if controller is not None:
            controller.undo()

    def _redo(self):
        controller = self._appController.activeController
        if controller is not None:
            controller.redo()

    def refreshUndoRedo(self):
        controller = self._appController.activeController
        self._undoAction.setEnabled(controller is not None and controller.canUndo)
        self._redoAction.setEnabled(controller is not None and controller.canRedo)
