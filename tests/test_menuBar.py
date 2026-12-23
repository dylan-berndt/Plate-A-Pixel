from utils.ui.menuBar import ThemedMenu
from utils.ui.base import Theme


def test_themed_menu_paints_without_raising():
    theme = Theme()
    menu = ThemedMenu("File", theme)
    menu.addAction("Open Image...")
    menu.resize(200, 100)
    menu.repaint()  # should not raise


def test_file_menu_names_the_two_kinds_of_open_apart():
    from utils.controllers.appController import AppController
    from utils.ui.menuBar import MenuBar
    menuBar = MenuBar(AppController())
    fileMenu = menuBar.actions()[0].menu()
    labels = [action.text() for action in fileMenu.actions() if not action.isSeparator()]
    assert labels[:2] == ["Open Image...", "Open Project..."]


def test_the_glow_covers_the_name_and_not_its_divider():
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QColor, QMouseEvent
    from PySide6.QtWidgets import QApplication
    from utils.controllers.appController import AppController
    from utils.ui.menuBar import MenuBar
    bar = MenuBar(AppController())
    bar.resize(300, MenuBar.HEIGHT)
    bar.show()
    plain = bar.grab().toImage()
    edit = bar.actions()[1]
    rect = bar.actionGeometry(edit)
    over = QPointF(rect.center())
    QApplication.sendEvent(bar, QMouseEvent(QEvent.MouseMove, over, bar.mapToGlobal(over), Qt.NoButton, Qt.NoButton,
                                            Qt.NoModifier))
    assert bar.activeAction() is edit
    glowing = bar.grab().toImage()
    glow = lambda y: [x for x in range(bar.width()) if QColor(plain.pixel(x, y)) != QColor(glowing.pixel(x, y))]
    divider = rect.right() + 1 - MenuBar.PADDING_RIGHT + MenuBar.DIVIDER_GAP
    top, bottom = glow(0), glow(bar.height() - 1)
    assert top == bottom == list(range(rect.x(), top[-1] + 1))  # the bar's full height
    assert rect.center().x() < top[-1] < divider
    bar.close()
