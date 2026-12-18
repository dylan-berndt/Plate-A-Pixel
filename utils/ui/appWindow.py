from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QFileDialog, QSplitter, QStackedLayout,
    QSizePolicy,
)
from PySide6.QtCore import Qt

from .base import Theme
from .fonts import applyAppStyle
from .menuBar import MenuBar
from .toolOptionsBar import ToolOptionsBar
from .toolRail import ToolRail
from .paletteRail import PaletteRail
from .meshSettingsWindow import MeshSettingsWindow
from .statusBar import StatusBar
from .settingsWindow import SettingsWindow
from .elements import Panel, TabBar, ViewModeTabs, MessageWindow
from .frameless import EdgeResizer
from .focus import installClickAwayCommit


class AppWindow(QMainWindow):
    """Assembles every top-level piece (menu bar, tab strip, tool options
    bar, tool rail, palette column, status bar, and the Mesh Settings popup) around an
    AppController and keeps them all in sync with it. The color canvas,
    layer canvas, and 3D mesh view (canvasElement.py/meshElement.py) are
    built separately and slotted in via setCanvasArea/setLayerCanvasArea/
    setMeshElement (see main.py) rather than constructed here directly,
    so this class doesn't import Qt-OpenGL machinery it doesn't
    otherwise need.

    The work area is a QStackedLayout of three pages - "Canvas" (the
    color canvas), "Layer" (the layer canvas), "Mesh" (the mesh view) -
    with a ViewModeTabs floating over its top-left corner rather than
    laid out beside/above it, so the tabs and whichever page is showing
    genuinely share the same screen area. Overlapping a QOpenGLWidget
    (the mesh page's MeshElement) with an ordinary widget only composites
    reliably in Qt when the two are direct siblings under the *same*
    parent (see QOpenGLWidget's own docs on overlaps and
    Qt.WA_AlwaysStackOnTop) - so setCanvasArea/setLayerCanvasArea/
    setMeshElement below install the real view widget directly as a page
    of this QStackedLayout (replacing a placeholder), rather than into a
    wrapper QWidget the way earlier versions did, which put ViewModeTabs
    and MeshElement two parents apart and left the tabs painted under it
    on at least one real setup despite WA_AlwaysStackOnTop being set.

    ProjectController has no dedicated "dirty changed" or "undo state
    changed" signal (see ARCHITECTURE.md - isDirty/canUndo/canRedo are
    plain properties the view polls), so this class re-polls them after
    every one of a project's editing signals rather than waiting for a
    signal that doesn't exist."""

    def __init__(self, appController, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        self._appController = appController
        self.theme = theme or Theme()
        self._exportHandler = None
        self._settingsWindow = None

        self.setWindowTitle("Plate-A-Pixel")
        # The menu row is the title bar (see MenuBar). The min/max hints keep
        # the taskbar able to minimize and restore a frameless window.
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint | Qt.WindowMinMaxButtonsHint)
        # Held, so the Python side of its event filter outlives __init__.
        self._edgeResizer = EdgeResizer(self)
        applyAppStyle(self.theme)
        installClickAwayCommit()
        self.setStyleSheet(self.theme.stylesheet())

        self._menuBar = MenuBar(appController, theme=self.theme)
        self._menuBar.openImageRequested.connect(self.openImage)
        self._menuBar.exportRequested.connect(self._onExportRequested)
        self._menuBar.settingsRequested.connect(self._onSettingsRequested)
        self._menuBar.meshSettingsRequested.connect(self._onMeshSettingsRequested)
        self._menuBar.closeActiveTabRequested.connect(self._closeActiveTabFromMenu)
        self.setMenuBar(self._menuBar)
        # No menu lists the tool shortcuts (brush size, next color/layer),
        # so the window holds their actions for them to fire.
        for commandId in appController.keymapController.TOOL_COMMANDS:
            self.addAction(appController.keymapController.actions[commandId])
        appController.toolController.viewRequested.connect(self.showView)

        central = QWidget()
        rootLayout = QVBoxLayout(central)
        rootLayout.setContentsMargins(0, 0, 0, 0)
        rootLayout.setSpacing(0)

        self._tabBar = TabBar(
            onSelect=self._selectTab, onClose=self._closeTab, onNewTab=self._newTab, theme=self.theme,
        )
        self._optionsBar = ToolOptionsBar(appController, appController.toolController, theme=self.theme)

        # Three columns, each starting right under the menu: the tool rail,
        # the document (tabs, options, work area), and the right pane. Only
        # the right pane can be resized.
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self._toolRail = ToolRail(appController.toolController, theme=self.theme)
        leftColumn = self._column(self._columnHeader("right"), self._toolRail)
        leftColumn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        body.addWidget(leftColumn)

        splitter = QSplitter(Qt.Horizontal)
        # The handle is the black line between the work area and right pane.
        splitter.setHandleWidth(self.theme.borderWidth)
        splitter.setStyleSheet(f"QSplitter::handle {{ background: {self.theme.ink}; }}")
        splitter.setChildrenCollapsible(False)

        centerWidget = QWidget()
        self._centerStack = QStackedLayout(centerWidget)
        self._centerStack.setContentsMargins(0, 0, 0, 0)

        # Blank placeholders, each replaced in place (see _installPage)
        # once main.py provides the real view - a plain, otherwise-unused
        # QWidget makes the swap simple to detect (identity check) and
        # gives QStackedLayout something valid to hold in the meantime.
        self._canvasSlot = QWidget()
        self.canvasArea = None
        self._centerStack.addWidget(self._canvasSlot)

        self._layerCanvasSlot = QWidget()
        self.layerCanvasArea = None
        self._centerStack.addWidget(self._layerCanvasSlot)

        self._meshSlot = QWidget()
        self.meshElement = None
        self._centerStack.addWidget(self._meshSlot)

        self._viewModeTabs = ViewModeTabs(
            modes=("Canvas", "Layer", "Mesh"), active="Canvas", onChange=self._setViewMode, theme=self.theme,
            parent=centerWidget,
        )
        # The documented requirement for an ordinary widget to reliably
        # stay visually on top of a QOpenGLWidget sibling (see the class
        # docstring) - raise_() alone isn't enough on every platform.
        self._viewModeTabs.setAttribute(Qt.WA_AlwaysStackOnTop, True)
        self._viewModeTabs.raise_()

        splitter.addWidget(self._column(self._tabBar, self._optionsBar, centerWidget))

        rightContainer = Panel(self.theme.clay400, theme=self.theme)
        rightLayout = QVBoxLayout(rightContainer)
        rightLayout.setContentsMargins(0, 0, 0, 0)
        self._paletteRail = PaletteRail(theme=self.theme, toolController=appController.toolController)
        rightLayout.addWidget(self._paletteRail)
        splitter.addWidget(self._column(self._columnHeader(), rightContainer))

        # Built up front (hidden) so it follows the active project like
        # everything else and is current whenever Mesh > Mesh Settings opens it.
        self._meshSettingsWindow = MeshSettingsWindow(theme=self.theme, parent=self)
        self._meshSettingsPlaced = False

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        # The palette column starts as narrow as it goes (five swatches
        # across, as drawn); widening it fits more per row.
        splitter.setSizes([1000, 0])

        body.addWidget(splitter, 1)
        rootLayout.addLayout(body, 1)

        self._statusBar = StatusBar(theme=self.theme)
        rootLayout.addWidget(self._statusBar)

        self.setCentralWidget(central)
        self.resize(1440, 900)

        appController.projectOpened.connect(self._onProjectOpened)
        appController.projectClosed.connect(self._onProjectClosed)
        appController.activeProjectChanged.connect(self._onActiveProjectChanged)

        self._onActiveProjectChanged(None)

    def _column(self, *widgets):
        """`widgets` stacked with no gaps, the last one taking the slack."""
        column = QWidget()
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for widget in widgets:
            layout.addWidget(widget)
        layout.setStretchFactor(widgets[-1], 1)
        return column

    def _columnHeader(self, *lines):
        """The plain block level with the document tabs, over each side
        column (the drawn UI has a decoration there, undecided for now)."""
        header = Panel(self.theme.clay700, ("top", "bottom", *lines), theme=self.theme)
        header.setFixedHeight(TabBar.HEIGHT)
        return header

    # -- slotting in the Canvas/Layer/Mesh views once they exist ----------

    def _installPage(self, placeholder, widget):
        """Swaps `widget` in for `placeholder` as a page of _centerStack,
        preserving whichever one is current - see the class docstring for
        why this (not adding `widget` into a wrapper QWidget) matters:
        it's what keeps every page a direct child of centerWidget, a true
        sibling of _viewModeTabs."""
        index = self._centerStack.indexOf(placeholder)
        wasCurrent = self._centerStack.currentWidget() is placeholder
        self._centerStack.insertWidget(index, widget)
        self._centerStack.removeWidget(placeholder)
        placeholder.deleteLater()
        if wasCurrent:
            self._centerStack.setCurrentWidget(widget)
        # Defensive re-raise: installing a page can, on some platforms,
        # disturb the sibling stacking order WA_AlwaysStackOnTop depends
        # on (see the class docstring) - cheap enough to just always redo.
        self._viewModeTabs.raise_()

    def setCanvasArea(self, widget):
        self._installPage(self._canvasSlot, widget)
        self._canvasSlot = widget
        self.canvasArea = widget
        if hasattr(widget, "zoomChanged"):
            widget.zoomChanged.connect(self._onZoomChanged)
        if hasattr(widget, "resetView"):
            self._menuBar.viewMenu().addAction("Zoom to Fit", self._resetCanvasViews)
        if self._appController.activeController is not None and hasattr(widget, "bindProject"):
            widget.bindProject(self._appController.activeController)

    def _onZoomChanged(self, percent):
        self._statusBar.refresh(self._appController.activeController, zoomPercent=percent)

    def setLayerCanvasArea(self, widget):
        self._installPage(self._layerCanvasSlot, widget)
        self._layerCanvasSlot = widget
        self.layerCanvasArea = widget
        artist = getattr(widget, "artist", None)
        if artist is not None and hasattr(artist, "setShowLabels"):
            action = self._menuBar.viewMenu().addAction("Show Layer Numbers")
            action.setCheckable(True)
            action.setChecked(artist.showLabels)
            action.toggled.connect(artist.setShowLabels)
        if self._appController.activeController is not None and hasattr(widget, "bindProject"):
            widget.bindProject(self._appController.activeController)

    def _resetCanvasViews(self):
        # One "Zoom to Fit" action resets both the Canvas and Layer pages
        # together (see setCanvasArea) rather than needing a second action
        # for whichever of the two isn't currently on screen.
        for widget in (self.canvasArea, self.layerCanvasArea):
            if widget is not None and hasattr(widget, "resetView"):
                widget.resetView()

    def setMeshElement(self, widget):
        self._installPage(self._meshSlot, widget)
        self._meshSlot = widget
        self.meshElement = widget
        if self._appController.activeController is not None and hasattr(widget, "bindProject"):
            widget.bindProject(self._appController.activeController)

    _VIEW_MODE_INDEX = {"Canvas": 0, "Layer": 1, "Mesh": 2}

    def _setViewMode(self, mode):
        self._centerStack.setCurrentIndex(self._VIEW_MODE_INDEX[mode])
        # See _installPage - switching pages can disturb stacking order
        # the same way installing one can.
        self._viewModeTabs.raise_()
        # The tool shortcuts follow the view, and a color/layer tool
        # switches to its counterpart (see ToolController.setView).
        self._appController.toolController.setView(mode)

    def showView(self, mode):
        """Shows `mode` ("Canvas", "Layer" or "Mesh") as if its tab were
        clicked - the Z/X/C shortcuts (ToolController.viewRequested)."""
        self._viewModeTabs.setActive(mode)
        self._setViewMode(mode)

    def setExportHandler(self, handler):
        """`handler` is called with no arguments when File > Export is
        chosen - the seam main.py plugs ExportDialog into, so this class
        doesn't need to import it directly."""
        self._exportHandler = handler

    def _onExportRequested(self):
        if self._exportHandler is not None:
            self._exportHandler()

    def _onMeshSettingsRequested(self):
        window = self._meshSettingsWindow
        if not window.isVisible():
            # First to the right edge of the work area, then wherever the
            # user last dragged it.
            if not self._meshSettingsPlaced:
                window.adjustSize()
                corner = self.mapToGlobal(self.rect().topRight())
                window.move(corner.x() - window.width() - 160, corner.y() + 120)
                self._meshSettingsPlaced = True
        window.show()
        window.raise_()
        window.activateWindow()

    def _onSettingsRequested(self):
        # Built lazily and kept around (not re-created per click, not
        # exec()'d modally) so it behaves like a normal single settings
        # window - closing and reopening it doesn't lose its place, and
        # every edit inside it already commits immediately through
        # KeymapController (see SettingsWindow), so there's no state here
        # that closing would need to discard anyway.
        if self._settingsWindow is None:
            self._settingsWindow = SettingsWindow(
                self._appController.keymapController, theme=self.theme, parent=self,
            )
        self._settingsWindow.show()
        self._settingsWindow.raise_()
        self._settingsWindow.activateWindow()

    # -- tab strip -----------------------------------------------------

    IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"

    def _newTab(self):
        self.openImage()

    def openImage(self, filePath=None):
        """File > Open Image... and the + tab: pick an image, set up how it
        comes in (ImportImageDialog), and open it as a new project. Returns
        the new ProjectController, or None if nothing was opened."""
        import os
        from ..importDialog import ImportImageDialog
        from ..data.imageImport import loadImage

        if filePath is None:
            filePath, _ = QFileDialog.getOpenFileName(self, "Open Image", "", self.IMAGE_FILTER)
            if not filePath:
                return None
        name = os.path.splitext(os.path.basename(filePath))[0]
        try:
            image = loadImage(filePath)
        except (OSError, ValueError) as error:
            MessageWindow.ask(self, "Can't Open That Image", str(error), theme=self.theme)
            return None
        dialog = ImportImageDialog(image, name, theme=self.theme, parent=self)
        dialog.exec()
        if dialog.canvas is None:
            return None
        return self._appController.newProjectFromCanvas(dialog.canvas, name)

    def _selectTab(self, index):
        self._appController.setActiveProject(index)

    def _closeTab(self, index):
        if not (0 <= index < len(self._appController.projectControllers)):
            return
        controller = self._appController.projectControllers[index]
        if not self._confirmDiscardingChanges(controller):
            return
        self._appController.closeProject(index)

    def _closeActiveTabFromMenu(self):
        """File > Close Tab - see MenuBar.closeActiveTabRequested's own
        docstring for why this, not AppController.closeProject directly,
        is what that action is wired to."""
        controller = self._appController.activeController
        if controller is not None:
            self._closeTab(self._appController.projectControllers.index(controller))

    def _rebuildTabs(self):
        activeController = self._appController.activeController
        entries = [
            (controller.project.name, controller is activeController, controller.isDirty)
            for controller in self._appController.projectControllers
        ]
        self._tabBar.setTabs(entries)

    # -- unsaved-changes confirmation -------------------------------------

    def _confirmDiscardingChanges(self, controller):
        """Asks before losing `controller`'s unsaved changes - used
        everywhere a project can be closed (a single tab, via either the
        tab strip's own close button or File > Close Tab, and the whole
        window - see closeEvent below). Returns True if it's fine to
        proceed (nothing was dirty, the user chose Discard, or a chosen
        Save actually went through) - False if the user cancelled or a
        prompted Save As was itself cancelled, meaning the caller must
        abort whatever it was about to do rather than lose anything."""
        if not controller.isDirty:
            return True

        choice = MessageWindow.ask(
            self, "Unsaved Changes",
            f'"{controller.project.name}" has unsaved changes. Save them before closing?',
            choices=("Save", "Discard", "Cancel"), theme=self.theme,
        )
        if choice == "Discard":
            return True
        if choice == "Save":
            return self._saveController(controller)
        return False  # Cancel, or the window closed

    def _saveController(self, controller):
        """Save (prompting for a destination via Save As if `controller`'s
        project has never been saved) - the same two-path logic
        MenuBar._save/_saveAs implement for the *active* project, but
        usable for any controller, since the project a close-confirmation
        prompt is about isn't necessarily the one currently on screen
        (closing a background tab, or every open tab on window close).
        Returns whether the save actually happened."""
        filePath = controller.project.filePath
        if filePath is None:
            filePath, _ = QFileDialog.getSaveFileName(self, "Save Project", "", "Plate-A-Pixel Files (*.pap)")
            if not filePath:
                return False
        controller.save(filePath)
        return True

    def closeEvent(self, event):
        for controller in self._appController.projectControllers:
            if not self._confirmDiscardingChanges(controller):
                event.ignore()
                return
        event.accept()

    # -- AppController signals ------------------------------------------

    def _onProjectOpened(self, controller):
        handler = lambda: self._onProjectEdited(controller)
        controller.selectionChanged.connect(handler)
        controller.paletteChanged.connect(handler)
        controller.viewSettingsChanged.connect(handler)
        controller.meshReady.connect(handler)
        # Edits that only announce meshInvalidated (the paint tools'
        # strokes) would otherwise show no dirty marker until the mesh
        # finished recomputing.
        controller.meshInvalidated.connect(handler)
        # A full rebuild (not just the dirty-only refresh _onProjectEdited
        # gives every other edit signal above) - a save can change the
        # tab's actual label text (Project.save renames the project to
        # match wherever it was saved), which setDirty alone can't reflect.
        controller.nameChanged.connect(self._rebuildTabs)
        self._rebuildTabs()
        # A brand-new ProjectController's mesh is never computed until
        # something edits through editing(affectsMesh=True) - without this,
        # the 3D view stays empty until the user's first height edit.
        controller.rebuildMesh()

    def _onProjectClosed(self, controller):
        self._rebuildTabs()

    def _onActiveProjectChanged(self, controller):
        self._rebuildTabs()
        self._paletteRail.bindProject(controller)
        self._meshSettingsWindow.bindProject(controller)
        if self.canvasArea is not None and hasattr(self.canvasArea, "bindProject"):
            self.canvasArea.bindProject(controller)
        if self.layerCanvasArea is not None and hasattr(self.layerCanvasArea, "bindProject"):
            self.layerCanvasArea.bindProject(controller)
        if self.meshElement is not None and hasattr(self.meshElement, "bindProject"):
            self.meshElement.bindProject(controller)
        self._statusBar.refresh(controller, zoomPercent=self._currentZoomPercent())
        self._menuBar.refreshUndoRedo()
        self._optionsBar.refreshUndoRedo()

    def _onProjectEdited(self, controller):
        if controller in self._appController.projectControllers:
            index = self._appController.projectControllers.index(controller)
            self._tabBar.setDirty(index, controller.isDirty)
        if controller is self._appController.activeController:
            self._statusBar.refresh(controller, zoomPercent=self._currentZoomPercent())
            self._menuBar.refreshUndoRedo()
            self._optionsBar.refreshUndoRedo()

    def _currentZoomPercent(self):
        if self.canvasArea is not None and hasattr(self.canvasArea, "artist"):
            return self.canvasArea.artist.zoom * 100
        return 100
