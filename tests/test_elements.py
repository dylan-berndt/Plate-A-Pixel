from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QWidget

from utils.ui.elements import (
    TabBar, TickToggle, BubbleButton, BubbleLineEdit, SegmentedControl, SpriteButton, Dropdown, ViewModeTabs,
)


def test_tab_bar_survives_repeated_set_tabs_with_deferred_deletion_flushed():
    # Regression: setTabs() used to deleteLater() every widget currently
    # in its layout to clear it for a rebuild, including _newTabButton -
    # a single persistent widget re-added at the end of *every* call
    # rather than recreated. That queues its actual C++ object for
    # destruction on the next event-loop pass; once that fires, the next
    # setTabs() call reuses (and tries to deleteLater() or addWidget())
    # a Python wrapper around an already-deleted object, raising
    # "Internal C++ object (GlyphButton) already deleted" - exactly what
    # happened switching project tabs in a real running app, where the
    # event loop gets to actually process events between calls.
    bar = TabBar(onSelect=lambda i: None, onClose=lambda i: None, onNewTab=lambda: None)

    for i in range(5):
        bar.setTabs([("Project A", i % 2 == 0, False), ("Project B", i % 2 == 1, True)])
        # Forces the deferred deletion right away instead of leaving it
        # to whenever the ambient event loop happens to get to it -
        # deterministic, rather than relying on processEvents() timing.
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)  # should not raise

    assert bar._layout.count() == 4  # 2 tabs + the persistent new-tab button + the trailing stretch


# -- buttons -------------------------------------------------------------------

def test_tick_toggle_reports_its_state_and_paints_both():
    states = []
    toggle = TickToggle("Contiguous", onToggle=states.append)
    toggle.grab()
    toggle.click()
    toggle.grab()
    assert states == [True]


def test_bubble_button_paints_and_fires_on_click():
    calls = []
    button = BubbleButton("Reset", onClick=lambda: calls.append(True))
    button.grab()
    button.click()
    assert calls == [True]


def test_segmented_control_selects_one_and_joins_only_inner_sides():
    picked = []
    control = SegmentedControl({"A": 1, "B": 2, "C": 3}, selected=1, onChange=picked.append)
    control._buttons[3].click()

    assert picked == [3]
    assert [b.isChecked() for b in control._buttons.values()] == [False, False, True]
    assert [tuple(b._joins.values()) for b in control._buttons.values()] == [
        (False, True), (True, True), (True, False),
    ]


def test_sprite_button_is_the_size_of_its_sprite():
    button = SpriteButton("controls/button_undo")
    assert button.size().toTuple() == (30, 26)
    button.setEnabled(False)
    button.grab()


def test_bubble_line_edit_paints_and_keeps_its_text():
    edit = BubbleLineEdit("hello")
    edit.grab()
    assert edit.text() == "hello"


def test_dropdown_paints_without_raising():
    dropdown = Dropdown({"One": 1, "Two": 2})
    dropdown.resize(120, 24)
    dropdown.repaint()  # should not raise
    assert dropdown.currentData() == 1


def test_view_mode_tabs_active_button_tracks_setActive():
    tabs = ViewModeTabs(modes=("Canvas", "Layer", "Mesh"), active="Canvas")
    assert tabs._buttons["Canvas"]._active is True
    assert tabs._buttons["Layer"]._active is False

    tabs.setActive("Layer")

    assert tabs._buttons["Canvas"]._active is False
    assert tabs._buttons["Layer"]._active is True


def test_view_mode_tabs_stay_in_the_parents_top_right_corner():
    parent = QWidget()
    parent.resize(400, 300)
    tabs = ViewModeTabs(modes=("Canvas", "Layer"), parent=parent)
    parent.show()
    parent.resize(700, 300)
    assert tabs.geometry().right() == parent.width() - 1
    assert tabs.y() == 0


# -- slider and the slider option row ------------------------------------------

def test_slider_ends_map_to_its_minimum_and_maximum():
    from utils.ui.elements import Slider
    slider = Slider((1, 35), lambda v: None, defaultValue=10)
    assert slider.valueAt(0) == 1
    assert slider.valueAt(slider.width()) == 35
    slider.setValue(1)
    assert slider.handleX() == 0
    slider.setValue(35)
    assert slider.handleX() == slider.width() - Slider.HANDLE
    slider.grab()


def test_slider_click_sets_the_value_under_the_pointer():
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtTest import QTest
    from utils.ui.elements import Slider
    seen = []
    slider = Slider((1, 35), seen.append, defaultValue=1)
    QTest.mouseClick(slider, Qt.LeftButton, Qt.NoModifier, QPointF(slider.width() - 1, 5).toPoint())
    assert slider.value() == 35
    assert seen[-1] == 35


def test_slider_option_keeps_its_number_field_in_step():
    from utils.tools.tool import Options
    from utils.ui.elements import Slider, NumberField, buildOptionWidget
    chosen = []
    widget = buildOptionWidget(Options("Brush Size", "slider", {"Minimum": 1, "Maximum": 35}), 4, chosen.append)
    slider = widget.findChild(Slider)
    field = widget.findChild(NumberField)
    assert field.text() == "4"

    slider.setValue(9)
    assert field.text() == "9"

    field.setText("50")  # past the maximum
    field.editingFinished.emit()
    assert slider.value() == 35 and field.text() == "35"
    assert chosen[-1] == 35