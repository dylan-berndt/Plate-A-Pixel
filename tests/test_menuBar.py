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
