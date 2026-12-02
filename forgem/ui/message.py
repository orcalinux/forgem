"""ForgeM message dialogs: one component for every question, notice and error.

Replaces ``QMessageBox``, whose dialogs looked like a different program (a native "?"
graphic, stock icons) and clipped their buttons: ``QMessageBox`` fixes its own size
before the style sheet's button padding is known, so a longer label - the desktop's
"Close without Saving" - was squeezed to the button's minimum width.

Here nothing has a fixed width.  Each button is at least as wide as its label needs
(font metrics + padding, :func:`fit_button`), the text column is measured from its
content, and the dialog takes the size its layout asks for.

Structure (``DESIGN.md`` › Dialogs)::

    [badge]  Title                                   semibold, the question or the fact
             Message                                 what happened / what will happen
             Detail                                  optional, secondary colour
    ─────────────────────────────────────────────
    [Destructive]                [Secondary] [Primary]     footer band

* the badge is a Lucide icon on a soft circle in the kind's colour (info, question,
  warning, error, success, save) - never a native graphic;
* the primary action is filled cobalt, Cancel is neutral, a destructive action is
  restrained red text and sits apart on the left;
* Escape, the window's close button and :meth:`reject` all mean the *escape* choice
  (Cancel), so closing a dialog never silently does something;
* Enter activates the default button, which is always a safe one.

Helpers: :func:`info`, :func:`warning`, :func:`error`, :func:`confirm`, :func:`ask_save`,
and :func:`ask` for anything else.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from forgem.ui import themes
from forgem.ui.design import SPACE, alpha
from forgem.ui.icons import icon

#: kind -> (icon name, palette role of its colour)
KINDS = {
    "info": ("info", "accent"),
    "question": ("question", "accent"),
    "save": ("save", "accent"),
    "success": ("ok", "success"),
    "warning": ("warning", "warning"),
    "danger": ("warning", "error"),
    "error": ("error", "error"),
}

TEXT_MIN_W = 300          # the text column wraps between these widths
TEXT_MAX_W = 460
BUTTON_MIN_W = 84


@dataclass(frozen=True)
class Button:
    key: str                  # what ask() returns when it is clicked
    label: str
    variant: str = "secondary"   # "primary", "secondary" or "danger"


def fit_button(button: QPushButton, minimum: int = BUTTON_MIN_W) -> int:
    """Give a button at least the width its label needs (style padding included) and return it.

    ``sizeHint`` of a polished button includes the style sheet's padding and border; it is
    the content-aware width, so labels are never clipped whatever the font or scale."""
    button.ensurePolished()
    fm = QFontMetrics(button.font())
    need = max(minimum, button.sizeHint().width(), fm.horizontalAdvance(button.text()) + 2 * SPACE["lg"] + 6)
    button.setMinimumWidth(need)
    button.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
    return need


def badge_pixmap(kind: str, side: int = 40, dpr: float = 1.0) -> QPixmap:
    """The kind's icon on a soft circle of its colour."""
    name, role = KINDS.get(kind, KINDS["info"])
    p = themes.current().p
    color = getattr(p, role)
    pm = QPixmap(round(side * dpr), round(side * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    qp = QPainter(pm)
    try:
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(Qt.NoPen)
        tint = QColor(color)
        tint.setAlphaF(0.15 if themes.current().dark else 0.11)
        qp.setBrush(tint)
        qp.drawEllipse(QRectF(0, 0, side, side))
        glyph = round(side * 0.5)
        ic = icon(name, color)
        off = (side - glyph) / 2
        ic.paint(qp, round(off), round(off), glyph, glyph)
    finally:
        qp.end()
    return pm


class ForgeMessage(QDialog):
    """A ForgeM message dialog.  :attr:`choice` is the key of the button that closed it."""

    def __init__(self, parent: QWidget | None, kind: str, title: str, text: str = "", detail: str = "",
                 buttons: tuple[Button, ...] = (Button("ok", "OK", "primary"),), default: str | None = None,
                 escape: str | None = None, window_title: str = "", rich: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("forgeMessage")
        self.setWindowTitle(window_title or title)
        self.setModal(True)
        self.setProperty("kind", kind)
        self.setProperty("_forgem_polished", True)          # its own layout: the dialog polisher keeps out
        keys = [b.key for b in buttons]
        self.escape_key = escape if escape in keys else ("cancel" if "cancel" in keys else keys[-1])
        self.choice = self.escape_key
        self.buttons: dict[str, QPushButton] = {}

        # ---- body: badge + text column
        self.badge = QLabel()
        self.badge.setObjectName("messageBadge")
        dpr = parent.devicePixelRatioF() if parent is not None else 1.0
        self.badge.setPixmap(badge_pixmap(kind, 40, max(1.0, dpr)))
        self.badge.setFixedSize(40, 40)
        self.title = QLabel(title)
        self.title.setObjectName("messageTitle")
        self.text = QLabel(text)
        self.text.setObjectName("messageText")
        self.detail = QLabel(detail)
        self.detail.setObjectName("messageDetail")
        fmt = Qt.RichText if rich else Qt.PlainText
        for lab in (self.title, self.text, self.detail):
            lab.setTextFormat(Qt.PlainText if lab is self.title else fmt)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._fit_text(rich)
        col = QVBoxLayout()
        col.setContentsMargins(0, SPACE["xxs"], 0, 0)
        col.setSpacing(SPACE["sm"])
        col.addWidget(self.title)
        col.addWidget(self.text)
        col.addWidget(self.detail)
        col.addStretch(1)
        body = QHBoxLayout()
        body.setContentsMargins(SPACE["xxl"], SPACE["xxl"] - 2, SPACE["xxl"], SPACE["xl"] + 2)
        body.setSpacing(SPACE["xl"])
        body.addWidget(self.badge, 0, Qt.AlignTop)
        body.addLayout(col, 1)

        # ---- footer: destructive on the left, secondary + primary on the right
        footer = QFrame()
        footer.setObjectName("messageFooter")
        flay = QHBoxLayout(footer)
        flay.setContentsMargins(SPACE["xxl"], SPACE["lg"], SPACE["xxl"], SPACE["lg"])
        flay.setSpacing(SPACE["md"])
        danger = [b for b in buttons if b.variant == "danger"]
        rest = [b for b in buttons if b.variant != "danger"]
        if len(buttons) > 2:
            for spec in danger:
                flay.addWidget(self._make_button(spec))
            flay.addStretch(1)
            ordered = rest
        else:
            flay.addStretch(1)
            ordered = list(buttons)
        ordered.sort(key=lambda b: b.variant in ("primary", "danger"))      # the main action last
        for spec in ordered:
            flay.addWidget(self._make_button(spec))

        default_key = default if default in self.buttons else next(
            (b.key for b in buttons if b.variant == "primary"), self.escape_key)
        for key, b in self.buttons.items():
            b.setDefault(key == default_key)
            b.setAutoDefault(True)
        self.default_key = default_key

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(body)
        lay.addWidget(footer)
        lay.setSizeConstraint(QLayout.SetFixedSize)          # exactly what the content needs
        for lab in (self.title, self.text, self.detail):
            lab.setHidden(not lab.text())
        self.buttons[default_key].setFocus()

    # ------------------------------------------------------------------ building
    def _make_button(self, spec: Button) -> QPushButton:
        b = QPushButton(spec.label)
        b.setObjectName(f"message_{spec.key}")
        if spec.variant == "primary":
            b.setProperty("primary", True)
        elif spec.variant == "danger":
            b.setProperty("variant", "danger")
        b.clicked.connect(lambda _=False, k=spec.key: self._choose(k))
        fit_button(b)
        self.buttons[spec.key] = b
        return b

    def _fit_text(self, rich: bool) -> None:
        """Measure the text column from its content, then let the labels wrap inside it.

        Plain text that needs more than one line gets a *balanced* width (lines of similar
        length, no orphan word on the last line).  Rich detail (lists, tables) keeps its
        natural width; the sentence above it wraps instead of widening the dialog."""
        import math
        labels = [lab for lab in (self.title, self.text, self.detail) if lab.text()]
        natural = {}
        for lab in labels:
            lab.setWordWrap(False)
            lab.ensurePolished()
            natural[lab] = lab.sizeHint().width()
        if rich:
            width = max([TEXT_MIN_W] + [w for lab, w in natural.items() if lab is not self.text])
            if self.text in natural:
                width = max(width, min(TEXT_MAX_W, natural[self.text]))
            for lab in labels:
                lab.setWordWrap(True)
                lab.setFixedWidth(width)
            return
        widest = max(natural.values(), default=TEXT_MIN_W)
        if widest <= TEXT_MAX_W:
            width = max(TEXT_MIN_W, widest + 2)
        else:
            lines = math.ceil(widest / TEXT_MAX_W)
            width = max(TEXT_MIN_W, min(TEXT_MAX_W, math.ceil(widest / lines * 1.06)))
        for lab in labels:
            lab.setWordWrap(True)
            lab.setFixedWidth(width)
            lab.setAccessibleName(lab.text())
            lab.setToolTip(lab.text())
            fm = QFontMetrics(lab.font())
            parts = []
            advance = 0
            for char in lab.text():
                char_width = fm.horizontalAdvance(char)
                if not char.isspace() and advance + char_width > width - 12:
                    parts.append("\u200b")
                    advance = 0
                parts.append(char)
                advance = 0 if char.isspace() else advance + char_width
            lab.setText("".join(parts))

    # ------------------------------------------------------------------ outcome
    def _choose(self, key: str) -> None:
        self.choice = key
        if key == self.escape_key:
            super().reject()
        else:
            self.accept()

    def reject(self) -> None:           # Escape, the title bar's close button
        self.choice = self.escape_key
        super().reject()

    def run(self) -> str:
        self.adjustSize()
        self.exec()
        return self.choice


# ---------------------------------------------------------------------- helpers
def ask(parent, kind: str, title: str, text: str = "", detail: str = "",
        buttons: tuple[Button, ...] = (Button("cancel", "Cancel"), Button("ok", "OK", "primary")),
        default: str | None = None, escape: str | None = None, window_title: str = "", rich: bool = False) -> str:
    """Show a message and return the key of the chosen button (the escape key when dismissed)."""
    dialog = ForgeMessage(parent, kind, title, text, detail, buttons, default, escape, window_title, rich)
    try:
        return dialog.run()
    finally:
        dialog.deleteLater()


def info(parent, title: str, text: str = "", detail: str = "", window_title: str = "", rich: bool = False) -> None:
    ask(parent, "info", title, text, detail, (Button("ok", "OK", "primary"),), window_title=window_title, rich=rich)


def warning(parent, title: str, text: str = "", detail: str = "", window_title: str = "") -> None:
    ask(parent, "warning", title, text, detail, (Button("ok", "OK", "primary"),), window_title=window_title)


def error(parent, title: str, text: str = "", detail: str = "", window_title: str = "") -> None:
    ask(parent, "error", title, text, detail, (Button("ok", "OK", "primary"),), window_title=window_title)


def confirm(parent, title: str, text: str = "", detail: str = "", action: str = "OK", cancel: str = "Cancel",
            destructive: bool = False, kind: str | None = None, window_title: str = "") -> bool:
    """Ask to go ahead with something.  A destructive action is red and *not* the Enter
    default: Enter (and Escape) cancel, so a reflex key press never erases anything."""
    buttons = (Button("cancel", cancel), Button("ok", action, "danger" if destructive else "primary"))
    return ask(parent, kind or ("danger" if destructive else "question"), title, text, detail, buttons,
               default="cancel" if destructive else "ok", escape="cancel", window_title=window_title) == "ok"


def save_changes_dialog(parent, filename: str, path: str = "") -> ForgeMessage:
    """The unsaved-changes dialog (not shown yet): Don't Save · Cancel · Save."""
    detail = "If you don't save, your changes to this file will be lost."
    dialog = ForgeMessage(
        parent, "save", "Save your changes?",
        f"“{filename}” has changes that have not been saved.", detail,
        (Button("discard", "Don't Save", "danger"), Button("cancel", "Cancel"), Button("save", "Save", "primary")),
        default="save", escape="cancel", window_title="Unsaved changes")
    if path:
        dialog.text.setToolTip(path)
        dialog.text.setAccessibleDescription(path)
    return dialog


def ask_save(parent, filename: str, path: str = "") -> str:
    """``"save"``, ``"discard"`` (only when Don't Save was clicked) or ``"cancel"``."""
    dialog = save_changes_dialog(parent, filename, path)
    try:
        return dialog.run()
    finally:
        dialog.deleteLater()
