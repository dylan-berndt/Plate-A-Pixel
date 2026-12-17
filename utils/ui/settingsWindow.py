from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence

from .base import Theme
from .elements import PopupWindow, MessageWindow, SectionLabel, BubbleButton, KeyField, labelled
from ..data.preferences import COMMANDS, KeybindConflictError


class SettingsWindow(PopupWindow):
    """Edit > Settings...: one row per Command (see utils/data/preferences.py)
    to rebind its shortcut, or Reset it to the default. Edits apply at once
    through KeymapController, so there's nothing to save or cancel.

    A shortcut another command already has is refused (KeybindConflictError)
    rather than letting two commands share a key: the row says which
    command has it and goes back to what's still bound."""

    def __init__(self, keymapController, theme: Theme = None, parent=None):
        theme = theme or Theme()
        super().__init__("Settings", theme=theme, parent=parent)
        self._theme = theme
        self._keymapController = keymapController
        self._fields = {}
        self.body.addWidget(SectionLabel("Keybinds", theme=theme))
        for command in COMMANDS:
            field = KeyField(self._bound(command.id), theme=theme)
            field.editingFinished.connect(lambda c=command: self._rebind(c.id))
            reset = BubbleButton("Reset", onClick=lambda checked=False, c=command: self._reset(c.id), theme=theme)
            self._fields[command.id] = field
            self.body.addWidget(labelled(command.label, field, reset, theme=theme), 0, Qt.AlignLeft)

    def _bound(self, commandId):
        return QKeySequence(self._keymapController.preferences.keybind(commandId))

    def _apply(self, commandId, change):
        try:
            change()
        except KeybindConflictError as error:
            MessageWindow.ask(
                self, "Shortcut In Use",
                f"{error.sequence} is already bound to \"{error.conflictingLabel}\". Choose a different "
                "shortcut, or clear that command's binding first.",
                theme=self._theme,
            )
        # Whatever is actually bound now - the refused change never applied.
        self._fields[commandId].setKeySequence(self._bound(commandId))

    def _rebind(self, commandId):
        sequence = self._fields[commandId].keySequence().toString()
        self._apply(commandId, lambda: self._keymapController.setKeybind(commandId, sequence))

    def _reset(self, commandId):
        self._apply(commandId, lambda: self._keymapController.resetKeybind(commandId))
