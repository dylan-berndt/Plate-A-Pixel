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
            QMenu::item {{ padding: 3px 10px 2px 10px; }}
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

    # Open Image... goes through the Import Image dialog, which AppWindow
    # owns (as it does the + tab's), so this only asks for it.
    openImageRequested = Signal()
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
            QMenuBar::item {{ background: transparent; padding: 2px {self.PADDING_RIGHT}px 0 {EDGE_INSET}px; }}
            QMenuBar::item:selected {{ background: transparent; }}
        """)

        fileMenu = ThemedMenu("File", theme, self)
        self.addMenu(fileMenu)
        openImageAction = fileMenu.addAction("Open Image...")
        openImageAction.triggered.connect(self.openImageRequested.emit)
        openAction = fileMenu.addAction("Open Project...")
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
        keymapController = appController.keymapController
        self._undoAction = keymapController.actions["undo"]
        self._redoAction = keymapController.actions["redo"]
        editMenu.addAction(self._undoAction)
        editMenu.addAction(self._redoAction)

        editMenu.addSeparator()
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
        # The row is 10 art pixels tall; the controls sit level with the names.
        self.setFixedHeight(self.HEIGHT)
        controls = WindowControls()
        # On the same rows as the menu names and their "|" (TEXT_TOP): the
        # 5-pixel controls in the 10-pixel row, as near centred as the pixel
        # grid allows.
        controls.setContentsMargins(0, self.TEXT_TOP, 0, 0)
        self.setCornerWidget(controls, Qt.TopRightCorner)
        WindowDragger(self, onDoubleClick=toggleMaximized, canStart=lambda pos: self.actionAt(pos) is None)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not event.rect().contains(self.rect()):
            # Qt repaints just the item, which stops a row short of the bar.
            self.update()
        painter = QPainter(self)
        # The glow on the name under the pointer: the same bit of room either
        # side of it, not the whole item, which runs on past the "|". Over the
        # names, which being white don't show it.
        active = self.activeAction()
        if active is not None:
            rect = self.actionGeometry(active)
            width = rect.width() - self.PADDING_RIGHT - STANDARD_SCALE + EDGE_INSET  # less the last letter's gap
            painter.fillRect(rect.x(), 0, width, self.height(), QColor(255, 255, 255, 31))
        # The drawn "|" between menu names.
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

    def refreshUndoRedo(self):
        controller = self._appController.activeController
        self._undoAction.setEnabled(controller is not None and controller.canUndo)
        self._redoAction.setEnabled(controller is not None and controller.canRedo)
