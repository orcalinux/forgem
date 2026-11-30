"""Dockable project-wide Find in Files and preview-based Replace in Files."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
import os
import stat
import tempfile
from typing import Callable

from PySide6.QtCore import QRect, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QTextCursor, QTextOption
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMenu, QPlainTextEdit, QProgressBar,
                               QPushButton, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTextEdit,
                               QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget)

from forgem.core.search import (DEFAULT_INCLUDE_HINT, LOSSY_ENCODING, FileResult, SearchMatch, SearchRequest,
                                SearchResult, apply_replacements, search_project, split_patterns)
from forgem.ui import message, themes
from forgem.ui.design import SIZE, SPACE, TYPE
from forgem.ui.editor import editor_font
from forgem.ui.icons import file_icon, icon
from forgem.ui.widgets import EmptyState


ROLE_PATH = Qt.UserRole
ROLE_LINE = Qt.UserRole + 1
ROLE_COLUMN = Qt.UserRole + 2
ROLE_MATCH = Qt.UserRole + 3
ROLE_EXCERPT = Qt.UserRole + 4
ROLE_EXCERPT_START = Qt.UserRole + 5
ROLE_EXCERPT_END = Qt.UserRole + 6
ROLE_FILE = Qt.UserRole + 7


class SearchWorker(QThread):
    progress = Signal(int, int, str)
    finishedSearch = Signal(object)

    def __init__(self, request: SearchRequest, parent=None) -> None:
        super().__init__(parent)
        self.request = request
        import threading
        self.cancel_token = threading.Event()

    def cancel(self) -> None:
        self.cancel_token.set()

    def run(self) -> None:
        result = search_project(self.request, self.cancel_token,
                                lambda i, total, path: self.progress.emit(i, total, path))
        self.finishedSearch.emit(result)


def fit_excerpt(excerpt: str, start: int, end: int, fm: QFontMetrics, width: int) -> tuple[str, int, int]:
    """Keep the match visible in ``width`` pixels: when the text before it would push it past the
    edge, the start is replaced by an ellipsis and a little context.  Returns (text, start, end)."""
    if start <= 0 or fm.horizontalAdvance(excerpt[:end]) <= width:
        return excerpt, start, end
    for cut in range(max(0, start - 12), start + 1):
        if fm.horizontalAdvance("…" + excerpt[cut:end]) <= width:
            break
    return "…" + excerpt[cut:], start - cut + 1, end - cut + 1


class SearchResultDelegate(QStyledItemDelegate):
    """Rows keep ForgeM's flat continuous selection and highlight the matching text.  The line
    and column are in their own column; this one shows the excerpt with the match kept in view."""

    def sizeHint(self, option, index) -> QSize:
        height = max(SIZE["row_h"], option.fontMetrics.height() + 2 * SPACE["sm"])
        return QSize(super().sizeHint(option, index).width(), height)

    def paint(self, painter: QPainter, option, index) -> None:
        excerpt = index.data(ROLE_EXCERPT)
        if index.column() != 0 or not isinstance(excerpt, str):
            super().paint(painter, option, index)
            return
        t = themes.current()
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        painter.save()
        if opt.state & QStyle.State_Selected:
            painter.fillRect(option.rect, QColor(t.p.selected if opt.state & QStyle.State_Active
                                                 else t.p.selected_inactive))
        elif opt.state & QStyle.State_MouseOver:
            painter.fillRect(option.rect, QColor(t.hover))
        rect = option.rect.adjusted(SPACE["sm"], 0, -SPACE["sm"], 0)
        fm = QFontMetrics(option.font)
        painter.setFont(option.font)
        x = rect.left()
        text_rect = QRect(rect)
        start = max(0, int(index.data(ROLE_EXCERPT_START) or 0))
        end = max(start, int(index.data(ROLE_EXCERPT_END) or start))
        available = text_rect.width()
        if available <= 0:
            painter.restore()
            return
        excerpt, start, end = fit_excerpt(excerpt, start, end, fm, available)
        visible = fm.elidedText(excerpt, Qt.ElideRight, available)
        before = excerpt[:start]
        matched = excerpt[start:end]
        x_before = fm.horizontalAdvance(before)
        x_match = min(fm.horizontalAdvance(matched), max(0, fm.horizontalAdvance(visible) - x_before))
        if start < len(visible) and matched:
            highlight = QRect(x + x_before, rect.top() + 2, max(1, x_match), rect.height() - 4)
            painter.fillRect(highlight.intersected(rect), QColor(t.p.search_match))
        painter.setPen(QColor(t.text))
        painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter | Qt.TextSingleLine, visible)
        if opt.state & QStyle.State_HasFocus:
            painter.fillRect(QRect(option.rect.left(), option.rect.top() + 2, 2,
                                   option.rect.height() - 4), QColor(t.p.focus))
        painter.restore()


@dataclass
class ApplyReport:
    changed_files: int = 0
    changed_matches: int = 0
    changed_paths: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    backup_dir: str = ""
    partial: bool = False


def _options_button(text: str, tip: str) -> QToolButton:
    from forgem.ui.widgets import option_button
    return option_button(text, tip)


class ReplacePreviewDialog(QDialog):
    def __init__(self, result: SearchResult, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("replacePreview")
        self.setWindowTitle("Replace in Files")
        self.result = result
        self._populating = False
        self._file_items: dict[str, QTreeWidgetItem] = {}
        self.tree = self._tree()
        self.before = QPlainTextEdit()
        self.after = QPlainTextEdit()
        for box in (self.before, self.after):
            box.setReadOnly(True)
            box.setLineWrapMode(QPlainTextEdit.WidgetWidth)
            box.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
            box.setFont(editor_font("", max(8, round(TYPE["code"] - 1))))
            box.setMinimumHeight(130)
        self.count = QLabel()
        self.count.setProperty("role", "secondary")
        self.summary = QLabel(
            "Review the affected files and matches. Only checked rows are written. "
            "ForgeM keeps a recoverable copy under .forgem/backups.")
        self.summary.setWordWrap(True)
        self.summary.setProperty("role", "secondary")

        split = QFrame()
        split.setObjectName("replaceDiff")
        diff = QHBoxLayout(split)
        diff.setContentsMargins(0, 0, 0, 0)
        diff.setSpacing(SPACE["sm"])
        before_col = QVBoxLayout()
        before_col.addWidget(QLabel("Before"))
        before_col.addWidget(self.before, 1)
        after_col = QVBoxLayout()
        after_col.addWidget(QLabel("After"))
        after_col.addWidget(self.after, 1)
        diff.addLayout(before_col, 1)
        diff.addLayout(after_col, 1)

        self.apply_button = QPushButton("Replace selected")
        self.apply_button.setProperty("primary", True)
        self.apply_button.setIcon(icon("replace"))
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setDefault(True)
        self.apply_button.setAutoDefault(False)
        self.cancel_button.clicked.connect(self.reject)
        self.apply_button.clicked.connect(self._accept)
        message.fit_button(self.cancel_button)
        message.fit_button(self.apply_button)

        footer = QHBoxLayout()
        footer.addWidget(self.count)
        footer.addStretch(1)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.apply_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACE["xxl"], SPACE["xl"], SPACE["xxl"], SPACE["xl"])
        layout.setSpacing(SPACE["md"])
        layout.addWidget(self.summary)
        layout.addWidget(self.tree, 1)
        layout.addWidget(split, 0)
        layout.addLayout(footer)
        self.resize(980, 720)
        self._populate()
        self.tree.currentItemChanged.connect(self._show_diff)
        first = self.tree.topLevelItem(0)
        if first is not None:
            first.setExpanded(True)
            self.tree.setCurrentItem(first.child(0) if first.childCount() else first)

    def _tree(self):
        from forgem.ui.widgets import flat_tree
        tree = flat_tree(["File / match", "Line", "Replacement"])
        tree.setObjectName("searchResults")
        tree.setItemDelegate(SearchResultDelegate(tree))
        tree.header().setStretchLastSection(True)
        return tree

    def _populate(self) -> None:
        self._populating = True
        self.tree.clear()
        for file_result in self.result.files:
            parent = QTreeWidgetItem([file_result.rel_path, f"{len(file_result.matches)}", ""])
            parent.setIcon(0, file_icon(file_result.path))
            parent.setData(0, ROLE_FILE, file_result.path)
            parent.setFlags(parent.flags() | Qt.ItemIsUserCheckable)
            parent.setCheckState(0, Qt.Checked)
            parent.setToolTip(0, file_result.path)
            parent.setExpanded(True)
            self.tree.addTopLevelItem(parent)
            self._file_items[file_result.path] = parent
            for index, match in enumerate(file_result.matches):
                child = QTreeWidgetItem([
                    match.excerpt,
                    f"{match.line}:{match.column}",
                    match.replacement.replace("\n", "↵") or " ",
                ])
                child.setData(0, ROLE_PATH, file_result.path)
                child.setData(0, ROLE_LINE, match.line)
                child.setData(0, ROLE_COLUMN, match.column)
                child.setData(0, ROLE_MATCH, index)
                child.setData(0, ROLE_EXCERPT, match.excerpt)
                child.setData(0, ROLE_EXCERPT_START, match.excerpt_start)
                child.setData(0, ROLE_EXCERPT_END, match.excerpt_end)
                child.setFlags(child.flags() | Qt.ItemIsUserCheckable)
                child.setCheckState(0, Qt.Checked)
                child.setToolTip(0, f"{file_result.path}:{match.line}:{match.column}\n{match.line_text}")
                parent.addChild(child)
        self._populating = False
        self.tree.itemChanged.connect(self._item_changed)
        self._update_count()

    def _item_changed(self, item: QTreeWidgetItem, _column: int) -> None:
        if self._populating:
            return
        self._populating = True
        try:
            parent = item.parent()
            if parent is None:
                state = item.checkState(0)
                for i in range(item.childCount()):
                    item.child(i).setCheckState(0, state)
            elif parent.childCount():
                states = [parent.child(i).checkState(0) for i in range(parent.childCount())]
                if all(state == Qt.Checked for state in states):
                    parent.setCheckState(0, Qt.Checked)
                elif all(state == Qt.Unchecked for state in states):
                    parent.setCheckState(0, Qt.Unchecked)
                else:
                    parent.setCheckState(0, Qt.PartiallyChecked)
        finally:
            self._populating = False
        self._update_count()

    def _update_count(self) -> None:
        count = sum(len(indexes) for indexes in self.selected().values())
        self.apply_button.setText(f"Replace {count} match{'es' if count != 1 else ''}")
        message.fit_button(self.apply_button)
        self.apply_button.setEnabled(count > 0)
        self.count.setText(f"{count:,} match{'es' if count != 1 else ''} selected")

    def selected(self) -> dict[str, set[int]]:
        selected: dict[str, set[int]] = {}
        for path, parent in self._file_items.items():
            indexes = {parent.child(i).data(0, ROLE_MATCH) for i in range(parent.childCount())
                       if parent.child(i).checkState(0) == Qt.Checked}
            if indexes:
                selected[path] = indexes
        return selected

    def _file_for_path(self, path: str) -> FileResult | None:
        return next((f for f in self.result.files if f.path == path), None)

    def _show_diff(self, current, _previous=None) -> None:
        if current is None:
            self.before.clear()
            self.after.clear()
            return
        path = current.data(0, ROLE_PATH) or current.data(0, ROLE_FILE)
        index = current.data(0, ROLE_MATCH)
        file_result = self._file_for_path(path)
        if file_result is None or index is None:
            if file_result and file_result.matches:
                index = 0
            else:
                self.before.clear()
                self.after.clear()
                return
        match = file_result.matches[int(index)]
        start = file_result.content.rfind("\n", 0, max(0, match.start - 1))
        start = 0 if start < 0 else start + 1
        for _ in range(2):
            previous = file_result.content.rfind("\n", 0, max(0, start - 1))
            if previous < 0:
                break
            start = previous + 1
        end = file_result.content.find("\n", match.end)
        if end < 0:
            end = len(file_result.content)
        for _ in range(2):
            following = file_result.content.find("\n", end + 1)
            if following < 0:
                break
            end = following
        before = file_result.content[start:end]
        after = before[:match.start - start] + match.replacement + before[match.end - start:]
        self.before.setPlainText(before)
        self.after.setPlainText(after)
        offset = match.start - start
        self._mark(self.before, offset, offset + (match.end - match.start))
        self._mark(self.after, offset, offset + len(match.replacement))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._reveal_current)

    def _reveal_current(self) -> None:
        self._show_diff(self.tree.currentItem())

    @staticmethod
    def _mark(box: QPlainTextEdit, start: int, end: int) -> None:
        """Highlight the changed span and scroll it into view, so a match far to the right of a
        long line is still what the reviewer sees (redone once the dialog is shown and laid out)."""
        cursor = box.textCursor()
        cursor.setPosition(end)
        box.setTextCursor(cursor)
        box.ensureCursorVisible()
        cursor.setPosition(start)
        box.setTextCursor(cursor)
        box.ensureCursorVisible()
        if end <= start:
            box.setExtraSelections([])
            return
        span = QTextEdit.ExtraSelection()
        marked = box.textCursor()
        marked.setPosition(end, QTextCursor.KeepAnchor)
        span.cursor = marked
        span.format.setBackground(QColor(themes.current().p.search_current))
        box.setExtraSelections([span])

    def _accept(self) -> None:
        if not any(self.selected().values()):
            message.info(self, "No matches selected", "Check at least one match to replace.",
                         window_title="Replace in Files")
            return
        self.accept()


class ProjectSearchPanel(QWidget):
    locationActivated = Signal(str, int, int)
    filesChanged = Signal(list)
    helpRequested = Signal()

    def __init__(self, project_provider: Callable | None = None,
                 editors_provider: Callable | None = None,
                 current_editor_provider: Callable | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("searchPanel")
        self.project_provider = project_provider
        self.editors_provider = editors_provider
        self.current_editor_provider = current_editor_provider
        self.worker: SearchWorker | None = None
        self.last_result: SearchResult | None = None
        self._preview_when_done = False
        self._build_ui()
        self._set_empty("Find in files", "Search source, headers, configuration and documentation "
                                         "across this ForgeM project.")

    def _build_ui(self) -> None:
        self.controls = QWidget()
        self.controls.setObjectName("searchControls")
        query_row = QHBoxLayout()
        query_row.setContentsMargins(0, 0, 0, 0)
        query_row.setSpacing(SPACE["xs"])
        self.query = QLineEdit()
        self.query.setObjectName("findEdit")
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText("Find in files")
        self.query.setAccessibleName("Find in files")
        self.query.addAction(icon("find"), QLineEdit.LeadingPosition)
        self.search_button = QPushButton("Search")
        self.search_button.setProperty("compact", True)
        self.search_button.setProperty("primary", True)
        self.search_button.setIcon(icon("find"))
        self.cancel_button = QToolButton()
        self.cancel_button.setIcon(icon("stop"))
        self.cancel_button.setToolTip("Cancel this search")
        self.cancel_button.setAccessibleName("Cancel search")
        self.cancel_button.setAutoRaise(True)
        self.cancel_button.hide()
        query_row.addWidget(self.query, 1)
        query_row.addWidget(self.search_button)
        query_row.addWidget(self.cancel_button)

        option_row = QHBoxLayout()
        option_row.setContentsMargins(0, 0, 0, 0)
        option_row.setSpacing(SPACE["xs"])
        self.case_box = _options_button("Aa", "Match case")
        self.word_box = _options_button("W", "Match whole word")
        self.regex_box = _options_button(".*", "Regular expression")
        self.multiline_box = _options_button("ML", "Let . match new lines in regular expressions")
        for box in (self.case_box, self.word_box, self.regex_box, self.multiline_box):
            option_row.addWidget(box)
        option_row.addStretch(1)
        self.help_button = QToolButton()
        self.help_button.setIcon(icon("help"))
        self.help_button.setAutoRaise(True)
        self.help_button.setToolTip("Open the Find and Replace guide")
        self.help_button.setAccessibleName("Find and Replace help")
        option_row.addWidget(self.help_button)

        self.scope = QComboBox()
        self.scope.addItem("Project files on disk", "tree")
        self.scope.addItem("Project file list", "files")
        self.scope.addItem("Open editors", "open")
        self.scope.setToolTip("Where to search: the whole project folder, only files in the project, "
                              "or the files currently open in the editor")

        self.include_edit = QLineEdit()
        self.include_edit.setPlaceholderText("Include: *.c, *.h, src/**")
        self.include_edit.setToolTip("Include patterns separated by commas. Empty searches every text file.")
        self.include_edit.setClearButtonEnabled(True)
        self.exclude_edit = QLineEdit()
        self.exclude_edit.setPlaceholderText("Exclude: build/**, *.map")
        self.exclude_edit.setToolTip("Additional exclusions. Build output, VCS metadata, binaries and caches "
                                     "are always skipped by default.")
        self.exclude_edit.setClearButtonEnabled(True)

        self.replace_panel = QWidget()
        self.replace_panel.setObjectName("searchReplaceRow")
        replace_row = QHBoxLayout(self.replace_panel)
        replace_row.setContentsMargins(0, 0, 0, 0)
        replace_row.setSpacing(SPACE["xs"])
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("Replace with")
        self.replace_edit.setClearButtonEnabled(True)
        self.preview_button = QPushButton("Preview…")
        self.preview_button.setProperty("compact", True)
        self.preview_button.setIcon(icon("replace"))
        self.preview_button.setToolTip("Preview every affected file and match before writing")
        replace_row.addWidget(self.replace_edit, 1)
        replace_row.addWidget(self.preview_button)
        self.replace_panel.hide()

        self.progress = QProgressBar()
        self.progress.setProperty("slim", True)
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 0)
        self.progress.hide()

        from forgem.ui.widgets import ElidedLabel
        self.status = ElidedLabel("")
        self.status.setObjectName("searchStatus")

        controls_layout = QVBoxLayout(self.controls)
        controls_layout.setContentsMargins(SPACE["md"], SPACE["md"], SPACE["md"], SPACE["sm"])
        controls_layout.setSpacing(SPACE["xs"])
        controls_layout.addLayout(query_row)
        controls_layout.addLayout(option_row)
        controls_layout.addWidget(self.scope)
        controls_layout.addWidget(self.include_edit)
        controls_layout.addWidget(self.exclude_edit)
        controls_layout.addWidget(self.replace_panel)
        controls_layout.addWidget(self.progress)
        controls_layout.addWidget(self.status)

        self.tree = self._result_tree()
        self.empty = EmptyState(self.tree, "Find in files", "")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.controls)
        layout.addWidget(self.tree, 1)

        self.query.textChanged.connect(self._clear_error)
        self.query.returnPressed.connect(self.search)
        self.replace_edit.returnPressed.connect(self.preview_replacements)
        self.search_button.clicked.connect(self.search)
        self.cancel_button.clicked.connect(self.cancel)
        self.preview_button.clicked.connect(self.preview_replacements)
        self.help_button.clicked.connect(self.helpRequested)
        self.tree.itemActivated.connect(self._activate)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)

    def _result_tree(self):
        from forgem.ui.widgets import flat_tree
        tree = flat_tree(["Result", "Line"])
        tree.setObjectName("searchResults")
        tree.setItemDelegate(SearchResultDelegate(tree))
        tree.setIconSize(QSize(18, 18))
        tree.header().setStretchLastSection(False)
        tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        return tree

    def _set_empty(self, title: str, text: str, action: str = "") -> None:
        self.empty.set_message(title, text, action)
        self.empty.show()
        self.empty.raise_()

    def _clear_error(self, *_args) -> None:
        self.query.setProperty("error", False)
        self.query.style().unpolish(self.query)
        self.query.style().polish(self.query)

    def set_project(self, project) -> None:
        self._project_value = project
        if project is None:
            self.last_result = None
            self._set_empty("No project", "Open a project, or search the files currently open in the editor.")

    def open(self, replace: bool = False) -> None:
        self.replace_panel.setVisible(replace)
        editor = self.current_editor_provider() if callable(self.current_editor_provider) else None
        if editor is None:
            editors = self._editors()
            editor = editors[0] if editors else None
        selection = ""
        if editor is not None:
            selected = editor.textCursor().selectedText().replace("\u2029", "\n")
            if selected and "\n" not in selected:
                selection = selected
        if selection:
            self.query.setText(selection)
        self.show()
        self.raise_()
        target = self.replace_edit if replace and self.query.text() else self.query
        target.setFocus()
        target.selectAll()
        if self.query.text() and (self.last_result is None or self.last_result.request.query != self.query.text()):
            self.search()

    def _project(self):
        return self.project_provider() if callable(self.project_provider) else None

    def _editors(self) -> list:
        values = self.editors_provider() if callable(self.editors_provider) else []
        return list(values or [])

    def request(self) -> SearchRequest:
        project = self._project()
        scope = self.scope.currentData()
        roots: tuple[str, ...] = ()
        files: tuple[str, ...] = ()
        if scope == "open":
            files = tuple(ed.path for ed in self._editors() if getattr(ed, "path", ""))
        elif project is not None and scope == "files":
            files = tuple(project.abspath(rel) for rel in project.all_files())
        elif project is not None:
            roots = (project.directory,)
        else:
            files = tuple(ed.path for ed in self._editors() if getattr(ed, "path", ""))
        return SearchRequest(
            query=self.query.text(),
            replace=self.replace_edit.text(),
            roots=roots,
            files=files,
            include=split_patterns(self.include_edit.text()),
            exclude=split_patterns(self.exclude_edit.text()),
            case_sensitive=self.case_box.isChecked(),
            whole_word=self.word_box.isChecked(),
            regex=self.regex_box.isChecked(),
            multiline=self.multiline_box.isChecked(),
        )

    def search(self, *_args, preview: bool = False) -> bool:
        """Start a search.  A search that is still running is replaced: it is cancelled and its
        late progress and results are ignored (only the Cancel button stops searching)."""
        if self.worker is not None:
            superseded, self.worker = self.worker, None
            superseded.cancel()
            self._set_busy(False)
        request = self.request()
        if not request.query:
            self._set_empty("Type something to find", "Enter text or a regular expression, then press Enter.")
            self.query.setFocus()
            return False
        if not request.roots and not request.files:
            self._set_empty("Nothing to search", "Open a project or an editor, then search again.")
            return False
        self._preview_when_done = preview
        self.query.setProperty("error", False)
        self.query.style().unpolish(self.query)
        self.query.style().polish(self.query)
        self.empty.hide()
        self.tree.clear()
        self.last_result = None
        self._set_busy(True)
        worker = SearchWorker(request, self)
        self.worker = worker
        worker.progress.connect(self._progress)
        worker.finishedSearch.connect(self._finished)
        worker.finished.connect(worker.deleteLater)
        worker.start()
        return True

    def cancel(self) -> None:
        if self.worker is not None:
            self.worker.cancel()
            self.status.setText("Cancelling…")
            self.cancel_button.setEnabled(False)

    def _set_busy(self, busy: bool) -> None:
        self.search_button.setEnabled(not busy)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)
        self.progress.setVisible(busy)
        self.preview_button.setEnabled(not busy)
        if busy:
            self.status.setText("Searching…")

    def _progress(self, current: int, total: int, path: str) -> None:
        if self.sender() is not None and self.sender() is not self.worker:
            return
        self.status.setText(f"{current:,} / {total:,} · {os.path.basename(path)}")

    def _finished(self, result: SearchResult) -> None:
        if self.sender() is not None and self.sender() is not self.worker:
            return                                  # a replaced search finishing late
        self.worker = None
        self._set_busy(False)
        self.last_result = result
        if result.cancelled:
            self.status.setText(f"Search cancelled · {result.total_matches:,} matches in "
                                f"{result.matched_files:,} files")
            self.refresh_results()
            self._preview_when_done = False
            return
        if result.error:
            self.query.setProperty("error", True)
            self.query.style().unpolish(self.query)
            self.query.style().polish(self.query)
            self.query.setToolTip(result.error)
            self.status.setText(result.error)
            self._set_empty("Search could not run", result.error)
            self._preview_when_done = False
            return
        self.refresh_results()
        suffix = " · result limit reached" if result.truncated else ""
        errors = f" · {len(result.errors)} unreadable" if result.errors else ""
        self.status.setText(f"{result.total_matches:,} matches in {result.matched_files:,} files · "
                            f"{result.scanned:,} searched{suffix}{errors}")
        self.status.setToolTip("\n".join(result.errors))
        if result.total_matches == 0:
            self._set_empty("No matches", "Try a different query or widen the include patterns.")
        if self._preview_when_done:
            self._preview_when_done = False
            self._show_preview()

    def refresh_results(self) -> None:
        result = self.last_result
        self.tree.clear()
        if result is None:
            return
        for file_result in result.files:
            parent = QTreeWidgetItem([file_result.rel_path, f"{len(file_result.matches)}"])
            parent.setIcon(0, file_icon(file_result.path))
            parent.setData(0, ROLE_PATH, file_result.path)
            parent.setData(0, ROLE_FILE, file_result.path)
            parent.setToolTip(0, file_result.path)
            parent.setToolTip(1, f"{len(file_result.matches)} matches")
            self.tree.addTopLevelItem(parent)
            for index, match in enumerate(file_result.matches):
                child = QTreeWidgetItem([match.excerpt, f"{match.line}:{match.column}"])
                child.setData(0, ROLE_PATH, file_result.path)
                child.setData(0, ROLE_LINE, match.line)
                child.setData(0, ROLE_COLUMN, match.column)
                child.setData(0, ROLE_MATCH, index)
                child.setData(0, ROLE_EXCERPT, match.excerpt)
                child.setData(0, ROLE_EXCERPT_START, match.excerpt_start)
                child.setData(0, ROLE_EXCERPT_END, match.excerpt_end)
                child.setToolTip(0, f"{file_result.path}:{match.line}:{match.column}\n{match.line_text}")
                parent.addChild(child)
            if result.total_matches <= 200:
                parent.setExpanded(True)
        if result.total_matches:
            self.empty.hide()

    def _activate(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        path = item.data(0, ROLE_PATH)
        if not path:
            return
        self.locationActivated.emit(path, int(item.data(0, ROLE_LINE) or 1),
                                    int(item.data(0, ROLE_COLUMN) or 1))

    def _context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        path = item.data(0, ROLE_PATH)
        if not path:
            return
        menu = QMenu(self)
        menu.addAction(icon("open"), "Open", lambda: self._activate(item))
        menu.addAction(icon("copy"), "Copy File Path", lambda: QApplication.clipboard().setText(path))
        line = item.data(0, ROLE_LINE)
        if line:
            location = f"{path}:{line}:{item.data(0, ROLE_COLUMN)}"
            menu.addAction(icon("copy"), "Copy Location", lambda: QApplication.clipboard().setText(location))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def preview_replacements(self, *_args) -> None:
        if self.worker is not None:
            return
        request = self.request()
        result = self.last_result
        same = result is not None and (
            result.request.query == request.query
            and result.request.case_sensitive == request.case_sensitive
            and result.request.whole_word == request.whole_word
            and result.request.regex == request.regex
            and result.request.multiline == request.multiline
            and result.request.include == request.include
            and result.request.exclude == request.exclude
            and result.request.replace == request.replace
            and result.request.roots == request.roots
            and result.request.files == request.files
        )
        if not same:
            self.search(preview=True)
            return
        self._show_preview()

    def _show_preview(self) -> None:
        result = self.last_result
        if result is None or not result.files:
            self._set_empty("No matches to replace", "Run a search first, then review its matches here.")
            return
        dialog = ReplacePreviewDialog(result, self)
        try:
            accepted = dialog.exec() == QDialog.Accepted
            selected = dialog.selected() if accepted else {}
        finally:
            dialog.deleteLater()
        if not accepted or not selected:
            return
        report = self.apply_replacement_selection(result, selected)
        if report.changed_matches:
            self.status.setText(f"Replaced {report.changed_matches:,} matches in "
                                f"{report.changed_files:,} files · backup: {report.backup_dir}")
        else:
            self.status.setText("Nothing was written.")
        if report.skipped:
            message.warning(
                self, "Some files were not changed",
                "ForgeM changed every safe selection and left the rest untouched.",
                "\n".join(report.skipped[:12]) + ("\n…" if len(report.skipped) > 12 else ""),
                window_title="Replace in Files")
        self.search()

    def apply_replacement_selection(self, result: SearchResult,
                                    selected: dict[str, set[int]]) -> ApplyReport:
        report = ApplyReport()
        editors = self._editors()
        by_path = {os.path.normpath(ed.path): ed for ed in editors if getattr(ed, "path", "")}
        modified = {path for path, ed in by_path.items() if ed.is_modified}
        project = self._project()
        base = os.path.join(project.directory, ".forgem") if project is not None else None
        if base is None:
            from forgem.core.settings import config_dir
            base = config_dir()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup_dir = os.path.join(base, "backups", f"search-replace-{stamp}")
        suffix = 1
        while os.path.exists(backup_dir):
            suffix += 1
            backup_dir = os.path.join(base, "backups", f"search-replace-{stamp}-{suffix}")
        prepared: list[tuple[FileResult, str, bytes, bytes, int]] = []

        for file_result in result.files:
            indexes = selected.get(file_result.path)
            if not indexes:
                continue
            path = os.path.normpath(file_result.path)
            if path in modified:
                report.skipped.append(f"{file_result.rel_path}: it has unsaved editor changes. Save it first.")
                continue
            if not os.access(path, os.W_OK):
                report.skipped.append(f"{file_result.rel_path}: the file is read-only.")
                continue
            try:
                with open(path, "rb") as fh:
                    current = fh.read()
            except OSError as exc:
                report.skipped.append(f"{file_result.rel_path}: {exc}")
                continue
            if hashlib.sha256(current).hexdigest() != file_result.digest:
                report.skipped.append(f"{file_result.rel_path}: it changed on disk after the search. Search again.")
                continue
            if file_result.encoding == LOSSY_ENCODING:
                report.skipped.append(f"{file_result.rel_path}: it is not valid UTF-8 text; writing it back "
                                      "would change bytes that could not be decoded.")
                continue
            chosen = [file_result.matches[i] for i in sorted(indexes) if 0 <= i < len(file_result.matches)]
            new_content, count = apply_replacements(file_result.content, chosen)
            if count == 0:
                continue
            try:
                new_data = new_content.encode(file_result.encoding)
            except (UnicodeEncodeError, LookupError) as exc:
                report.skipped.append(f"{file_result.rel_path}: {exc}")
                continue
            if new_data == current:
                continue
            prepared.append((file_result, path, current, new_data, count))

        if not prepared:
            return report
        try:
            os.makedirs(backup_dir, exist_ok=True)
            manifest = {"created": datetime.now().isoformat(timespec="seconds"),
                        "note": "Original files are beside this manifest. Restore them manually if needed.",
                        "files": []}
            for index, (file_result, path, current, _new, _count) in enumerate(prepared):
                backup_name = f"{index:04d}-{hashlib.sha256(path.encode()).hexdigest()[:10]}-{os.path.basename(path)}"
                backup_path = os.path.join(backup_dir, backup_name)
                with open(backup_path, "wb") as fh:
                    fh.write(current)
                manifest["files"].append({
                    "path": path,
                    "relative_path": file_result.rel_path,
                    "backup": backup_name,
                    "sha256_before": file_result.digest,
                    "sha256_after": hashlib.sha256(_new).hexdigest(),
                })
            with open(os.path.join(backup_dir, "manifest.json"), "w", encoding="utf-8") as fh:
                json.dump(manifest, fh, indent=2)
                fh.write("\n")
        except OSError as exc:
            report.skipped.append(f"Could not create the recovery backup: {exc}")
            return report

        report.backup_dir = backup_dir
        for file_result, path, _current, new_data, count in prepared:
            try:
                mode = stat.S_IMODE(os.stat(path).st_mode)
                fd, temporary = tempfile.mkstemp(prefix=".forgem-replace-", dir=os.path.dirname(path))
                try:
                    with os.fdopen(fd, "wb") as fh:
                        fh.write(new_data)
                        fh.flush()
                        os.fsync(fh.fileno())
                    os.chmod(temporary, mode)
                    os.replace(temporary, path)
                    temporary = ""
                finally:
                    if temporary and os.path.exists(temporary):
                        os.unlink(temporary)
            except OSError as exc:
                report.skipped.append(f"{file_result.rel_path}: write failed ({exc}); the backup is intact.")
                report.partial = True
                continue
            report.changed_files += 1
            report.changed_matches += count
            report.changed_paths.append(path)
            editor = by_path.get(path)
            if editor is not None and not editor.is_modified:
                line, column = editor.cursor_line_col()
                try:
                    editor.load(path)
                    editor.go_to_line(line, column, focus=False)
                except OSError:
                    pass
        if report.changed_paths:
            self.filesChanged.emit(report.changed_paths)
        return report
