"""Find in Files / Replace in Files: the search engine and the panel's safety rules.

Every test runs against a real temporary project tree.  The replacement tests check
what is (and is not) written to disk, and that a recovery copy exists for each file.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import threading

import pytest

from forgem.core.search import (SearchRequest, apply_replacements, decode_text,
                                search_project, split_patterns)


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "proj"
    files = {
        "src/main.c": "int counter = 0;\nvoid tick(void) { counter++; }\nint counters;\n",
        "src/uart.c": "// Counter in a comment\nint Counter_Value;\n",
        "inc/board.h": "#define COUNTER_MAX 10\n",
        "docs/notes.md": "counter notes\n",
        "build/Debug/main.lst": "counter in build output\n",
        ".git/HEAD": "counter in git metadata\n",
        ".forgem/backups/old/main.c": "counter in an old backup\n",
        "firmware.hex": ":counter\n",
        "lib/libx.a": "counter\n",
    }
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (root / "blob.dat").write_bytes(b"counter\x00\x01\x02binary")
    return root


def rels(result) -> list[str]:
    return [f.rel_path for f in result.files]


# ------------------------------------------------------------------ engine
def test_default_exclusions_skip_build_vcs_backups_and_binaries(tree):
    res = search_project(SearchRequest("counter", roots=(str(tree),)))
    assert rels(res) == ["docs/notes.md", "inc/board.h", "src/main.c", "src/uart.c"]
    assert res.skipped >= 3                     # .hex, .a and the NUL-containing blob
    assert not res.error and not res.cancelled


def test_case_word_and_regex_options(tree):
    root = (str(tree),)
    assert search_project(SearchRequest("counter", roots=root)).total_matches == 7
    assert search_project(SearchRequest("counter", roots=root, case_sensitive=True)).total_matches == 4
    words = search_project(SearchRequest("counter", roots=root, whole_word=True))
    assert sorted((f.rel_path, len(f.matches)) for f in words.files) == [
        ("docs/notes.md", 1), ("src/main.c", 2), ("src/uart.c", 1)]
    rx = search_project(SearchRequest(r"COUNTER_\w+", roots=root, regex=True, case_sensitive=True))
    assert [(m.rel_path, m.line, m.column, m.matched_text) for f in rx.files for m in f.matches] == [
        ("inc/board.h", 1, 9, "COUNTER_MAX")]


def test_include_and_exclude_patterns(tree):
    root = (str(tree),)
    only_c = search_project(SearchRequest("counter", roots=root, include=split_patterns("*.c; *.h")))
    assert rels(only_c) == ["inc/board.h", "src/main.c", "src/uart.c"]
    no_src = search_project(SearchRequest("counter", roots=root, exclude=split_patterns("src/*")))
    assert rels(no_src) == ["docs/notes.md", "inc/board.h"]
    assert split_patterns(" *.c,*.c ;\n*.h ") == ("*.c", "*.h")


def test_invalid_regex_and_empty_query_are_reported_not_raised(tree):
    bad = search_project(SearchRequest("count(er", roots=(str(tree),), regex=True))
    assert bad.error.startswith("Invalid regular expression") and not bad.files
    assert "Enter text" in search_project(SearchRequest("", roots=(str(tree),))).error


def test_unicode_and_lossy_files(tmp_path):
    (tmp_path / "u.c").write_text("// Größe: µA\nint größe;\n", encoding="utf-8")
    (tmp_path / "latin.c").write_bytes(b"// caf\xe9 counter\n")
    res = search_project(SearchRequest("größe", roots=(str(tmp_path),)))
    assert [(m.line, m.column) for f in res.files for m in f.matches] == [(1, 4), (2, 5)]
    text, enc = decode_text(b"caf\xe9")
    assert "caf" in text and enc != "utf-8"
    latin = search_project(SearchRequest("counter", roots=(str(tmp_path),)))
    assert [f.rel_path for f in latin.files] == ["latin.c"]      # undecodable bytes never abort a search


def test_cancellation_stops_the_search(tree):
    cancel = threading.Event()
    seen: list[str] = []

    def progress(index, total, path):
        seen.append(path)
        cancel.set()

    res = search_project(SearchRequest("counter", roots=(str(tree),)), cancel=cancel, progress=progress)
    assert res.cancelled and len(seen) == 1 and res.matched_files <= 1


def test_explicit_open_files_scope(tree):
    res = search_project(SearchRequest("counter", files=(str(tree / "src/main.c"), str(tree / "firmware.hex"))))
    assert rels(res) == ["main.c"]


def test_excerpts_drop_source_indentation_but_keep_the_match(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.c").write_text("void f(void)\n{\n\t    g_ticks++;\n}\n    \n", encoding="utf-8")
    (match,) = search_project(SearchRequest("g_ticks", roots=(str(root),))).files[0].matches
    assert match.excerpt == "g_ticks++;"
    assert match.excerpt[match.excerpt_start:match.excerpt_end] == "g_ticks"
    assert match.column == 6
    blank = search_project(SearchRequest(r"^\s+$", roots=(str(root),), regex=True)).files[0].matches[0]
    assert blank.excerpt[blank.excerpt_start:blank.excerpt_end].strip() == ""


def test_replace_with_capture_groups_and_zero_length_matches():
    from forgem.core.search import _compile, _search_file
    content = "a1 b22 c333\n"
    req = SearchRequest(r"(\w)(\d+)", regex=True)
    matches = _search_file("x.c", content, _compile(req), req, r"\2\1")
    assert apply_replacements(content, matches) == ("1a 22b 333c\n", 3)
    zero = SearchRequest(r"^", regex=True)
    zmatches = _search_file("x.c", "one\ntwo\n", _compile(zero), zero, "> ")
    assert apply_replacements("one\ntwo\n", zmatches)[0].startswith("> one\n> two\n")
    assert apply_replacements(content, []) == (content, 0)


# ---------------------------------------------------------- replace in files
pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class FakeEditor:
    def __init__(self, path: str, modified: bool = False) -> None:
        self.path, self.is_modified = path, modified
        self.loaded: list[str] = []

    def cursor_line_col(self):
        return 1, 1

    def load(self, path):
        self.loaded.append(path)

    def go_to_line(self, *a, **k):
        pass


class FakeProject:
    def __init__(self, directory: str) -> None:
        self.directory = directory


def make_panel(app, tree, editors=()):
    from forgem.ui.search_panel import ProjectSearchPanel
    return ProjectSearchPanel(project_provider=lambda: FakeProject(str(tree)),
                              editors_provider=lambda: list(editors))


def everything(result) -> dict[str, set[int]]:
    return {f.path: set(range(len(f.matches))) for f in result.files}


def sha(path) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_selective_replace_writes_only_chosen_matches_and_keeps_backups(app, tree):
    panel = make_panel(app, tree)
    res = search_project(SearchRequest("counter", replace="ticks", roots=(str(tree),), whole_word=True))
    main_c = str(tree / "src/main.c")
    before = open(main_c, "rb").read()
    report = panel.apply_replacement_selection(res, {main_c: {1}})
    assert (report.changed_files, report.changed_matches, report.skipped) == (1, 1, [])
    assert open(main_c).read() == "int counter = 0;\nvoid tick(void) { ticks++; }\nint counters;\n"
    assert (tree / "docs/notes.md").read_text() == "counter notes\n"
    manifest = json.load(open(os.path.join(report.backup_dir, "manifest.json")))
    entry, = manifest["files"]
    assert entry["path"] == os.path.normpath(main_c) and entry["sha256_after"] == sha(main_c)
    assert open(os.path.join(report.backup_dir, entry["backup"]), "rb").read() == before
    assert os.path.commonpath([report.backup_dir, str(tree / ".forgem" / "backups")]) == str(
        tree / ".forgem" / "backups")
    again = search_project(SearchRequest("counter", roots=(str(tree),)))
    assert not any(".forgem" in f.rel_path for f in again.files)    # backups are never searched


def test_replace_refuses_unsaved_buffers(app, tree):
    main_c = str(tree / "src/main.c")
    panel = make_panel(app, tree, [FakeEditor(os.path.normpath(main_c), modified=True)])
    res = search_project(SearchRequest("counter", replace="x", roots=(str(tree),)))
    old = sha(main_c)
    report = panel.apply_replacement_selection(res, everything(res))
    assert sha(main_c) == old
    assert any("main.c" in s and "unsaved editor changes" in s for s in report.skipped)
    assert report.changed_files == 3                # the other files were still changed


@pytest.mark.skipif(sys.platform.startswith("win") or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="needs POSIX permissions and a non-root user")
def test_replace_refuses_read_only_files(app, tree):
    uart = tree / "src/uart.c"
    os.chmod(uart, stat.S_IRUSR | stat.S_IRGRP)
    try:
        res = search_project(SearchRequest("counter", replace="x", roots=(str(tree),)))
        report = make_panel(app, tree).apply_replacement_selection(res, everything(res))
        assert uart.read_text() == "// Counter in a comment\nint Counter_Value;\n"
        assert any("uart.c" in s and "read-only" in s for s in report.skipped)
    finally:
        os.chmod(uart, stat.S_IRUSR | stat.S_IWUSR)


def test_replace_refuses_files_changed_after_the_search(app, tree):
    res = search_project(SearchRequest("counter", replace="x", roots=(str(tree),)))
    (tree / "inc/board.h").write_text("#define COUNTER_MAX 99\n")
    report = make_panel(app, tree).apply_replacement_selection(res, everything(res))
    assert (tree / "inc/board.h").read_text() == "#define COUNTER_MAX 99\n"
    assert any("board.h" in s and "changed on disk" in s for s in report.skipped)


def test_replace_refuses_lossy_decoded_files(app, tmp_path):
    path = tmp_path / "weird.c"
    from forgem.core import search as search_mod
    path.write_bytes(b"counter \xff\xfe\n")
    res = search_project(SearchRequest("counter", replace="x", roots=(str(tmp_path),)))
    res.files[0].encoding = search_mod.LOSSY_ENCODING   # whatever the locale, force the lossy case
    report = make_panel(app, tmp_path).apply_replacement_selection(res, everything(res))
    assert path.read_bytes() == b"counter \xff\xfe\n"
    assert any("not valid UTF-8" in s for s in report.skipped) and not report.backup_dir


def test_clean_open_editor_is_reloaded_after_replace(app, tree):
    main_c = os.path.normpath(str(tree / "src/main.c"))
    editor = FakeEditor(main_c)
    res = search_project(SearchRequest("counter", replace="x", roots=(str(tree),)))
    report = make_panel(app, tree, [editor]).apply_replacement_selection(res, {main_c: {0}})
    assert report.changed_paths == [main_c] and editor.loaded == [main_c]
    assert stat.S_IMODE(os.stat(main_c).st_mode) & stat.S_IRUSR


def test_a_new_search_replaces_a_running_one_and_ignores_its_late_result(app, tree, monkeypatch):
    """Pressing Enter on an edited query used to cancel the running search and start nothing,
    leaving "Search cancelled · 0 matches" instead of the new results."""
    import time

    from forgem.ui import search_panel as module
    release = threading.Event()
    real = module.search_project

    def slow_first(request, cancel=None, progress=None):
        if request.query == "first":
            release.wait(10)                    # still running when the second search starts
        return real(request, cancel, progress)

    monkeypatch.setattr(module, "search_project", slow_first)
    panel = make_panel(app, tree)
    panel.query.setText("first")
    assert panel.search()
    first = panel.worker
    panel.query.setText("counter")
    assert panel.search()                       # replaces, does not merely cancel
    assert panel.worker is not first and first.cancel_token.is_set()
    deadline = time.monotonic() + 10
    while panel.worker is not None and time.monotonic() < deadline:
        app.processEvents()
    release.set()
    first.wait(5000)
    for _ in range(20):
        app.processEvents()                     # the replaced search's late result arrives now
    assert panel.last_result is not None and panel.last_result.request.query == "counter"
    assert not panel.last_result.cancelled and panel.last_result.total_matches > 0
    assert "cancelled" not in panel.status.text()


def test_narrow_result_rows_keep_the_match_visible(app):
    from PySide6.QtGui import QFont, QFontMetrics

    from forgem.ui.search_panel import fit_excerpt
    fm = QFontMetrics(QFont())
    line = "volatile uint32_t g_ticks;      /* milliseconds since start */"
    start = line.index("g_ticks")
    end = start + len("g_ticks")
    text, s, e = fit_excerpt(line, start, end, fm, 10_000)
    assert (text, s, e) == (line, start, end)                     # room: unchanged
    width = fm.horizontalAdvance("volatile uint32_t g_t")         # match would be cut off
    text, s, e = fit_excerpt(line, start, end, fm, width)
    assert text.startswith("…") and text[s:e] == "g_ticks"
    assert fm.horizontalAdvance(text[:e]) <= width                 # whole match fits
    assert fit_excerpt("g_ticks++;", 0, 7, fm, 5) == ("g_ticks++;", 0, 7)   # match at the start


def test_replace_preview_highlights_and_reveals_the_change_on_long_lines(app, tmp_path):
    from forgem.ui.search_panel import ReplacePreviewDialog
    root = tmp_path / "p"
    root.mkdir()
    padding = "x" * 400
    (root / "a.c").write_text(f"int a;\nint b = {padding} + g_ticks;\nint c;\n", encoding="utf-8")
    res = search_project(SearchRequest("g_ticks", replace="g_millis", roots=(str(root),)))
    dialog = ReplacePreviewDialog(res)
    try:
        dialog.resize(700, 500)
        dialog.show()
        match_item = dialog.tree.topLevelItem(0).child(0)
        dialog.tree.setCurrentItem(match_item)
        app.processEvents()
        (before,) = dialog.before.extraSelections()
        (after,) = dialog.after.extraSelections()
        assert before.cursor.selectedText() == "g_ticks"
        assert after.cursor.selectedText() == "g_millis"
        for box in (dialog.before, dialog.after):
            assert box.horizontalScrollBar().value() == 0           # wrapped: lines read from their start
            assert box.viewport().rect().contains(box.cursorRect())  # and the far-right match is in view
    finally:
        dialog.close()
