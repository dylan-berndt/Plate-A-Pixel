from PySide6.QtWidgets import (
    QLabel, QLineEdit, QSlider, QPushButton, QComboBox, QDialog, QWidget,
    QHBoxLayout, QVBoxLayout, QButtonGroup, QKeySequenceEdit, QScrollArea, QApplication, QStyle, QProxyStyle,
)
from PySide6.QtCore import Qt, QEvent, QObject, QTimer, QRect, QSize
from PySide6.QtGui import QPainter, QColor, QDoubleValidator, QKeySequence
from .base import *
from .nineSlice import paintBubble, BUBBLE_BORDER
from .sprites import sprite, STANDARD_SCALE
from .frameless import WindowDragger, EdgeResizer, toggleMaximized

# How far text and controls sit in from a column's or bar's edge: the menu
# names, the tool rail's headings and the options bar line up on it.
EDGE_INSET = 3 * STANDARD_SCALE


class Text(QLabel):
    def __init__(self, text, **kwargs):
        super().__init__(text, **kwargs)
        self.setAlignment(Qt.AlignCenter)

    def setStyleSheet(self, styleSheet):
        # QLabel is itself a QFrame subclass, and Qt auto-enables
        # WA_StyledBackground the instant any per-instance stylesheet is
        # set on a widget - without an explicit background property, it
        # then paints an opaque fill from the inherited palette instead
        # of staying transparent (this is exactly what made SectionLabel/
        # MonoText render as a filled pill once nested inside a bordered
        # QFrame card). Every Text subclass here
        # only ever styles font/color, so default to transparent unless
        # the caller's own sheet says otherwise.
        if "background" not in styleSheet:
            styleSheet = f"background: transparent; {styleSheet}"
        super().setStyleSheet(styleSheet)


class SectionLabel(Text):
    """A heading or field label, optionally followed by the drawn "|"."""

    def __init__(self, text, theme: Theme = None, divider: bool = False, **kwargs):
        super().__init__(text, **kwargs)
        theme = theme or Theme()
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setStyleSheet(f"color: {theme.ink};")
        self._divider = sprite("dividers/divider_inline", STANDARD_SCALE) if divider else None
        if divider:
            self.setContentsMargins(0, 0, self._divider.width(), 0)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._divider is not None:
            painter = QPainter(self)
            paintDivider(painter, self.fontMetrics().horizontalAdvance(self.text()), self.height())
            painter.end()


def paintDivider(painter, x, height):
    """The "|" at `x`, on the same rows as the capitals of a line of text
    centred in `height` (the "|" is exactly as tall as they are)."""
    divider = sprite("dividers/divider_inline", STANDARD_SCALE)
    painter.drawPixmap(x, (height - divider.height()) // 2, divider)


class Panel(QWidget):
    """A flat area with one-art-pixel black lines along the given `lines`
    ("left"/"top"/"right"/"bottom"); its layout is inset to clear them."""

    def __init__(self, color: str, lines=(), theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        theme = theme or Theme()
        self._fill = QColor(color)
        self._lineColor = QColor(theme.ink)
        self._insets = [theme.borderWidth if side in lines else 0 for side in ("left", "top", "right", "bottom")]
        self.setContentsMargins(*self._insets)

    def paintEvent(self, event):
        left, top, right, bottom = self._insets
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._lineColor)
        painter.fillRect(self.rect().adjusted(left, top, -right, -bottom), self._fill)
        painter.end()


class ColorSwatch(QWidget):
    """The drawn swatch frame over a flat color."""

    def __init__(self, color: str = "#ffffff", spriteName: str = "palette/swatch_large", **kwargs):
        super().__init__(**kwargs)
        self._frame = sprite(spriteName, STANDARD_SCALE)
        self._color = QColor(color)
        self.setFixedSize(self._frame.size())

    def setColor(self, color: str):
        self._color = QColor(color)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._color)
        painter.drawPixmap(0, 0, self._frame)
        painter.end()


class MonoText(Text):
    """A value readout - RGB triples, coordinates, the layer-height
    number - rather than a label."""

    def __init__(self, text, theme: Theme = None, **kwargs):
        super().__init__(text, **kwargs)
        self.setStyleSheet("background: transparent;")


