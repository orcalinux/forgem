"""Code folding: which lines can fold, and hiding them in a ``QPlainTextEdit``.

:func:`fold_regions` is pure (lines in, regions out) so it is tested without Qt.  A region
is ``header -> last`` in 0-based line numbers: folding keeps the header visible and hides
``header + 1 .. last``.  For braces the closing ``}`` line stays visible, exactly as it does
in most IDEs, so a folded function reads ``int main(void) { ⋯`` followed by ``}``.

:class:`Folding` keeps folds on ``QTextCursor`` anchors, so inserting lines above a fold moves
it with the text.  Folding only changes block visibility: it never edits the document, its
undo history or its modified flag.
"""

from __future__ import annotations

import re

from PySide6.QtGui import QTextCursor

_PREPROCESSOR_OPEN = re.compile(r"^\s*#\s*(if|ifdef|ifndef)\b")
_PREPROCESSOR_SPLIT = re.compile(r"^\s*#\s*(else|elif|elifdef|elifndef)\b")
_PREPROCESSOR_CLOSE = re.compile(r"^\s*#\s*endif\b")
_REGION_OPEN = re.compile(r"^\s*(?://|;|#)\s*(?:#\s*)?(?:pragma\s+)?region\b|^\s*#\s*pragma\s+region\b")
_REGION_CLOSE = re.compile(r"^\s*(?://|;|#)\s*(?:#\s*)?(?:pragma\s+)?endregion\b|^\s*#\s*pragma\s+endregion\b")

BRACE_LANGUAGES = ("c", "cpp", "c++", "h", "json", "linker", "ld", "rust", "java", "js")


def _brace_events(lines: list[str]):
    """``(line, char)`` for every ``{``/``}`` outside comments, strings and character literals,
    plus the spans of multi-line block comments."""
    events, comments = [], []
    in_comment = False
    comment_start = 0
    for number, text in enumerate(lines):
        index, length = 0, len(text)
        quote = ""
        while index < length:
            char = text[index]
            pair = text[index:index + 2]
            if in_comment:
                if pair == "*/":
                    in_comment = False
                    if number > comment_start:
                        comments.append((comment_start, number))
                    index += 2
                    continue
                index += 1
                continue
            if quote:
                if char == "\\":
                    index += 2
                    continue
                if char == quote:
                    quote = ""
                index += 1
                continue
            if pair == "//":
                break
            if pair == "/*":
                in_comment, comment_start = True, number
                index += 2
                continue
            if char in "\"'":
                quote = char
            elif char in "{}":
                events.append((number, char))
            index += 1
    return events, comments


def _header_for(lines: list[str], line: int) -> int:
    """An Allman-style lone ``{`` folds from the declaration line above it."""
    if lines[line].strip() == "{" and line > 0:
        above = line - 1
        while above > 0 and not lines[above].strip():
            above -= 1
        if lines[above].strip() and not lines[above].rstrip().endswith((";", "}")):
            return above
    return line


def _indent_regions(lines: list[str]) -> dict[int, int]:
    regions: dict[int, int] = {}
    stack: list[tuple[int, int]] = []
    last_content = -1
    for number, text in enumerate(lines + ["\0"]):
        if not text.strip():
            continue
        indent = len(text) - len(text.lstrip()) if text != "\0" else -1
        while stack and indent <= stack[-1][1]:
            header, _ = stack.pop()
            if last_content > header:
                regions[header] = last_content
        if text != "\0":
            stack.append((number, indent))
            last_content = number
    return regions


def fold_regions(lines: list[str], language: str = "c") -> dict[int, int]:
    """Map each foldable header line to the last line it hides (both 0-based)."""
    regions: dict[int, int] = {}
    language = (language or "").lower()
    if language in ("python", "yaml", "yml", "robot"):
        return _indent_regions(lines)
    if language in BRACE_LANGUAGES or language in ("asm", "s", "assembly", ""):
        events, comments = _brace_events(lines)
        if language in BRACE_LANGUAGES or language == "":
            stack: list[int] = []
            for number, char in events:
                if char == "{":
                    stack.append(number)
                elif stack:
                    opened = stack.pop()
                    header = _header_for(lines, opened)
                    if number - 1 > header:
                        regions.setdefault(header, number - 1)
        for start, end in comments:
            if end > start:
                regions.setdefault(start, end)
    stack = []
    regions_stack: list[int] = []
    for number, text in enumerate(lines):
        if _PREPROCESSOR_OPEN.match(text):
            stack.append(number)
        elif _PREPROCESSOR_SPLIT.match(text) and stack:
            opened = stack.pop()
            if number - 1 > opened:
                regions.setdefault(opened, number - 1)
            stack.append(number)
        elif _PREPROCESSOR_CLOSE.match(text) and stack:
            opened = stack.pop()
            if number - 1 > opened:
                regions.setdefault(opened, number - 1)
        elif _REGION_OPEN.match(text):
            regions_stack.append(number)
        elif _REGION_CLOSE.match(text) and regions_stack:
            opened = regions_stack.pop()
            if number > opened:
                regions.setdefault(opened, number)
    return dict(sorted(regions.items()))


