"""Qt side of code intelligence: background indexing and the suggestion popup.

* :class:`CodeIntel` owns a :class:`~forgem.core.symbols.ProjectIndex`,
  re-indexes the project in a worker thread (on open, after saving, after a
  build) and answers the editor's questions: where is ``name`` defined, what
  to show on hover, which completions fit a prefix, where an ``#include``
  points.
* :class:`CompletionPopup` is the suggestion list shown under the cursor
  (Ctrl+Space, or by itself after three letters): a coloured badge per kind
  (ƒ function, # macro, T type, S struct, E enum constant, v variable, m
  member, k keyword, w word from this file), the name, its signature, and a
  details line with the declaration and documentation of the selected entry.
  It never takes the keyboard focus: the editor forwards Up/Down/PgUp/PgDn,
  Enter/Tab (accept) and Esc while it is open.
"""

from __future__ import annotations

import html
import os

from PySide6.QtCore import QObject, QRect, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QListWidget, QListWidgetItem, QVBoxLayout

from forgem.core.symbols import ProjectIndex, Symbol, include_at, keyword_candidates, resolve_include
from forgem.ui import themes, transient

#: kind -> (letter, palette role).  Colours come from the theme's syntax colours, so a
#: function badge has the colour functions have in the editor.
BADGE_ROLES = {
    "function": ("ƒ", "function"), "prototype": ("ƒ", "function"), "macro": ("#", "preproc"),
    "type": ("T", "type"), "struct": ("S", "type"), "enum": ("E", "type"),
    "enumerator": ("E", "number"), "variable": ("v", "string"), "extern": ("v", "string"),
    "member": ("m", "register"), "label": ("L", "label"), "keyword": ("k", "keyword"), "word": ("w", "text_muted"),
    "local": ("l", "accent"), "param": ("p", "accent"),
}
_ICON_CACHE: dict[tuple[str, str], QIcon] = {}


def badge(kind: str) -> tuple[str, str]:
    """(letter, colour) of a symbol kind in the current theme."""
    letter, role = BADGE_ROLES.get(kind, ("?", "text_muted"))
    return letter, getattr(themes.current().p, role)


class _Badges(dict):
    """``BADGES[kind]`` -> (letter, colour), always in the current theme's colours."""

    def __getitem__(self, kind):
        return badge(kind)

    def get(self, kind, default=None):
        return badge(kind) if kind in BADGE_ROLES else default

    def __contains__(self, kind):
        return kind in BADGE_ROLES


BADGES = _Badges()


def badge_icon(kind: str) -> QIcon:
    letter, color = badge(kind)
    key = (kind, color)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    pm = QPixmap(36, 36)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    bg = QColor(c)
    bg.setAlpha(46)
    p.setBrush(bg)
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(2, 2, 32, 32, 7, 7)
    p.setPen(c)
    f = QFont()
    f.setBold(True)
    f.setPixelSize(20)
    p.setFont(f)
    p.drawText(QRect(0, 0, 36, 36), Qt.AlignCenter, letter)
    p.end()
    _ICON_CACHE[key] = QIcon(pm)
    return _ICON_CACHE[key]


class _IndexWorker(QThread):
    done = Signal(int)

    def __init__(self, index: ProjectIndex, parent=None) -> None:
        super().__init__(parent)
        self.index = index

    def run(self) -> None:
        self.done.emit(self.index.refresh())


