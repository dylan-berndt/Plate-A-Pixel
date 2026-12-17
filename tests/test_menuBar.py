from utils.ui.menuBar import ThemedMenu
from utils.ui.base import Theme


def test_themed_menu_paints_without_raising():
    theme = Theme()
    menu = ThemedMenu("File", theme)
    menu.addAction("New From Image...")
    menu.resize(200, 100)
    menu.repaint()  # should not raise