class Folding:
    """Fold state of one editor."""

    def __init__(self, editor) -> None:
        self.editor = editor
        self.regions: dict[int, int] = {}
        self._anchors: list[QTextCursor] = []

    # ------------------------------------------------------------ queries
    def recompute(self, language: str) -> None:
        lines = self.editor.toPlainText().split("\n")
        self.regions = fold_regions(lines, language)
        kept: dict[int, QTextCursor] = {}
        for anchor in self._anchors:
            header = anchor.block().blockNumber()
            if header in self.regions:
                kept.setdefault(header, anchor)
        self._anchors = list(kept.values())
        self._apply_visibility()
        # an edit must never leave the caret on a line nobody can see
        self.reveal(self.editor.textCursor().blockNumber())
        self._refresh()

    def folded_headers(self) -> set[int]:
        return {anchor.block().blockNumber() for anchor in self._anchors}

    def is_folded(self, header: int) -> bool:
        return header in self.folded_headers()

    def region_containing(self, line: int) -> int | None:
        """The innermost region header whose body contains ``line`` (0-based)."""
        best = None
        for header, last in self.regions.items():
            if header < line <= last and (best is None or header > best):
                best = header
        return best

    # ------------------------------------------------------------ changes
    def fold(self, header: int) -> bool:
        if header not in self.regions or self.is_folded(header):
            return False
        doc = self.editor.document()
        anchor = QTextCursor(doc.findBlockByNumber(header))
        self._anchors.append(anchor)
        self._set_visible(header + 1, self.regions[header], False)
        self._move_cursor_out(header)
        self._refresh()
        return True

    def unfold(self, header: int) -> bool:
        anchors = [anchor for anchor in self._anchors if anchor.block().blockNumber() == header]
        if not anchors:
            return False
        self._anchors = [anchor for anchor in self._anchors if anchor not in anchors]
        self._set_visible(header + 1, self.regions.get(header, header), True)
        for other in self._anchors:
            nested = other.block().blockNumber()
            if header < nested <= self.regions.get(header, header):
                self._set_visible(nested + 1, self.regions.get(nested, nested), False)
        self._refresh()
        return True

    def toggle(self, header: int) -> bool:
        return self.unfold(header) if self.is_folded(header) else self.fold(header)

    def fold_at(self, line: int) -> bool:
        """Fold the region that starts on ``line``, else the innermost one around it."""
        if line in self.regions and not self.is_folded(line):
            return self.fold(line)
        header = self.region_containing(line)
        return self.fold(header) if header is not None else False

    def unfold_at(self, line: int) -> bool:
        if self.is_folded(line):
            return self.unfold(line)
        header = self.region_containing(line)
        return self.unfold(header) if header is not None else False

    def fold_all(self) -> None:
        for header in sorted(self.regions, reverse=True):
            if not self.is_folded(header) and self.editor.document().findBlockByNumber(header).isVisible():
                self.fold(header)
        for header in sorted(self.regions):
            if not self.is_folded(header) and self.region_containing(header) is None:
                self.fold(header)

    def unfold_all(self) -> None:
        self._anchors = []
        self._set_visible(0, self.editor.blockCount() - 1, True)
        self._refresh()

    def reveal(self, line: int) -> bool:
        """Unfold every fold hiding ``line`` (0-based).  True when something unfolded."""
        changed = False
        while True:
            block = self.editor.document().findBlockByNumber(line)
            if not block.isValid() or block.isVisible():
                return changed
            hiding = [anchor.block().blockNumber() for anchor in self._anchors
                      if anchor.block().blockNumber() < line <= self.regions.get(anchor.block().blockNumber(), -1)]
            if not hiding:
                self._set_visible(line, line, True)
                self._refresh()
                return True
            for header in hiding:
                changed = self.unfold(header) or changed

    # ------------------------------------------------------------ helpers
    def _apply_visibility(self) -> None:
        """Make exactly the lines inside the current folds hidden (after the text changed)."""
        hidden: set[int] = set()
        for header in self.folded_headers():
            hidden.update(range(header + 1, self.regions[header] + 1))
        doc = self.editor.document()
        block = doc.firstBlock()
        first = end = -1
        while block.isValid():
            visible = block.blockNumber() not in hidden
            if block.isVisible() != visible:
                block.setVisible(visible)
                first = block.position() if first < 0 else first
                end = block.position() + block.length()
            block = block.next()
        if end > first >= 0:
            doc.markContentsDirty(first, min(end, doc.characterCount()) - first)

    def _set_visible(self, first: int, last: int, visible: bool) -> None:
        """Change visibility and relayout only those lines (no document signal is emitted)."""
        doc = self.editor.document()
        block = doc.findBlockByNumber(first)
        start = block.position() if block.isValid() else 0
        end = start
        while block.isValid() and block.blockNumber() <= last:
            block.setVisible(visible)
            end = block.position() + block.length()
            block = block.next()
        if end > start:
            doc.markContentsDirty(start, min(end, doc.characterCount()) - start)

    def _move_cursor_out(self, header: int) -> None:
        cursor = self.editor.textCursor()
        if not cursor.block().isVisible():
            cursor = QTextCursor(self.editor.document().findBlockByNumber(header))
            cursor.movePosition(QTextCursor.EndOfBlock)
            self.editor.setTextCursor(cursor)

    def _refresh(self) -> None:
        multi = getattr(self.editor, "multi", None)
        if multi:
            multi.drop_hidden()                  # a caret on a hidden line could type unseen
        self.editor.viewport().update()
        self.editor.gutter.update()
        self.editor.updateGeometry()
        if self.editor.minimap is not None:
            self.editor.minimap.invalidate()
