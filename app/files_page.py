"""原文件管理页：查看、定位、复制和重新关联书目的源文件。"""

from __future__ import annotations

import os
import re
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .models import LibraryBook
from .storage import Store
from .theme import Theme
from .widgets import SearchBox


def _display_path(path: str) -> str:
    if not path:
        return ""
    normalized = os.path.normpath(path)
    home = os.path.normpath(os.path.expanduser("~"))
    try:
        if os.path.normcase(normalized) == os.path.normcase(home):
            return "~"
        prefix = home + os.sep
        if os.path.normcase(normalized).startswith(os.path.normcase(prefix)):
            return "~" + normalized[len(home):]
        # 同一台机器上把书放在其他盘的用户目录时，也隐去用户名。
        matched = re.match(r"^[A-Za-z]:\\Users\\[^\\]+\\(.*)$", normalized)
        if matched:
            return "~" + os.sep + matched.group(1)
    except (OSError, ValueError):
        pass
    return normalized


class FileRow(QFrame):
    open_requested = Signal(str)
    locate_requested = Signal(str)
    relink_requested = Signal(str)
    remove_requested = Signal(str)

    def __init__(
        self,
        book: LibraryBook,
        store: Store,
        theme: Theme,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.book = book
        self._store = store
        self._theme = theme
        self.setObjectName("BookRow")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 13, 14, 13)
        layout.setSpacing(14)

        info = QVBoxLayout()
        info.setSpacing(4)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title = QLabel(book.title, self)
        title.setStyleSheet("font-size: 14px; font-weight: 600;")
        title_row.addWidget(title)
        fmt = QLabel(book.format_display, self)
        fmt.setObjectName("Faint")
        title_row.addWidget(fmt)
        if not book.source_available:
            missing = QLabel("原件缺失", self)
            missing.setObjectName("MissingBadge")
            title_row.addWidget(missing)
        title_row.addStretch(1)
        info.addLayout(title_row)

        source = _display_path(book.source_path)
        path_label = QLabel(source or "（没有记录原文件路径）", self)
        path_label.setObjectName("Muted")
        path_label.setWordWrap(True)
        path_label.setToolTip(source)
        info.addWidget(path_label)

        detail = f"{book.word_display}   ·   {book.chapter_count} 章"
        if book.fmt == "ocr" and book.path and book.path != book.original_path:
            detail += f"   ·   阅读副本：{os.path.basename(book.path)}"
        meta = QLabel(detail, self)
        meta.setObjectName("CardMeta")
        info.addWidget(meta)
        layout.addLayout(info, 1)

        actions = QVBoxLayout()
        actions.setSpacing(6)
        open_button = QPushButton("阅读", self)
        open_button.setObjectName("Ghost")
        open_button.setCursor(Qt.PointingHandCursor)
        open_button.clicked.connect(lambda: self.open_requested.emit(self.book.id))
        actions.addWidget(open_button, 0, Qt.AlignRight)

        button_row = QHBoxLayout()
        button_row.setSpacing(6)
        locate = QPushButton("定位", self)
        locate.setObjectName("Ghost")
        locate.clicked.connect(lambda: self.locate_requested.emit(self.book.id))
        button_row.addWidget(locate)
        copy = QPushButton("复制路径", self)
        copy.setObjectName("Ghost")
        copy.clicked.connect(self._copy_path)
        button_row.addWidget(copy)
        relink = QPushButton("重新关联", self)
        relink.setObjectName("Ghost")
        relink.clicked.connect(lambda: self.relink_requested.emit(self.book.id))
        button_row.addWidget(relink)
        remove = QPushButton("移除", self)
        remove.setObjectName("Ghost")
        remove.clicked.connect(lambda: self.remove_requested.emit(self.book.id))
        button_row.addWidget(remove)
        actions.addLayout(button_row)
        layout.addLayout(actions)

    def _copy_path(self) -> None:
        path = os.path.normpath(self.book.source_path) if self.book.source_path else ""
        if path:
            QApplication.clipboard().setText(path)


class FilesPage(QWidget):
    open_requested = Signal(str)
    locate_requested = Signal(str)
    relink_requested = Signal(str)
    remove_requested = Signal(str)
    notice = Signal(str)

    def __init__(self, store: Store, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.store = store
        self._theme = theme
        self._rows: List[FileRow] = []
        self._query = ""
        self.setObjectName("ContentArea")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        root.addWidget(self.scroll)
        body = QWidget(self.scroll)
        body.setObjectName("ScrollBody")
        self.scroll.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(40, 28, 40, 40)
        layout.setSpacing(0)

        title = QLabel("原文件", body)
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        self.subtitle = QLabel("查看书目对应的源文件，定位或重新关联被移动的文件。", body)
        self.subtitle.setObjectName("PageSubtitle")
        layout.addWidget(self.subtitle)
        layout.addSpacing(16)
        self.search = SearchBox("搜索书名或文件路径", theme, width=320, parent=body)
        self.search.textChanged.connect(self._on_search)
        layout.addWidget(self.search)
        layout.addSpacing(16)

        self.holder = QWidget(body)
        self.list_layout = QVBoxLayout(self.holder)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(10)
        layout.addWidget(self.holder)
        layout.addStretch(1)
        self.refresh()

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.search.set_theme(theme)
        self.refresh()

    def focus_search(self) -> None:
        self.search.focus()

    def _on_search(self, text: str) -> None:
        self._query = text.strip().lower()
        self.refresh()

    def refresh(self, preserve_scroll: bool = True) -> None:
        position = self.scroll.verticalScrollBar().value() if preserve_scroll else 0
        for row in self._rows:
            row.setParent(None)
            row.deleteLater()
        self._rows = []
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        books = []
        for book in self.store.books:
            source = book.source_path
            if not source:
                continue
            if self._query and self._query not in book.title.lower() and self._query not in source.lower():
                continue
            books.append(book)
        books.sort(key=lambda book: book.title)
        self.subtitle.setText(
            f"共 {len(books)} 个原文件  ·  阅读副本由墨阅生成，原文件不会被修改。"
            if books
            else "查看书目对应的源文件，定位或重新关联被移动的文件。"
        )
        for book in books:
            row = FileRow(book, self.store, self._theme, self.holder)
            row.open_requested.connect(self.open_requested)
            row.locate_requested.connect(self.locate_requested)
            row.relink_requested.connect(self.relink_requested)
            row.remove_requested.connect(self.remove_requested)
            row.remove_requested.connect(self.remove_requested)
            self.list_layout.addWidget(row)
            self._rows.append(row)
        self.scroll.verticalScrollBar().setValue(position)
