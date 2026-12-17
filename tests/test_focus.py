from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget

from utils.ui.elements import KeyField, NumberField
from utils.ui.focus import installClickAwayCommit


def _window(*fields):
    """A window holding `fields` and a plain widget that never takes focus
    (like the canvas or a panel)."""
    window = QWidget()
    layout = QVBoxLayout(window)
    for field in fields:
        layout.addWidget(field)
    elsewhere = QWidget()
    elsewhere.setFixedSize(80, 40)
    layout.addWidget(elsewhere)
    window.show()
    window.activateWindow()
    QTest.qWaitForWindowExposed(window)
    return window, elsewhere


def _focus(widget):
    widget.setFocus()
    QApplication.processEvents()
    assert QApplication.focusWidget() is widget


def test_clicking_something_that_never_takes_focus_commits_the_field():
    installClickAwayCommit()
    committed = []
    field = NumberField(onChange=committed.append, maximum=100)
    field.setValue(4)
    window, elsewhere = _window(field)
    _focus(field)
    field.selectAll()
    QTest.keyClicks(field, "12")
    assert committed == []  # still typing

    QTest.mouseClick(elsewhere, Qt.LeftButton)

    assert committed == [12]
    assert not field.hasFocus()


def test_clicking_inside_the_field_keeps_editing():
    installClickAwayCommit()
    committed = []
    field = NumberField(onChange=committed.append, maximum=100)
    window, elsewhere = _window(field)
    _focus(field)
    QTest.keyClicks(field, "7")
    QTest.mouseClick(field, Qt.LeftButton)
    assert field.hasFocus() and committed == []


def test_a_key_field_counts_as_one_field_with_its_inner_parts():
    installClickAwayCommit()
    keyField = KeyField()
    window, elsewhere = _window(keyField)
    inner = keyField.findChild(QLineEdit)
    _focus(keyField)  # a QKeySequenceEdit holds focus itself
    QTest.mouseClick(inner, Qt.LeftButton)  # inside: still recording
    assert keyField.hasFocus()
    QTest.mouseClick(elsewhere, Qt.LeftButton)
    assert not keyField.hasFocus()


def test_installing_twice_keeps_one_filter():
    assert installClickAwayCommit() is installClickAwayCommit()
