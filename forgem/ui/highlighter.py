"""Syntax highlighting for C, C++ and GNU assembler.

Built on ``QSyntaxHighlighter``: each language is a list of (regex, format)
rules applied per line, plus block-state tracking for ``/* ... */`` comments
that span lines.  Colours come from the active :mod:`theme <forgem.ui.themes>`.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

from forgem.ui import themes

C_KEYWORDS = (
    "auto break case const continue default do else enum extern for goto if inline register restrict "
    "return sizeof static struct switch typedef union volatile while _Alignas _Alignof _Atomic _Bool "
    "_Complex _Generic _Noreturn _Static_assert _Thread_local asm __asm __asm__ __attribute__ __volatile__ "
    "true false NULL"
).split()
CXX_KEYWORDS = (
    "alignas alignof and bitand bitor catch class compl constexpr consteval constinit const_cast decltype "
    "delete dynamic_cast explicit export friend mutable namespace new noexcept not nullptr operator or "
    "override final private protected public reinterpret_cast static_assert static_cast template this "
    "thread_local throw try typeid typename using virtual xor concept requires co_await co_return co_yield"
).split()
C_TYPES = (
    "void char short int long float double signed unsigned bool size_t ssize_t ptrdiff_t intptr_t uintptr_t "
    "int8_t int16_t int32_t int64_t uint8_t uint16_t uint32_t uint64_t wchar_t char16_t char32_t "
    "__IO __I __O __IM __OM __IOM"
).split()
ASM_DIRECTIVES = r"\.[A-Za-z_][\w.]*"
ARM_REGISTERS = r"\b(?:r(?:1[0-5]|[0-9])|sp|lr|pc|ip|fp|sl|apsr|xpsr|primask|basepri|faultmask|control|msp|psp|s(?:[12][0-9]|3[01]|[0-9])|d(?:1[0-5]|[0-9]))\b"


def _fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Bold)
    if italic:
        f.setFontItalic(True)
    return f


def language_for(path: str) -> str:
    low = path.lower()
    if low.endswith((".s", ".asm", ".sx", ".inc")):
        return "asm"
    if low.endswith((".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx", ".c++")):
        return "cpp"
    if low.endswith((".c", ".h")):
        return "c"
    if low.endswith((".ld", ".lds")):
        return "ld"
    return "text"


class CodeHighlighter(QSyntaxHighlighter):
    def __init__(self, document, language: str = "c") -> None:
        super().__init__(document)
        self.language = language
        self._rules: list[tuple[QRegularExpression, QTextCharFormat, int]] = []
        self._comment_fmt = QTextCharFormat()
        self.rebuild_rules()

    def set_language(self, language: str) -> None:
        self.language = language
        self.rebuild_rules()
        self.rehighlight()

    def rebuild_rules(self) -> None:
        """(Re)create rules for the current language and theme."""
        t = themes.current()
        rules: list[tuple[str, QTextCharFormat, int]] = []
        self._comment_fmt = _fmt(t.comment, italic=True)
        lang = self.language
        if lang in ("c", "cpp"):
            words = C_KEYWORDS + (CXX_KEYWORDS if lang == "cpp" else [])
            rules += [
                (r"\b(?:%s)\b" % "|".join(map(re.escape, words)), _fmt(t.keyword, bold=True), 0),
                (r"\b(?:%s)\b" % "|".join(map(re.escape, C_TYPES)), _fmt(t.type), 0),
                (r"\b[A-Z_][A-Z0-9_]{2,}\b", _fmt(t.number), 0),  # MACRO_NAMES
                (r"\b([A-Za-z_]\w*)\s*(?=\()", _fmt(t.function), 1),
                (r"\b(?:0[xX][0-9a-fA-F']+|0[bB][01']+|\d[\d']*\.?\d*(?:[eE][+-]?\d+)?)[uUlLfF]*\b", _fmt(t.number), 0),
                (r"^\s*#\s*\w+", _fmt(t.preproc, bold=True), 0),
                (r"(?<=#include)\s*<[^>]*>", _fmt(t.string), 0),
                (r"'(?:\\.|[^'\\])*'", _fmt(t.string), 0),
                (r'"(?:\\.|[^"\\])*"', _fmt(t.string), 0),
                (r"//[^\n]*", self._comment_fmt, 0),
            ]
        elif lang == "asm":
            rules += [
                (r"^\s*[A-Za-z_.$][\w.$]*:", _fmt(t.label, bold=True), 0),
                (r"^\s+([a-zA-Z][\w.]*)", _fmt(t.keyword, bold=True), 1),
                (ASM_DIRECTIVES, _fmt(t.directive), 0),
                (ARM_REGISTERS, _fmt(t.register), 0),
                (r"#?-?\b(?:0[xX][0-9a-fA-F]+|\d+)\b", _fmt(t.number), 0),
                (r"^\s*#\s*\w+", _fmt(t.preproc, bold=True), 0),
                (r'"(?:\\.|[^"\\])*"', _fmt(t.string), 0),
                (r"(?:@|//)[^\n]*", self._comment_fmt, 0),
            ]
        elif lang == "ld":
            rules += [
                (r"\b(?:ENTRY|MEMORY|SECTIONS|ORIGIN|LENGTH|ALIGN|KEEP|PROVIDE|PROVIDE_HIDDEN|LOADADDR|"
                 r"SORT|AT|NOLOAD|DISCARD|INCLUDE|ASSERT|ADDR|SIZEOF)\b", _fmt(t.keyword, bold=True), 0),
                (r"\.[A-Za-z_][\w.]*", _fmt(t.directive), 0),
                (r"\b(?:0[xX][0-9a-fA-F]+|\d+)[KM]?\b", _fmt(t.number), 0),
            ]
        self._rules = [(QRegularExpression(p, QRegularExpression.MultilineOption), f, g) for p, f, g in rules]

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt API)
        for regex, fmt, group in self._rules:
            it = regex.globalMatch(text)
            while it.hasNext():
                m = it.next()
                g = group if m.capturedStart(group) >= 0 else 0
                self.setFormat(m.capturedStart(g), m.capturedLength(g), fmt)
        if self.language == "text":
            return
        # multi-line /* */ comments (C, asm and linker scripts all use them)
        self.setCurrentBlockState(0)
        start = 0 if self.previousBlockState() == 1 else self._find_comment_start(text, 0)
        while start >= 0:
            end = text.find("*/", start + (0 if self.previousBlockState() == 1 and start == 0 else 2))
            if end < 0:
                self.setCurrentBlockState(1)
                self.setFormat(start, len(text) - start, self._comment_fmt)
                break
            self.setFormat(start, end - start + 2, self._comment_fmt)
            start = self._find_comment_start(text, end + 2)

    @staticmethod
    def _find_comment_start(text: str, pos: int) -> int:
        """Position of the next ``/*`` that is not inside a string literal."""
        in_str = False
        i = pos
        while i < len(text) - 1:
            ch = text[i]
            if ch == "\\" and in_str:
                i += 2
                continue
            if ch == '"':
                in_str = not in_str
            elif not in_str and ch == "/" and text[i + 1] == "/":
                return -1
            elif not in_str and ch == "/" and text[i + 1] == "*":
                return i
            i += 1
        return -1