class CodeIntel(QObject):
    """Project-wide symbol knowledge for every open editor."""

    indexed = Signal(int, int)     # files, names

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.index = ProjectIndex()
        self.project = None
        self._worker: _IndexWorker | None = None
        self._again = False

    # ------------------------------------------------------------ indexing
    def set_project(self, project, gcc: str = "") -> None:
        self.project = project
        self.index = ProjectIndex()
        if project is not None:
            self.index.configure(project, gcc)
            self.refresh()

    def refresh(self) -> None:
        """Re-index in the background (only changed files are read again)."""
        if self.project is None:
            return
        if self._worker is not None:
            self._again = True
            return
        self._worker = _IndexWorker(self.index, self)
        self._worker.done.connect(self._finished)
        self._worker.start()

    def refresh_now(self) -> None:
        """Index synchronously (tests, small projects)."""
        self.wait()
        if self.project is not None:
            self.index.refresh()

    def wait(self, ms: int = 10000) -> None:
        """Let a running background index finish (before quitting or a synchronous refresh)."""
        if self._worker is not None:
            self._worker.wait(ms)

    def shutdown(self) -> None:
        self._again = False
        self.wait()

    def _finished(self, _scanned: int) -> None:
        self._worker = None
        self.indexed.emit(len(self.index.files), len(self.index.by_name))
        if self._again:
            self._again = False
            self.refresh()

    def update_text(self, path: str, text: str) -> None:
        if path and path.lower().endswith((".c", ".h", ".cpp", ".hpp", ".cc", ".s", ".asm")):
            self.index.update_file(path, text)

    # ------------------------------------------------------------- queries
    def include_target(self, line_text: str, current_file: str) -> tuple[str, str]:
        """(resolved path, header name) for an ``#include`` line; path "" when not found."""
        inc = include_at(line_text)
        if not inc:
            return "", ""
        name, angle = inc
        return resolve_include(name, current_file, self.index.include_dirs, self.index.system_dirs, angle), name

    def definitions(self, name: str, from_file: str) -> list[Symbol]:
        return self.index.definitions(name, from_file)

    def local_hover_html(self, sym: Symbol) -> str:
        letter, color = badge(sym.kind)
        what = "parameter" if sym.kind == "param" else "local variable"
        return (f"<span style='color:{color};font-weight:bold'>{letter} {what}</span> &nbsp;"
                f"<span style='color:gray'>of {html.escape(sym.scope)}()</span>"
                f"<pre style='margin:4px 0'>{html.escape(sym.signature)}</pre>"
                f"<span style='color:gray'>line {sym.line} · Ctrl+click or F12 to go there</span>")

    def hover_html(self, name: str, from_file: str) -> str:
        defs = self.index.definitions(name, from_file)
        if not defs:
            return ""
        best = defs[0]
        letter, color = badge(best.kind)
        sig = html.escape(best.signature or best.name)
        scope = f" &nbsp;<span style='color:gray'>in {html.escape(best.scope)}</span>" if best.scope else ""
        doc = self.index.doc_for(name)
        doc_html = f"<p style='margin-top:6px'>{html.escape(doc).replace(chr(10), '<br>')}</p>" if doc else ""
        where = f"{html.escape(os.path.relpath(best.file, self._root()) if self._inside(best.file) else best.file)}" \
                f":{best.line}"
        more = len({(d.file, d.line) for d in defs}) - 1
        more_html = f" · {more} more place(s)" if more > 0 else ""
        return (f"<span style='color:{color};font-weight:bold'>{letter} {best.kind}</span>{scope}"
                f"<pre style='margin:4px 0'>{sig}</pre>{doc_html}"
                f"<span style='color:gray'>{where}{more_html} · Ctrl+click or F12 to open</span>")

    def _root(self) -> str:
        return self.project.directory if self.project else os.getcwd()

    def _inside(self, path: str) -> bool:
        return path.startswith(self._root() + os.sep)

    def completions(self, prefix: str, document_words: set[str], members: bool = False,
                    limit: int = 80, locals_: list[Symbol] | None = None,
                    member_of: str = "") -> list[tuple[str, str, str, Symbol | None]]:
        """(name, kind, detail, symbol) candidates for a typed prefix.

        Order: the function's own parameters and local variables first (they are
        what you most often mean), then project/library symbols, keywords, and
        other words of the file.  After ``obj.``/``obj->`` the members of
        ``obj``'s struct type (``member_of``) come first.
        """
        from forgem.core.symbols import member_owner_names
        out: list[tuple[str, str, str, Symbol | None]] = []
        seen: set[str] = set()
        p = prefix.lower()

        def matches(name: str) -> bool:
            return name != prefix and (not p or p in name.lower())

        def rank(name: str):
            return (not name.startswith(prefix), not name.lower().startswith(p), name.lower())

        if not members:
            for s in sorted((x for x in (locals_ or []) if matches(x.name)), key=lambda x: rank(x.name)):
                out.append((s.name, s.kind, s.signature, s))
                seen.add(s.name)
        cands = self.index.complete(prefix, limit + 40, members=members)
        if members and member_of:
            owners = member_owner_names(self.index, member_of)
            own = []
            for name in {c.name for c in cands} | {x.name for xs in self.index.by_name.values() for x in xs
                                                    if x.kind == "member" and x.scope in owners}:
                sym = next((x for x in self.index.by_name.get(name, []) if x.kind == "member" and x.scope in owners),
                           None)
                if sym and matches(name):
                    own.append(sym)
            for s in sorted(own, key=lambda x: rank(x.name)):
                out.append((s.name, s.kind, s.signature, s))
                seen.add(s.name)
        for s in cands:
            if s.name == prefix or s.name in seen:
                continue
            out.append((s.name, s.kind, s.signature, s))
            seen.add(s.name)
        if not members:
            for k in keyword_candidates(prefix):
                if k not in seen:
                    out.append((k, "keyword", "C keyword / standard type", None))
                    seen.add(k)
        for w in sorted(document_words):
            if w not in seen and w != prefix and len(w) > 2 and w.lower().startswith(p):
                out.append((w, "word", "used in this file", None))
                seen.add(w)
        return out[:limit]


