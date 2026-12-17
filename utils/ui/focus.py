"""Text fields take effect when you click anywhere else.

A QLineEdit only finishes editing (editingFinished: NumberField commits,
a KeyField rebinds, a name is saved) when it loses focus - and most of
the app never takes focus when clicked: the canvas, the panels, labels.
So clicking one of those used to leave the field focused and its text
not applied until you clicked another field. An application-wide filter
clears the focused field's focus on any mouse press outside it."""

from PySide6.QtCore import QObject, QEvent
from PySide6.QtWidgets import QApplication, QKeySequenceEdit, QLineEdit, QWidget


def _fieldOf(focus):
    """The widget that is "the field" for a focused line edit - a
    QKeySequenceEdit's own inner line edit counts as the whole key field."""
    parent = focus.parentWidget()
    return parent if isinstance(parent, QKeySequenceEdit) else focus


class _ClickAwayCommitter(QObject):
    def eventFilter(self, watched, event):
        # The event type first: this sees every event in the app.
        if event.type() != QEvent.MouseButtonPress or not isinstance(watched, QWidget):
            return False
        focus = QApplication.focusWidget()
        # A KeyField (QKeySequenceEdit) holds focus itself, not its inner line edit.
        if isinstance(focus, (QLineEdit, QKeySequenceEdit)):
            field = _fieldOf(focus)
            if watched is not field and not field.isAncestorOf(watched):
                focus.clearFocus()  # -> editingFinished, as tabbing away would
        return False


def installClickAwayCommit(app=None):
    """Installs the filter on the QApplication, once."""
    app = app or QApplication.instance()
    if getattr(app, "_clickAwayCommitter", None) is None:
        app._clickAwayCommitter = _ClickAwayCommitter(app)
        app.installEventFilter(app._clickAwayCommitter)
    return app._clickAwayCommitter
