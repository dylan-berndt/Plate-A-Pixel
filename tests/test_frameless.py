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



def test_edge_resizer_follows_a_recreated_native_window():
    # Regression: the main window's QWindow is replaced when it's shown
    # (the 3D view makes it an OpenGL window), and the resizer used to
    # stay on the old one - no resize cursor, no resizing.
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    from utils.ui.frameless import EdgeResizer

    window = QWidget()
    window.setWindowFlags(Qt.FramelessWindowHint)
    window.resize(200, 150)
    resizer = EdgeResizer(window)  # held: a collected wrapper loses its attributes
    window.winId()
    first = window.windowHandle()
    window.destroy()  # what a surface-type switch does: a new QWindow on the next show
    window.show()
    assert QTest.qWaitForWindowExposed(window)
    assert window.windowHandle() is not first

    def hover(x, y):
        # A plain no-button move: QTest's own mouse helpers carry button
        # state over from earlier tests (a double-click leaves one "held").
        point = QPointF(x, y)
        event = QMouseEvent(QEvent.MouseMove, point, window.mapToGlobal(point), Qt.NoButton, Qt.NoButton,
                            Qt.NoModifier)
        QApplication.sendEvent(window.windowHandle(), event)

    hover(199, 75)
    try:
        cursor = QApplication.overrideCursor()
        assert cursor is not None and cursor.shape() == Qt.SizeHorCursor
    finally:
        hover(100, 75)
    assert QApplication.overrideCursor() is None
    del resizer


def test_popups_resize_down_to_their_content_width_and_scroll_vertically():
    from PySide6.QtWidgets import QApplication
    from utils.ui.elements import SectionLabel
    popup = PopupWindow("Tall")
    for i in range(30):
        popup.body.addWidget(SectionLabel(f"A fairly long row of settings text {i}"))
    popup.show()
    QApplication.processEvents()
    natural = popup.width()
    popup.resize(50, 200)
    QApplication.processEvents()
    assert popup.width() == natural  # never narrower than its content
    assert popup.height() == 200
    assert popup._scroll.verticalScrollBar().isVisible()
    assert not popup._scroll.horizontalScrollBar().isVisible()