class CompletionPopup(QFrame):
    """Suggestion list + details line; driven by the editor's keystrokes."""

    def __init__(self, editor) -> None:
        # A child overlay of the main window, not a separate tool-tip window: it can't
        # outlive the window being minimized or another application taking over.
        super().__init__(transient.overlay_host(editor))
        self.setObjectName("completionPopup")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        transient.register(self)
        self.editor = editor
        self.list = QListWidget()
        self.list.setObjectName("completionList")
        self.list.setIconSize(QSize(18, 18))
        self.list.setUniformItemSizes(True)
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.itemClicked.connect(lambda _it: self.accept())
        self.list.currentRowChanged.connect(self._show_details)
        self.details = QLabel()
        self.details.setObjectName("completionDetails")
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.RichText)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 1)
        lay.setSpacing(0)
        lay.addWidget(self.list)
        lay.addWidget(self.details)
        self.items: list[tuple[str, str, str, Symbol | None]] = []
        self.prefix = ""
        self.resize(560, 300)

    def show_items(self, items, prefix: str, rect: QRect) -> None:
        self.items = items
        self.prefix = prefix
        self.list.clear()
        mono = QFont(self.editor.font())
        for name, kind, detail, _sym in items:
            it = QListWidgetItem(badge_icon(kind), f"{name}    {self._short(detail, name)}")
            it.setFont(mono)
            it.setToolTip(detail or name)
            self.list.addItem(it)
        if not items:
            self.hide()
            return
        self.list.setCurrentRow(0)
        rows = min(10, len(items))
        h = rows * (self.list.sizeHintForRow(0) + 2) + 64
        if not transient.may_show(self.editor.viewport()):
            self.hide()
            return
        host = transient.overlay_host(self.editor)
        if self.parentWidget() is not host:
            self.setParent(host)
        self.resize(min(560, max(260, host.width() - 8)), min(h, max(80, host.height() - 8)))
        below = host.mapFromGlobal(self.editor.viewport().mapToGlobal(rect.bottomLeft()))
        top = host.mapFromGlobal(self.editor.viewport().mapToGlobal(rect.topLeft())).y()
        self.move(transient.place_in(host, self.size(), below, top))
        self.raise_()
        self.show()

    @staticmethod
    def _short(detail: str, name: str) -> str:
        if not detail:
            return ""
        d = " ".join(detail.replace(name, "", 1).split()) if len(detail) > len(name) else detail
        d = d.replace("#define", "").strip() or detail
        return d if len(d) < 64 else d[:61] + "…"

    def _show_details(self, row: int) -> None:
        if not (0 <= row < len(self.items)):
            self.details.clear()
            return
        name, kind, detail, sym = self.items[row]
        t = themes.current()
        where = f"<br><span style='color:{t.dim_text}'>{html.escape(os.path.basename(sym.file))}:{sym.line}</span>" \
            if sym else ""
        doc = f"<br>{html.escape(sym.doc.splitlines()[0])}" if sym and sym.doc else ""
        self.details.setText(f"<b>{html.escape(kind)}</b> &nbsp;<code>{html.escape(detail or name)}</code>"
                             f"{doc}{where}")

    def move_selection(self, delta: int) -> None:
        n = self.list.count()
        if n:
            self.list.setCurrentRow(max(0, min(n - 1, self.list.currentRow() + delta)))

    def current(self):
        r = self.list.currentRow()
        return self.items[r] if 0 <= r < len(self.items) else None

    def accept(self) -> None:
        item = self.current()
        self.hide()
        if item:
            self.editor.insert_completion(item[0], item[1], item[3])
