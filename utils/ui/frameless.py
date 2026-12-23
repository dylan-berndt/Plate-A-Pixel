"""Moving and resizing windows that draw their own title bar (the main
window's menu row, PopupWindow's title strip) instead of the system's."""

from PySide6.QtCore import QObject, QEvent, Qt
from PySide6.QtWidgets import QApplication


def toggleMaximized(window):
    if window.isMaximized():
        window.showNormal()
    else:
        window.showMaximized()


class WindowDragger(QObject):
    """Makes `widget` a handle for moving its window: dragging it starts the
    system move (once the mouse has actually moved, so clicks still reach
    the widget), and a double-click calls `onDoubleClick(window)` if given.
    `canStart(pos)` can rule out parts of the widget, such as menu names."""

    def __init__(self, widget, onDoubleClick=None, canStart=None):
        super().__init__(widget)
        self._widget = widget
        self._onDoubleClick = onDoubleClick
        self._canStart = canStart or (lambda pos: True)
        self._pressPos = None
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind not in (QEvent.MouseButtonPress, QEvent.MouseMove, QEvent.MouseButtonRelease,
                        QEvent.MouseButtonDblClick):
            return False
        pos = event.position().toPoint()
        if kind == QEvent.MouseButtonPress:
            ok = event.button() == Qt.LeftButton and self._canStart(pos)
            self._pressPos = pos if ok else None
        elif kind == QEvent.MouseMove and self._pressPos is not None:
            if (pos - self._pressPos).manhattanLength() >= QApplication.startDragDistance():
                self._pressPos = None
                handle = self._widget.window().windowHandle()
                if handle is not None:
                    handle.startSystemMove()
                return True
        elif kind == QEvent.MouseButtonRelease:
            self._pressPos = None
        elif kind == QEvent.MouseButtonDblClick and self._onDoubleClick is not None and self._canStart(pos):
            self._onDoubleClick(self._widget.window())
            return True
        return False


def edgesAt(pos, width, height, margin):
    """The window edges within `margin` px of `pos` (window coordinates)."""
    edges = Qt.Edge(0)
    if pos.x() < margin:
        edges |= Qt.LeftEdge
    elif pos.x() >= width - margin:
        edges |= Qt.RightEdge
    if pos.y() < margin:
        edges |= Qt.TopEdge
    elif pos.y() >= height - margin:
        edges |= Qt.BottomEdge
    return edges


_CURSORS = {
    Qt.LeftEdge: Qt.SizeHorCursor, Qt.RightEdge: Qt.SizeHorCursor,
    Qt.TopEdge: Qt.SizeVerCursor, Qt.BottomEdge: Qt.SizeVerCursor,
    Qt.TopEdge | Qt.LeftEdge: Qt.SizeFDiagCursor, Qt.BottomEdge | Qt.RightEdge: Qt.SizeFDiagCursor,
    Qt.TopEdge | Qt.RightEdge: Qt.SizeBDiagCursor, Qt.BottomEdge | Qt.LeftEdge: Qt.SizeBDiagCursor,
}


class EdgeResizer(QObject):
    """Resizes a frameless `window` from its outer `margin` px: shows the
    resize cursor there and hands a press to the system's resize. Watches
    the QWindow rather than the widgets, which only see mouse moves while
    tracking.

    Qt can replace a window's QWindow after it's first created - the main
    window's is swapped for an OpenGL one when it's shown, because the 3D
    view is a QOpenGLWidget - so this follows the widget's WinIdChange
    (and Show) and moves onto whichever QWindow is current."""

    def __init__(self, window, margin: int = 2):
        super().__init__(window)
        self._window = window
        self._margin = margin
        self._shownEdges = Qt.Edge(0)
        self._handle = None
        window.installEventFilter(self)
        self._watchHandle()

    def _watchHandle(self):
        handle = self._window.windowHandle()
        if handle is not None and handle is not self._handle:
            handle.installEventFilter(self)
            self._handle = handle

    def _edges(self, event):
        if self._window.isMaximized() or self._window.isFullScreen():
            return Qt.Edge(0)
        return edgesAt(event.position().toPoint(), self._window.width(), self._window.height(), self._margin)

    def _showCursor(self, edges):
        if edges == self._shownEdges:
            return
        if self._shownEdges:
            QApplication.restoreOverrideCursor()
        if edges:
            QApplication.setOverrideCursor(_CURSORS[edges])
        self._shownEdges = edges

    def eventFilter(self, watched, event):
        # The event type first, before touching any attribute: while the
        # window is torn down Qt still sends it events, after Python may
        # have cleared this object's attributes.
        kind = event.type()
        if kind in (QEvent.WinIdChange, QEvent.Show):
            # getattr: a WinIdChange arrives as the window's native
            # handle is destroyed, which can be after that clearing.
            if watched is getattr(self, "_window", None):
                self._watchHandle()
            return False
        if kind == QEvent.MouseMove and not event.buttons():
            self._showCursor(self._edges(event))
        elif kind == QEvent.Leave:
            self._showCursor(Qt.Edge(0))
        elif kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            edges = self._edges(event)
            if edges:
                watched.startSystemResize(edges)
                return True
        return False
