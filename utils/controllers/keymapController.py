from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QKeySequence

from ..data.preferences import Preferences, COMMANDS


def shortcutsFor(sequence: str):
    """The key sequences an action bound to `sequence` answers to: just
    that one - except a lone symbol ("+", "]"), which also answers with
    Shift held, since on many layouts the symbol is only typed with Shift
    (US "+" is Shift+=) and Qt can report that press as Shift and "+"."""
    shortcuts = [QKeySequence(sequence)]
    if len(sequence) == 1 and not sequence.isalnum() and not sequence.isspace():
        shortcuts.append(QKeySequence(f"Shift+{sequence}"))
    return shortcuts


def _onProject(action):
    """A command handler that runs `action(projectController)` on the
    active project, and does nothing with no project open."""
    def handler(appController):
        controller = appController.activeController
        if controller is not None:
            action(controller)
    return handler


class KeymapController(QObject):
    """Owns the user's Preferences (persisted keybinds) and one QAction
    per known Command (see utils/data/preferences.py), kept in sync with
    them - the single source of truth for both "what shortcut fires
    this" and "what a menu shows next to this item's label", since a
    QAction covers both at once. A view (MenuBar, right now) just adds
    these actions directly rather than building its own parallel ones,
    so there's exactly one shortcut registration per command, not two
    competing for the same key press.

    Each action's handler resolves AppController.activeController at the
    moment it fires - the same pattern ToolController uses for tool
    presses - rather than binding to one fixed CanvasController, since
    which project a command should act on can change while the app is
    open (or be nothing at all, if no project is open, in which case the
    action is simply a no-op)."""

    keybindsChanged = Signal()

    # command id -> what it actually does, given the AppController.
    # Add an entry here (and to preferences.COMMANDS) to make a new
    # command bindable - this is deliberately the only place that maps a
    # command id to real behavior, so "what does this command do" always
    # has exactly one answer. Project commands go through _onProject,
    # which makes them a no-op with no project open; the tool commands
    # work without one.
    _HANDLERS = {
        "undo": _onProject(lambda controller: controller.undo()),
        "redo": _onProject(lambda controller: controller.redo()),
        "selectAll": _onProject(lambda controller: controller.canvasController.selectAll()),
        "deselectAll": _onProject(lambda controller: controller.canvasController.deselectAll()),
        "invertSelection": _onProject(lambda controller: controller.canvasController.invertSelection()),
        "brushSizeUp": lambda app: app.toolController.stepBrushSize(1),
        "brushSizeDown": lambda app: app.toolController.stepBrushSize(-1),
        "nextPaint": lambda app: app.toolController.stepPaintValue(1),
        "previousPaint": lambda app: app.toolController.stepPaintValue(-1),
        "viewCanvas": lambda app: app.toolController.requestView("Canvas"),
        "viewLayer": lambda app: app.toolController.requestView("Layer"),
        "viewMesh": lambda app: app.toolController.requestView("Mesh"),
        "toolBrush": lambda app: app.toolController.selectAction("brush"),
        "toolBucket": lambda app: app.toolController.selectAction("bucket"),
        "toolEyedropper": lambda app: app.toolController.selectAction("eyedropper"),
        "toolSelectBrush": lambda app: app.toolController.setActiveTool("brushSelect"),
        "toolSelectBucket": lambda app: app.toolController.setActiveTool("wand"),
    }

    # Commands no menu lists: AppWindow adds their actions to itself so
    # their shortcuts still fire.
    TOOL_COMMANDS = (
        "brushSizeUp", "brushSizeDown", "nextPaint", "previousPaint",
        "viewCanvas", "viewLayer", "viewMesh",
        "toolBrush", "toolBucket", "toolEyedropper", "toolSelectBrush", "toolSelectBucket",
    )

    def __init__(self, appController, preferences: Preferences = None, parent=None):
        super().__init__(parent)
        self._appController = appController
        self.preferences = preferences or Preferences.load()

        self.actions = {}
        for command in COMMANDS:
            action = QAction(command.label, self)
            action.triggered.connect(lambda checked=False, commandId=command.id: self._trigger(commandId))
            self.actions[command.id] = action
        self._applyShortcuts()

    def _applyShortcuts(self):
        for command in COMMANDS:
            self.actions[command.id].setShortcuts(shortcutsFor(self.preferences.keybind(command.id)))

    def _trigger(self, commandId):
        handler = self._HANDLERS.get(commandId)
        if handler is not None:
            handler(self._appController)

    def setKeybind(self, commandId, sequence):
        """`sequence` is a Qt key-sequence string ("Ctrl+A"), or "" to
        leave the command unbound. Persists immediately - a rebind here
        isn't part of any project, so there's no separate "save" step
        for the user to remember. Raises KeybindConflictError (from
        Preferences.setKeybind), changing nothing, if `sequence` is
        already bound to a different command - it's the caller's job
        (SettingsWindow's KeybindRow, right now) to catch that and tell
        the user, e.g. by reverting whatever UI control they just edited."""
        self.preferences.setKeybind(commandId, sequence)
        self.preferences.save()
        self._applyShortcuts()
        self.keybindsChanged.emit()

    def resetKeybind(self, commandId):
        """Same conflict behavior as setKeybind (see Preferences.
        resetKeybind) - resetting to default can itself collide with
        another command's current binding."""
        self.preferences.resetKeybind(commandId)
        self.preferences.save()
        self._applyShortcuts()
        self.keybindsChanged.emit()
