"""Code intelligence for the editor: a symbol index, ``#include`` lookup and
completion candidates - the features behind *Go to Definition* (F12 /
Ctrl+click), hover information and code suggestions (Ctrl+Space).

It is a small, fast scanner written for ForgeM (no compiler front end, no
external tool):

* comments and string literals are blanked out first (positions kept);
* the text is split into statements at brace depth 0;
* each statement is classified - function definition or prototype,
  ``typedef``, ``struct``/``union``/``enum`` (members and enumerators are
  read from their body), global variable, ``#define`` macro;
* assembler files give labels, ``.global``/``EXPORT`` names and ``.equ``.

A definition keeps the comment block right above it as documentation, which
the editor shows on hover (Doxygen ``/** ... */`` or ``//`` lines).

:class:`ProjectIndex` scans a project's files plus every header they include
(resolved like GCC: the file's folder, the project's include paths, then the
compiler's own folders, found once with ``gcc -E -v``), re-reading only files
whose modification time changed.  It is plain Python, so it is used from a
worker thread and from tests alike.
"""

from __future__ import annotations

import bisect
import os
import re
import subprocess
from dataclasses import dataclass, field

C_KEYWORDS = sorted("""auto break case char const continue default do double else enum extern float for goto if
inline int long register restrict return short signed sizeof static struct switch typedef union unsigned void
volatile while _Bool _Static_assert bool true false NULL uint8_t uint16_t uint32_t uint64_t int8_t int16_t int32_t
int64_t size_t uintptr_t""".split())

_NOT_FUNCTIONS = {"if", "while", "for", "switch", "return", "sizeof", "do", "else", "case", "__attribute__",
                  "__asm", "asm", "__asm__", "defined", "_Static_assert", "alignof", "__typeof__", "typeof"}
_STORAGE = {"static", "extern", "const", "volatile", "inline", "register", "unsigned", "signed", "struct",
            "union", "enum", "typedef", "__IO", "__I", "__O", "__STATIC_INLINE", "__weak", "__INLINE"}

KIND_ORDER = {"function": 0, "macro": 1, "type": 2, "struct": 2, "enum": 2, "variable": 3, "enumerator": 3,
              "label": 4, "member": 5, "prototype": 6, "extern": 7}


@dataclass
class Symbol:
    name: str
    kind: str           # function, prototype, macro, type, struct, enum, enumerator, variable, extern, member, label
    file: str
    line: int
    column: int = 1
    signature: str = ""  # e.g. "void delay_ms(uint32_t ms)" or "#define LED_PIN 13"
    scope: str = ""      # struct/enum the member belongs to
    doc: str = ""

    @property
    def is_definition(self) -> bool:
        return self.kind not in ("prototype", "extern")

    def describe(self) -> str:
        where = f"{os.path.basename(self.file)}:{self.line}"
        head = self.signature or self.name
        scope = f" (in {self.scope})" if self.scope else ""
        return f"{head}{scope}  —  {self.kind}, {where}"


# --------------------------------------------------------------- scanning
def blank_comments_and_strings(text: str) -> str:
    """Replace comments and string/char literals with spaces (newlines kept)."""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = " "
            i = j
        elif c == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != "\n":
                    out[k] = " "
            i = j
        elif c in "\"'":
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            j = min(j + 1, n)
            for k in range(i + 1, j - 1):
                if out[k] != "\n":
                    out[k] = " "
            i = j
        else:
            i += 1
    return "".join(out)


def _blank_preprocessor(text: str) -> str:
    """Blank preprocessor lines (incl. continuations) so they don't confuse the C scan."""
    lines = text.split("\n")
    cont = False
    for i, ln in enumerate(lines):
        if cont or ln.lstrip().startswith("#"):
            cont = ln.rstrip().endswith("\\")
            lines[i] = " " * len(ln)
    return "\n".join(lines)


class _Lines:
    def __init__(self, text: str) -> None:
        self.starts = [0] + [i + 1 for i, c in enumerate(text) if c == "\n"]

    def pos(self, offset: int) -> tuple[int, int]:
        ln = bisect.bisect_right(self.starts, offset)
        return ln, offset - self.starts[ln - 1] + 1