class Slider(QSlider):
    """A horizontal slider in the bubble art: a cream bubble track, blue up
    to the handle, under a cream bubble handle the height of a button.
    Click or drag anywhere along it to set the value; the wheel and arrow
    keys still step it as a QSlider does."""

    WIDTH = 48 * STANDARD_SCALE
    TRACK = 7 * STANDARD_SCALE
    HANDLE = 7 * STANDARD_SCALE

    def __init__(self, values: tuple, handleValue, defaultValue=None, **kwargs):
        super().__init__(Qt.Horizontal, **kwargs)
        self.setMinimum(values[0])
        self.setMaximum(values[1])
        self.setValue(values[0] if defaultValue is None else defaultValue)
        self.setFixedSize(self.WIDTH, BubbleButton.HEIGHT)
        self.setCursor(Qt.PointingHandCursor)

        self.handleValue = handleValue
        self.valueChanged.connect(self.handleValue)

    def _fraction(self):
        return (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())

    def handleX(self):
        """The handle's left edge, on the art-pixel grid."""
        span = (self.width() - self.HANDLE) // STANDARD_SCALE
        return round(self._fraction() * span) * STANDARD_SCALE

    def valueAt(self, x):
        """The value that puts the handle's middle nearest to `x`."""
        fraction = (x - self.HANDLE / 2) / max(1, self.width() - self.HANDLE)
        fraction = min(1.0, max(0.0, fraction))
        return self.minimum() + round(fraction * (self.maximum() - self.minimum()))

    # QSlider's own mouse handling places the handle where the native
    # style would draw it, not where paintEvent below does.
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self.setValue(self.valueAt(event.position().x()))
        event.accept()

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self.setValue(self.valueAt(event.position().x()))
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.isSliderDown():
            self.setSliderDown(False)
        event.accept()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setOpacity(1 if self.isEnabled() else 0.5)
        x = self.handleX()
        top = (self.height() - self.TRACK) // 2
        paintBubble(painter, QRect(0, top, self.width(), self.TRACK))
        # The blue part is its own bubble, ending under the handle so its
        # round right end never shows (paintBubble sets its own clip, so
        # clipping the full track here wouldn't hold).
        paintBubble(painter, QRect(0, top, x + self.HANDLE, self.TRACK), selected=True)
        paintBubble(painter, QRect(x, 0, self.HANDLE, self.height()))
        painter.end()


class Dropdown(QComboBox):
    """A longer options dropdown (buildOptionWidget falls back to this
    past 4 choices; nothing built into a real tool uses it yet). The popup
    list stays native."""

    def __init__(self, options: dict, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        theme = theme or Theme()
        for label, value in options.items():
            self.addItem(label, value)
        t = BUBBLE_BORDER
        self.setStyleSheet(
            f"QComboBox {{ background: transparent; border: none; padding: 2px {t + 18}px 2px {t + 4}px; }}"
        )

    def paintEvent(self, event):
        painter = QPainter(self)
        paintBubble(painter, self.rect())
        painter.end()
        super().paintEvent(event)


class WindowControls(QWidget):
    """The drawn minimize / maximize / close buttons for whichever window
    they sit in - only those named in `buttons`."""

    ACTIONS = {
        "minimize": ("Minimize", lambda window: window.showMinimized()),
        "maximize": ("Maximize", toggleMaximized),
        "close": ("Close", lambda window: window.close()),
    }

    def __init__(self, buttons=("minimize", "maximize", "close"), **kwargs):
        super().__init__(**kwargs)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2 * STANDARD_SCALE)
        for name in buttons:
            tooltip, action = self.ACTIONS[name]
            layout.addWidget(SpriteButton(
                f"window/{name}", tooltip=tooltip, onClick=lambda checked=False, a=action: a(self.window()),
            ))


class _TitleBar(QWidget):
    """A PopupWindow's dark top strip: the title, the close X, and a handle
    for dragging the window around."""

    def __init__(self, title: str, theme: Theme, **kwargs):
        super().__init__(**kwargs)
        self._fill = QColor(theme.clay950)
        self.setFixedHeight(PopupWindow.TITLE_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3 * STANDARD_SCALE, 0, 3 * STANDARD_SCALE, 0)
        label = Text(title)
        label.setStyleSheet(f"color: {theme.paper};")
        layout.addWidget(label)
        layout.addStretch(1)
        layout.addWidget(WindowControls(("close",)))
        WindowDragger(self)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._fill)
        painter.end()


