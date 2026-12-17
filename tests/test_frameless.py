from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from utils.controllers.appController import AppController
from utils.ui.appWindow import AppWindow
from utils.ui.elements import WindowControls, PopupWindow
from utils.ui.frameless import edgesAt, WindowDragger


def test_edges_at_the_window_border():
    def at(x, y):
        return edgesAt(QPoint(x, y), 100, 80, 4)

    assert at(50, 40) == Qt.Edge(0)
    assert at(1, 40) == Qt.LeftEdge
    assert at(99, 40) == Qt.RightEdge
    assert at(50, 0) == Qt.TopEdge
    assert at(50, 79) == Qt.BottomEdge
    assert at(0, 79) == Qt.BottomEdge | Qt.LeftEdge
    assert at(96, 3) == Qt.TopEdge | Qt.RightEdge


def _buttons(controls):
    return {button.toolTip(): button for button in controls.findChildren(QWidget) if button.toolTip()}


def test_window_controls_act_on_their_own_window():
    window = QWidget()
    controls = WindowControls(parent=window)
    window.show()
    buttons = _buttons(controls)
    assert set(buttons) == {"Minimize", "Maximize", "Close"}

    buttons["Maximize"].click()
    assert window.isMaximized()
    buttons["Maximize"].click()
    assert not window.isMaximized()
    buttons["Close"].click()
    assert not window.isVisible()


def test_window_controls_only_build_the_named_buttons():
    assert set(_buttons(WindowControls(("close",)))) == {"Close"}


def test_popup_title_bar_closes_the_popup():
    popup = PopupWindow("Test")
    popup.show()
    _buttons(popup)["Close"].click()
    assert not popup.isVisible()


def test_dragger_double_click_respects_can_start():
    calls = []
    handle = QWidget()
    handle.resize(100, 20)
    WindowDragger(handle, onDoubleClick=calls.append, canStart=lambda pos: pos.x() > 50)
    QTest.mouseDClick(handle, Qt.LeftButton, pos=QPoint(10, 10))
    assert calls == []
    QTest.mouseDClick(handle, Qt.LeftButton, pos=QPoint(80, 10))
    assert calls == [handle]


def test_main_window_is_frameless_with_controls_in_the_menu_row():
    appController = AppController()
    window = AppWindow(appController)
    assert window.windowFlags() & Qt.FramelessWindowHint
    assert isinstance(window.menuBar().cornerWidget(Qt.TopRightCorner), WindowControls)