def _doc_above(lines: list[str], line: int) -> str:
    """The comment block that ends right above ``line`` (1-based)."""
    i = line - 2
    block: list[str] = []
    while i >= 0:
        s = lines[i].strip()
        if not s:
            break
        if s.startswith(("//", "/*", "*")):
            block.append(s)
            i -= 1
            continue
        break
    block.reverse()
    cleaned = []
    for s in block:
        s = re.sub(r"^(///?<?|/\*+!?<?|\*+/?)", "", s).rstrip("*/").strip()
        s = re.sub(r"^[@\\](brief|details)\s*", "", s)
        if s and not re.fullmatch(r"[-=*_~]{3,}", s):
            cleaned.append(s)
    return "\n".join(cleaned[-8:])


_IDENT = re.compile(r"[A-Za-z_]\w*")
_FUNC = re.compile(r"(?P<name>[A-Za-z_]\w*)\s*\((?P<params>[^()]*(?:\([^()]*\)[^()]*)*)\)\s*"
                   r"(?:__attribute__\s*\(\(.*?\)\)\s*)?$", re.S)


def _squash(s: str) -> str:
    return " ".join(s.split())


def scan_c(text: str, path: str) -> list[Symbol]:
    """All symbols declared in one C/C++ source or header."""
    syms: list[Symbol] = []
    raw_lines = text.split("\n")
    lines = _Lines(text)

    # macros (from the original text, continuation lines joined)
    i = 0
    while i < len(raw_lines):
        ln = raw_lines[i]
        m = re.match(r"\s*#\s*define\s+([A-Za-z_]\w*)(\([^)]*\))?(.*)$", ln)
        if m:
            body = m.group(3)
            j = i
            while raw_lines[j].rstrip().endswith("\\") and j + 1 < len(raw_lines):
                j += 1
                body = body.rstrip()[:-1] + " " + raw_lines[j].strip()
            body = _squash(re.sub(r"/\*.*?\*/|//.*$", "", body.rstrip("\\")))
            sig = f"#define {m.group(1)}{m.group(2) or ''} {body}".strip()
            col = ln.find(m.group(1)) + 1
            syms.append(Symbol(m.group(1), "macro", path, i + 1, col, sig[:160], doc=_doc_above(raw_lines, i + 1)))
            i = j
        i += 1

    code = _blank_preprocessor(blank_comments_and_strings(text))
    depth = 0
    start = 0
    k = 0
    n = len(code)
    while k < n:
        c = code[k]
        if c == "{":
            if depth == 0:
                stmt = code[start:k]
                if re.search(r'\bextern\s*(?:"\s*")?\s*$', stmt):
                    k += 1               # extern "C" { ... }: its contents are top level
                    start = k
                    continue
                end = _match_brace(code, k)
                if re.search(r"=\s*$", stmt) or ("=" in stmt and not re.search(r"\b(struct|union|enum)\b", stmt)
                                                 and not _FUNC.search(stmt.strip())):
                    k = end + 1          # an initialiser list `= {1, 2}`: still the same declaration
                    continue
                _classify_block(stmt, start, code, k, end, path, lines, raw_lines, syms)
                if re.search(r"\b(struct|union|enum)\b", stmt):
                    # names after the closing brace belong to the same statement: typedef names, variables
                    semi = code.find(";", end)
                    if semi < 0:
                        break
                    _typedef_names(stmt, code[end + 1:semi], end + 1, path, lines, raw_lines, syms)
                    k = semi + 1
                else:
                    k = end + 1          # a function body: nothing inside is global
                start = k
                continue
            depth += 1
        elif c == "}":
            depth = max(0, depth - 1)
            if depth == 0:
                start = k + 1
        elif c == ";" and depth == 0:
            _classify_statement(code[start:k], start, path, lines, raw_lines, syms)
            start = k + 1
        k += 1
    return syms


