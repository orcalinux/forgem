"""Several carets in one editor.

The editor's own text cursor stays the *primary* caret; :class:`MultiCursor` holds the
*extra* ones.  While there are extras, typing, deleting, Enter, Tab, caret movement and the
clipboard act on every caret, and each key press is a single undo step.  Any change that did
not come from here (Undo, a line command, Replace) ends multi-caret editing, so a stale
caret can never receive text.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QTextCursor, QTextDocument
from PySide6.QtWidgets import QApplication

_MOVES = {Qt.Key_Left: (QTextCursor.Left, QTextCursor.WordLeft),
          Qt.Key_Right: (QTextCursor.Right, QTextCursor.WordRight),
          Qt.Key_Up: (QTextCursor.Up, QTextCursor.Up),
          Qt.Key_Down: (QTextCursor.Down, QTextCursor.Down),
          Qt.Key_Home: (QTextCursor.StartOfLine, QTextCursor.Start),
          Qt.Key_End: (QTextCursor.EndOfLine, QTextCursor.End)}
_MODIFIER_KEYS = (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr, Qt.Key_CapsLock,
                  Qt.Key_NumLock)


def _span(cursor: QTextCursor) -> tuple[int, int]:
    return cursor.selectionStart(), cursor.selectionEnd()


def _overlaps(first: QTextCursor, second: QTextCursor) -> bool:
    (a, b), (c, d) = _span(first), _span(second)
    if (a, b) == (c, d):
        return True
    if a == b:
        return c <= a <= d
    if c == d:
        return a <= c <= b
    return a < d and c < b


class MultiCursor:
    def __init__(self, editor) -> None:
        self.editor = editor
        self.extras: list[QTextCursor] = []
        self._editing = False
        self._revision = 0
        #: the last edit was typing ending in this character (None: something else happened since)
        self._typed: str | None = None
        editor.textChanged.connect(self._text_changed)

    def __bool__(self) -> bool:
        return bool(self.extras)

    def cursors(self) -> list[QTextCursor]:
        """Every caret, the primary one first."""
        return [self.editor.textCursor(), *self.extras]

    # ------------------------------------------------------------ adding and removing
    def clear(self) -> None:
        self._typed = None
        if self.extras:
            self.extras = []
            self._changed()

    def toggle_at(self, position: int) -> None:
        """Alt+Click: add a caret at ``position``, or remove the one that is there."""
        primary = self.editor.textCursor()
        for index, cursor in enumerate(self.extras):
            start, end = _span(cursor)
            if start <= position <= end:
                del self.extras[index]
                self._changed()
                return
        start, end = _span(primary)
        if start <= position <= end:
            if self.extras:                              # remove the primary: another takes over
                self.editor.setTextCursor(self.extras.pop())
                self._changed()
            return
        added = QTextCursor(self.editor.document())
        added.setPosition(position)
        self.extras.append(primary)
        self.editor.setTextCursor(added)
        self._changed()

    def add_line(self, direction: int) -> bool:
        """Add a caret on the visible line above (-1) or below (+1) the outermost caret."""
        cursors = self.cursors()
        edge = (min if direction < 0 else max)(cursors, key=lambda c: c.position())
        column = self.editor.textCursor().positionInBlock()
        block = edge.block()
        while True:
            block = block.previous() if direction < 0 else block.next()
            if not block.isValid():
                return False
            if block.isVisible():
                break
        added = QTextCursor(block)
        added.setPosition(block.position() + min(column, len(block.text())))
        self.extras.append(added)
        self._merge()
        self._changed()
        return True

    def _word_selection(self) -> QTextCursor:
        cursor = self.editor.textCursor()
        cursor.select(QTextCursor.WordUnderCursor)
        return cursor

    def _find(self, text: str, start: int, whole_word: bool) -> QTextCursor:
        flags = QTextDocument.FindCaseSensitively
        if whole_word:
            flags |= QTextDocument.FindWholeWords
        return self.editor.document().find(text, start, flags)

    def _is_word(self, cursor: QTextCursor) -> bool:
        probe = QTextCursor(self.editor.document())
        probe.setPosition(cursor.selectionStart())
        probe.select(QTextCursor.WordUnderCursor)
        return _span(probe) == _span(cursor)

    def add_next_occurrence(self) -> bool:
        """First press selects the word; each further press adds its next occurrence."""
        primary = self.editor.textCursor()
        if not primary.hasSelection():
            word = self._word_selection()
            if not word.hasSelection():
                return False
            self.editor.setTextCursor(word)
            return True
        text = primary.selectedText()
        if "\u2029" in text:
            return False
        whole = self._is_word(primary)
        taken = {_span(cursor) for cursor in self.cursors()}
        position, wrapped = primary.selectionEnd(), False
        while True:
            found = self._find(text, position, whole)
            if found.isNull():
                if wrapped:
                    return False
                position, wrapped = 0, True
                continue
            if _span(found) not in taken:
                break
            if wrapped and found.selectionStart() >= primary.selectionStart():
                return False
            position = found.selectionEnd()
        self.extras.append(primary)
        self.editor.setTextCursor(found)                 # scrolls to it and unfolds it
        self._changed()
        return True

    def select_all_occurrences(self) -> int:
        """A caret on every occurrence of the selection (or word).  Returns how many."""
        primary = self.editor.textCursor()
        if not primary.hasSelection():
            primary = self._word_selection()
        text = primary.selectedText()
        if not text or "\u2029" in text:
            return 0
        whole = self._is_word(primary)
        found, position = [], 0
        while True:
            cursor = self._find(text, position, whole)
            if cursor.isNull():
                break
            position = cursor.selectionEnd()
            if _span(cursor) != _span(primary):
                found.append(cursor)
        self.extras = found
        self.editor.setTextCursor(primary)
        self._changed()
        return len(found) + 1

    def drop_hidden(self) -> None:
        """Folding hid some carets: forget them."""
        kept = [cursor for cursor in self.extras if cursor.block().isVisible()]
        if len(kept) != len(self.extras):
            self.extras = kept
            self._changed()

    # ------------------------------------------------------------ editing
    def edit(self, change, join: bool = False) -> None:
        """Run ``change(index, cursor)`` for every caret as one undo step.

        ``join`` adds it to the previous undo step (typing a word is undone as a word).

        Breakpoints and diagnostics are tied to their lines with their own anchors, because
        one combined document change cannot say which of several insertions moved them."""
        editor = self.editor
        if editor.isReadOnly():
            return
        document = editor.document()
        cursors = self.cursors()
        ordered = sorted(cursors, key=lambda c: c.selectionStart())
        marked = set(editor.breakpoints) | {line for line, _s, _m in editor.diagnostics}
        anchors = {line: QTextCursor(document.findBlockByNumber(line - 1)) for line in marked
                   if document.findBlockByNumber(line - 1).isValid()}
        group = QTextCursor(document)
        self._editing, editor._remapping_lines = True, True
        if join:
            group.joinPreviousEditBlock()
        else:
            group.beginEditBlock()
        self._typed = None
        try:
            for cursor in cursors:
                change(ordered.index(cursor), cursor)
        finally:
            group.endEditBlock()
            self._editing, editor._remapping_lines = False, False
        self.extras = cursors[1:]
        editor.setTextCursor(cursors[0])
        mapping = {line: anchor.block().blockNumber() + 1 for line, anchor in anchors.items()}
        if any(old != new for old, new in mapping.items()):
            editor.diagnostics = [(mapping.get(line, line), severity, message)
                                  for line, severity, message in editor.diagnostics]
            editor._map_breakpoints({line: mapping.get(line, line) for line in editor.breakpoints})
        self._merge()
        self._changed()

    def insert(self, text: str) -> None:
        self.edit(lambda _index, cursor: cursor.insertText(text))

    def type(self, text: str) -> None:
        """Typed characters: a word and the spaces after it are one undo step."""
        previous = self._typed
        join = previous is not None and not (previous.isspace() and not text[:1].isspace())
        self.edit(lambda _index, cursor: cursor.insertText(text), join)
        self._typed = text[-1:]

    def newline(self) -> None:
        auto, unit = self.editor.options.auto_indent, self.editor.indent_unit()

        def change(_index, cursor):
            cursor.removeSelectedText()
            before = cursor.block().text()[:cursor.positionInBlock()]
            indent = ""
            if auto:
                indent = before[:len(before) - len(before.lstrip())]
                if before.rstrip().endswith("{"):
                    indent += unit
            cursor.insertText("\n" + indent)
        self.edit(change)

    def delete(self, backwards: bool, word: bool = False) -> None:
        def change(_index, cursor):
            if not cursor.hasSelection():
                if word:
                    cursor.movePosition(QTextCursor.WordLeft if backwards else QTextCursor.WordRight,
                                        QTextCursor.KeepAnchor)
                elif backwards:
                    cursor.deletePreviousChar()
                    return
                else:
                    cursor.deleteChar()
                    return
            cursor.removeSelectedText()
        self.edit(change)

    def move(self, operation, select: bool) -> None:
        self._typed = None
        mode = QTextCursor.KeepAnchor if select else QTextCursor.MoveAnchor
        cursors = self.cursors()
        for cursor in cursors:
            cursor.movePosition(operation, mode)
        self.extras = cursors[1:]
        self.editor.setTextCursor(cursors[0])
        self._merge()
        self._changed()

    # ------------------------------------------------------------ clipboard
    def selected_text(self) -> str:
        ordered = sorted(self.cursors(), key=lambda c: c.selectionStart())
        return "\n".join(c.selectedText().replace("\u2029", "\n") for c in ordered if c.hasSelection())

    def copy(self) -> None:
        text = self.selected_text()
        if text:
            QApplication.clipboard().setText(text)

    def cut(self) -> None:
        if self.selected_text() and not self.editor.isReadOnly():
            self.copy()
            self.edit(lambda _index, cursor: cursor.removeSelectedText())

    def paste(self, text: str) -> None:
        """One clipboard line per caret when the counts match, else all of it at each."""
        if not text:
            return
        lines = text.split("\n")
        if len(lines) == len(self.extras) + 1:
            self.edit(lambda index, cursor: cursor.insertText(lines[index]))
        else:
            self.insert(text)

    # ------------------------------------------------------------ keys
    def handle_key(self, event) -> bool:
        """Act on every caret.  False: not a multi-caret key, handle it normally."""
        if not self.extras:
            return False
        key, modifiers = event.key(), event.modifiers()
        control = bool(modifiers & Qt.ControlModifier)
        if key in _MODIFIER_KEYS:
            return False
        if key == Qt.Key_Escape:
            self.clear()
            return True
        if event.matches(QKeySequence.Copy):
            self.copy()
            return True
        if event.matches(QKeySequence.Cut):
            self.cut()
            return True
        if event.matches(QKeySequence.Paste):
            self.paste(QApplication.clipboard().text())
            return True
        if key in _MOVES and not modifiers & (Qt.AltModifier | Qt.MetaModifier):
            self.move(_MOVES[key][1 if control else 0], bool(modifiers & Qt.ShiftModifier))
            return True
        if key in (Qt.Key_Backspace, Qt.Key_Delete):
            self.delete(key == Qt.Key_Backspace, control)
            return True
        if key in (Qt.Key_Return, Qt.Key_Enter) and not control:
            self.newline()
            return True
        if key == Qt.Key_Tab and not modifiers:
            self.insert(self.editor.indent_unit())
            return True
        text = event.text()
        # AltGr arrives as Ctrl+Alt on some layouts and still types a character
        if text and text.isprintable() and (not control or modifiers & Qt.AltModifier):
            self.type(text)
            return True
        self.clear()
        return False

    # ------------------------------------------------------------ bookkeeping
    def _merge(self) -> None:
        """Carets that ran into each other become one."""
        kept: list[QTextCursor] = [self.editor.textCursor()]
        for cursor in self.extras:
            if not any(_overlaps(cursor, other) for other in kept):
                kept.append(cursor)
        self.extras = kept[1:]

    def _text_changed(self) -> None:
        revision = self.editor.document().revision()
        if not self._editing and revision != self._revision:
            self.clear()

    def _changed(self) -> None:
        self._revision = self.editor.document().revision()
        self.editor.refresh_selections()
        self.editor.viewport().update()
        self.editor.copyAvailable.emit(self.editor.textCursor().hasSelection())