class PopupWindow(QDialog):
    """A small floating window drawn like the mockup's popups (Mesh
    Settings): a dark title bar with a close X - drag it to move the
    window - over a flat body, the whole window, title bar included,
    inside a black and then a white line. Put the content in `body`, a
    QVBoxLayout. Not modal; Escape closes it."""

    TITLE_HEIGHT = 12 * STANDARD_SCALE

    def __init__(self, title: str, theme: Theme = None, parent=None):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint)
        theme = theme or Theme()
        self.setWindowTitle(title)
        self._colors = [QColor(theme.paper), QColor(theme.ink), QColor(theme.clay400)]

        outer = QVBoxLayout(self)
        frame = 2 * STANDARD_SCALE  # the white line and the black one
        # The frame runs all the way round, title bar included: the bar
        # sits inside it at its full height, so the window is that much
        # taller and the title and close X sit in from the outline.
        outer.setContentsMargins(frame, frame, frame, frame)
        outer.setSpacing(0)
        self._titleBar = _TitleBar(title, theme)
        outer.addWidget(self._titleBar)

        # The body scrolls vertically inside the frame, so the window can be
        # made shorter than its content; it never scrolls sideways - the
        # window's minimum width is the content's (see _fitToContent).
        self._content = QWidget()
        self._content.setAttribute(Qt.WA_TranslucentBackground)
        self.body = QVBoxLayout(self._content)
        pad = 4 * STANDARD_SCALE
        self.body.setContentsMargins(pad, pad, pad, pad)
        self.body.setSpacing(4 * STANDARD_SCALE)
        self._scroll = QScrollArea()
        self._scroll.setWidget(self._content)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet(f"""
            QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}
            QScrollBar:vertical {{ background: {theme.clay500}; width: {self.SCROLLBAR_WIDTH}px; margin: 0; }}
            QScrollBar::handle:vertical {{ background: {theme.ink}; min-height: {6 * STANDARD_SCALE}px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
        """)
        outer.addWidget(self._scroll, 1)
        self._frame = frame
        self._fitted = False
        # Resizable from its edges, like the main window.
        self._edgeResizer = EdgeResizer(self)

    SCROLLBAR_WIDTH = 3 * STANDARD_SCALE
    MIN_BODY_HEIGHT = 30 * STANDARD_SCALE

    def _fitToContent(self):
        """Opens at the content's own size (no taller than the screen), and
        never narrower than the content: it can only be made shorter, and
        then scrolls."""
        hint = self._content.sizeHint()
        width = max(hint.width() + self.SCROLLBAR_WIDTH, self._titleBar.sizeHint().width()) + 2 * self._frame
        chrome = self._titleBar.height() + 2 * self._frame
        self.setMinimumSize(width, chrome + min(self.MIN_BODY_HEIGHT, hint.height()))
        height = chrome + hint.height()
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            height = min(height, screen.availableGeometry().height())
        self.resize(width, height)

    def sizeHint(self):
        hint = self._content.sizeHint()
        return QSize(max(hint.width() + self.SCROLLBAR_WIDTH, self._titleBar.sizeHint().width()) + 2 * self._frame,
                     self._titleBar.sizeHint().height() + hint.height() + 2 * self._frame)

    def showEvent(self, event):
        # Only the first time: after that the window keeps the size it was given.
        if not self._fitted:
            self._fitted = True
            self._fitToContent()
        super().showEvent(event)

    def paintEvent(self, event):
        # White outside, black inside, then the body; the title bar paints
        # over the top of the body.
        painter = QPainter(self)
        for inset, color in enumerate(self._colors):
            d = inset * STANDARD_SCALE
            painter.fillRect(self.rect().adjusted(d, d, -d, -d), color)
        painter.end()


class MessageWindow(PopupWindow):
    """The drawn stand-in for a message box: the text, then one BubbleButton
    per choice. Use `MessageWindow.ask(...)`, which waits for the answer."""

    TEXT_WIDTH = 140 * STANDARD_SCALE

    def __init__(self, title: str, text: str, choices=("OK",), theme: Theme = None, parent=None):
        theme = theme or Theme()
        super().__init__(title, theme=theme, parent=parent)
        self.setModal(True)
        self.choice = None
        message = Text(text)
        message.setAlignment(Qt.AlignLeft)
        message.setWordWrap(True)
        message.setFixedWidth(self.TEXT_WIDTH)
        message.setStyleSheet(f"color: {theme.ink};")
        self.body.addWidget(message)
        self.body.addWidget(row(None, *(
            BubbleButton(choice, onClick=lambda checked=False, c=choice: self._choose(c), theme=theme)
            for choice in choices
        )))

    def _choose(self, choice):
        self.choice = choice
        self.accept()

    @classmethod
    def ask(cls, parent, title: str, text: str, choices=("OK",), theme: Theme = None):
        """Shows the message and returns the chosen label, or None if the
        window was closed instead."""
        window = cls(title, text, choices, theme=theme, parent=parent)
        window.exec()
        return window.choice


class GlyphButton(QPushButton):
    """A borderless one-character button (a tab's X, the new-tab +)."""

    def __init__(self, text: str, onClick=None, color: str = "#ffffff", **kwargs):
        super().__init__(text, **kwargs)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; color: {color}; padding: 0 6px; }}"
        )
        if onClick is not None:
            self.clicked.connect(onClick)


class BubbleButton(QPushButton):
    """The app's bordered text button, drawn with the bubble art (see
    paintBubble): cream, and blue while pressed or checked. `joinLeft`/
    `joinRight` butt it against a neighbour (SegmentedControl)."""

    HEIGHT = 13 * STANDARD_SCALE

    def __init__(self, text: str = "", onClick=None, checkable: bool = False, joinLeft: bool = False,
                 joinRight: bool = False, padding: str = "0 6px 0 8px", theme: Theme = None, **kwargs):
        super().__init__(text, **kwargs)
        theme = theme or Theme()
        self._joins = {"joinLeft": joinLeft, "joinRight": joinRight}
        self.setCheckable(checkable)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.HEIGHT)
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; color: {theme.ink}; padding: {padding}; }}"
        )
        if onClick is not None:
            self.clicked.connect(onClick)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setOpacity(1 if self.isEnabled() else 0.5)
        paintBubble(painter, self.rect(), selected=self.isChecked() or self.isDown(), **self._joins)
        painter.end()
        super().paintEvent(event)