def _match_brace(code: str, open_pos: int) -> int:
    depth = 0
    for i in range(open_pos, len(code)):
        if code[i] == "{":
            depth += 1
        elif code[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(code) - 1


def _name_pos(stmt_start: int, stmt: str, name: str, after: int = 0) -> int:
    m = re.search(rf"\b{re.escape(name)}\b", stmt[after:])
    return stmt_start + after + (m.start() if m else 0)


def _add(syms, name, kind, path, lines, raw_lines, offset, signature="", scope=""):
    line, col = lines.pos(offset)
    syms.append(Symbol(name, kind, path, line, col, signature[:200], scope, _doc_above(raw_lines, line)))


def _classify_block(stmt: str, start: int, code: str, brace: int, end: int, path, lines, raw_lines, syms) -> None:
    s = stmt.strip()
    agg = re.search(r"\b(struct|union|enum)\s*([A-Za-z_]\w*)?\s*$", stmt)
    if agg:
        kind, tag = agg.group(1), agg.group(2)
        scope = tag or ""
        if tag:
            _add(syms, tag, "enum" if kind == "enum" else "struct", path, lines, raw_lines,
                 start + agg.start(2), f"{kind} {tag}")
        body = code[brace + 1:end]
        if kind == "enum":
            _enumerators(body, brace + 1, scope, path, lines, raw_lines, syms)
        else:
            _members(body, brace + 1, scope or "(anonymous)", path, lines, raw_lines, syms)
        return
    m = _FUNC.search(s)
    if m and m.group("name") not in _NOT_FUNCTIONS:
        head = s[:m.start()].strip()
        if head and not head.endswith(("=", ",")):
            name = m.group("name")
            sig = _squash(f"{head} {name}({m.group('params')})")
            _add(syms, name, "function", path, lines, raw_lines, _name_pos(start, stmt, name, len(stmt) - len(stmt.lstrip()) + len(head)), sig)


def _typedef_names(stmt: str, tail: str, tail_start: int, path, lines, raw_lines, syms) -> None:
    """``typedef struct {...} Name, *PName;`` or ``struct x {...} var;``"""
    is_typedef = bool(re.search(r"\btypedef\b", stmt))
    agg = re.search(r"\b(struct|union|enum)\b", stmt).group(1)
    for m in _IDENT.finditer(tail):
        name = m.group(0)
        if name in _STORAGE or name in ("__attribute__", "packed", "aligned"):
            continue
        _add(syms, name, "type" if is_typedef else "variable", path, lines, raw_lines, tail_start + m.start(),
             f"typedef {agg} {{...}} {name}" if is_typedef else f"{agg} {{...}} {name}")
        # members of an anonymous typedef struct belong to the typedef name
        for sym in syms:
            if sym.scope == "(anonymous)":
                sym.scope = name
        break


def _members(body: str, body_start: int, scope: str, path, lines, raw_lines, syms) -> None:
    depth = 0
    start = 0
    for i, c in enumerate(body):
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == ";" and depth == 0:
            decl = body[start:i]
            names = _declared_names(decl)
            for nm, off in names:
                _add(syms, nm, "member", path, lines, raw_lines, body_start + start + off, _squash(decl), scope)
            start = i + 1


def _enumerators(body: str, body_start: int, scope: str, path, lines, raw_lines, syms) -> None:
    pos = 0
    for part in body.split(","):
        m = re.match(r"\s*([A-Za-z_]\w*)\s*(=\s*(.+))?", part, re.S)
        if m:
            val = f" = {_squash(m.group(3))}" if m.group(3) else ""
            _add(syms, m.group(1), "enumerator", path, lines, raw_lines, body_start + pos + m.start(1),
                 f"{m.group(1)}{val}", scope)
        pos += len(part) + 1


def _declared_names(decl: str) -> list[tuple[str, int]]:
    """Names declared by ``uint8_t a, *b, c[4] = {...}`` (with their offsets)."""
    d = decl
    while re.search(r"\{[^{}]*\}", d):                       # initialiser lists may contain commas
        d = re.sub(r"\{[^{}]*\}", lambda m: " " * len(m.group(0)), d)
    d = re.sub(r"\([^()]*\)(?=[^,]*$)", lambda m: m.group(0) if "*" in m.group(0) else " " * len(m.group(0)), d) \
        if "=" in d else d
    d = re.sub(r"=[^,]*", lambda m: " " * len(m.group(0)), d)
    d = re.sub(r"\[[^\]]*\]", lambda m: " " * len(m.group(0)), d)
    d = re.sub(r":\s*\d+\s*$", "", d)          # bit fields
    fp = re.search(r"\(\s*\*\s*([A-Za-z_]\w*)\s*\)", d)
    if fp:
        return [(fp.group(1), fp.start(1))]
    out = []
    for part_m in re.finditer(r"[^,]+", d):
        idents = list(_IDENT.finditer(part_m.group(0)))
        if len(idents) >= 2 or (out and idents):
            last = idents[-1]
            if last.group(0) not in _STORAGE and last.group(0) not in C_KEYWORDS:
                out.append((last.group(0), part_m.start() + last.start()))
    return out


def _classify_statement(stmt: str, start: int, path, lines, raw_lines, syms) -> None:
    s = stmt.strip()
    if not s:
        return
    lead = len(stmt) - len(stmt.lstrip())
    if s.startswith("typedef"):
        fp = re.search(r"\(\s*\*\s*([A-Za-z_]\w*)\s*\)", s)
        name = fp.group(1) if fp else (_IDENT.findall(re.sub(r"\[[^\]]*\]", "", s)) or [""])[-1]
        if name and name != "typedef":
            _add(syms, name, "type", path, lines, raw_lines, _name_pos(start, stmt, name, lead + 7), _squash(s))
        return
    m = _FUNC.search(s)
    if m and m.group("name") not in _NOT_FUNCTIONS and "=" not in s[:m.start()]:
        head = s[:m.start()].strip()
        if head and not re.fullmatch(r"[A-Z_][A-Z0-9_]*", head):    # not a macro call like INIT(x);
            name = m.group("name")
            sig = _squash(f"{head} {name}({m.group('params')})")
            _add(syms, name, "prototype", path, lines, raw_lines, _name_pos(start, stmt, name, lead + len(head)), sig)
        return
    kind = "extern" if re.match(r"extern\b", s) else "variable"
    for nm, off in _declared_names(s):
        _add(syms, nm, kind, path, lines, raw_lines, start + lead + off, _squash(s))


def scan_asm(text: str, path: str) -> list[Symbol]:
    syms: list[Symbol] = []
    raw = text.split("\n")
    for i, ln in enumerate(raw, 1):
        code = re.split(r"(?<!\\)[;@]|//", ln, maxsplit=1)[0]
        m = re.match(r"^([A-Za-z_.$][\w.$]*):", code)
        if m and not m.group(1).startswith(".L"):
            syms.append(Symbol(m.group(1), "label", path, i, 1, m.group(1) + ":", doc=_doc_above(raw, i)))
            continue
        m = re.match(r"^\s*\.(?:equ|set)\s+([A-Za-z_]\w*)\s*,\s*(.+)$", code)
        if m:
            syms.append(Symbol(m.group(1), "macro", path, i, code.find(m.group(1)) + 1,
                               f".equ {m.group(1)}, {m.group(2).strip()}"))
            continue
        m = re.match(r"^([A-Za-z_]\w*)\s+(?:PROC|EQU|FUNCTION)\b(.*)", code)   # armasm syntax
        if m:
            syms.append(Symbol(m.group(1), "label" if "EQU" not in code else "macro", path, i, 1,
                               _squash(code)))
    return syms


def scan_file(path: str) -> list[Symbol]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read(2_000_000)
    except OSError:
        return []
    if path.lower().endswith((".s", ".asm")) or path.endswith(".S"):
        return scan_asm(text, path)
    return scan_c(text, path)


# --------------------------------------------------------------- includes
_SYS_DIRS: dict[str, list[str]] = {}
_INCLUDE_RE = re.compile(r'^\s*#\s*include\s*([<"])([^>"]+)[>"]', re.M)


def toolchain_include_dirs(gcc: str) -> list[str]:
    """The compiler's own header folders (``gcc -xc -E -v -``), cached per compiler."""
    if not gcc:
        return []
    if gcc not in _SYS_DIRS:
        dirs: list[str] = []
        try:
            r = subprocess.run([gcc, "-xc", "-E", "-v", "-"], input="", capture_output=True, text=True, timeout=10)
            inside = False
            for ln in r.stderr.splitlines():
                if ln.startswith("#include <...> search starts here"):
                    inside = True
                elif ln.startswith("End of search list"):
                    break
                elif inside and ln.startswith(" "):
                    dirs.append(os.path.normpath(ln.strip()))
        except (OSError, subprocess.SubprocessError):
            pass
        _SYS_DIRS[gcc] = dirs
    return _SYS_DIRS[gcc]


def resolve_include(name: str, current_file: str, include_dirs: list[str], system_dirs: list[str],
                    angle: bool = False) -> str:
    """Where ``#include "name"`` (or ``<name>``) points, like GCC searches; "" if not found."""
    candidates = ([] if angle else [os.path.dirname(current_file)]) + list(include_dirs) + list(system_dirs)
    for d in candidates:
        p = os.path.normpath(os.path.join(d, name))
        if os.path.isfile(p):
            return p
    return ""


def include_at(line_text: str) -> tuple[str, bool] | None:
    """``("stdint.h", True)`` when the line is an ``#include``."""
    m = re.match(r'\s*#\s*include\s*([<"])([^>"]+)[>"]', line_text)
    return (m.group(2), m.group(1) == "<") if m else None


# ------------------------------------------------------------------ index
@dataclass
class ProjectIndex:
    """Symbols of a project's files and the headers they reach."""

    include_dirs: list[str] = field(default_factory=list)
    system_dirs: list[str] = field(default_factory=list)
    max_files: int = 3000
    files: dict[str, tuple[float, list[Symbol]]] = field(default_factory=dict)
    by_name: dict[str, list[Symbol]] = field(default_factory=dict)

    @classmethod
    def for_project(cls, project, gcc: str = "") -> "ProjectIndex":
        idx = cls()
        idx.configure(project, gcc)
        return idx

    def configure(self, project, gcc: str = "") -> None:
        t = project.target()
        self.project_dir = project.directory
        self.project_files = [project.abspath(f) for f in project.all_files()]
        self.include_dirs = [project.abspath(i) for i in t.include_paths]
        self.system_dirs = toolchain_include_dirs(gcc) if gcc else []

    def refresh(self, extra_files: list[str] | None = None, index_system: bool = True) -> int:
        """(Re)scan changed files; returns how many files were scanned.  Thread-safe for readers:
        the lookup tables are rebuilt and swapped in one assignment."""
        todo = list(dict.fromkeys(list(getattr(self, "project_files", [])) + list(extra_files or [])))
        seen: set[str] = set()
        new_files: dict[str, tuple[float, list[Symbol]]] = {}
        scanned = 0
        while todo and len(seen) < self.max_files:
            path = todo.pop(0)
            if path in seen:
                continue
            seen.add(path)
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            old = self.files.get(path)
            if old and old[0] == mtime:
                syms = old[1]
            else:
                syms = scan_file(path)
                scanned += 1
            new_files[path] = (mtime, syms)
            # follow #include so library headers (CMSIS, FreeRTOS...) are known too
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    head = fh.read(400_000)
            except OSError:
                continue
            for m in _INCLUDE_RE.finditer(head):
                angle = m.group(1) == "<"
                if angle and not index_system:
                    continue
                p = resolve_include(m.group(2), path, self.include_dirs, self.system_dirs, angle)
                if p and p not in seen:
                    todo.append(p)
        by_name: dict[str, list[Symbol]] = {}
        for _mt, syms in new_files.values():
            for s in syms:
                by_name.setdefault(s.name, []).append(s)
        self.files, self.by_name = new_files, by_name
        return scanned

    def update_file(self, path: str, text: str) -> None:
        """Rescan one file from unsaved editor text (no disk access)."""
        syms = scan_asm(text, path) if path.lower().endswith((".s", ".asm")) else scan_c(text, path)
        files = dict(self.files)
        files[path] = (-1.0, syms)
        by_name: dict[str, list[Symbol]] = {}
        for _mt, ss in files.values():
            for s in ss:
                by_name.setdefault(s.name, []).append(s)
        self.files, self.by_name = files, by_name

    # ---------------------------------------------------------- lookups
    def definitions(self, name: str, from_file: str = "") -> list[Symbol]:
        """Everything named ``name``, best match first (definitions, same file, project files)."""
        syms = list(self.by_name.get(name, []))
        proj = set(getattr(self, "project_files", []))
        root = getattr(self, "project_dir", "") + os.sep

        def outside(s: Symbol) -> int:
            return 0 if s.file in proj else 1 if root != os.sep and s.file.startswith(root) else 2

        syms.sort(key=lambda s: (not s.is_definition, s.file != from_file, outside(s),
                                 KIND_ORDER.get(s.kind, 9), s.file, s.line))
        return syms

    def doc_for(self, name: str) -> str:
        """The first documentation comment found for ``name`` (prototypes often carry it)."""
        return next((s.doc for s in self.definitions(name) if s.doc), "")

    def definition(self, name: str, from_file: str = "") -> Symbol | None:
        d = self.definitions(name, from_file)
        return d[0] if d else None

    def complete(self, prefix: str, limit: int = 60, members: bool = False) -> list[Symbol]:
        """Symbols for a typed prefix: exact-case prefix, then any-case prefix, then 'contains'."""
        p = prefix.lower()
        out: dict[str, Symbol] = {}
        for name, syms in self.by_name.items():
            if p and p not in name.lower():
                continue
            pick = [s for s in syms if (s.kind == "member") == members] if members else \
                [s for s in syms if s.kind != "member"]
            if not pick:
                continue
            pick.sort(key=lambda s: (not s.is_definition, KIND_ORDER.get(s.kind, 9)))
            out[name] = pick[0]

        def rank(s: Symbol):          # exact-case prefix, any-case prefix, then 'contains'; A-Z within
            n = s.name
            return (not n.startswith(prefix), not n.lower().startswith(p), n.lower(), n)

        return sorted(out.values(), key=rank)[:limit]


def keyword_candidates(prefix: str) -> list[str]:
    p = prefix.lower()
    return [k for k in C_KEYWORDS if k.lower().startswith(p) and k != prefix]


def identifier_at(text: str, col: int) -> tuple[str, int, int]:
    """(identifier, start, end) around column ``col`` (0-based) of a line; ("", col, col) if none."""
    for m in _IDENT.finditer(text):
        if m.start() <= col <= m.end():
            return m.group(0), m.start(), m.end()
    return "", col, col


def number_info(token: str) -> str:
    """``0x1F`` -> ``31 · 0x1F · 0b11111`` for hovering over a number."""
    t = token.rstrip("uUlL")
    try:
        v = int(t, 0)
    except ValueError:
        return ""
    return f"{v} · 0x{v:X} · 0b{v:b}"


# ----------------------------------------------------------- local scope
_TYPE_WORDS = set(C_KEYWORDS) | _STORAGE


def locals_at(text: str, offset: int, path: str = "") -> list[Symbol]:
    """Parameters and local variables visible at ``offset`` inside a function body.

    Declarations are taken from the start of the enclosing function up to the
    cursor (the innermost are listed first, so they win on name clashes).
    Kinds: ``param`` and ``local``; ``signature`` holds the declaration.
    """
    code = _blank_preprocessor(blank_comments_and_strings(text[:offset]))
    # find the '{' at depth 0 that opened the function containing offset
    depth, body_open = 0, -1
    stack: list[int] = []
    for i, c in enumerate(code):
        if c == "{":
            stack.append(i)
        elif c == "}" and stack:
            stack.pop()
    if not stack:
        return []
    body_open = stack[0]
    head_start = max(code.rfind(";", 0, body_open), code.rfind("}", 0, body_open)) + 1
    head = code[head_start:body_open]
    m = _FUNC.search(head.strip())
    if not m:
        return []
    lines = _Lines(text)
    out: list[Symbol] = []
    params_text = m.group("params")
    params_off = head_start + head.find(params_text) if params_text else head_start
    pos = 0
    for part in params_text.split(","):
        names = _declared_names(part) if part.strip() not in ("void", "") else []
        for nm, off in names:
            ln, col = lines.pos(params_off + pos + off)
            out.append(Symbol(nm, "param", path, ln, col, _squash(part), m.group("name")))
        pos += len(part) + 1
    body = code[body_open + 1:]
    base = body_open + 1
    # blocks that are already closed before the cursor: their declarations are out of scope
    closed: list[tuple[int, int]] = []
    opens: list[int] = []
    for i, c in enumerate(body):
        if c == "{":
            opens.append(i)
        elif c == "}" and opens:
            closed.append((opens.pop(), i))

    def out_of_scope(p: int) -> bool:
        return any(o < p < c for o, c in closed)
    # statements inside the body (any depth): split on ; { } and the for-loop '('
    for sm in re.finditer(r"[^;{}]+", body):
        stmt = sm.group(0)
        s = stmt.strip()
        if not s:
            continue
        for_m = re.match(r"for\s*\(\s*(.*)$", s, re.S)
        if for_m:
            s = for_m.group(1)
            stmt = sm.group(0)
            nxt = body.find("{", sm.end())      # the loop body: its variable lives only there
            if nxt >= 0 and any(o == nxt for o, _c in closed):
                continue
        if out_of_scope(sm.start()):
            continue
        if re.match(r"(return|if|while|switch|case|goto|break|continue|else|do)\b", s):
            continue
        first = _IDENT.match(s)
        if not first:
            continue
        # a declaration starts with a type: a known type word, a *_t / typedef-looking name followed by a name
        words = _IDENT.findall(re.sub(r"=.*", "", s, flags=re.S))
        if len(words) < 2 or "(" in re.sub(r"\(\s*\*", "", re.sub(r"=.*", "", s, flags=re.S)):
            continue
        if words[0] not in _TYPE_WORDS and not re.search(r"(_t|_T|_TypeDef|Type|Handle_t)$", words[0]) \
                and not words[0][:1].isupper() and words[0] not in ("u8", "u16", "u32", "s8", "s16", "s32"):
            continue
        lead = sm.start() + stmt.find(s[:10]) if s else sm.start()
        declared = [(nm, off) for nm, off in _declared_names(s) if nm not in _TYPE_WORDS]
        type_prefix = _squash(re.sub(r"[*\s]+$", "", s[:declared[0][1]])) if declared else ""
        for nm, off in declared:
            stars = re.search(r"(\**)\s*$", s[:off]).group(1)
            ln, col = lines.pos(base + lead + off)
            out.append(Symbol(nm, "local", path, ln, col, f"{type_prefix} {stars}{nm}".strip(), m.group("name")))
    # innermost / latest first, one entry per name
    seen: set[str] = set()
    result = []
    for s in reversed(out):
        if s.name not in seen:
            seen.add(s.name)
            result.append(s)
    return result


def base_type(declaration: str, name: str) -> str:
    """``const GPIO_Regs *p`` + ``p`` -> ``GPIO_Regs``; struct/union tags keep their tag name."""
    d = re.sub(r"\b(const|volatile|static|extern|register|struct|union|enum|__IO|__I|__O)\b", " ", declaration)
    m = re.search(rf"([A-Za-z_]\w*)\s*[\s*]*\b{re.escape(name)}\b", d)
    return m.group(1) if m else ""


def object_type(index: "ProjectIndex", local_syms: list[Symbol], obj: str) -> str:
    """Type name of ``obj`` (before ``.``/``->``): a local, a global, or a CMSIS-style
    macro such as ``#define GPIOA ((GPIO_TypeDef *) GPIOA_BASE)``."""
    for s in local_syms:
        if s.name == obj:
            return base_type(s.signature, obj)
    for s in index.definitions(obj):
        if s.kind in ("variable", "extern", "member", "param", "local"):
            t = base_type(s.signature, obj)
            if t:
                return t
        if s.kind == "macro":
            m = re.search(r"\(\s*\(?\s*([A-Za-z_]\w*)\s*\*\s*\)", s.signature)
            if m:
                return m.group(1)
    return ""


def member_owner_names(index: "ProjectIndex", type_name: str) -> set[str]:
    """Scope names whose members belong to ``type_name`` (follows ``typedef struct x X``)."""
    names = {type_name}
    for s in index.definitions(type_name):
        m = re.search(r"\b(?:struct|union)\s+([A-Za-z_]\w*)", s.signature)
        if m:
            names.add(m.group(1))
    return names
