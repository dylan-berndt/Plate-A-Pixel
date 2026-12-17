from unittest.mock import patch

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QPushButton

from utils.controllers.appController import AppController
from utils.controllers.keymapController import KeymapController
from utils.data.preferences import Preferences, COMMANDS
from utils.ui.elements import MessageWindow, Debouncer
from utils.ui.settingsWindow import SettingsWindow


def _button(widget, text):
    return next(b for b in widget.findChildren(QPushButton) if b.text() == text)


def test_message_window_returns_the_clicked_choice():
    window = MessageWindow("Title", "Text", choices=("Save", "Discard", "Cancel"))
    _button(window, "Discard").click()
    assert window.choice == "Discard"
    assert window.result() == MessageWindow.Accepted


def test_message_window_ask_returns_none_when_closed():
    with patch.object(MessageWindow, "exec", lambda self: self.reject()):
        assert MessageWindow.ask(None, "Title", "Text") is None


def test_debouncer_runs_only_the_latest_call_per_key():
    calls = []
    debouncer = Debouncer(10_000)
    debouncer.call("a", lambda: calls.append(1))
    debouncer.call("a", lambda: calls.append(2))
    debouncer.call("b", lambda: calls.append(3))
    assert calls == []
    debouncer.flush()
    assert sorted(calls) == [2, 3]
    debouncer.flush()
    assert sorted(calls) == [2, 3]


def _settings(tmp_path):
    app = AppController()
    keymap = KeymapController(app, preferences=Preferences(path=str(tmp_path / "preferences.json")))
    return SettingsWindow(keymap), keymap


def test_settings_has_a_field_per_command(tmp_path):
    window, keymap = _settings(tmp_path)
    assert set(window._fields) == {c.id for c in COMMANDS}
    for command in COMMANDS:
        assert window._fields[command.id].keySequence() == QKeySequence(keymap.preferences.keybind(command.id))


def test_settings_rebind_and_reset(tmp_path):
    window, keymap = _settings(tmp_path)
    command = COMMANDS[0]
    window._fields[command.id].setKeySequence(QKeySequence("Ctrl+Shift+Y"))
    window._rebind(command.id)
    assert keymap.preferences.keybind(command.id) == "Ctrl+Shift+Y"
    window._reset(command.id)
    assert keymap.preferences.keybind(command.id) == command.default
    assert window._fields[command.id].keySequence() == QKeySequence(command.default)


def test_settings_conflict_is_reported_and_reverted(tmp_path):
    window, keymap = _settings(tmp_path)
    first, second = COMMANDS[0], COMMANDS[1]
    window._fields[first.id].setKeySequence(QKeySequence(keymap.preferences.keybind(second.id)))
    with patch.object(MessageWindow, "ask") as askMock:
        window._rebind(first.id)
    askMock.assert_called_once()
    assert keymap.preferences.keybind(first.id) == first.default
    assert window._fields[first.id].keySequence() == QKeySequence(first.default)