class TextButton(QPushButton):
    """A flat button that is just its text - or a sprite, with `spriteName`
    - underlined with a short brown line, and optionally followed by the
    drawn "|" (Edit..., the layer +/-, the colour swap)."""

    def __init__(self, text: str = "", onClick=None, spriteName: str = None, divider: bool = True,
                 tooltip: str = "", theme: Theme = None, **kwargs):
        super().__init__(text, **kwargs)
        theme = theme or Theme()
        self._sprite = sprite(spriteName, STANDARD_SCALE) if spriteName else None
        self._lineColor = QColor(theme.clay500)
        self._dividerWidth = sprite("dividers/divider_inline", STANDARD_SCALE).width() if divider else 0
        self.setToolTip(tooltip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(BubbleButton.HEIGHT)
        self.setStyleSheet(f"""
            QPushButton {{
                background: transparent; border: none; color: {theme.ink}; text-align: left;
                padding: 0 {self._dividerWidth}px 0 0;
            }}
        """)
        if self._sprite is not None:
            self.setFixedWidth(self._sprite.width() + self._dividerWidth)
        if onClick is not None:
            self.clicked.connect(onClick)

    def _contentWidth(self):
        if self._sprite is not None:
            return self._sprite.width()
        return self.fontMetrics().horizontalAdvance(self.text())

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        width = self._contentWidth()
        if self._sprite is not None:
            painter.drawPixmap(0, (self.height() - self._sprite.height()) // 2, self._sprite)
        painter.fillRect(0, self.height() - STANDARD_SCALE, width, STANDARD_SCALE, self._lineColor)
        if self._dividerWidth:
            paintDivider(painter, width, self.height())
        painter.end()


class SpriteButton(QPushButton):
    """A button that is just a sprite (undo/redo) - faded when disabled."""

    def __init__(self, spriteName: str, onClick=None, tooltip: str = "", **kwargs):
        super().__init__(**kwargs)
        self._sprite = sprite(spriteName, STANDARD_SCALE)
        self.setFixedSize(self._sprite.size())
        self.setToolTip(tooltip)
        self.setCursor(Qt.PointingHandCursor)
        if onClick is not None:
            self.clicked.connect(onClick)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setOpacity(1 if self.isEnabled() else 0.5)
        self._paintSprite(painter)
        painter.end()

    def _paintSprite(self, painter):
        painter.drawPixmap(0, 0, self._sprite)


class ToolTileButton(SpriteButton):
    """A checkable tool-rail button: the sprite on a flat tile with a drop
    shadow, and the drawn white corners around it while checked."""

    SHADOW = 2 * STANDARD_SCALE

    def __init__(self, spriteName: str, theme: Theme = None, **kwargs):
        super().__init__(spriteName, **kwargs)
        theme = theme or Theme()
        self._tileColor = QColor(theme.clay300)
        self._shadowColor = QColor(theme.clay500)
        self.setCheckable(True)
        # The shadow is the tile moved by SHADOW, and one art pixel larger.
        grow = self.SHADOW + STANDARD_SCALE
        self.setFixedSize(self._sprite.width() + grow, self._sprite.height() + grow)

    def _paintSprite(self, painter):
        painter.fillRect(self.rect().adjusted(self.SHADOW, self.SHADOW, 0, 0), self._shadowColor)
        painter.fillRect(self._sprite.rect(), self._tileColor)
        super()._paintSprite(painter)
        if self.isChecked():
            painter.drawPixmap(0, 0, sprite("tools/active_corners", STANDARD_SCALE))


class TickToggle(QPushButton):
    """A label, the "|", and the drawn round tick box - Contiguous,
    Diagonals."""

    def __init__(self, label: str, checked: bool = False, onToggle=None, theme: Theme = None, **kwargs):
        super().__init__(label, **kwargs)
        theme = theme or Theme()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self._dividerWidth = sprite("dividers/divider_inline", STANDARD_SCALE).width()
        box = sprite("controls/radio_off", STANDARD_SCALE)
        self.setStyleSheet(f"""
            QPushButton {{
                background: transparent; border: none; color: {theme.ink}; text-align: left;
                padding: 0 {self._dividerWidth + box.width()}px 0 0;
            }}
            QPushButton:disabled {{ color: {theme.clay600}; }}
        """)
        if onToggle is not None:
            self.toggled.connect(onToggle)

    def paintEvent(self, event):
        super().paintEvent(event)
        box = sprite("controls/radio_on" if self.isChecked() else "controls/radio_off", STANDARD_SCALE)
        x = self.width() - box.width()
        painter = QPainter(self)
        paintDivider(painter, x - self._dividerWidth, self.height())
        painter.setOpacity(1.0 if self.isEnabled() else 0.4)
        painter.drawPixmap(x, (self.height() - box.height()) // 2, box)
        painter.end()


# -- grouped controls --------------------------------------------------------

class SegmentedControl(QWidget):
    """A row of joined, mutually-exclusive BubbleButtons - the tools' Mode,
    the Mesh panel's Solid/Hollow - from a {label: value} dict."""

    def __init__(self, options: dict, selected=None, onChange=None, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        self.onChange = onChange
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons = {}
        for index, (label, value) in enumerate(options.items()):
            button = BubbleButton(
                label, checkable=True, joinLeft=index > 0, joinRight=index < len(options) - 1, theme=theme,
                onClick=lambda checked, v=value: self._select(v),
            )
            button.setChecked(value == selected)
            layout.addWidget(button)
            self._group.addButton(button)
            self._buttons[value] = button

    def _select(self, value):
        if self.onChange is not None:
            self.onChange(value)

    def setValue(self, value):
        button = self._buttons.get(value)
        if button is not None:
            button.setChecked(True)


class _TextCursorStyle(QProxyStyle):
    """The system's style, with a text cursor one art pixel wide."""

    def pixelMetric(self, metric, option=None, widget=None):
        if metric == QStyle.PM_TextCursorWidth:
            return STANDARD_SCALE
        return super().pixelMetric(metric, option, widget)


class BubbleLineEdit(QLineEdit):
    """A text field drawn with the bubble art."""

    def __init__(self, text: str = "", theme: Theme = None, **kwargs):
        super().__init__(text, **kwargs)
        theme = theme or Theme()
        self._cursorStyle = _TextCursorStyle()  # kept: setStyle doesn't hold on to it
        self.setStyle(self._cursorStyle)
        self.setFrame(False)
        t = BUBBLE_BORDER
        # 2px at the sides, and 1px more below than above, puts the text on
        # the art-pixel grid, centred in the bubble's face as drawn.
        self.setStyleSheet("QLineEdit { background: transparent; border: none; padding: 2px 2px 3px 2px; }")
        self.setTextMargins(t + 2, t, t + 2, t)

    def paintEvent(self, event):
        painter = QPainter(self)
        paintBubble(painter, self.rect())
        painter.end()
        super().paintEvent(event)


class KeyField(QKeySequenceEdit):
    """A shortcut field in the bubble art: click it and press one key chord
    (one chord only - nothing here uses multi-step sequences, and allowing
    them makes it easy to record one by accident). Its clear button
    unbinds."""

    WIDTH = 60 * STANDARD_SCALE

    def __init__(self, sequence=None, theme: Theme = None, **kwargs):
        super().__init__(sequence or QKeySequence(), **kwargs)
        theme = theme or Theme()
        self.setMaximumSequenceLength(1)
        self.setClearButtonEnabled(True)
        self.setFixedSize(self.WIDTH, BubbleButton.HEIGHT)
        t = BUBBLE_BORDER
        self.setContentsMargins(t + 2, t, t, t)
        self.setStyleSheet(f"QLineEdit {{ background: transparent; border: none; color: {theme.ink}; }}")

    def paintEvent(self, event):
        painter = QPainter(self)
        paintBubble(painter, self.rect())
        painter.end()


class NumberField(BubbleLineEdit):
    """A short typed-number field (Mesh Settings). Calls `onChange(value)`
    when an edit is finished (Enter or leaving the field) and on each
    mouse-wheel notch, which steps the value by `step`. Values are rounded
    to `decimals` places and shown without trailing zeros."""

    def __init__(self, onChange=None, step: float = 1, minimum: float = 0, maximum: float = 1e6, decimals: int = 0,
                 width: int = 20 * STANDARD_SCALE, theme: Theme = None, **kwargs):
        super().__init__("", theme=theme, **kwargs)
        self._onChange = onChange
        self._step = step
        self._minimum = minimum
        self._maximum = maximum
        self._decimals = decimals
        self._value = minimum
        self.setFixedSize(width, BubbleButton.HEIGHT)
        # Left-aligned, and 1px more margin on the right: a number too long to
        # fit is scrolled 1px extra, for the cursor, and the odd width makes
        # up for it, so it's cut off between art pixels rather than in one.
        self.setTextMargins(BUBBLE_BORDER, BUBBLE_BORDER, BUBBLE_BORDER + 1, BUBBLE_BORDER)
        validator = QDoubleValidator(minimum, maximum, decimals, self)
        validator.setNotation(QDoubleValidator.StandardNotation)
        self.setValidator(validator)
        self.editingFinished.connect(self._commitText)

    def value(self):
        return self._value

    def setValue(self, value):
        """Shows `value` without calling onChange."""
        self._value = value
        self.setText(f"{value:g}")

    def _commit(self, value):
        value = min(self._maximum, max(self._minimum, round(value, self._decimals) if self._decimals else round(value)))
        changed = value != self._value
        self.setValue(value)
        if changed and self._onChange is not None:
            self._onChange(value)

    def _commitText(self):
        try:
            self._commit(float(self.text()))
        except ValueError:
            self.setValue(self._value)

    def wheelEvent(self, event):
        notches = event.angleDelta().y() / 120
        if notches:
            self._commit(self._value + notches * self._step)
        event.accept()


class Debouncer(QObject):
    """Holds back calls until `ms` has passed with no newer call under the
    same key, so spinning a NumberField's wheel makes one edit (one undo
    step, one mesh rebuild) rather than one per notch. A newer call
    replaces the pending one; `flush()` runs everything pending now - for
    when the project they were meant for is about to change."""

    def __init__(self, ms: int, parent=None):
        super().__init__(parent)
        self._ms = ms
        self._timers = {}
        self._pending = {}

    def call(self, key, fn):
        self._pending[key] = fn
        timer = self._timers.get(key)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(self._ms)
            timer.timeout.connect(lambda k=key: self._fire(k))
            self._timers[key] = timer
        timer.start()

    def pending(self):
        """Whether any call is still waiting."""
        return bool(self._pending)

    def _fire(self, key):
        fn = self._pending.pop(key, None)
        if fn is not None:
            fn()

    def flush(self):
        for key, timer in self._timers.items():
            if timer.isActive():
                timer.stop()
                self._fire(key)


class _ViewModeButton(QPushButton):
    """One Canvas/Layer/Mesh tab: the sprite is its left end, and the
    sprite's last column repeated is the rest of it. Each tab tucks OVERLAP
    under the next one, as drawn, so its fill shows in the next tab's
    rounded corner."""

    OVERLAP = 3 * STANDARD_SCALE

    def __init__(self, text: str, theme: Theme, **kwargs):
        super().__init__(text, **kwargs)
        self._active = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(sprite("controls/view_tab_active", STANDARD_SCALE).height())
        self.setStyleSheet(
            # The text sits high in the tab, as drawn (art rows 2-6 of 12).
            f"QPushButton {{ background: transparent; border: none; color: {theme.ink}; padding: 0 8px 6px 10px; }}"
        )

    def setActive(self, active: bool):
        self._active = active
        self.update()

    def paintEvent(self, event):
        cap = sprite("controls/view_tab_active" if self._active else "controls/view_tab_inactive", STANDARD_SCALE)
        column = cap.copy(cap.width() - STANDARD_SCALE, 0, STANDARD_SCALE, cap.height())
        painter = QPainter(self)
        painter.drawPixmap(0, 0, cap)
        painter.drawTiledPixmap(self.rect().adjusted(cap.width(), 0, 0, 0), column)
        painter.end()
        super().paintEvent(event)


class ViewModeTabs(QWidget):
    """The Canvas/Layer/Mesh switcher, floating over the top-right corner of
    its parent (the work area) rather than laid out beside the views, and
    following that corner as the parent resizes.

    Give it no background of its own: only the tabs should show over
    whatever view is behind."""

    def __init__(self, modes=("2D", "3D"), active=None, onChange=None, theme: Theme = None, **kwargs):
        super().__init__(**kwargs)
        theme = theme or Theme()
        self._theme = theme
        self._onChange = onChange
        self._active = active if active is not None else modes[0]

        # Plain (non-checkable) buttons, not a QButtonGroup of checkables -
        # a checkable button toggles itself off on a second click, which
        # would let the user click the active tab into an unselected
        # state; restyling by hand on every click sidesteps that instead
        # of fighting Qt's default toggle behavior.
        self._buttons = {}
        for mode in modes:
            button = _ViewModeButton(mode, theme, parent=self)
            button.clicked.connect(lambda checked=False, m=mode: self._select(m))
            self._buttons[mode] = button

        self._applyStyles()
        self._place()
        if self.parentWidget() is not None:
            self.parentWidget().installEventFilter(self)

    def _place(self):
        # Placed by hand, not by a layout: each tab but the last is OVERLAP
        # wider than its text needs and tucked that far under the next one
        # (created later, so drawn on top). Nothing else sizes or positions
        # this widget either - it's in no layout.
        x = 0
        buttons = list(self._buttons.values())
        for index, button in enumerate(buttons):
            width = button.sizeHint().width()
            overlap = _ViewModeButton.OVERLAP if index < len(buttons) - 1 else 0
            button.setGeometry(x, 0, width + overlap, button.height())
            x += width
        self.setFixedSize(x, buttons[0].height())
        if self.parentWidget() is not None:
            self.move(self.parentWidget().width() - self.width(), 0)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize:
            self._place()
        return False

    def showEvent(self, event):
        super().showEvent(event)
        # Re-adjust on first real show, not just at construction: some
        # styles/platforms don't finish resolving an instance stylesheet's
        # font metrics until the widget is actually polished for display,
        # which can leave the construction-time adjustSize() sized off an
        # only-provisional sizeHint.
        self._place()

    def _applyStyles(self):
        for mode, button in self._buttons.items():
            button.setActive(mode == self._active)

    def _select(self, mode):
        if mode != self._active:
            self._active = mode
            self._applyStyles()
            if self._onChange is not None:
                self._onChange(mode)

    def setActive(self, mode):
        if mode in self._buttons and mode != self._active:
            self._active = mode
            self._applyStyles()


DIRTY_MARK = "*"  # the unsaved-changes mark next to a tab's project name


class Tab(Panel):
    """One project tab. `dirty` shows a mark next to the project's name
    (ProjectController.isDirty)."""

    # A long project name is cut short with "..." past this width (the full
    # name is the tab's tooltip), so one tab can't take over the strip.
    MAX_LABEL_WIDTH = 80 * STANDARD_SCALE

    def __init__(self, label: str, active: bool = False, dirty: bool = False,
                 onSelect=None, onClose=None, theme: Theme = None, **kwargs):
        theme = theme or Theme()
        super().__init__(theme.clay500 if active else theme.clay700, theme=theme, **kwargs)
        self._onSelect = onSelect

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 2, 0)
        layout.setSpacing(4)
        self.labelText = Text(label)
        self._dirtyMark = Text("")
        for text in (self.labelText, self._dirtyMark):
            text.setStyleSheet(f"color: {theme.paper};")
            layout.addWidget(text)
        self.labelText.setText(self._shortened(label))
        if self.labelText.text() != label:
            self.setToolTip(label)
        self.setDirty(dirty)
        if onClose is not None:
            layout.addWidget(GlyphButton("X", onClick=onClose, color=theme.paper))

    def _shortened(self, label):
        """`label`, or as much of it as fits MAX_LABEL_WIDTH followed by
        "..." (plain dots: the pixel font may have no ellipsis character)."""
        metrics = self.labelText.fontMetrics()
        if metrics.horizontalAdvance(label) <= self.MAX_LABEL_WIDTH:
            return label
        text = label
        while text and metrics.horizontalAdvance(text.rstrip() + "...") > self.MAX_LABEL_WIDTH:
            text = text[:-1]
        return text.rstrip() + "..."

    def setDirty(self, dirty: bool):
        self._dirtyMark.setText(DIRTY_MARK if dirty else "")

    def mousePressEvent(self, event):
        if self._onSelect is not None:
            self._onSelect()
        super().mousePressEvent(event)


class TabBar(Panel):
    """The project-tab strip. `setTabs` takes the full list of
    (label, active, dirty) tuples and rebuilds; call it from
    AppController.projectOpened/projectClosed/activeProjectChanged. A
    dirty-only refresh (no structural change) can go through setDirty
    instead of a full rebuild."""

    HEIGHT = 14 * STANDARD_SCALE  # including the line above and below

    def __init__(self, onSelect=None, onClose=None, onNewTab=None, theme: Theme = None, **kwargs):
        theme = theme or Theme()
        super().__init__(theme.clay800, ("top", "bottom"), theme=theme, **kwargs)
        self._theme = theme
        self._onSelect = onSelect
        self._onClose = onClose
        self._tabs = []
        self.setFixedHeight(self.HEIGHT)

        # The tabs scroll sideways when they don't fit: a scroll area with no
        # visible scrollbar, moved by the mouse wheel over the strip (see
        # eventFilter) and kept on the active tab.
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._strip = QWidget()
        self._strip.setAutoFillBackground(False)
        self._layout = QHBoxLayout(self._strip)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(3 * STANDARD_SCALE)
        self._scroll = QScrollArea()
        self._scroll.setWidget(self._strip)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setAutoFillBackground(False)
        self._scroll.viewport().setAutoFillBackground(False)
        self._scroll.viewport().installEventFilter(self)
        # Far more stretch than the spacer after "+": the strip takes the room it
        # needs (up to its tabs' width - see _refit) before the spacer gets any.
        outer.addWidget(self._scroll, 100)
        # Outside the scrolling strip, so it never scrolls out of view: right
        # after the tabs while they fit, pinned beside the strip when not.
        self._newTabButton = GlyphButton("+", onClick=onNewTab, color=theme.paper)
        outer.addWidget(self._newTabButton)
        outer.addStretch(1)

    def eventFilter(self, watched, event):
        # The wheel scrolls the tabs sideways (the strip has no other use for it).
        if event.type() == QEvent.Wheel:
            delta = event.angleDelta()
            step = delta.y() if delta.y() else delta.x()
            bar = self._scroll.horizontalScrollBar()
            bar.setValue(bar.value() - step)
            return True
        return False

    def setTabs(self, entries):
        """entries: list of (label, active, dirty)."""
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            # deleteLater(), not setParent(None) - see the identical note
            # in ToolOptionsBar._rebuild. Not identical in one way that
            # matters, though: unlike that layout (which only ever holds
            # disposable rows), this one also holds _newTabButton, a
            # single persistent widget re-added at the end of every call
            # rather than recreated - deleteLater()-ing it here too would
            # still let it be re-added lower down in *this* call (the
            # actual deletion is deferred to the next event-loop tick),
            # but the very next setTabs() call would be reusing a Python
            # wrapper around an already-destroyed C++ object, raising
            # "Internal C++ object already deleted" the moment it's
            # touched again (addWidget, or this same deleteLater()).
            if widget is not None and widget is not self._newTabButton:
                widget.deleteLater()

        self._tabs = []
        for index, (label, active, dirty) in enumerate(entries):
            tab = Tab(
                label, active=active, dirty=dirty,
                # Tab calls onSelect directly in mousePressEvent (no Qt
                # signal involved), so no bool ever lands in `i` there.
                # onClose does reach GlyphButton.clicked though, which
                # passes its checked:bool positionally to any connected
                # callable declaring a parameter - the leading `checked`
                # absorbs that so `i` still falls through to its default.
                onSelect=(lambda i=index: self._onSelect(i)) if self._onSelect else None,
                onClose=(lambda checked=False, i=index: self._onClose(i)) if self._onClose else None,
                theme=self._theme,
            )
            self._layout.addWidget(tab)
            self._tabs.append(tab)
        active = next((tab for tab, (_, isActive, _) in zip(self._tabs, entries) if isActive), None)
        self._refit()
        # Again once the new tabs are laid out (their real size isn't known
        # until Qt has polished them), bringing the active one into view.
        QTimer.singleShot(0, lambda: self._refit(active))

    def _refit(self, active=None):
        """The strip only as wide as its tabs, up to all the room there is,
        so "+" sits right after them while they fit; then `active` scrolled
        into view."""
        try:
            self._strip.adjustSize()
            self._scroll.setMaximumWidth(self._strip.sizeHint().width())
            if active is not None:
                self._scroll.ensureWidgetVisible(active, 0, 0)
        except RuntimeError:
            pass  # replaced by a newer setTabs before this ran

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._refit)

    def setDirty(self, index: int, dirty: bool):
        if 0 <= index < len(self._tabs):
            self._tabs[index].setDirty(dirty)


# -- Options-schema-driven controls -----------------------------------------

def row(*widgets, spacing: int = 4) -> QWidget:
    """`widgets` side by side. A None among them is a stretch: whatever
    follows it is pushed to the right end of the row's width."""
    container = QWidget()
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    for widget in widgets:
        if widget is None:
            layout.addStretch(1)
        else:
            layout.addWidget(widget)
    return container


def labelled(label: str, *widgets, theme: Theme = None, alignRight: bool = False) -> QWidget:
    """"Label |" followed by `widgets`, as one row - with `alignRight`, the
    label stays left and the widgets go to the right end."""
    return row(SectionLabel(label, theme=theme, divider=True), *((None,) if alignRight else ()), *widgets)


def buildOptionWidget(option, currentValue, onChange, theme: Theme = None):
    """Builds the right widget for one Tool Options entry (see
    utils/tools/tool.py's Options dataclass) generically off its
    optionType, so a new tool's options bar never needs hand-written UI -
    only a schema. A "dropdown" with a handful of choices (Wand's 4-way
    selection mode) reads better as a SegmentedControl than an actual
    combo box, matching the mockup; a longer dropdown falls back to a
    real one."""
    theme = theme or Theme()

    if option.optionType == "dropdown":
        if len(option.options) <= 4:
            return labelled(
                option.name, SegmentedControl(option.options, selected=currentValue, onChange=onChange, theme=theme),
                theme=theme,
            )
        dropdown = Dropdown(option.options, theme=theme)
        index = dropdown.findData(currentValue)
        if index >= 0:
            dropdown.setCurrentIndex(index)
        dropdown.currentIndexChanged.connect(lambda i: onChange(dropdown.itemData(i)))
        return labelled(option.name, dropdown, theme=theme)

    if option.optionType == "checkbox":
        return TickToggle(option.name, checked=bool(currentValue), onToggle=onChange, theme=theme)

    if option.optionType == "slider":
        # One row - label, slider, value field - not stacked, so this
        # option never changes the tool options bar's height relative to
        # any other option type (a dropdown/checkbox row and a slider row
        # used to be different heights, which made the whole window
        # resize - and the tool rail along with it, since it has no fixed
        # height of its own - just from switching tools).
        bounds = (option.options.get("Minimum", 0), option.options.get("Maximum", 100))
        slider = Slider(bounds, onChange, defaultValue=currentValue)

        valueField = NumberField(onChange=lambda value: slider.setValue(int(value)),
                                 minimum=bounds[0], maximum=bounds[1], theme=theme)
        valueField.setValue(slider.value())
        slider.valueChanged.connect(valueField.setValue)

        return labelled(option.name, slider, valueField, theme=theme)

    raise NotImplementedError(f"No widget for option type '{option.optionType}'")
