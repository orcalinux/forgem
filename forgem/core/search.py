"""Text search and safe replacement over a ForgeM project.

The search engine is deliberately independent of Qt widgets: it can be exercised
against a temporary project, run in a worker thread, and reused by future search
surfaces.  It reads files as UTF-8 (replacement characters are kept rather than
failing a whole search), skips binary content and generated firmware artifacts,
and returns byte-stable snapshots used by the replacement preview and apply step.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import fnmatch
import hashlib
import os
import re
from typing import Callable, Iterable


DEFAULT_EXCLUDED_DIRS = frozenset({
    ".git", ".hg", ".svn", ".forgem", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".tox", ".venv", "venv", "env", "node_modules", "build", "out", "dist",
    "CMakeFiles", ".idea", ".vscode",
})

#: Generated or binary artifacts that should never enter a text search by default.
BINARY_EXTENSIONS = frozenset({
    ".elf", ".axf", ".bin", ".hex", ".ihex", ".srec", ".s19", ".s28", ".s37", ".mot",
    ".o", ".obj", ".a", ".lib", ".so", ".dll", ".dylib", ".exe", ".pack",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".ico", ".tif", ".tiff",
    ".pdf", ".zip", ".7z", ".rar", ".gz", ".bz2", ".xz", ".tar", ".tgz",
    ".woff", ".woff2", ".ttf", ".otf", ".db", ".sqlite", ".pyc", ".class",
})

DEFAULT_EXCLUDED_GLOBS = (
    "*.elf", "*.axf", "*.bin", "*.hex", "*.ihex", "*.srec", "*.s19", "*.s28", "*.s37",
    "*.o", "*.obj", "*.a", "*.lib", "*.pack", "*.map.tmp",
)

DEFAULT_INCLUDE_HINT = "*.c, *.h, *.cpp, *.hpp, *.s, *.S, *.py, *.ld, *.txt, *.md, *.json"


class SearchError(ValueError):
    """A search request that cannot be run (for example an invalid expression)."""


@dataclass(frozen=True)
class SearchRequest:
    query: str
    replace: str = ""
    roots: tuple[str, ...] = ()
    files: tuple[str, ...] = ()
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    case_sensitive: bool = False
    whole_word: bool = False
    regex: bool = False
    multiline: bool = False
    max_results: int = 5000
    max_file_bytes: int = 4_000_000


@dataclass(frozen=True)
class SearchMatch:
    path: str
    rel_path: str
    line: int
    column: int
    start: int
    end: int
    matched_text: str
    line_text: str
    excerpt: str
    excerpt_start: int
    excerpt_end: int
    replacement: str = ""


@dataclass
class FileResult:
    path: str
    rel_path: str
    content: str
    digest: str
    encoding: str = "utf-8"
    matches: list[SearchMatch] = field(default_factory=list)


@dataclass
class SearchResult:
    request: SearchRequest
    files: list[FileResult] = field(default_factory=list)
    scanned: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)
    cancelled: bool = False
    truncated: bool = False
    error: str = ""

    @property
    def total_matches(self) -> int:
        return sum(len(f.matches) for f in self.files)

    @property
    def matched_files(self) -> int:
        return len(self.files)


def split_patterns(value: str | Iterable[str] | None) -> tuple[str, ...]:
    """Accept GUI text (commas, semicolons or lines) or an iterable; trim and de-duplicate."""
    if value is None:
        return ()
    values = re.split(r"[,;\n]+", value) if isinstance(value, str) else list(value)
    seen: dict[str, None] = {}
    for item in values:
        item = str(item).strip()
        if item:
            seen.setdefault(item, None)
    return tuple(seen)


def _matches_any(rel_path: str, name: str, patterns: Iterable[str]) -> bool:
    normalized = rel_path.replace("\\", "/")
    for pattern in patterns:
        pattern = pattern.replace("\\", "/")
        if fnmatch.fnmatchcase(normalized, pattern) or fnmatch.fnmatchcase(name, pattern):
            return True
        if pattern.startswith("**/") and fnmatch.fnmatchcase(normalized, pattern[3:]):
            return True
    return False


def _is_binary_name(path: str) -> bool:
    return os.path.splitext(path)[1].casefold() in BINARY_EXTENSIONS


def _safe_rel(path: str, root: str) -> str:
    try:
        rel = os.path.relpath(path, root)
    except ValueError:
        rel = path
    if rel == ".":
        rel = os.path.basename(path)
    return rel.replace(os.sep, "/")


def iter_files(request: SearchRequest, cancel=None) -> tuple[list[str], int, int, list[str]]:
    """Return ``(files, skipped, walked, errors)`` in deterministic path order."""
    found: dict[str, None] = {}
    skipped = walked = 0
    errors: list[str] = []
    excluded = tuple(DEFAULT_EXCLUDED_GLOBS) + tuple(request.exclude)

    explicit = [os.path.normpath(os.path.abspath(p)) for p in request.files if p]
    try:
        explicit_root = os.path.commonpath([os.path.dirname(p) for p in explicit]) if explicit else os.getcwd()
    except ValueError:
        explicit_root = os.path.dirname(explicit[0]) if explicit else os.getcwd()
    for path in explicit:
        if cancel is not None and cancel.is_set():
            break
        walked += 1
        name = os.path.basename(path)
        if not os.path.isfile(path) or _is_binary_name(path):
            skipped += 1
            continue
        rel = _safe_rel(path, explicit_root)
        if request.include and not _matches_any(rel, name, request.include):
            skipped += 1
            continue
        if _matches_any(rel, name, excluded):
            skipped += 1
            continue
        found.setdefault(path, None)

    for raw_root in request.roots:
        if cancel is not None and cancel.is_set():
            break
        root = os.path.normpath(os.path.abspath(raw_root))
        if not os.path.isdir(root):
            if os.path.isfile(root):
                explicit.append(root)
            else:
                errors.append(f"{root}: folder not found")
            continue
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            if cancel is not None and cancel.is_set():
                break
            dirnames[:] = sorted(d for d in dirnames if d not in DEFAULT_EXCLUDED_DIRS)
            for name in sorted(filenames):
                path = os.path.normpath(os.path.join(dirpath, name))
                rel = _safe_rel(path, root)
                walked += 1
                if _is_binary_name(path) or _matches_any(rel, name, excluded):
                    skipped += 1
                    continue
                if request.include and not _matches_any(rel, name, request.include):
                    skipped += 1
                    continue
                if os.path.islink(path) or not os.path.isfile(path):
                    skipped += 1
                    continue
                found.setdefault(path, None)
    return sorted(found), skipped, walked, errors


def _compile(request: SearchRequest) -> re.Pattern:
    query = request.query
    if not query:
        raise SearchError("Enter text or a regular expression to find.")
    pattern = query if request.regex else re.escape(query)
    if request.whole_word:
        pattern = rf"(?<!\w)(?:{pattern})(?!\w)"
    flags = re.MULTILINE
    if not request.case_sensitive:
        flags |= re.IGNORECASE
    if request.regex and request.multiline:
        flags |= re.DOTALL
    try:
        return re.compile(pattern, flags)
    except re.error as exc:
        raise SearchError(f"Invalid regular expression: {exc}") from exc


def _line_and_column(text: str, position: int) -> tuple[int, int, int]:
    line_start = text.rfind("\n", 0, position) + 1
    line = text.count("\n", 0, position) + 1
    return line, position - line_start + 1, line_start


def _excerpt(line: str, start: int, end: int, limit: int = 360) -> tuple[str, int, int]:
    indent = min(len(line) - len(line.lstrip(" \t")), start)
    if indent:
        line, start, end = line[indent:], start - indent, end - indent
    if len(line) <= limit:
        return line, start, end
    left = max(0, start - 100)
    left = min(left, max(0, len(line) - limit))
    right = min(len(line), left + limit)
    return line[left:right], max(0, start - left), max(0, end - left)


def _search_file(path: str, content: str, regex: re.Pattern, request: SearchRequest,
                 replacement: str = "") -> list[SearchMatch]:
    matches: list[SearchMatch] = []
    for found in regex.finditer(content):
        start, end = found.span()
        line, column, line_start = _line_and_column(content, start)
        line_end = content.find("\n", end)
        if line_end < 0:
            line_end = len(content)
        line_text = content[line_start:line_end].rstrip("\r")
        local_start = max(0, start - line_start)
        local_end = max(local_start, end - line_start)
        excerpt, ex_start, ex_end = _excerpt(line_text, local_start, local_end)
        if request.regex and replacement:
            try:
                replacement_text = found.expand(replacement)
            except (re.error, IndexError) as exc:
                raise SearchError(f"Invalid replacement expression: {exc}") from exc
        else:
            replacement_text = replacement
        matches.append(SearchMatch(
            path=path,
            rel_path=os.path.basename(path),
            line=line,
            column=column,
            start=start,
            end=end,
            matched_text=found.group(0),
            line_text=line_text,
            excerpt=excerpt,
            excerpt_start=ex_start,
            excerpt_end=ex_end,
            replacement=replacement_text,
        ))
    return matches


#: Encoding label for text that could only be decoded with replacement characters.  Such a
#: file can be searched, but writing it back would corrupt the bytes that did not decode.
LOSSY_ENCODING = "utf-8 (lossy)"


def decode_text(data: bytes) -> tuple[str, str]:
    """Decode bytes as UTF-8; fall back to the locale encoding, then replacement characters.

    The last fallback is reported as :data:`LOSSY_ENCODING` so replacement can refuse it."""
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        import locale
        encoding = locale.getpreferredencoding(False) or "utf-8"
        try:
            return data.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError):
            return data.decode("utf-8", errors="replace"), LOSSY_ENCODING


def search_project(request: SearchRequest, cancel=None,
                   progress: Callable[[int, int, str], None] | None = None,
                   replacement: str | None = None) -> SearchResult:
    """Run a search synchronously.  The UI wraps this in :class:`SearchWorker`."""
    result = SearchResult(request)
    try:
        regex = _compile(request)
    except SearchError as exc:
        result.error = str(exc)
        return result
    paths, result.skipped, _walked, result.errors = iter_files(request, cancel)
    replacement = request.replace if replacement is None else replacement
    if request.roots:
        display_root = os.path.normpath(os.path.abspath(request.roots[0]))
    elif paths:
        try:
            display_root = os.path.commonpath([os.path.dirname(p) for p in paths])
        except ValueError:
            display_root = os.path.dirname(paths[0])
    else:
        display_root = os.getcwd()
    total = len(paths)
    for index, path in enumerate(paths, 1):
        if cancel is not None and cancel.is_set():
            result.cancelled = True
            break
        if progress is not None:
            progress(index, total, path)
        try:
            if os.path.getsize(path) > request.max_file_bytes:
                result.skipped += 1
                continue
            with open(path, "rb") as fh:
                data = fh.read()
            if b"\x00" in data[:8192]:
                result.skipped += 1
                continue
            content, encoding = decode_text(data)
            matches = _search_file(path, content, regex, request, replacement)
            result.scanned += 1
            if matches:
                digest = hashlib.sha256(data).hexdigest()
                rel = _safe_rel(path, display_root)
                matches = [SearchMatch(**{**m.__dict__, "rel_path": rel}) for m in matches]
                result.files.append(FileResult(path, rel, content, digest, encoding, matches))
            if result.total_matches >= request.max_results:
                result.truncated = True
                break
        except (OSError, UnicodeError, SearchError) as exc:
            result.errors.append(f"{_safe_rel(path, os.getcwd())}: {exc}")
            if isinstance(exc, SearchError):
                result.error = str(exc)
                break
    if cancel is not None and cancel.is_set():
        result.cancelled = True
    return result


def apply_replacements(content: str, matches: Iterable[SearchMatch]) -> tuple[str, int]:
    """Apply selected matches to *content* and return ``(new_content, count)``.

    Matches are non-overlapping regex results.  Applying in source order keeps the
    operation deterministic, including zero-length regular-expression matches.
    """
    selected = sorted(matches, key=lambda m: (m.start, m.end))
    if not selected:
        return content, 0
    parts: list[str] = []
    cursor = 0
    count = 0
    for match in selected:
        if match.start < cursor or match.end < match.start:
            continue
        parts.append(content[cursor:match.start])
        parts.append(match.replacement)
        cursor = match.end
        count += 1
    parts.append(content[cursor:])
    return "".join(parts), count
